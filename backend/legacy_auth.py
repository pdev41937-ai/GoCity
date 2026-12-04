"""Existing authentication kept available during the SMS rollout."""
from datetime import timedelta
import secrets
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend import email_otp
from backend.database import get_db
from backend.dispatch import utc_now
from backend.mobile_auth import auth_mode
from backend.models import OTPChallenge, User
from backend.otp import check_challenge, limit, provider as otp_provider, reserve_sms, send_sms, validate_phone
from backend.phone_numbers import phone_identity, stored_phone_key
from backend.security import hash_otp, hash_password, verify_password
from backend.sessions import current_user, issue_session, revoke_sessions

router = APIRouter(prefix="/api/auth")


class OTPRequest(BaseModel):
    phone: str = Field(min_length=10, max_length=16)
    purpose: str = "login"


class OTPVerify(BaseModel):
    phone: str
    otp: str = Field(min_length=4, max_length=6)
    purpose: str = "login"


class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    phone: str = Field(min_length=10, max_length=16)
    password: str = Field(min_length=8, max_length=128)
    role: str = "user"


class LoginRequest(BaseModel):
    phone: str
    password: str


class EmailOTPRequest(BaseModel):
    email: EmailStr = Field(max_length=254)
    purpose: Literal["register", "login", "reset"]


class EmailOTPProof(BaseModel):
    email: EmailStr = Field(max_length=254)
    challenge_id: UUID
    otp: str = Field(pattern=r"^[0-9]{6}$")


class EmailRegisterRequest(RegisterRequest, EmailOTPProof):
    pass


class EmailPasswordResetRequest(EmailOTPProof):
    new_password: str = Field(min_length=8, max_length=128)


class EmailEnrollmentRequest(BaseModel):
    email: EmailStr = Field(max_length=254)
    current_password: str = Field(min_length=1, max_length=128)


class EmailEnrollmentProof(EmailOTPProof):
    current_password: str = Field(min_length=1, max_length=128)


class PasswordResetRequest(BaseModel):
    phone: str
    otp: str = Field(min_length=4, max_length=6)
    new_password: str = Field(min_length=8, max_length=128)


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


def legacy_options() -> dict[str, bool]:
    try:
        otp_provider("login")
        sms_available = True
    except HTTPException:
        sms_available = False
    return {"email_otp": email_otp.brevo_config() is not None, "sms_otp": sms_available,
            "email_registration_required": email_otp.email_registration_required()}


def find_email_user(db, email):
    return db.scalar(select(User).where(User.email == email.lower()))


@router.post("/email/request")
def request_email_otp(payload: EmailOTPRequest, request: Request, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    account = find_email_user(db, payload.email)
    if payload.purpose == "register":
        return email_otp.request_code(db, request, tasks, payload.email.lower(), "register", send=account is None)
    return email_otp.request_code(db, request, tasks, payload.email.lower(), payload.purpose,
                                  account.id if account else None, send=account is not None)


@router.post("/email/login")
def email_login(payload: EmailOTPProof, db: Session = Depends(get_db)):
    user = find_email_user(db, payload.email)
    email_otp.verify_code(db, payload, "login", user.id if user else None)
    return {"access_token": issue_session(user, db)}


@router.post("/email/reset")
def email_reset_password(payload: EmailPasswordResetRequest, db: Session = Depends(get_db)):
    user = find_email_user(db, payload.email)
    email_otp.verify_code(db, payload, "reset", user.id if user else None)
    return save_new_password(db, user, payload.new_password)


def require_email_enrollment(db, user, password):
    if user.email:
        raise HTTPException(status_code=409, detail="This account already has a verified email address")
    limit(db, f"email-enrollment:{user.id}", 600, 10)
    if not user.password_hash or not verify_password(password, user.password_hash):
        db.commit()
        raise HTTPException(status_code=401, detail="Current password is incorrect")


@router.post("/email/enroll/request")
def request_email_enrollment(payload: EmailEnrollmentRequest, request: Request, tasks: BackgroundTasks,
                             db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_email_enrollment(db, user, payload.current_password)
    available = find_email_user(db, payload.email) is None
    return email_otp.request_code(db, request, tasks, payload.email.lower(), "enroll", user.id, send=available)


@router.post("/email/enroll/verify")
def verify_email_enrollment(payload: EmailEnrollmentProof, db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_email_enrollment(db, user, payload.current_password)
    email_otp.verify_code(db, payload, "enroll", user.id)
    try:
        # The conditional write prevents two pending enrollments from replacing each other.
        changed = db.execute(update(User).where(User.id == user.id, User.email.is_(None))
            .values(email=payload.email.lower()).returning(User.id)).scalar_one_or_none()
        if changed is None:
            raise HTTPException(status_code=409, detail="This account already has a verified email address")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This email address is already in use") from None
    return {"email": payload.email.lower()}


@router.post("/otp/request")
def request_otp(payload: OTPRequest, request: Request, db: Session = Depends(get_db)):
    if payload.purpose not in {"login", "reset"}:
        raise HTTPException(status_code=400, detail="Invalid OTP purpose")
    return create_challenge(payload.phone, payload.purpose, db, request)


def create_challenge(phone, purpose, db, request):
    validate_phone(phone)
    config = otp_provider(purpose)
    reserve_sms(db, request, phone)
    response = {"detail": "OTP created"}
    if config:
        try:
            sid = send_sms(config, phone)
        except HTTPException:
            db.commit()
            raise
        marker = "twilio:" + sid
    else:
        otp = "".join(secrets.choice("0123456789") for _ in range(6))
        marker = hash_otp(otp)
        response["simulated_otp"] = otp
    db.query(OTPChallenge).filter_by(phone=phone, purpose=purpose, used=False).update({"used": True})
    db.add(OTPChallenge(phone=phone, purpose=purpose, otp_hash=marker, expires_at=utc_now() + timedelta(minutes=5)))
    db.commit()
    return response


@router.post("/phone/request")
def request_phone_change(payload: OTPRequest, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    validate_phone(payload.phone)
    if db.query(User.id).filter(phone_identity(User.phone) == stored_phone_key(payload.phone)).first():
        raise HTTPException(status_code=409, detail="This mobile number is already in use")
    return create_challenge(payload.phone, f"phone:{user.id}", db, request)


@router.post("/phone/verify")
def change_phone(payload: OTPVerify, user: User = Depends(current_user), db: Session = Depends(get_db)):
    check_challenge(db, payload.phone, f"phone:{user.id}", payload.otp)
    user.phone = payload.phone
    user.is_verified = True
    revoke_sessions(db, user.id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This mobile number is already in use") from None
    return {"detail": "Mobile number updated"}


@router.post("/otp/verify")
def verify(payload: OTPVerify, db: Session = Depends(get_db)):
    if payload.purpose != "login":
        raise HTTPException(status_code=400, detail="This login verification is unavailable")
    check_challenge(db, payload.phone, payload.purpose, payload.otp)
    user = db.query(User).filter(phone_identity(User.phone) == stored_phone_key(payload.phone)).first()
    if not user or (not user.is_verified and (user.email or auth_mode() == "pilot")):
        db.commit()
        return {"detail": "Phone verified", "verified": True}
    user.is_verified = True
    return {"detail": "Phone verified", "verified": True, "access_token": issue_session(user, db)}


@router.post("/register")
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    if email_otp.email_registration_required():
        raise HTTPException(status_code=400, detail="Registration requires email verification")
    return create_account(db, payload)


@router.post("/email/register")
def email_register(payload: EmailRegisterRequest, db: Session = Depends(get_db)):
    validate_phone(payload.phone)
    email_otp.verify_code(db, payload, "register")
    return create_account(db, payload, email=payload.email.lower())


def create_account(db, payload, email=None):
    if payload.role not in {"user", "driver"}:
        raise HTTPException(status_code=400, detail="Invalid account role")
    if db.query(User.id).filter(phone_identity(User.phone) == stored_phone_key(payload.phone)).first():
        raise HTTPException(status_code=409, detail="A user with this phone already exists")
    user = User(name=payload.name, phone=payload.phone, email=email, password_hash=hash_password(payload.password), role=payload.role)
    db.add(user)
    try:
        db.flush()
        token = issue_session(user, db)
    except IntegrityError:
        db.rollback()
        detail = "This mobile number or email address is already in use" if email else "A user with this phone already exists"
        raise HTTPException(status_code=409, detail=detail) from None
    return {"access_token": token, "user": {"id": user.id, "name": user.name, "role": user.role}}


@router.post("/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(phone_identity(User.phone) == stored_phone_key(payload.phone)).first()
    if not user or not user.password_hash or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid phone or password")
    return {"access_token": issue_session(user, db), "user": {"id": user.id, "name": user.name, "role": user.role}}


@router.post("/password/change")
def change_password(payload: PasswordChangeRequest, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if not user.password_hash or not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect")
    user.password_hash = hash_password(payload.new_password)
    revoke_sessions(db, user.id)
    db.commit()
    return {"detail": "Password changed successfully"}


@router.post("/password/reset")
def reset_password(payload: PasswordResetRequest, db: Session = Depends(get_db)):
    check_challenge(db, payload.phone, "reset", payload.otp)
    user = db.query(User).filter(phone_identity(User.phone) == stored_phone_key(payload.phone)).first()
    if not user or (not user.is_verified and (user.email or auth_mode() == "pilot")):
        db.commit()
        raise HTTPException(status_code=404, detail="User not found")
    return save_new_password(db, user, payload.new_password)


def save_new_password(db, user, password):
    user.password_hash = hash_password(password)
    revoke_sessions(db, user.id)
    db.commit()
    return {"detail": "Password reset successfully"}
