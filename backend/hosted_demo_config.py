"""Fail-closed configuration for the separate hosted demo service."""
import hashlib
import hmac
import os
from urllib.parse import urlsplit

from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError


def hosted_demo_enabled() -> bool:
    return os.getenv("APP_ENV") == "hosted-demo"


def is_hosted_demo_database(url: URL) -> bool:
    return (url.drivername in {"postgresql", "postgresql+psycopg"} and bool(url.host) and bool(url.password)
            and url.database == "gocity_hosted_demo" and url.username == "gocity_hosted_demo_app"
            and set(url.query) <= {"sslmode"})


def hosted_demo_database_url() -> str:
    if os.getenv("DATABASE_URL") or os.getenv("JWT_SECRET"):
        raise RuntimeError("Hosted demo must use its dedicated database and JWT settings.")
    if os.getenv("GOCITY_AUTH_MODE") != "sms" or os.getenv("OTP_PROVIDER") != "hosted-demo":
        raise RuntimeError("Hosted demo requires GOCITY_AUTH_MODE=sms and OTP_PROVIDER=hosted-demo.")
    try:
        url = make_url(os.getenv("HOSTED_DEMO_DATABASE_URL", ""))
    except (ArgumentError, ValueError, TypeError):
        raise RuntimeError("Configure HOSTED_DEMO_DATABASE_URL for the dedicated demo database.") from None
    if not is_hosted_demo_database(url) or any(os.getenv(key) for key in ("PGHOSTADDR", "PGSERVICE", "PGOPTIONS")):
        raise RuntimeError("Hosted demo requires the dedicated gocity_hosted_demo database and role, without connection overrides.")
    return url.set(drivername="postgresql+psycopg").render_as_string(hide_password=False)


def hosted_demo_origin() -> str:
    origin = os.getenv("HOSTED_DEMO_FRONTEND_ORIGIN", "").strip().rstrip("/")
    url = urlsplit(origin)
    local = url.hostname in {"127.0.0.1", "localhost"} and not os.getenv("RENDER")
    if (url.scheme != "https" and not (url.scheme == "http" and local) or not url.hostname
        or any((url.username, url.path, url.query, url.fragment, "*" in origin))
        or url.hostname in {"gocity-pi.vercel.app", "gocity-1.onrender.com"}):
        raise RuntimeError("Set HOSTED_DEMO_FRONTEND_ORIGIN to the exact separate demo origin.")
    return origin


def hosted_demo_signing_key(purpose: str) -> str:
    secret = os.getenv("HOSTED_DEMO_JWT_SECRET", "")
    access_key = os.getenv("HOSTED_DEMO_ACCESS_KEY", "")
    if min(len(secret), len(access_key)) < 32 or secret == access_key:
        raise RuntimeError("Set different random HOSTED_DEMO_JWT_SECRET and HOSTED_DEMO_ACCESS_KEY values of at least 32 characters.")
    # Separate account sessions from access grants; rotating the invite key invalidates grants.
    material = f"gocity-hosted-demo:{purpose}" + (":" + access_key if purpose == "access" else "")
    return hmac.new(secret.encode(), material.encode(), hashlib.sha256).hexdigest()
