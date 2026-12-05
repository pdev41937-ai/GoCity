import os
from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker
from backend.hosted_demo_config import hosted_demo_database_url, hosted_demo_enabled

DATABASE_URL = hosted_demo_database_url() if hosted_demo_enabled() else os.getenv("DATABASE_URL", "sqlite:///./gocity.db").replace(
    "postgres://", "postgresql+psycopg://"
).replace("postgresql://", "postgresql+psycopg://")
if os.getenv("APP_ENV") == "production" and not DATABASE_URL.startswith("postgresql"):
    raise RuntimeError("Production requires a PostgreSQL DATABASE_URL")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
    pool_pre_ping=True,
)
if engine.dialect.name == "sqlite":
    @event.listens_for(engine, "connect")
    def enforce_foreign_keys(connection, _):
        cursor = connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
