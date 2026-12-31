"""Tests for health check, password hashing, JWT login, and role checks."""

import pytest
from app.core.config import DEFAULT_JWT_SECRET_KEY, Settings, get_settings, validate_security_settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    require_roles,
    verify_password,
)
from app.models.enums import UserRole
from app.models.user import User
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


def _create_user(db: Session, email: str, password: str, role: UserRole) -> User:
    user = User(email=email, password_hash=hash_password(password), role=role)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_health_check(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_password_hashing_round_trip() -> None:
    hashed = hash_password("strong-local-pass")
    assert hashed != "strong-local-pass"
    assert verify_password("strong-local-pass", hashed) is True
    assert verify_password("wrong-pass", hashed) is False


def test_jwt_create_and_decode() -> None:
    token = create_access_token(subject="42", role="manager", expires_minutes=5)
    payload = decode_access_token(token)
    assert payload["sub"] == "42"
    assert payload["role"] == "manager"


def test_login_success_and_me(client: TestClient, db_session: Session) -> None:
    _create_user(db_session, "clerk@invoiceguard.local", "local-test-pw", UserRole.CLERK)

    login_resp = client.post(
        "/auth/login",
        json={"email": "Clerk@InvoiceGuard.Local", "password": "local-test-pw"},
    )
    assert login_resp.status_code == 200
    data = login_resp.json()
    assert data["token_type"] == "bearer"
    assert data["user"]["email"] == "clerk@invoiceguard.local"
    assert data["user"]["role"] == "clerk"

    me_resp = client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {data['access_token']}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "clerk@invoiceguard.local"


def test_login_rejects_wrong_password_and_unknown_user(client: TestClient, db_session: Session) -> None:
    _create_user(db_session, "manager@invoiceguard.local", "correct-pw", UserRole.MANAGER)

    wrong_pw = client.post(
        "/auth/login",
        json={"email": "manager@invoiceguard.local", "password": "wrong-pw"},
    )
    assert wrong_pw.status_code == 401

    unknown = client.post(
        "/auth/login",
        json={"email": "nobody@invoiceguard.local", "password": "correct-pw"},
    )
    assert unknown.status_code == 401


def test_me_requires_valid_token(client: TestClient) -> None:
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer invalid"}).status_code == 401


def test_require_roles_allows_matching_and_denies_other(db_session: Session) -> None:
    clerk = _create_user(db_session, "c@invoiceguard.local", "pw", UserRole.CLERK)
    admin = _create_user(db_session, "a@invoiceguard.local", "pw", UserRole.ADMIN)

    checker = require_roles("admin", "manager")
    assert isinstance(checker, type(lambda: None))
    assert checker(current_user=admin) is admin

    try:
        checker(current_user=clerk)
        raise AssertionError("Expected HTTPException(403) for clerk role")
    except HTTPException as exc:
        assert exc.status_code == 403


def test_production_refuses_default_or_blank_jwt_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)

    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        validate_security_settings(Settings(jwt_secret_key=DEFAULT_JWT_SECRET_KEY, app_env="production"))

    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        validate_security_settings(Settings(jwt_secret_key="   ", app_env="production"))

    # Strong non-default secret is allowed in production
    validate_security_settings(Settings(jwt_secret_key="a-real-random-prod-secret-value-123", app_env="production"))

    # Local dev allows default secret
    validate_security_settings(Settings(jwt_secret_key=DEFAULT_JWT_SECRET_KEY, app_env="development"))

    # Vercel production env also triggers guard
    monkeypatch.setenv("APP_ENV", "")
    monkeypatch.setenv("VERCEL_ENV", "production")
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        validate_security_settings(Settings(jwt_secret_key=DEFAULT_JWT_SECRET_KEY))


def test_login_rate_limits_repeated_failures(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.rate_limit import reset_login_rate_limiter

    _create_user(db_session, "limited@invoiceguard.local", "correct-pw", UserRole.CLERK)
    monkeypatch.setenv("LOGIN_RATE_LIMIT_MAX_ATTEMPTS", "2")
    monkeypatch.setenv("LOGIN_RATE_LIMIT_WINDOW_SECONDS", "60")
    get_settings.cache_clear()
    reset_login_rate_limiter()
    try:
        r1 = client.post("/auth/login", json={"email": "limited@invoiceguard.local", "password": "bad"})
        r2 = client.post("/auth/login", json={"email": "limited@invoiceguard.local", "password": "bad"})
        r3 = client.post("/auth/login", json={"email": "limited@invoiceguard.local", "password": "bad"})
        assert r1.status_code == 401
        assert r2.status_code == 401
        assert r3.status_code == 429
        assert "retry-after" in r3.headers
    finally:
        reset_login_rate_limiter()
        get_settings.cache_clear()
