"""Passwordless sign-in and staged phone enrollment."""
from datetime import timedelta
import hashlib
from ipaddress import ip_address
import os
import re
import secrets
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.database import engine, get_db
from backend.demo_config import DEMO_OTP_CODE, LOCAL_HOSTS, is_demo_database, is_hosted_environment
from backend.dispatch import utc_now
from backend.hosted_demo_config import hosted_demo_enabled, is_hosted_demo_database
from backend.models import MobileChallenge, User
from backend.otp import SMS_RESEND_SECONDS, TwilioConfig, limit, reserve_sms, send_sms, twilio
from backend.phone_numbers import normalize_mobile, phone_identity, stored_phone_key
from backend.sessions import AccountProfile, account_profile, current_user, issue_session, revoke_sessions

AuthMode = Literal["legacy", "pilot", "sms"]
MobileNumber = Annotated[str, StringConstraints(strip_whitespace=True, max_length=32), AfterValidator(normalize_mobile)]
MobileRole = Literal["user", "driver"]
MAX_ATTEMPTS = 5
DEMO_SID_PREFIX = "MO"


def auth_mode() -> AuthMode:
    mode = os.getenv("GOCITY_AUTH_MODE", "legacy")
    if mode not in ("legacy", "pilot", "sms"):
        raise RuntimeError("GOCITY_AUTH_MODE must be legacy, pilot, or sms")
    return mode


def demo_otp() -> str:
    if hosted_demo_enabled():
        return DEMO_OTP_CODE
    if (os.getenv("APP_ENV") == "development" and os.getenv("OTP_PROVIDER") == "mock"
        and not is_hosted_environment() and auth_mode() == "sms"
        and os.getenv("DEMO_OTP") == DEMO_OTP_CODE):
        return DEMO_OTP_CODE
    raise HTTPException(status_code=503, detail="Demo OTP is unavailable in this environment.")


def mobile_provider(db: Session | None = None, request: Request | None = None) -> TwilioConfig | None:
    url = db.get_bind().engine.url if db is not None else engine.url
    if hosted_demo_enabled():
        if not is_hosted_demo_database(url):
            raise HTTPException(status_code=503, detail="Hosted demo database is unavailable.")
        if request is None or not getattr(request.state, "hosted_demo_access", False):
            raise HTTPException(status_code=403, detail="Demo access is required.")
        return None
    if is_demo_database(url):
        demo_otp()
        if request is not None:
            try:
                origin = request.headers.get("origin")
                is_local = (request.client is not None and ip_address(request.client.host).is_loopback
                            and request.url.hostname in LOCAL_HOSTS
                            and (origin is None or urlsplit(origin).hostname in LOCAL_HOSTS))
            except ValueError:
                is_local = False
            if not is_local:
                raise HTTPException(status_code=503, detail="Demo OTP is available only on localhost.")
        return None
    if (os.getenv("APP_ENV") == "development" and os.getenv("OTP_PROVIDER") == "mock"
        and os.getenv("DEMO_OTP")):
        raise HTTPException(status_code=503, detail="Demo OTP requires the localhost PostgreSQL database gocity_demo.")
    account = os.getenv("TWILIO_ACCOUNT_SID", "")
    token = os.getenv("TWILIO_AUTH_TOKEN", "")
    service = os.getenv("TWILIO_VERIFY_LOGIN_SID", "")
    if (os.getenv("OTP_PROVIDER", "twilio") != "twilio" or not re.fullmatch(r"AC[0-9a-fA-F]{32}", account)
        or not token or not re.fullmatch(r"VA[0-9a-fA-F]{32}", service)):
        raise HTTPException(status_code=503, detail="SMS sign-in requires a configured Twilio Verify service. Contact GoCity support.")
    return account, token, service


def require_mobile() -> None:
    if auth_mode() == "legacy":
        raise HTTPException(status_code=404, detail="SMS sign-in is currently unavailable.")


def require_pilot() -> None:
    if auth_mode() != "pilot":
        raise HTTPException(status_code=404, detail="Mobile enrollment is currently unavailable.")


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/api/auth/mobile", dependencies=[Depends(require_mobile), Depends(no_store)])
enrollment_router = APIRouter(prefix="/api/auth/mobile/enroll", dependencies=[Depends(require_pilot), Depends(no_store)])


class MobileRequest(BaseModel):
    phone: MobileNumber


class MobileSignInRequest(MobileRequest):
    role: MobileRole | None = None


class MobileCode(BaseModel):
    challenge_id: UUID
    otp: str = Field(pattern=r"^[0-9]{6}$")


class MobileRegistration(BaseModel):
    registration_token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
    role: MobileRole
    language: Literal["en", "hi", "gu"] = "en"


class ChallengeResponse(BaseModel):
    challenge_id: UUID
    resend_after_seconds: int = SMS_RESEND_SECONDS


class SignedIn(BaseModel):
    access_token: str
    user: AccountProfile


class RegistrationRequired(BaseModel):
    registration_token: str


def send_challenge(
    db: Session, request: Request, phone: str, enrollment_user_id: int | None = None,
    *, requested_role: MobileRole | None = None,
) -> ChallengeResponse:
    config = mobile_provider(db, request)
    reserve_sms(db, request, phone)
    try:
        sid = send_sms(config, phone) if config is not None else DEMO_SID_PREFIX + uuid4().hex
    except HTTPException:
        db.commit()
        raise
    row = db.scalar(select(MobileChallenge).where(MobileChallenge.provider_sid == sid).with_for_update())
    if row is None:
        row = MobileChallenge(id=str(uuid4()), provider_sid=sid, phone=phone,
                              enrollment_user_id=enrollment_user_id, requested_role=requested_role,
                              expires_at=utc_now() + timedelta(minutes=5 if config is None else 10))
        db.add(row)
    elif row.used or stored_phone_key(row.phone) != phone or row.attempts >= MAX_ATTEMPTS or row.expires_at <= utc_now():
        db.commit()
        raise HTTPException(status_code=429, detail="Please wait for the previous OTP to expire before requesting another.")
    elif row.enrollment_user_id != enrollment_user_id or row.requested_role != requested_role:
        row.id = str(uuid4())
        row.enrollment_user_id = enrollment_user_id
        row.requested_role = requested_role
    db.execute(update(MobileChallenge).where(
        phone_identity(MobileChallenge.phone) == phone,
        MobileChallenge.provider_sid != sid,
        MobileChallenge.used.is_(False),
    ).values(used=True))
    challenge = ChallengeResponse(challenge_id=row.id)
    db.commit()
    return challenge


def verify_challenge(
    db: Session, request: Request, payload: MobileCode, enrollment_user_id: int | None = None,
) -> MobileChallenge:
    config = mobile_provider(db, request)
    ip = request.client.host if request.client else "unknown"
    limit(db, f"mobile-check:{ip}", 600, 60, "Too many verification attempts. Try again later.")
    db.commit()
    row = db.scalar(select(MobileChallenge).where(
        MobileChallenge.id == str(payload.challenge_id),
        MobileChallenge.enrollment_user_id == enrollment_user_id,
    ).with_for_update())
    if not row or row.used or row.provider_sid.startswith(DEMO_SID_PREFIX) != (config is None):
        raise HTTPException(status_code=400, detail="OTP challenge is unavailable or already used. Request another OTP.")
    if row.expires_at <= utc_now():
        raise HTTPException(status_code=400, detail="OTP expired. Request another OTP.")
    if row.attempts >= MAX_ATTEMPTS:
        raise HTTPException(status_code=429, detail="Too many attempts. Request another OTP after this one expires.")

    if config is None:
        approved = secrets.compare_digest(payload.otp, demo_otp())
    else:
        result = twilio(config, "VerificationCheck", {"VerificationSid": row.provider_sid, "Code": payload.otp})
        approved = (result.get("status") == "approved" and result.get("sid") == row.provider_sid
                    and result.get("to") == stored_phone_key(row.phone))
    if not approved:
        row.attempts += 1
        db.commit()
        raise HTTPException(status_code=400, detail="Invalid or expired OTP.")
    row.used = True
    return row


def registration_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def sign_in(user: User, db: Session) -> SignedIn:
    profile = account_profile(user)
    return SignedIn(access_token=issue_session(user, db), user=profile)


def create_account_and_sign_in(user: User, db: Session) -> SignedIn:
    db.add(user)
    try:
        db.flush()
        return sign_in(user, db)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account already exists for this number. Sign in with a new OTP.") from None


@router.post("/request")
def request_code(payload: MobileSignInRequest, request: Request, db: Session = Depends(get_db)) -> ChallengeResponse:
    return send_challenge(db, request, payload.phone, requested_role=payload.role)


@router.post("/verify")
def verify_code(payload: MobileCode, request: Request, db: Session = Depends(get_db)) -> SignedIn | RegistrationRequired:
    challenge = verify_challenge(db, request, payload)
    phone = stored_phone_key(challenge.phone)
    is_demo = challenge.provider_sid.startswith(DEMO_SID_PREFIX)
    user = db.scalar(select(User).where(phone_identity(User.phone) == phone).with_for_update())
    if user is not None:
        if is_demo:
            if user.role == "admin" or not user.demo_account:
                db.commit()
                raise HTTPException(status_code=403, detail="Demo OTP is available only for demo accounts.")
        elif not user.is_verified:
            db.commit()
            detail = ("Sign in with your existing method and verify your mobile number in Account settings."
                      if auth_mode() == "pilot" else "This account needs mobile verification. Contact GoCity support.")
            raise HTTPException(status_code=409, detail=detail)
        if challenge.requested_role and user.role != challenge.requested_role:
            db.commit()
            raise HTTPException(status_code=409, detail="This number is registered for a different account type.")
        return sign_in(user, db)

    if is_demo and challenge.requested_role != "driver":
        # verify_challenge has already checked the local demo provider and the OTP.
        user = User(name="Demo User", phone=phone, role="user", demo_account=True, is_verified=False)
        return create_account_and_sign_in(user, db)

    token = secrets.token_urlsafe(32)
    challenge.registration_hash = registration_hash(token)
    challenge.registration_expires_at = utc_now() + timedelta(minutes=10)
    db.commit()
    return RegistrationRequired(registration_token=token)


@router.post("/register", status_code=201)
def register(payload: MobileRegistration, request: Request, db: Session = Depends(get_db)) -> SignedIn:
    is_demo = mobile_provider(db, request) is None
    demo_challenge = MobileChallenge.provider_sid.startswith(DEMO_SID_PREFIX)
    phone = db.execute(update(MobileChallenge).where(
        MobileChallenge.registration_hash == registration_hash(payload.registration_token),
        MobileChallenge.registration_expires_at > utc_now(),
        demo_challenge if is_demo else ~demo_challenge,
        or_(MobileChallenge.requested_role.is_(None), MobileChallenge.requested_role == payload.role),
    ).values(registration_hash=None, registration_expires_at=None).returning(MobileChallenge.phone)).scalar_one_or_none()
    if phone is None:
        raise HTTPException(status_code=400, detail="Registration verification expired or already used. Request another OTP.")
    user = User(name=payload.name, phone=stored_phone_key(phone), role=payload.role, language=payload.language,
                is_verified=not is_demo, demo_account=is_demo)
    return create_account_and_sign_in(user, db)


@enrollment_router.post("/request")
def request_enrollment(
    payload: MobileRequest, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user),
) -> ChallengeResponse:
    return send_challenge(db, request, payload.phone, user.id)


@enrollment_router.post("/verify")
def verify_enrollment(
    payload: MobileCode, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user),
) -> AccountProfile | SignedIn:
    user_id = user.id
    challenge = verify_challenge(db, request, payload, user_id)
    locked_user = db.scalar(select(User).where(User.id == user_id).with_for_update().execution_options(populate_existing=True))
    if locked_user is None:
        raise HTTPException(status_code=401, detail="This account is unavailable.")
    phone = stored_phone_key(challenge.phone)
    existing = db.scalar(select(User.id).where(phone_identity(User.phone) == phone, User.id != user_id))
    if existing is not None:
        db.commit()
        raise HTTPException(status_code=409, detail="This mobile number is already in use.")
    changed = stored_phone_key(locked_user.phone) != phone
    if changed:
        locked_user.phone = phone
    locked_user.is_verified = True
    try:
        if changed:
            revoke_sessions(db, user_id)
            return sign_in(locked_user, db)
        profile = account_profile(locked_user)
        db.commit()
        return profile
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This mobile number is already in use.") from None
