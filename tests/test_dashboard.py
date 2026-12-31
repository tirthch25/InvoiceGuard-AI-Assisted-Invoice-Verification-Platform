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


def test_dashboard_deduplicates_money_at_risk_per_invoice(client: TestClient, db_session: Session) -> None:
    user = User(email="dedup@invoiceguard.local", password_hash=hash_password("pw"), role=UserRole.MANAGER)
    db_session.add(user)
    db_session.flush()
    headers = {"Authorization": f"Bearer {create_access_token(str(user.id), user.role.value)}"}

    vendor_cap = Vendor(name="Gamma Parts", tax_id="TX-G1")
    vendor_whole = Vendor(name="Delta Tools", tax_id="TX-D1")
    db_session.add_all([vendor_cap, vendor_whole])
    db_session.flush()

    # Unknown supplier $250 invoice: missing_po ($250) + low_confidence ($250) -> $250 (not $500)
    inv_unknown = Invoice(
        vendor_id=None,
        total_amount=Decimal("250.00"),
        status=InvoiceStatus.NEEDS_REVIEW,
        original_filename="unknown.pdf",
        file_path="unknown.pdf",
        file_hash="a" * 64,
    )
    # $200 invoice with partial flags summing to $270 -> capped at invoice total $200
    inv_capped = Invoice(
        vendor_id=vendor_cap.id,
        total_amount=Decimal("200.00"),
        status=InvoiceStatus.NEEDS_REVIEW,
        original_filename="capped.pdf",
        file_path="capped.pdf",
        file_hash="b" * 64,
    )
    # $250 invoice with whole-invoice flag ($250) + partial flag ($29) -> largest flag $250
    inv_whole_plus_partial = Invoice(
        vendor_id=vendor_whole.id,
        total_amount=Decimal("250.00"),
        status=InvoiceStatus.ON_HOLD,
        original_filename="whole.pdf",
        file_path="whole.pdf",
        file_hash="c" * 64,
    )
    # $100 invoice with partial flag $25 -> $25 (sanity check normal case)
    inv_partial = Invoice(
        vendor_id=vendor_cap.id,
        total_amount=Decimal("100.00"),
        status=InvoiceStatus.NEEDS_REVIEW,
        original_filename="partial.pdf",
        file_path="partial.pdf",
        file_hash="d" * 64,
    )
    db_session.add_all([inv_unknown, inv_capped, inv_whole_plus_partial, inv_partial])
    db_session.flush()

    db_session.add_all(
        [
            Flag(invoice_id=inv_unknown.id, rule="missing_po", amount_at_risk=Decimal("250.00")),
            Flag(invoice_id=inv_unknown.id, rule="low_confidence", amount_at_risk=Decimal("250.00")),
            Flag(invoice_id=inv_capped.id, rule="price", amount_at_risk=Decimal("150.00")),
            Flag(invoice_id=inv_capped.id, rule="unknown_item", amount_at_risk=Decimal("120.00")),
            Flag(invoice_id=inv_whole_plus_partial.id, rule="missing_po", amount_at_risk=Decimal("250.00")),
            Flag(invoice_id=inv_whole_plus_partial.id, rule="arithmetic", amount_at_risk=Decimal("29.00")),
            Flag(invoice_id=inv_partial.id, rule="price", amount_at_risk=Decimal("25.00")),
        ]
    )
    db_session.commit()

    resp = client.get("/dashboard/summary", headers=headers)
    assert resp.status_code == 200
    data = resp.json()

    # Overall open money at risk: 250 + 200 + 250 + 25 = 725.00 (NOT 1074.00)
    assert data["total_money_at_risk"] == "725.00"

    # Per-supplier totals are also deduplicated per invoice
    by_supplier = {s["vendor_name"]: s["amount_at_risk"] for s in data["top_problem_suppliers"]}
    assert by_supplier["Unmatched Vendor"] == "250.00"
    assert by_supplier["Delta Tools"] == "250.00"
    assert by_supplier["Gamma Parts"] == "225.00"  # 200 (capped) + 25

    # Per-rule breakdown still shows each rule's overlapping total
    by_rule = {r["rule"]: r["amount_at_risk"] for r in data["by_rule"]}
    assert by_rule["missing_po"] == "500.00"
    assert by_rule["low_confidence"] == "250.00"
    assert by_rule["price"] == "175.00"
    assert by_rule["unknown_item"] == "120.00"
    assert by_rule["arithmetic"] == "29.00"
