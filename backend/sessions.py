from datetime import timedelta
import os
import secrets
from typing import Any, Literal

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from backend.hosted_demo_config import hosted_demo_enabled
from jwt import InvalidTokenError
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dispatch import utc_now
from backend.models import AuthSession, User
from backend.security import ALGORITHM, SECRET_KEY, create_token

bearer = HTTPBearer()


class AccountProfile(BaseModel):
    id: int
    name: str
    phone: str
    email: str | None
    role: Literal["user", "driver", "admin"]
    language: str | None
    photo_url: str | None
    phone_verified: bool


def account_profile(user: User) -> AccountProfile:
    return AccountProfile(
        id=user.id, name=user.name, phone=user.phone, email=user.email, role=user.role,
        language=user.language, photo_url=user.photo_url, phone_verified=bool(user.is_verified),
    )


def session_claims(token: str, db: Session) -> dict[str, Any]:
    payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM], options={"require": ["exp", "sub"]})
    user_id = int(payload["sub"])
    session_id = payload.get("sid")
    if session_id:
        session = db.get(AuthSession, session_id)
        if not session or session.user_id != user_id or session.revoked_at or session.expires_at <= utc_now():
            raise ValueError
    elif os.getenv("APP_ENV") == "production" or hosted_demo_enabled():
        raise ValueError
    return payload


def issue_session(user: User, db: Session) -> str:
    session_id = secrets.token_hex(24)
    db.add(AuthSession(id=session_id, user_id=user.id, expires_at=utc_now() + timedelta(hours=24)))
    token = create_token(user.id, session_id)
    db.commit()
    return token


def revoke_sessions(db: Session, user_id: int) -> None:
    db.query(AuthSession).filter_by(user_id=user_id, revoked_at=None).update({"revoked_at": utc_now()})


def current_user(credentials: HTTPAuthorizationCredentials = Depends(bearer), db: Session = Depends(get_db)) -> User:
    try:
        payload = session_claims(credentials.credentials, db)
        user_id = int(payload["sub"])
    except (InvalidTokenError, KeyError, TypeError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid or expired session") from None
    user = db.get(User, user_id)
    if not user or (hosted_demo_enabled() and (not user.demo_account or user.role == "admin")):
        raise HTTPException(status_code=401, detail="User not found")
    return user
