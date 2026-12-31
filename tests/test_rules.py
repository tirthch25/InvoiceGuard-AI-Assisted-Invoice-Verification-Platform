"""Unit & API tests covering all 8 deterministic 3-way matching rules, line matching, and PATCH re-check."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from app.core.security import create_access_token, hash_password
from app.models.enums import InvoiceStatus, UserRole
from app.models.goods_receipt import GoodsReceipt, GRNLine
from app.models.invoice import Invoice, InvoiceLine
from app.models.purchase_order import POLine, PurchaseOrder
from app.models.user import User
from app.models.vendor import Vendor
from app.rules.engine import run_and_save_flags
from app.rules.matching import match_invoice_line
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


def _seed_po_and_grn(
    db: Session,
    *,
    po_number: str = "PO-2026-100",
    ordered_qty: Decimal = Decimal("10"),
    received_qty: Decimal = Decimal("10"),
    unit_price: Decimal = Decimal("25.00"),
    item_code: str = "HW-1001",
    description: str = "Hex Bolt M10 x 40mm Stainless Steel (Box of 100)",
) -> tuple[Vendor, PurchaseOrder, GoodsReceipt]:
    vendor = Vendor(name="Northbridge Fasteners Ltd", tax_id=f"TX-{po_number}")
    db.add(vendor)
    db.flush()

    po = PurchaseOrder(
        po_number=po_number,
        vendor_id=vendor.id,
        order_date=date(2026, 12, 1),
        currency="USD",
        total_amount=ordered_qty * unit_price,
    )
    po_line = POLine(
        item_code=item_code,
        description=description,
        quantity=ordered_qty,
        unit_price=unit_price,
        line_total=ordered_qty * unit_price,
    )
    po.lines.append(po_line)
    db.add(po)
    db.flush()

    grn = GoodsReceipt(
        grn_number=f"GRN-{po_number}",
        po_id=po.id,
        received_date=date(2026, 12, 3),
    )
    grn.lines.append(
        GRNLine(
            po_line_id=po_line.id,
            item_code=item_code,
            description=description,
            quantity_received=received_qty,
        )
    )
    db.add(grn)
    db.flush()
    return vendor, po, grn


def _make_invoice(
    db: Session,
    *,
    vendor_id: int | None,
    po_id: int | None,
    inv_num: str | None = "INV-1001",
    inv_date: date | None = date(2026, 12, 5),
    file_hash: str = "a" * 64,
    subtotal: Decimal | None = Decimal("250.00"),
    tax: Decimal | None = Decimal("0.00"),
    total: Decimal | None = Decimal("250.00"),
    lines: list[tuple[str | None, str, Decimal, Decimal, Decimal]] | None = None,
    status: InvoiceStatus = InvoiceStatus.NEEDS_REVIEW,
    created_at: datetime | None = None,
) -> Invoice:
    inv = Invoice(
        vendor_id=vendor_id,
        po_id=po_id,
        invoice_number=inv_num,
        invoice_date=inv_date,
        currency="USD",
        subtotal=subtotal,
        tax_amount=tax,
        total_amount=total,
        status=status,
        original_filename=f"{inv_num or 'missing'}.pdf",
        file_path=f"{inv_num or 'missing'}.pdf",
        file_hash=file_hash,
    )
    if created_at is not None:
        inv.created_at = created_at
    for code, desc, qty, price, ltot in lines or [
        ("HW-1001", "Hex Bolt M10 x 40mm Stainless Steel (Box of 100)", Decimal("10"), Decimal("25.00"), Decimal("250.00"))
    ]:
        inv.lines.append(
            InvoiceLine(
                item_code=code,
                description=desc,
                quantity=qty,
                unit_price=price,
                line_total=ltot,
            )
        )
    db.add(inv)
    db.commit()
    db.refresh(inv)
    return inv


def test_clean_invoice_produces_zero_flags(db_session: Session) -> None:
    vendor, po, _ = _seed_po_and_grn(db_session)
    inv = _make_invoice(db_session, vendor_id=vendor.id, po_id=po.id)
    flags = run_and_save_flags(db_session, inv)
    assert flags == []
    assert inv.lines[0].match_method == "exact_code"
    assert inv.lines[0].confidence == Decimal("1.0000")


def test_line_matching_fuzzy_and_embedding_hook(db_session: Session) -> None:
    _, po, _ = _seed_po_and_grn(db_session)
    po_lines = list(po.lines)

    # Paraphrased description with omitted item code -> fuzzy match
    paraphrased = InvoiceLine(item_code=None, description="M10x40 SS Hex Bolts 100pk")
    fuzzy_res = match_invoice_line(paraphrased, po_lines)
    assert fuzzy_res.method == "fuzzy"
    assert fuzzy_res.po_line is po_lines[0]

    # Embedding fallback hook when text differs completely
    unrelated_text = InvoiceLine(item_code=None, description="Threaded fastener metric stainless")

    def fake_embed(texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0] for _ in texts]

    emb_res = match_invoice_line(unrelated_text, po_lines, embedding_fn=fake_embed)
    assert emb_res.method == "embedding"
    assert emb_res.po_line is po_lines[0]


def test_price_overcharge_flag(db_session: Session) -> None:
    vendor, po, _ = _seed_po_and_grn(db_session, unit_price=Decimal("25.00"))
    # Unit price $30 vs PO $25 (+20% > 2% tolerance) -> $50 at risk
    inv = _make_invoice(
        db_session,
        vendor_id=vendor.id,
        po_id=po.id,
        subtotal=Decimal("300.00"),
        total=Decimal("300.00"),
        lines=[("HW-1001", "Hex Bolt M10", Decimal("10"), Decimal("30.00"), Decimal("300.00"))],
    )
    flags = run_and_save_flags(db_session, inv)
    assert [f.rule for f in flags] == ["price"]
    assert flags[0].amount_at_risk == Decimal("50.00")


def test_quantity_overbill_single_and_cumulative(db_session: Session) -> None:
    vendor, po, _ = _seed_po_and_grn(db_session, ordered_qty=Decimal("20"), received_qty=Decimal("15"))

    # First partial invoice bills 10 (<= 15 received) -> clean!
    inv1 = _make_invoice(
        db_session,
        vendor_id=vendor.id,
        po_id=po.id,
        inv_num="INV-Q1",
        file_hash="1" * 64,
        subtotal=Decimal("250.00"),
        total=Decimal("250.00"),
        lines=[("HW-1001", "Hex Bolt M10", Decimal("10"), Decimal("25.00"), Decimal("250.00"))],
    )
    assert run_and_save_flags(db_session, inv1) == []

    # Second invoice bills 8 more (cumulative 18 > 15 received -> 3 excess * $25 = $75 at risk)
    inv2 = _make_invoice(
        db_session,
        vendor_id=vendor.id,
        po_id=po.id,
        inv_num="INV-Q2",
        inv_date=date(2026, 12, 20),
        file_hash="2" * 64,
        subtotal=Decimal("200.00"),
        total=Decimal("200.00"),
        lines=[("HW-1001", "Hex Bolt M10", Decimal("8"), Decimal("25.00"), Decimal("200.00"))],
    )
    flags = run_and_save_flags(db_session, inv2)
    assert [f.rule for f in flags] == ["quantity"]
    assert flags[0].amount_at_risk == Decimal("75.00")


def test_unknown_item_and_missing_po_flags(db_session: Session) -> None:
    vendor, po, _ = _seed_po_and_grn(db_session)
    inv_unknown = _make_invoice(
        db_session,
        vendor_id=vendor.id,
        po_id=po.id,
        inv_num="INV-UNK",
        file_hash="3" * 64,
        subtotal=Decimal("395.00"),
        total=Decimal("395.00"),
        lines=[
            ("HW-1001", "Hex Bolt M10", Decimal("10"), Decimal("25.00"), Decimal("250.00")),
            ("MISC-901", "Expedited Overnight Freight Surcharge", Decimal("1"), Decimal("145.00"), Decimal("145.00")),
        ],
    )
    flags = run_and_save_flags(db_session, inv_unknown)
    assert [f.rule for f in flags] == ["unknown_item"]
    assert flags[0].amount_at_risk == Decimal("145.00")

    inv_no_po = _make_invoice(
        db_session,
        vendor_id=vendor.id,
        po_id=None,
        inv_num="INV-NOPO",
        file_hash="4" * 64,
    )
    flags2 = run_and_save_flags(db_session, inv_no_po)
    assert [f.rule for f in flags2] == ["missing_po"]
    assert flags2[0].amount_at_risk == Decimal("250.00")


def test_exact_and_near_duplicates_skip_quantity_double_count(db_session: Session) -> None:
    vendor, po, _ = _seed_po_and_grn(db_session)
    orig = _make_invoice(db_session, vendor_id=vendor.id, po_id=po.id, inv_num="INV-D0", file_hash="d" * 64)
    assert run_and_save_flags(db_session, orig) == []

    # Exact duplicate by same file hash (and different inv number)
    exact_hash = _make_invoice(db_session, vendor_id=vendor.id, po_id=po.id, inv_num="INV-D1", file_hash="d" * 64)
    exact_flags = run_and_save_flags(db_session, exact_hash)
    assert [f.rule for f in exact_flags] == ["exact_duplicate"]

    # Near duplicate: same vendor, same total, 3 days later, unique hash & inv number
    near = _make_invoice(
        db_session,
        vendor_id=vendor.id,
        po_id=po.id,
        inv_num="INV-D2",
        inv_date=date(2026, 12, 8),
        file_hash="e" * 64,
    )
    near_flags = run_and_save_flags(db_session, near)
    assert [f.rule for f in near_flags] == ["near_duplicate"]


def test_arithmetic_and_low_confidence_flags(db_session: Session) -> None:
    vendor, po, _ = _seed_po_and_grn(db_session)

    inv_bad_math = _make_invoice(
        db_session,
        vendor_id=vendor.id,
        po_id=po.id,
        inv_num="INV-MATH",
        file_hash="5" * 64,
        subtotal=Decimal("250.00"),
        tax=Decimal("20.00"),
        total=Decimal("299.00"),  # should be 270.00 -> diff 29.00
    )
    math_flags = run_and_save_flags(db_session, inv_bad_math)
    assert [f.rule for f in math_flags] == ["arithmetic"]
    assert math_flags[0].amount_at_risk == Decimal("29.00")

    vendor2, po2, _ = _seed_po_and_grn(db_session, po_number="PO-2026-200")
    inv_missing = _make_invoice(
        db_session,
        vendor_id=vendor2.id,
        po_id=po2.id,
        inv_num=None,
        inv_date=None,
        file_hash="6" * 64,
    )
    lc_flags = run_and_save_flags(db_session, inv_missing, extraction_ungrounded=["total_amount"])
    assert [f.rule for f in lc_flags] == ["low_confidence"]
    assert "invoice_number" in (lc_flags[0].actual or "")
    assert "ungrounded total_amount" in (lc_flags[0].actual or "")


def test_patch_invoice_corrects_fields_and_clears_flags(client: TestClient, db_session: Session) -> None:
    user = User(email="mgr@invoiceguard.local", password_hash=hash_password("pw"), role=UserRole.MANAGER)
    db_session.add(user)
    db_session.flush()
    headers = {"Authorization": f"Bearer {create_access_token(str(user.id), user.role.value)}"}

    vendor, po, _ = _seed_po_and_grn(db_session)
    inv = _make_invoice(
        db_session,
        vendor_id=vendor.id,
        po_id=None,  # triggers missing_po initially
        inv_num="INV-FIX-1",
        file_hash="7" * 64,
        subtotal=Decimal("250.00"),
        total=Decimal("290.00"),  # triggers arithmetic initially
    )
    initial_flags = run_and_save_flags(db_session, inv)
    db_session.commit()
    assert {f.rule for f in initial_flags} == {"missing_po", "arithmetic"}

    patch_resp = client.patch(
        f"/invoices/{inv.id}",
        headers=headers,
        json={"po_number": po.po_number, "total_amount": "250.00"},
    )
    assert patch_resp.status_code == 200
    body = patch_resp.json()
    assert body["po_id"] == po.id
    assert body["total_amount"] == "250.00"
    assert body["flag_count"] == 0
    assert any(e["action"] == "invoice_corrected" for e in body["audit_entries"])

    # Cannot edit an approved invoice
    inv.status = InvoiceStatus.APPROVED
    db_session.commit()
    assert client.patch(f"/invoices/{inv.id}", headers=headers, json={"total_amount": "251.00"}).status_code == 409


def test_decision_rbac_lifecycle_and_audit_log(client: TestClient, db_session: Session) -> None:
    clerk = User(email="clerk-dec@invoiceguard.local", password_hash=hash_password("pw"), role=UserRole.CLERK)
    manager = User(email="mgr-dec@invoiceguard.local", password_hash=hash_password("pw"), role=UserRole.MANAGER)
    db_session.add_all([clerk, manager])
    db_session.flush()
    clerk_headers = {"Authorization": f"Bearer {create_access_token(str(clerk.id), clerk.role.value)}"}
    mgr_headers = {"Authorization": f"Bearer {create_access_token(str(manager.id), manager.role.value)}"}

    vendor, po, _ = _seed_po_and_grn(db_session, po_number="PO-2026-300")
    inv = _make_invoice(db_session, vendor_id=vendor.id, po_id=po.id, inv_num="INV-DEC-1", file_hash="8" * 64)

    # Clerk cannot approve or reject (403), but CAN put on hold
    assert (
        client.post(f"/invoices/{inv.id}/decision", headers=clerk_headers, json={"decision": "approved"}).status_code
        == 403
    )
    hold_resp = client.post(
        f"/invoices/{inv.id}/decision",
        headers=clerk_headers,
        json={"decision": "on_hold", "note": "Waiting on warehouse confirmation"},
    )
    assert hold_resp.status_code == 200
    assert hold_resp.json()["status"] == "on_hold"

    # Manager approves held invoice -> audited
    approve_resp = client.post(
        f"/invoices/{inv.id}/decision",
        headers=mgr_headers,
        json={"decision": "approved", "note": "Verified with receiving"},
    )
    assert approve_resp.status_code == 200
    body = approve_resp.json()
    assert body["status"] == "approved"
    actions = [e["action"] for e in body["audit_entries"]]
    assert actions == ["invoice_on_hold", "invoice_approved"]

    # Cannot decide again once approved (409)
    assert (
        client.post(f"/invoices/{inv.id}/decision", headers=mgr_headers, json={"decision": "rejected"}).status_code
        == 409
    )


def test_rechecking_earlier_invoice_ignores_later_duplicates_and_tiebreaks_by_id(db_session: Session) -> None:
    vendor, po, _ = _seed_po_and_grn(db_session, po_number="PO-2026-401")
    same_ts = datetime(2026, 12, 10, 9, 0, 0, tzinfo=timezone.utc)

    inv_a = _make_invoice(
        db_session,
        vendor_id=vendor.id,
        po_id=po.id,
        inv_num="INV-A",
        inv_date=date(2026, 12, 5),
        file_hash="1" * 64,
        created_at=same_ts,
    )
    assert run_and_save_flags(db_session, inv_a) == []
    db_session.commit()

    # Exact duplicate uploaded at the exact same timestamp (higher id)
    inv_b = _make_invoice(
        db_session,
        vendor_id=vendor.id,
        po_id=po.id,
        inv_num="INV-A",
        inv_date=date(2026, 12, 5),
        file_hash="1" * 64,
        created_at=same_ts,
    )
    # Near duplicate uploaded later
    inv_c = _make_invoice(
        db_session,
        vendor_id=vendor.id,
        po_id=po.id,
        inv_num="INV-C",
        inv_date=date(2026, 12, 7),
        file_hash="2" * 64,
        created_at=datetime(2026, 12, 10, 10, 0, 0, tzinfo=timezone.utc),
    )

    assert [f.rule for f in run_and_save_flags(db_session, inv_b)] == ["exact_duplicate"]
    assert [f.rule for f in run_and_save_flags(db_session, inv_c)] == ["near_duplicate"]
    db_session.commit()

    # Re-checking A must keep A clean; B and C remain flagged
    assert run_and_save_flags(db_session, inv_a) == []
    assert [f.rule for f in run_and_save_flags(db_session, inv_b)] == ["exact_duplicate"]
    assert [f.rule for f in run_and_save_flags(db_session, inv_c)] == ["near_duplicate"]


def test_rechecking_earlier_invoice_ignores_later_partial_quantity_bills(db_session: Session) -> None:
    vendor, po, _ = _seed_po_and_grn(
        db_session,
        po_number="PO-2026-402",
        ordered_qty=Decimal("20"),
        received_qty=Decimal("15"),
    )
    inv_a = _make_invoice(
        db_session,
        vendor_id=vendor.id,
        po_id=po.id,
        inv_num="INV-QA",
        inv_date=date(2026, 12, 1),
        file_hash="3" * 64,
        subtotal=Decimal("250.00"),
        total=Decimal("250.00"),
        lines=[("HW-1001", "Hex Bolt M10", Decimal("10"), Decimal("25.00"), Decimal("250.00"))],
        created_at=datetime(2026, 12, 10, 9, 0, 0, tzinfo=timezone.utc),
    )
    assert run_and_save_flags(db_session, inv_a) == []
    db_session.commit()

    inv_b = _make_invoice(
        db_session,
        vendor_id=vendor.id,
        po_id=po.id,
        inv_num="INV-QB",
        inv_date=date(2026, 12, 20),
        file_hash="4" * 64,
        subtotal=Decimal("200.00"),
        total=Decimal("200.00"),
        lines=[("HW-1001", "Hex Bolt M10", Decimal("8"), Decimal("25.00"), Decimal("200.00"))],
        created_at=datetime(2026, 12, 10, 10, 0, 0, tzinfo=timezone.utc),
    )
    flags_b = run_and_save_flags(db_session, inv_b)
    db_session.commit()
    assert [f.rule for f in flags_b] == ["quantity"]
    assert flags_b[0].amount_at_risk == Decimal("75.00")

    # Re-checking A must not count later invoice B against the GRN
    assert run_and_save_flags(db_session, inv_a) == []
    # Re-checking B still catches the 3-unit overbill
    flags_b_again = run_and_save_flags(db_session, inv_b)
    assert [f.rule for f in flags_b_again] == ["quantity"]
    assert flags_b_again[0].amount_at_risk == Decimal("75.00")


def test_rejected_and_failed_invoices_do_not_block_or_count_against_later_uploads(db_session: Session) -> None:
    vendor, po, _ = _seed_po_and_grn(
        db_session,
        po_number="PO-2026-403",
        ordered_qty=Decimal("10"),
        received_qty=Decimal("10"),
    )
    inv_rejected = _make_invoice(
        db_session,
        vendor_id=vendor.id,
        po_id=po.id,
        inv_num="INV-DUP-OK",
        file_hash="5" * 64,
        status=InvoiceStatus.REJECTED,
        created_at=datetime(2026, 12, 10, 8, 0, 0, tzinfo=timezone.utc),
    )
    run_and_save_flags(db_session, inv_rejected)

    inv_failed = _make_invoice(
        db_session,
        vendor_id=vendor.id,
        po_id=po.id,
        inv_num="INV-DUP-OK",
        file_hash="5" * 64,
        status=InvoiceStatus.FAILED,
        created_at=datetime(2026, 12, 10, 9, 0, 0, tzinfo=timezone.utc),
    )
    db_session.commit()

    # Uploading the same valid invoice after rejected & failed attempts must be clean
    inv_clean = _make_invoice(
        db_session,
        vendor_id=vendor.id,
        po_id=po.id,
        inv_num="INV-DUP-OK",
        file_hash="5" * 64,
        status=InvoiceStatus.NEEDS_REVIEW,
        created_at=datetime(2026, 12, 10, 10, 0, 0, tzinfo=timezone.utc),
    )
    assert run_and_save_flags(db_session, inv_clean) == []
    assert inv_failed.status == InvoiceStatus.FAILED

    # Rejected and failed invoices also must not consume GRN quantity for a later valid bill
    vendor2, po2, _ = _seed_po_and_grn(
        db_session,
        po_number="PO-2026-404",
        ordered_qty=Decimal("10"),
        received_qty=Decimal("10"),
    )
    rej_q = _make_invoice(
        db_session,
        vendor_id=vendor2.id,
        po_id=po2.id,
        inv_num="INV-RQ-1",
        inv_date=date(2026, 12, 1),
        file_hash="6" * 64,
        subtotal=Decimal("250.00"),
        total=Decimal("250.00"),
        lines=[("HW-1001", "Hex Bolt M10", Decimal("10"), Decimal("25.00"), Decimal("250.00"))],
        status=InvoiceStatus.REJECTED,
        created_at=datetime(2026, 12, 10, 8, 0, 0, tzinfo=timezone.utc),
    )
    run_and_save_flags(db_session, rej_q)
    fail_q = _make_invoice(
        db_session,
        vendor_id=vendor2.id,
        po_id=po2.id,
        inv_num="INV-FQ-1",
        inv_date=date(2026, 12, 2),
        file_hash="7" * 64,
        subtotal=Decimal("250.00"),
        total=Decimal("250.00"),
        lines=[("HW-1001", "Hex Bolt M10", Decimal("10"), Decimal("25.00"), Decimal("250.00"))],
        status=InvoiceStatus.FAILED,
        created_at=datetime(2026, 12, 10, 9, 0, 0, tzinfo=timezone.utc),
    )
    run_and_save_flags(db_session, fail_q)
    db_session.commit()

    valid_q = _make_invoice(
        db_session,
        vendor_id=vendor2.id,
        po_id=po2.id,
        inv_num="INV-VQ-1",
        inv_date=date(2026, 12, 20),
        file_hash="8" * 64,
        subtotal=Decimal("250.00"),
        total=Decimal("250.00"),
        lines=[("HW-1001", "Hex Bolt M10", Decimal("10"), Decimal("25.00"), Decimal("250.00"))],
        status=InvoiceStatus.NEEDS_REVIEW,
        created_at=datetime(2026, 12, 10, 10, 0, 0, tzinfo=timezone.utc),
    )
    assert run_and_save_flags(db_session, valid_q) == []
