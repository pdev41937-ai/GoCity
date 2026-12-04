"""Seed the existing default fares and explicitly requested review accounts."""
import argparse
import os
from getpass import getpass
from pathlib import Path

from sqlalchemy import select, text

if __package__:
    from .database import Base, SessionLocal, engine
    from .models import User
    from .phone_numbers import phone_identity, stored_phone_key
    from .security import hash_password
else:
    from database import Base, SessionLocal, engine
    from models import User
    from phone_numbers import phone_identity, stored_phone_key
    from security import hash_password


ACCOUNTS = (
    ("Demo Rider", "9999999999", "user", "GOCITY_REVIEW_RIDER_PASSWORD"),
    ("Demo Driver", "8888888888", "driver", "GOCITY_REVIEW_DRIVER_PASSWORD"),
    ("Demo Admin", "7777777777", "admin", "GOCITY_REVIEW_ADMIN_PASSWORD"),
)


def seed():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fares-only", action="store_true")
    mode.add_argument("--review-accounts", action="store_true")
    args = parser.parse_args()
    production = os.getenv("APP_ENV") == "production"
    if args.review_accounts and (not production or os.getenv("GOCITY_ENABLE_REVIEW_ACCOUNTS") != "1"):
        parser.error("Hosted review accounts require an explicitly enabled, dedicated review environment.")
    if production and not (args.fares_only or args.review_accounts):
        parser.error("Use --fares-only when preparing a production database.")
    if not production:
        Base.metadata.create_all(bind=engine)

    passwords = {}
    if args.review_accounts:
        passwords = {role: os.getenv(key, "") for _, _, role, key in ACCOUNTS}
        if any(len(value) < 16 or len(value) > 128 for value in passwords.values()) or len(set(passwords.values())) != len(ACCOUNTS):
            parser.error("Set a different 16–128 character password for each hosted review account.")

    with SessionLocal.begin() as db:
        fares = Path(__file__).resolve().parents[1] / "database" / "seed.sql"
        db.execute(text(fares.read_text(encoding="utf-8-sig")))
        if not args.fares_only:
            for name, phone, role, _ in ACCOUNTS:
                existing = db.scalar(select(User).where(phone_identity(User.phone) == stored_phone_key(phone)))
                if existing:
                    if args.review_accounts and (existing.role != role or existing.name != name):
                        parser.error("A review phone number is already in use. Use a dedicated review database.")
                    continue
                if not args.review_accounts and not passwords:
                    password = os.getenv("GOCITY_DEMO_PASSWORD") or getpass("Choose a local demo password: ")
                    if not 8 <= len(password) <= 128:
                        parser.error("Local demo passwords must be 8–128 characters.")
                    passwords = {account[2]: password for account in ACCOUNTS}
                db.add(User(name=name, phone=phone, password_hash=hash_password(passwords[role]), role=role, is_verified=True))

    print("Default fares are available." if args.fares_only else "Default fares and review accounts are available.")


if __name__ == "__main__":
    seed()
