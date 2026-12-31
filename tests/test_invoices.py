"""Tests for Phase 3 invoice upload, storage validation, listing, streaming, worker, and retry."""

from __future__ import annotations

import hashlib
from pathlib import Path

import app.workers.invoice_worker as worker_module
import pytest
from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.models.enums import InvoiceStatus, UserRole
from app.models.invoice import Invoice
from app.models.user import User
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
MINIMAL_PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"


def _auth_headers(db: Session, role: UserRole = UserRole.CLERK) -> dict[str, str]:
    user = User(email=f"{role.value}@invoiceguard.local", password_hash=hash_password("pw-123"), role=role)
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token(subject=str(user.id), role=user.role.value)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def phase3_env(tmp_path: Path, db_session: Session, monkeypatch: pytest.MonkeyPatch):
    """Isolate uploads to tmp_path and route worker sessions to the test SQLite DB."""
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))
    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", "")
    monkeypatch.setenv("BLOB_STORE_ID", "")
    monkeypatch.setenv("USE_VERCEL_QUEUE", "false")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("AI_GATEWAY_MODEL", "")
    monkeypatch.setenv("AI_GATEWAY_API_KEY", "")
    monkeypatch.setenv("MAX_UPLOAD_SIZE_MB", "1")
    get_settings.cache_clear()

    test_factory = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False, future=True)
    monkeypatch.setattr(worker_module, "SessionLocal", test_factory)
    try:
        yield tmp_path, test_factory
    finally:
        get_settings.cache_clear()


def test_invoice_endpoints_require_auth(client: TestClient) -> None:
    assert client.post("/invoices", files={"files": ("a.pdf", MINIMAL_PDF, "application/pdf")}).status_code == 401
    assert client.get("/invoices").status_code == 401
    assert client.get("/invoices/1").status_code == 401
    assert client.get("/invoices/1/file").status_code == 401
    assert client.post("/invoices/1/retry").status_code == 401


def test_batch_upload_processes_to_needs_review_and_streams_file(
    client: TestClient,
    db_session: Session,
    phase3_env,
) -> None:
    headers = _auth_headers(db_session)

    upload_resp = client.post(
        "/invoices",
        headers=headers,
        files=[
            ("files", ("inv_one.pdf", MINIMAL_PDF, "application/pdf")),
            ("files", ("scan_two.png", MINIMAL_PNG, "image/png")),
        ],
    )
    assert upload_resp.status_code == 202
    payload = upload_resp.json()
    assert len(payload) == 2
    assert payload[0]["dispatch_mode"] == "background_task"
    first_id = payload[0]["invoice"]["id"]
    expected_hash = hashlib.sha256(MINIMAL_PDF).hexdigest()
    assert payload[0]["invoice"]["file_hash"] == expected_hash

    # Background task already ran during TestClient request context
    detail = client.get(f"/invoices/{first_id}", headers=headers)
    assert detail.status_code == 200
    body = detail.json()
    assert body["status"] == InvoiceStatus.NEEDS_REVIEW.value
    actions = [entry["action"] for entry in body["audit_entries"]]
    assert actions == ["invoice_uploaded", "invoice_extracted", "invoice_processed"]

    # Stream original file back securely
    file_resp = client.get(f"/invoices/{first_id}/file", headers=headers)
    assert file_resp.status_code == 200
    assert file_resp.content == MINIMAL_PDF
    assert file_resp.headers["x-content-type-options"] == "nosniff"
    assert file_resp.headers["content-type"].startswith("application/pdf")

    # List & status filter
    listed = client.get("/invoices?status=needs_review", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 2
    assert client.get("/invoices?status=failed", headers=headers).json()["total"] == 0


def test_upload_rejects_invalid_type_magic_bytes_empty_and_oversize(
    client: TestClient,
    db_session: Session,
    phase3_env,
) -> None:
    headers = _auth_headers(db_session)

    bad_ext = client.post("/invoices", headers=headers, files={"files": ("bad.exe", b"MZ", "application/octet-stream")})
    assert bad_ext.status_code == 400

    spoofed = client.post("/invoices", headers=headers, files={"files": ("fake.pdf", b"not-a-pdf", "application/pdf")})
    assert spoofed.status_code == 400

    empty = client.post("/invoices", headers=headers, files={"files": ("empty.pdf", b"", "application/pdf")})
    assert empty.status_code == 400

    oversize_bytes = b"%PDF-" + (b"0" * (1024 * 1024 + 10))
    too_big = client.post("/invoices", headers=headers, files={"files": ("big.pdf", oversize_bytes, "application/pdf")})
    assert too_big.status_code == 413


def test_worker_failure_and_retry_flow(
    client: TestClient,
    db_session: Session,
    phase3_env,
) -> None:
    upload_dir, test_factory = phase3_env
    headers = _auth_headers(db_session, role=UserRole.MANAGER)

    inv = Invoice(
        original_filename="broken.pdf",
        file_path="missing_file.pdf",
        file_hash="b" * 64,
        status=InvoiceStatus.UPLOADED,
    )
    db_session.add(inv)
    db_session.commit()
    db_session.refresh(inv)

    result_status = worker_module.process_invoice_sync(inv.id, session_factory=test_factory)
    assert result_status == InvoiceStatus.FAILED
    db_session.expire_all()

    failed_detail = client.get(f"/invoices/{inv.id}", headers=headers).json()
    assert failed_detail["status"] == InvoiceStatus.FAILED.value
    assert failed_detail["error_message"] is not None

    # Restore file and retry
    (upload_dir / "missing_file.pdf").write_bytes(MINIMAL_PDF)
    retry_resp = client.post(f"/invoices/{inv.id}/retry", headers=headers)
    assert retry_resp.status_code == 202
    db_session.expire_all()

    recovered = client.get(f"/invoices/{inv.id}", headers=headers).json()
    assert recovered["status"] == InvoiceStatus.NEEDS_REVIEW.value

    # Retrying a non-failed invoice is rejected with 409
    assert client.post(f"/invoices/{inv.id}/retry", headers=headers).status_code == 409


def test_upload_enforces_max_files_per_request_and_daily_user_limit(
    client: TestClient,
    db_session: Session,
    phase3_env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MAX_FILES_PER_UPLOAD", "2")
    monkeypatch.setenv("MAX_UPLOADS_PER_USER_PER_DAY", "3")
    get_settings.cache_clear()
    try:
        headers = _auth_headers(db_session, role=UserRole.CLERK)

        # 3 files in a single request exceeds MAX_FILES_PER_UPLOAD=2
        too_many = client.post(
            "/invoices",
            headers=headers,
            files=[
                ("files", ("f1.pdf", MINIMAL_PDF, "application/pdf")),
                ("files", ("f2.pdf", MINIMAL_PDF, "application/pdf")),
                ("files", ("f3.pdf", MINIMAL_PDF, "application/pdf")),
            ],
        )
        assert too_many.status_code == 400
        assert "max 2" in too_many.json()["detail"].lower()

        # Upload 2 files (2/3 used today) -> accepted
        first_batch = client.post(
            "/invoices",
            headers=headers,
            files=[
                ("files", ("ok1.pdf", MINIMAL_PDF, "application/pdf")),
                ("files", ("ok2.pdf", MINIMAL_PDF, "application/pdf")),
            ],
        )
        assert first_batch.status_code == 202

        # Upload 2 more (2 + 2 = 4 > 3/day) -> rejected with 429 before saving
        over_daily = client.post(
            "/invoices",
            headers=headers,
            files=[
                ("files", ("over1.pdf", MINIMAL_PDF, "application/pdf")),
                ("files", ("over2.pdf", MINIMAL_PDF, "application/pdf")),
            ],
        )
        assert over_daily.status_code == 429

        # 1 final file (2 + 1 = 3/3 today) -> still accepted
        last_ok = client.post(
            "/invoices",
            headers=headers,
            files=[("files", ("ok3.pdf", MINIMAL_PDF, "application/pdf"))],
        )
        assert last_ok.status_code == 202

        # Next file (4th today) -> rejected with 429
        blocked = client.post(
            "/invoices",
            headers=headers,
            files=[("files", ("blocked.pdf", MINIMAL_PDF, "application/pdf"))],
        )
        assert blocked.status_code == 429
    finally:
        get_settings.cache_clear()
