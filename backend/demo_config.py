"""Shared database and hostname restrictions for the local OTP demo."""
from __future__ import annotations

import os
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy.engine import URL


LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
DEMO_OTP_CODE = "123456"


def is_demo_database(url: URL) -> bool:
    return (url.get_backend_name() == "postgresql" and url.host in LOCAL_HOSTS
            and url.database == "gocity_demo" and not url.query)


def is_hosted_environment() -> bool:
    return os.getenv("APP_ENV") == "production" or any(
        os.getenv(key, "").lower() in {"1", "true"} for key in ("RENDER", "VERCEL")
    )
