"""Shared pytest fixtures supporting SQLite (default) and PostgreSQL (via TEST_DATABASE_URL)."""

import os
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("JWT_SECRET_KEY", "test-only-jwt-secret-key-not-for-production")
_TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
os.environ.setdefault("DATABASE_URL", _TEST_DB_URL or "sqlite:///:memory:")

import app.models  # noqa: E402, F401
from app.core.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402

_PG_ENGINE = create_engine(_TEST_DB_URL, future=True) if _TEST_DB_URL else None
_PG_SESSION_LOCAL = (
    sessionmaker(bind=_PG_ENGINE, autoflush=False, autocommit=False, expire_on_commit=False, future=True)
    if _PG_ENGINE is not None
    else None
)


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    """Provide an isolated database session per test (SQLite by default, PostgreSQL when TEST_DATABASE_URL is set)."""
    if _PG_ENGINE is not None and _PG_SESSION_LOCAL is not None:
        session = _PG_SESSION_LOCAL()
        try:
            yield session
        finally:
            session.close()
            # Keep Alembic-migrated schema intact and clear rows between tests
            table_names = [t.name for t in reversed(Base.metadata.sorted_tables)]
            with _PG_ENGINE.begin() as conn:
                conn.execute(text(f"TRUNCATE TABLE {', '.join(table_names)} RESTART IDENTITY CASCADE"))
        return

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """Return a FastAPI TestClient wired to the isolated test DB session."""

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
