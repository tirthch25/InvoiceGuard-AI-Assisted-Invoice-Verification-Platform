"""SQLAlchemy engine, declarative base, and session dependency."""

import os
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


settings = get_settings()
_db_url = settings.sqlalchemy_database_url

_engine_kwargs: dict = {"pool_pre_ping": True, "future": True}
if os.environ.get("VERCEL") or _db_url.startswith("sqlite"):
    # Serverless Functions work best with NullPool (especially behind Neon PgBouncer)
    if not _db_url.startswith("sqlite"):
        _engine_kwargs["poolclass"] = NullPool

engine = create_engine(_db_url, **_engine_kwargs)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
    future=True,
)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session per request and ensure it closes cleanly."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
