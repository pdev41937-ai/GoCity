import hashlib
import hmac
import os
from datetime import timedelta
from typing import Any

import httpx
from fastapi import HTTPException, Request
from sqlalchemy import case, or_, update
from sqlalchemy.orm import Session

from backend.dispatch import utc_now
from backend.models import OTPChallenge, OTPThrottle
from backend.phone_numbers import stored_phone_key
from backend.security import SECRET_KEY, verify_otp

TwilioConfig = tuple[str, str, str]
SMS_RESEND_SECONDS = 60


def provider(purpose: str) -> TwilioConfig | None:
    selected = os.getenv("OTP_PROVIDER", "mock")
    if selected == "mock" and os.getenv("APP_ENV") != "production" and os.getenv("RENDER") != "true":
        return None
    services = [os.getenv(f"TWILIO_VERIFY_{kind}_SID", "") for kind in ("LOGIN", "RESET", "PHONE")]
    account, token = os.getenv("TWILIO_ACCOUNT_SID", ""), os.getenv("TWILIO_AUTH_TOKEN", "")
    if (selected != "twilio" or not account.startswith("AC") or not token or
        not all(sid.startswith("VA") and sid.isalnum() for sid in services) or len(set(services)) != 3):
        raise HTTPException(status_code=503, detail="Phone verification provider is unavailable")
    return account, token, services[{"login": 0, "reset": 1, "phone": 2}[purpose.split(":")[0]]]


def twilio(config: TwilioConfig, path: str, data: dict[str, str]) -> dict[str, Any]:
    account, token, service = config
    try:
        response = httpx.post(f"https://verify.twilio.com/v2/Services/{service}/{path}",
            data=data, auth=(account, token), timeout=8)
        if response.status_code == 429:
            raise HTTPException(status_code=429, detail="Please wait before requesting another OTP")
        if path == "VerificationCheck" and response.status_code == 404:
            return {}
        if path == "Verifications" and response.is_error:
            error = response.json()
            if isinstance(error, dict) and error.get("code") in (60205, 60600, 60605, 60607, 60610, 60612):
                raise HTTPException(status_code=422, detail="SMS verification is unavailable for this country or number.")
        response.raise_for_status()
        result = response.json()
        if not isinstance(result, dict):
            raise ValueError("Invalid Verify response")
        return result
    except (httpx.HTTPError, ValueError):
        raise HTTPException(status_code=502, detail="Phone verification provider is unavailable") from None


def send_sms(config: TwilioConfig, phone: str) -> str:
    target = stored_phone_key(phone)
    result = twilio(config, "Verifications", {"To": target, "Channel": "sms"})
    sid = result.get("sid")
    if not isinstance(sid, str) or not sid.startswith("VE") or len(sid) != 34 or (
        result.get("status") != "pending" or result.get("to") != target
    ):
        raise HTTPException(status_code=502, detail="SMS could not be sent. Try again later.")
    return sid


def reserve_sms(db: Session, request: Request, phone: str) -> None:
    ip = request.client.host if request.client else "unknown"
    limit(db, "ip:" + ip, 600, 15)
    subject = "phone:" + stored_phone_key(phone)
    limit(db, subject, SMS_RESEND_SECONDS, 1)
    limit(db, subject, 3600, 5)


def limit(
    db: Session, subject: str, seconds: int, maximum: int, detail: str = "Please wait before requesting another OTP",
) -> None:
    now = utc_now()
    key = hmac.new(SECRET_KEY.encode(), f"{seconds}:{subject}".encode(), hashlib.sha256).hexdigest()
    table = OTPThrottle.__table__
    if db.bind.dialect.name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:
        from sqlalchemy.dialects.postgresql import insert
    expired = table.c.resets_at <= now
    resets = now + timedelta(seconds=seconds)
    statement = insert(table).values(key=key, attempts=1, resets_at=resets).on_conflict_do_update(
        index_elements=[table.c.key],
        set_={"attempts": case((expired, 1), else_=table.c.attempts + 1),
            "resets_at": case((expired, resets), else_=table.c.resets_at)},
        where=or_(expired, table.c.attempts < maximum),
    ).returning(table.c.key)
    if db.execute(statement).scalar_one_or_none() is None:
        raise HTTPException(status_code=429, detail=detail)


def validate_phone(phone):
    if len(phone) != 10 or not phone.isascii() or not phone.isdigit():
        raise HTTPException(status_code=422, detail="Enter a 10-digit mobile number")


def check_challenge(db, phone, purpose, code):
    validate_phone(phone)
    config = provider(purpose)
    row = db.query(OTPChallenge).filter_by(phone=phone, purpose=purpose, used=False).order_by(
        OTPChallenge.id.desc()).with_for_update().first()
    if not row or row.expires_at <= utc_now():
        raise HTTPException(status_code=400, detail="OTP expired or not found")
    statement = update(OTPChallenge).where(
        OTPChallenge.id == row.id, OTPChallenge.attempts < 5, OTPChallenge.used.is_(False),
    ).values(attempts=OTPChallenge.attempts + 1).returning(OTPChallenge.id)
    if db.execute(statement).scalar_one_or_none() is None:
        raise HTTPException(status_code=429, detail="Maximum verification attempts exceeded")
    marker = row.otp_hash
    valid = False
    if config and marker.startswith("twilio:"):
        sid = marker.removeprefix("twilio:")
        try:
            result = twilio(config, "VerificationCheck", {"VerificationSid": sid, "Code": code})
        except HTTPException:
            db.commit()
            raise
        valid = result.get("status") == "approved" and result.get("sid") == sid and result.get("to") == stored_phone_key(phone)
    elif not config and not marker.startswith("twilio:"):
        valid = verify_otp(code, marker)
    if not valid:
        db.commit()
        raise HTTPException(status_code=400, detail="Invalid OTP")
    row.used = True
    return row
