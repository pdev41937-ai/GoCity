import hashlib
import hmac
import logging
import os
import secrets
from datetime import timedelta
from uuid import uuid4

import httpx
from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.exc import SQLAlchemyError

from backend.database import SessionLocal
from backend.dispatch import utc_now
from backend.models import EmailOTPChallenge
from backend.otp import limit
from backend.security import PRIVATE_JWT_SECRET, SECRET_KEY

logger = logging.getLogger(__name__)
RESEND_SECONDS = 60
EXPIRY_SECONDS = 300
MAX_ATTEMPTS = 5


def brevo_config():
    if os.getenv("RENDER") == "true" and not PRIVATE_JWT_SECRET:
        return None
    api_key = os.getenv("BREVO_API_KEY", "").strip()
    email = os.getenv("BREVO_SENDER_EMAIL", "").strip()
    name = os.getenv("BREVO_SENDER_NAME", "").strip()
    return (api_key, email, name) if api_key and email and name else None


def email_registration_required():
    return os.getenv("APP_ENV") == "production" or os.getenv("RENDER") == "true" or brevo_config() is not None


def otp_digest(challenge_id, purpose, code):
    message = f"email-otp:{challenge_id}:{purpose}:{code}".encode()
    return hmac.new(SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


def deliver(config, email, code, challenge_id):
    api_key, sender, name = config
    try:
        response = httpx.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={"api-key": api_key, "Accept": "application/json"},
            json={"sender": {"email": sender, "name": name}, "to": [{"email": email}],
                  "subject": "Your GoCity verification code",
                  "textContent": f"Your GoCity verification code is {code}. It expires in 5 minutes. "
                                 "If you did not request this code, you can ignore this email."},
            timeout=8,
        )
        response.raise_for_status()
        return
    except httpx.HTTPStatusError as exc:
        logger.warning("Brevo rejected an OTP email with HTTP %s", exc.response.status_code)
    except httpx.HTTPError as exc:
        logger.warning("Brevo OTP delivery failed (%s)", type(exc).__name__)

    try:
        with SessionLocal.begin() as db:
            db.execute(update(EmailOTPChallenge).where(EmailOTPChallenge.id == challenge_id).values(used=True))
    except SQLAlchemyError:
        logger.error("Could not invalidate an undelivered email OTP")


def request_code(db, request, tasks, email, purpose, account_id=None, *, send):
    config = brevo_config()
    if config is None:
        raise HTTPException(status_code=503, detail="Email verification is unavailable")
    ip = request.client.host if request.client else "unknown"
    limit(db, f"email-otp:ip:{ip}", 600, 15)
    limit(db, f"email-otp:{email}", RESEND_SECONDS, 1)
    limit(db, f"email-otp:{email}", 3600, 5)
    challenge_id = str(uuid4())
    if send:
        code = f"{secrets.randbelow(1_000_000):06d}"
        db.execute(update(EmailOTPChallenge).where(
            EmailOTPChallenge.email == email, EmailOTPChallenge.purpose == purpose,
            EmailOTPChallenge.account_id == account_id, EmailOTPChallenge.used.is_(False),
        ).values(used=True))
        db.add(EmailOTPChallenge(id=challenge_id, email=email, account_id=account_id, purpose=purpose,
                                 otp_hash=otp_digest(challenge_id, purpose, code),
                                 expires_at=utc_now() + timedelta(seconds=EXPIRY_SECONDS)))
        tasks.add_task(deliver, config, email, code, challenge_id)
    db.commit()
    return {"challenge_id": challenge_id, "resend_after_seconds": RESEND_SECONDS}


def verify_code(db, proof, purpose, account_id=None):
    if os.getenv("RENDER") == "true" and not PRIVATE_JWT_SECRET:
        raise HTTPException(status_code=503, detail="Email verification is unavailable")
    challenge_id = str(proof.challenge_id)
    statement = update(EmailOTPChallenge).where(
        EmailOTPChallenge.id == challenge_id, EmailOTPChallenge.email == proof.email.lower(),
        EmailOTPChallenge.purpose == purpose, EmailOTPChallenge.account_id == account_id,
        EmailOTPChallenge.used.is_(False), EmailOTPChallenge.expires_at > utc_now(),
        EmailOTPChallenge.attempts < MAX_ATTEMPTS,
    ).values(attempts=EmailOTPChallenge.attempts + 1).returning(EmailOTPChallenge.otp_hash)
    expected = db.execute(statement).scalar_one_or_none()
    if expected is None or not hmac.compare_digest(expected, otp_digest(challenge_id, purpose, proof.otp)):
        db.commit()
        raise HTTPException(status_code=400, detail="Invalid or expired verification code")
    db.execute(update(EmailOTPChallenge).where(EmailOTPChallenge.id == challenge_id).values(used=True))
