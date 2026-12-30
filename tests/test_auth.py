"""Tests for health check, password hashing, JWT login, and role checks."""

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
