"""Tests for manager/admin PO & GRN creation and end-to-end zero-flag matching."""

from datetime import date
from decimal import Decimal

from app.core.security import create_access_token, hash_password
from app.models.enums import InvoiceStatus, UserRole
from app.models.invoice import Invoice, InvoiceLine
from app.models.user import User
from app.rules.engine import run_and_save_flags
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


def _headers(db: Session, email: str, role: UserRole) -> dict[str, str]:
    u = User(email=email, password_hash=hash_password("pw-1234"), role=role)
    db.add(u)
    db.commit()
    db.refresh(u)
    return {"Authorization": f"Bearer {create_access_token(str(u.id), u.role.value)}"}


def test_po_and_grn_rbac_and_zero_flag_end_to_end(client: TestClient, db_session: Session) -> None:
    clerk_h = _headers(db_session, "pclerk@invoiceguard.local", UserRole.CLERK)
    mgr_h = _headers(db_session, "pmgr@invoiceguard.local", UserRole.MANAGER)

    assert client.get("/purchase-orders").status_code == 401
    assert client.get("/purchase-orders", headers=clerk_h).status_code == 403
    assert client.get("/goods-receipts", headers=clerk_h).status_code == 403

    # 1. Manager registers vendor
    v = client.post(
        "/vendors",
        headers=mgr_h,
        json={"name": "TechVision Distributors Pvt Ltd", "tax_id": "27AABCT1234F1Z5"},
    ).json()

    # 2. Manager creates PO (server computes total: 6 * 69613 = 417678.00)
    po_resp = client.post(
        "/purchase-orders",
        headers=mgr_h,
        json={
            "po_number": "PO-TV-2026-01",
            "vendor_id": v["id"],
            "order_date": "2026-12-01",
            "currency": "INR",
            "lines": [
                {
                    "item_code": "S24-256",
                    "description": "Samsung Galaxy S24 256GB",
                    "quantity": "6",
                    "unit_price": "69613.00",
                }
            ],
        },
    )
    assert po_resp.status_code == 201
    po = po_resp.json()
    assert po["total_amount"] == "417678.00"
    assert (
        client.post(
            "/purchase-orders",
            headers=mgr_h,
            json={
                "po_number": "PO-TV-2026-01",
                "vendor_id": v["id"],
                "order_date": "2026-12-01",
                "currency": "INR",
                "lines": [{"description": "Dup", "quantity": "1", "unit_price": "10.00"}],
            },
        ).status_code
        == 409
    )

    # 3. Manager records GRN against PO line
    po_line_id = po["lines"][0]["id"]
    grn_resp = client.post(
        "/goods-receipts",
        headers=mgr_h,
        json={
            "grn_number": "GRN-TV-2026-01",
            "po_id": po["id"],
            "received_date": "2026-12-05",
            "lines": [
                {
                    "po_line_id": po_line_id,
                    "item_code": "S24-256",
                    "description": "Samsung Galaxy S24 256GB",
                    "quantity_received": "6",
                }
            ],
        },
    )
    assert grn_resp.status_code == 201
    assert len(client.get("/goods-receipts", headers=mgr_h).json()) == 1

    # 4. Matching invoice produces ZERO flags!
    inv = Invoice(
        vendor_id=v["id"],
        po_id=po["id"],
        invoice_number="51109303",
        invoice_date=date(2026, 12, 8),
        currency="INR",
        subtotal=Decimal("417678.00"),
        tax_amount=Decimal("41767.80"),
        total_amount=Decimal("459445.80"),
        status=InvoiceStatus.NEEDS_REVIEW,
        original_filename="inv.pdf",
        file_path="inv.pdf",
        file_hash="f" * 64,
    )
    inv.lines.append(
        InvoiceLine(
            item_code="S24-256",
            description="Samsung Galaxy S24 256GB",
            quantity=Decimal("6"),
            unit_price=Decimal("69613.00"),
            line_total=Decimal("417678.00"),
        )
    )
    db_session.add(inv)
    db_session.commit()
    db_session.refresh(inv)
    assert run_and_save_flags(db_session, inv) == []
