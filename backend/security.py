import os
from datetime import datetime, timedelta, timezone
from passlib.context import CryptContext
import jwt
from backend.hosted_demo_config import hosted_demo_enabled, hosted_demo_signing_key

pwd_context = CryptContext(schemes=["argon2"], deprecated="auto")
SECRET_KEY = (hosted_demo_signing_key("session") if hosted_demo_enabled()
              else os.getenv("JWT_SECRET", "local-development-only-change-me"))
ALGORITHM = "HS256"
PRIVATE_JWT_SECRET = len(SECRET_KEY) >= 32 and SECRET_KEY not in {
    "local-development-only-change-me", "replace-with-a-long-random-secret",
}
if os.getenv("APP_ENV") == "production" and (
    not PRIVATE_JWT_SECRET or os.getenv("OTP_PROVIDER") == "mock"
):
    raise RuntimeError("Production requires a private JWT_SECRET and disables mock OTP")


def hash_password(value: str) -> str:
    return pwd_context.hash(value)


def verify_password(value: str, hashed: str) -> bool:
    return pwd_context.verify(value, hashed)


def hash_otp(value: str) -> str:
    return pwd_context.hash(value)


def verify_otp(value: str, hashed: str) -> bool:
    return pwd_context.verify(value, hashed)


def create_token(user_id: int, session_id: str | None = None) -> str:
    expires = datetime.now(timezone.utc) + timedelta(hours=24)
    payload = {"sub": str(user_id), "exp": expires}
    if session_id:
        payload["sid"] = session_id
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)
