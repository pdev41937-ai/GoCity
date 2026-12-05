"""Invitation gate and the demo's deliberately limited API surface."""
from datetime import datetime, timedelta, timezone
import os
import secrets

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from backend.database import engine, get_db
from backend.hosted_demo_config import hosted_demo_enabled, hosted_demo_origin, hosted_demo_signing_key
from backend.otp import limit


ACCESS_HEADER = "X-GoCity-Demo-Access"
ACCESS_AUDIENCE = "gocity-hosted-demo-access"
ACCESS_ROUTE = "/api/demo/access"
router = APIRouter()

READ_PATHS = frozenset({
    "/api/auth/options", "/api/auth/me", "/api/auth/sessions", "/api/bookings", "/api/fares",
    "/api/drivers/me", "/api/drivers/availability", "/api/drivers/subscriptions", "/api/maps/estimate",
    "/api/notifications", "/api/payments/config", "/api/payments", "/api/support",
})
WRITE_ROUTES = frozenset({
    ("POST", "/api/auth/mobile/request"), ("POST", "/api/auth/mobile/verify"),
    ("POST", "/api/auth/mobile/register"), ("POST", "/api/auth/logout"), ("POST", "/api/auth/logout-all"),
    ("PATCH", "/api/auth/me"), ("POST", "/api/fares/quote"),
})


class DemoInvitation(BaseModel):
    access_key: str = Field(min_length=1, max_length=256)


@router.post(ACCESS_ROUTE)
def unlock_demo(invite: DemoInvitation, request: Request, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    if request.headers.get("origin") != hosted_demo_origin():
        raise HTTPException(status_code=403, detail="Open the authorized GoCity demo site to enter the access key.")
    client = request.client.host if request.client else "unknown"
    limit(db, f"hosted-demo-access:{client}", 600, 20, "Too many access attempts. Try again later.")
    db.commit()
    if not secrets.compare_digest(invite.access_key.encode(), os.environ["HOSTED_DEMO_ACCESS_KEY"].encode()):
        raise HTTPException(status_code=401, detail="Invalid demo access key.")
    expires = datetime.now(timezone.utc) + timedelta(hours=8)
    token = jwt.encode({"aud": ACCESS_AUDIENCE, "exp": expires}, hosted_demo_signing_key("access"), algorithm="HS256")
    return {"access_token": token, "expires_at": int(expires.timestamp())}


async def hosted_demo_gate(request: Request, call_next):
    method, path = request.method, request.url.path
    if (method, path) in {("GET", "/api/health"), ("POST", ACCESS_ROUTE)}:
        response = await call_next(request)
    else:
        token = request.headers.get(ACCESS_HEADER, "")
        try:
            jwt.decode(token, hosted_demo_signing_key("access"), algorithms=["HS256"],
                       audience=ACCESS_AUDIENCE, options={"require": ["aud", "exp"]})
        except jwt.InvalidTokenError:
            return JSONResponse({"detail": "Demo access is required.", "code": "demo_access_required"},
                                status_code=403, headers={"Cache-Control": "no-store"})
        if not ((method == "GET" and path in READ_PATHS) or (method, path) in WRITE_ROUTES):
            return JSONResponse({"detail": "This action is unavailable in the hosted demo."},
                                status_code=403, headers={"Cache-Control": "no-store"})
        request.state.hosted_demo_access = True
        response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


def check_existing_demo_database(*, require_schema: bool = False) -> None:
    """Refuse to run migrations against a database containing non-demo accounts."""
    if not hosted_demo_enabled():
        raise RuntimeError("The hosted demo preflight requires APP_ENV=hosted-demo.")
    hosted_demo_origin()
    hosted_demo_signing_key("access")
    with engine.connect() as connection:
        database, user = connection.execute(text("SELECT current_database(), current_user")).one()
        if (database, user) != ("gocity_hosted_demo", "gocity_hosted_demo_app"):
            raise RuntimeError("The hosted demo connected to an unexpected PostgreSQL database or role.")
        schema = inspect(connection)
        if schema.has_table("users"):
            columns = {column["name"] for column in schema.get_columns("users")}
            predicate = "WHERE demo_account IS NOT TRUE" if "demo_account" in columns else ""
            if connection.execute(text(f"SELECT 1 FROM users {predicate} LIMIT 1")).first():
                raise RuntimeError("Initialize the hosted demo with an empty database. Non-demo accounts are present.")
        elif require_schema:
            raise RuntimeError("Apply the GoCity migrations before starting the hosted demo API.")


if __name__ == "__main__":
    check_existing_demo_database()
