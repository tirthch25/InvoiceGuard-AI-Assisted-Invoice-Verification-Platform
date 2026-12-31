"""Deterministic 3-way matching rules engine (Decimal math only, never float)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models.enums import InvoiceStatus
from app.models.flag import Flag
from app.models.goods_receipt import GoodsReceipt, GRNLine
from app.models.invoice import Invoice, InvoiceLine
from app.models.purchase_order import PurchaseOrder
from app.rules.matching import EmbeddingFn, match_invoice_line, normalize_code

TWO_PLACES = Decimal("0.01")
EXCLUDED_PRIOR_STATUSES = (InvoiceStatus.REJECTED, InvoiceStatus.FAILED)


def _earlier_active_invoices_filter(invoice: Invoice) -> tuple:
    """Select active invoices uploaded strictly before `invoice` by (created_at, id)."""
    return (
        Invoice.id != invoice.id,
        Invoice.status.not_in(EXCLUDED_PRIOR_STATUSES),
        or_(
            Invoice.created_at < invoice.created_at,
            and_(Invoice.created_at == invoice.created_at, Invoice.id < invoice.id),
        ),
    )


def _money(val: Decimal | None) -> Decimal:
    if val is None:
        return Decimal("0.00")
    return val.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class RuleFlag:
    rule: str
    expected: str | None
    actual: str | None
    amount_at_risk: Decimal


def _check_duplicates(
    db: Session,
    invoice: Invoice,
    near_days: int,
) -> list[RuleFlag]:
    """Check exact duplicate (file hash or vendor+invoice#) and near duplicate (vendor+total+close date)."""
    other_stmt = (
        select(Invoice)
        .where(*_earlier_active_invoices_filter(invoice))
        .order_by(Invoice.created_at.asc(), Invoice.id.asc())
    )
    others = db.scalars(other_stmt).all()

    exact_match: Invoice | None = None
    reason: str | None = None
    norm_inv_num = invoice.invoice_number.strip().lower() if invoice.invoice_number else None

    for other in others:
        if invoice.file_hash and other.file_hash == invoice.file_hash:
            exact_match = other
            reason = f"same file hash as invoice #{other.id}"
            break
        if (
            invoice.vendor_id is not None
            and other.vendor_id == invoice.vendor_id
            and norm_inv_num
            and other.invoice_number
            and other.invoice_number.strip().lower() == norm_inv_num
        ):
            exact_match = other
            reason = f"same vendor and invoice number ({invoice.invoice_number}) as invoice #{other.id}"
            break

    if exact_match is not None:
        return [
            RuleFlag(
                rule="exact_duplicate",
                expected="Unique invoice file and vendor/number",
                actual=reason,
                amount_at_risk=_money(invoice.total_amount),
            )
        ]

    # Near duplicate: same vendor, same total amount, close date
    if invoice.vendor_id is not None and invoice.total_amount is not None and invoice.invoice_date is not None:
        window = timedelta(days=near_days)
        for other in others:
            if (
                other.vendor_id == invoice.vendor_id
                and other.total_amount == invoice.total_amount
                and other.invoice_date is not None
                and abs(invoice.invoice_date - other.invoice_date) <= window
            ):
                days_apart = abs((invoice.invoice_date - other.invoice_date).days)
                return [
                    RuleFlag(
                        rule="near_duplicate",
                        expected=f"Distinct vendor/amount outside ±{near_days} days",
                        actual=(
                            f"Same vendor and total (${_money(invoice.total_amount)}) as invoice #{other.id} "
                            f"({days_apart} day(s) apart)"
                        ),
                        amount_at_risk=_money(invoice.total_amount),
                    )
                ]

    return []


def _check_arithmetic(invoice: Invoice, tolerance: Decimal) -> list[RuleFlag]:
    """Verify line math (qty * unit_price == line_total), subtotal, and grand total."""
    discrepancies: list[str] = []
    max_risk = Decimal("0.00")

    for idx, ln in enumerate(invoice.lines, start=1):
        if ln.quantity is not None and ln.unit_price is not None and ln.line_total is not None:
            expected_line = _money(ln.quantity * ln.unit_price)
            diff = abs(expected_line - _money(ln.line_total))
            if diff > tolerance:
                discrepancies.append(f"line {idx}: expected {expected_line}, got {_money(ln.line_total)}")
                max_risk = max(max_risk, diff)

    if invoice.lines and invoice.subtotal is not None and all(ln.line_total is not None for ln in invoice.lines):
        sum_lines = _money(sum((ln.line_total for ln in invoice.lines if ln.line_total is not None), Decimal("0.00")))
        diff = abs(sum_lines - _money(invoice.subtotal))
        if diff > tolerance:
            discrepancies.append(f"subtotal: lines sum to {sum_lines}, got {_money(invoice.subtotal)}")
            max_risk = max(max_risk, diff)

    if invoice.subtotal is not None and invoice.total_amount is not None:
        tax = _money(invoice.tax_amount)
        expected_total = _money(_money(invoice.subtotal) + tax)
        diff = abs(expected_total - _money(invoice.total_amount))
        if diff > tolerance:
            discrepancies.append(f"total: expected {expected_total}, got {_money(invoice.total_amount)}")
            max_risk = max(max_risk, diff)

    if not discrepancies:
        return []

    return [
        RuleFlag(
            rule="arithmetic",
            expected="Lines, subtotal, tax, and total must match",
            actual="; ".join(discrepancies),
            amount_at_risk=_money(max_risk),
        )
    ]


def _sum_received_by_po_line(db: Session, po: PurchaseOrder) -> dict[int, Decimal]:
    grn_lines = db.scalars(
        select(GRNLine).join(GoodsReceipt, GRNLine.grn_id == GoodsReceipt.id).where(GoodsReceipt.po_id == po.id)
    ).all()

    code_to_po_line_id = {
        normalize_code(ln.item_code): ln.id for ln in po.lines if ln.item_code
    }
    received: dict[int, Decimal] = {}
    for gline in grn_lines:
        target_id = gline.po_line_id
        if target_id is None and gline.item_code:
            target_id = code_to_po_line_id.get(normalize_code(gline.item_code))
        if target_id is not None:
            received[target_id] = received.get(target_id, Decimal("0")) + gline.quantity_received
    return received


def _sum_prior_billed_by_po_line(db: Session, invoice: Invoice, po_id: int) -> dict[int, Decimal]:
    """Sum billed quantities across earlier non-rejected, non-duplicate invoices on the same PO."""
    prior_invoices = db.scalars(
        select(Invoice)
        .options(selectinload(Invoice.lines), selectinload(Invoice.flags))
        .where(
            Invoice.po_id == po_id,
            *_earlier_active_invoices_filter(invoice),
        )
        .order_by(Invoice.created_at.asc(), Invoice.id.asc())
    ).all()

    prior: dict[int, Decimal] = {}
    for other in prior_invoices:
        # Exclude already-flagged duplicate invoices so they don't double-count against GRN
        flag_rules = {f.rule for f in other.flags if not f.resolved}
        if "exact_duplicate" in flag_rules or "near_duplicate" in flag_rules:
            continue
        for ln in other.lines:
            if ln.matched_po_line_id is not None and ln.quantity is not None:
                prior[ln.matched_po_line_id] = prior.get(ln.matched_po_line_id, Decimal("0")) + ln.quantity
    return prior


def _check_low_confidence(
    invoice: Invoice,
    uncertain_lines: list[InvoiceLine],
    extraction_missing: list[str] | None = None,
    extraction_ungrounded: list[str] | None = None,
    manual_verification_reasons: list[str] | None = None,
) -> list[RuleFlag]:
    reasons: list[str] = []

    if invoice.vendor_id is None:
        reasons.append("vendor not found in database")
    if not invoice.invoice_number:
        reasons.append("missing invoice_number")
    if invoice.invoice_date is None:
        reasons.append("missing invoice_date")
    if invoice.total_amount is None:
        reasons.append("missing total_amount")

    for field in extraction_missing or []:
        tag = f"unextracted {field}"
        if tag not in reasons and f"missing {field}" not in reasons:
            reasons.append(tag)
    for field in extraction_ungrounded or []:
        reasons.append(f"ungrounded {field} (not found in source text)")
    for note in manual_verification_reasons or []:
        if note not in reasons:
            reasons.append(note)
    if uncertain_lines:
        reasons.append(f"{len(uncertain_lines)} uncertain line match(es)")

    if not reasons:
        return []

    return [
        RuleFlag(
            rule="low_confidence",
            expected="All key fields present, grounded in source text, and matched cleanly",
            actual="; ".join(reasons),
            amount_at_risk=_money(invoice.total_amount),
        )
    ]


def evaluate_invoice_rules(
    db: Session,
    invoice: Invoice,
    *,
    price_tolerance_pct: Decimal | None = None,
    arithmetic_tolerance: Decimal | None = None,
    near_duplicate_days: int | None = None,
    embedding_fn: EmbeddingFn | None = None,
    extraction_missing: list[str] | None = None,
    extraction_ungrounded: list[str] | None = None,
    manual_verification_reasons: list[str] | None = None,
) -> list[RuleFlag]:
    """Run all 8 deterministic verification rules and update line matches on `invoice`."""
    settings = get_settings()
    price_tol = price_tolerance_pct if price_tolerance_pct is not None else Decimal(settings.price_tolerance_pct)
    arith_tol = arithmetic_tolerance if arithmetic_tolerance is not None else Decimal(settings.arithmetic_tolerance)
    dup_days = near_duplicate_days if near_duplicate_days is not None else settings.near_duplicate_days

    flags: list[RuleFlag] = []

    # 1 & 2. Exact and near duplicates
    dup_flags = _check_duplicates(db, invoice, near_days=dup_days)
    flags.extend(dup_flags)
    is_duplicate = bool(dup_flags)

    # 3. Arithmetic check
    flags.extend(_check_arithmetic(invoice, tolerance=arith_tol))

    # 4. PO / GRN 3-way matching (price, quantity, unknown_item, missing_po)
    uncertain_lines: list[InvoiceLine] = []
    po: PurchaseOrder | None = None
    if invoice.po_id is not None:
        po = db.scalar(
            select(PurchaseOrder)
            .options(selectinload(PurchaseOrder.lines))
            .where(PurchaseOrder.id == invoice.po_id)
        )

    if po is None:
        # Clear any stale line matches
        for ln in invoice.lines:
            ln.matched_po_line_id = None
            ln.match_method = None
            ln.confidence = None
        if not is_duplicate:
            flags.append(
                RuleFlag(
                    rule="missing_po",
                    expected="Valid purchase order in database",
                    actual="No valid PO linked to this invoice",
                    amount_at_risk=_money(invoice.total_amount),
                )
            )
    else:
        po_lines = list(po.lines)
        po_embeddings = (
            embedding_fn([ln.description for ln in po_lines])
            if embedding_fn is not None and po_lines
            else None
        )
        received_map = _sum_received_by_po_line(db, po)
        prior_billed_map = _sum_prior_billed_by_po_line(db, invoice, po.id)
        current_billed_map: dict[int, Decimal] = {}

        for ln in invoice.lines:
            match = match_invoice_line(
                ln,
                po_lines,
                embedding_fn=embedding_fn,
                po_embeddings=po_embeddings,
            )
            ln.matched_po_line_id = match.po_line.id if match.po_line is not None else None
            ln.match_method = match.method
            ln.confidence = match.confidence

            if match.method == "uncertain":
                uncertain_lines.append(ln)
                flags.append(
                    RuleFlag(
                        rule="unknown_item",
                        expected="Confident match to a PO line",
                        actual=f"Uncertain match for '{ln.description}' (score {match.confidence})",
                        amount_at_risk=_money(ln.line_total),
                    )
                )
                continue

            if match.po_line is None:
                flags.append(
                    RuleFlag(
                        rule="unknown_item",
                        expected="Item listed on PO",
                        actual=f"No PO line matches '{ln.description}' ({ln.item_code or 'no code'})",
                        amount_at_risk=_money(ln.line_total),
                    )
                )
                continue

            po_ln = match.po_line

            # Price check: invoice unit price above PO unit price + tolerance
            if ln.unit_price is not None and po_ln.unit_price is not None:
                allowed_price = po_ln.unit_price * (Decimal("1") + price_tol)
                if ln.unit_price > allowed_price:
                    qty = ln.quantity if ln.quantity is not None else Decimal("1")
                    overcharge = _money((ln.unit_price - po_ln.unit_price) * qty)
                    flags.append(
                        RuleFlag(
                            rule="price",
                            expected=f"{_money(po_ln.unit_price)} (+{price_tol * 100:.1f}% tol = {_money(allowed_price)})",
                            actual=f"{_money(ln.unit_price)} on '{ln.description}'",
                            amount_at_risk=overcharge,
                        )
                    )

            # Accumulate billed qty across lines on this invoice for quantity check
            if ln.quantity is not None:
                current_billed_map[po_ln.id] = current_billed_map.get(po_ln.id, Decimal("0")) + ln.quantity

        # Quantity check (skip on duplicates so duplicate bills aren't double-counted as overbills)
        if not is_duplicate:
            po_line_by_id = {ln.id: ln for ln in po_lines}
            for po_line_id, billed_now in current_billed_map.items():
                received_qty = received_map.get(po_line_id, Decimal("0"))
                prior_qty = prior_billed_map.get(po_line_id, Decimal("0"))
                cumulative = prior_qty + billed_now
                if cumulative > received_qty:
                    excess = min(billed_now, cumulative - received_qty)
                    po_ln = po_line_by_id[po_line_id]
                    at_risk = _money(excess * po_ln.unit_price)
                    flags.append(
                        RuleFlag(
                            rule="quantity",
                            expected=f"<= {received_qty} received (prior billed: {prior_qty})",
                            actual=f"billing {billed_now} (cumulative: {cumulative}) on {po_ln.item_code or po_ln.description}",
                            amount_at_risk=at_risk,
                        )
                    )

    # 5. Low confidence check
    flags.extend(
        _check_low_confidence(
            invoice,
            uncertain_lines=uncertain_lines,
            extraction_missing=extraction_missing,
            extraction_ungrounded=extraction_ungrounded,
            manual_verification_reasons=manual_verification_reasons,
        )
    )

    return flags


def run_and_save_flags(
    db: Session,
    invoice: Invoice,
    *,
    embedding_fn: EmbeddingFn | None = None,
    extraction_missing: list[str] | None = None,
    extraction_ungrounded: list[str] | None = None,
    manual_verification_reasons: list[str] | None = None,
) -> list[Flag]:
    """Evaluate rules, replace prior flags idempotently, and return saved Flag ORM rows."""
    computed = evaluate_invoice_rules(
        db,
        invoice,
        embedding_fn=embedding_fn,
        extraction_missing=extraction_missing,
        extraction_ungrounded=extraction_ungrounded,
        manual_verification_reasons=manual_verification_reasons,
    )

    # Ensure previous flags are replaced cleanly (re-check / retry idempotency)
    invoice.flags.clear()
    saved: list[Flag] = []
    for rf in computed:
        row = Flag(
            invoice_id=invoice.id,
            rule=rf.rule,
            expected=rf.expected,
            actual=rf.actual,
            amount_at_risk=_money(rf.amount_at_risk),
            resolved=False,
        )
        invoice.flags.append(row)
        saved.append(row)

    # Ensure DB sees updated flags count cleanly
    db.flush()
    _ = db.scalar(select(func.count(Flag.id)).where(Flag.invoice_id == invoice.id))
    return saved
