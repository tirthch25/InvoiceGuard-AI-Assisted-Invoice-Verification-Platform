"""Tests verifying GET /dashboard/summary matches database totals exactly."""

from decimal import Decimal

from app.core.security import create_access_token, hash_password
from app.models.enums import InvoiceStatus, UserRole
from app.models.flag import Flag
from app.models.invoice import Invoice
from app.models.user import User
from app.models.vendor import Vendor
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


def test_dashboard_requires_auth(client: TestClient) -> None:
    assert client.get("/dashboard/summary").status_code == 401


def test_dashboard_summary_matches_database_totals(client: TestClient, db_session: Session) -> None:
    user = User(email="dash@invoiceguard.local", password_hash=hash_password("pw"), role=UserRole.MANAGER)
    db_session.add(user)
    db_session.flush()
    headers = {"Authorization": f"Bearer {create_access_token(str(user.id), user.role.value)}"}

    v1 = Vendor(name="Alpha Fasteners", tax_id="TX-A1")
    v2 = Vendor(name="Beta Packaging", tax_id="TX-B2")
    db_session.add_all([v1, v2])
    db_session.flush()

    inv1 = Invoice(
        vendor_id=v1.id,
        total_amount=Decimal("1000.00"),
        status=InvoiceStatus.NEEDS_REVIEW,
        original_filename="a1.pdf",
        file_path="a1.pdf",
        file_hash="1" * 64,
    )
    inv2 = Invoice(
        vendor_id=v1.id,
        total_amount=Decimal("500.00"),
        status=InvoiceStatus.ON_HOLD,
        original_filename="a2.pdf",
        file_path="a2.pdf",
        file_hash="2" * 64,
    )
    inv3 = Invoice(
        vendor_id=v2.id,
        total_amount=Decimal("300.00"),
        status=InvoiceStatus.APPROVED,
        original_filename="b1.pdf",
        file_path="b1.pdf",
        file_hash="3" * 64,
    )
    inv4 = Invoice(
        vendor_id=None,
        total_amount=Decimal("200.00"),
        status=InvoiceStatus.UPLOADED,
        original_filename="u1.pdf",
        file_path="u1.pdf",
        file_hash="4" * 64,
    )
    db_session.add_all([inv1, inv2, inv3, inv4])
    db_session.flush()

    db_session.add_all(
        [
            Flag(invoice_id=inv1.id, rule="price", amount_at_risk=Decimal("120.50")),
            Flag(invoice_id=inv1.id, rule="quantity", amount_at_risk=Decimal("79.50")),
            Flag(invoice_id=inv2.id, rule="price", amount_at_risk=Decimal("50.00")),
            # Approved invoice flag should NOT count toward open money_at_risk
            Flag(invoice_id=inv3.id, rule="arithmetic", amount_at_risk=Decimal("10.00")),
        ]
    )
    db_session.commit()

    resp = client.get("/dashboard/summary", headers=headers)
    assert resp.status_code == 200
    data = resp.json()

    assert data["total_invoices"] == 4
    assert data["invoices_processed"] == 3  # needs_review + on_hold + approved
    assert data["total_flagged_invoices"] == 3
    assert data["total_flags"] == 4
    assert data["total_invoiced_amount"] == "2000.00"
    assert data["total_money_at_risk"] == "250.00"  # 120.50 + 79.50 + 50.00 (excludes approved)

    assert data["by_status"]["needs_review"] == 1
    assert data["by_status"]["on_hold"] == 1
    assert data["by_status"]["approved"] == 1
    assert data["by_status"]["uploaded"] == 1
    assert data["by_status"]["rejected"] == 0

    assert data["by_rule"][0]["rule"] == "price"
    assert data["by_rule"][0]["flag_count"] == 2
    assert data["by_rule"][0]["amount_at_risk"] == "170.50"

    assert data["top_problem_suppliers"][0]["vendor_name"] == "Alpha Fasteners"
    assert data["top_problem_suppliers"][0]["flagged_invoices"] == 2
    assert data["top_problem_suppliers"][0]["amount_at_risk"] == "250.00"
    assert data["top_problem_suppliers"][1]["vendor_name"] == "Beta Packaging"
