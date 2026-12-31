"""Dashboard aggregation endpoint with per-invoice deduplicated money at risk."""

from __future__ import annotations

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.enums import InvoiceStatus
from app.models.flag import Flag
from app.models.invoice import Invoice
from app.models.user import User
from app.models.vendor import Vendor
from app.schemas.dashboard import DashboardSummaryResponse, ProblemSupplier, RuleSummary

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

_PROCESSED_STATUSES = (
    InvoiceStatus.NEEDS_REVIEW,
    InvoiceStatus.APPROVED,
    InvoiceStatus.REJECTED,
    InvoiceStatus.ON_HOLD,
)
_OPEN_RISK_STATUSES = (
    InvoiceStatus.NEEDS_REVIEW,
    InvoiceStatus.ON_HOLD,
    InvoiceStatus.UPLOADED,
    InvoiceStatus.PROCESSING,
)
# Rules whose flag amount represents the entire invoice total (never sum two together)
_WHOLE_INVOICE_RULES = frozenset(
    {
        "exact_duplicate",
        "near_duplicate",
        "missing_po",
        "low_confidence",
    }
)


def _money(val: Decimal | None) -> Decimal:
    if val is None:
        return Decimal("0.00")
    return Decimal(val).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _invoice_money_at_risk(
    total_amount: Decimal | None,
    flags: list[tuple[str, Decimal]],
) -> Decimal:
    """Compute non-double-counted money at risk for a single invoice."""
    if not flags:
        return Decimal("0.00")

    amounts = [_money(amount) for _, amount in flags]
    has_whole_invoice_flag = any(rule in _WHOLE_INVOICE_RULES for rule, _ in flags)
    if has_whole_invoice_flag:
        return max(amounts)

    summed = sum(amounts, Decimal("0.00"))
    if total_amount is None:
        return _money(summed)
    return _money(min(_money(total_amount), summed))


@router.get("/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DashboardSummaryResponse:
    """Return aggregate invoice counts, deduplicated money at risk, overlapping rule totals, and top suppliers."""
    total_invoices = db.scalar(select(func.count(Invoice.id))) or 0

    status_rows = db.execute(select(Invoice.status, func.count(Invoice.id)).group_by(Invoice.status)).all()
    by_status = {s.value: 0 for s in InvoiceStatus}
    for st, cnt in status_rows:
        key = st.value if hasattr(st, "value") else str(st)
        by_status[key] = cnt

    invoices_processed = sum(by_status[s.value] for s in _PROCESSED_STATUSES)

    total_invoiced_raw = db.scalar(select(func.coalesce(func.sum(Invoice.total_amount), 0)))
    total_invoiced_amount = _money(total_invoiced_raw)

    total_flags = db.scalar(select(func.count(Flag.id))) or 0
    total_flagged_invoices = db.scalar(select(func.count(func.distinct(Flag.invoice_id)))) or 0

    # Fetch flagged invoices + flags once to compute deduplicated risk per invoice
    flagged_rows = db.execute(
        select(
            Flag.invoice_id,
            Flag.rule,
            Flag.amount_at_risk,
            Flag.resolved,
            Invoice.status,
            Invoice.total_amount,
            Vendor.id,
            Vendor.name,
        )
        .select_from(Flag)
        .join(Invoice, Flag.invoice_id == Invoice.id)
        .outerjoin(Vendor, Invoice.vendor_id == Vendor.id)
    ).all()

    open_flags_by_invoice: dict[int, list[tuple[str, Decimal]]] = defaultdict(list)
    all_flags_by_invoice: dict[int, list[tuple[str, Decimal]]] = defaultdict(list)
    invoice_meta: dict[int, tuple[Decimal | None, int | None, str]] = {}

    for inv_id, rule, amount, resolved, status, inv_total, vendor_id, vendor_name in flagged_rows:
        amt = _money(amount)
        all_flags_by_invoice[inv_id].append((rule, amt))
        invoice_meta[inv_id] = (inv_total, vendor_id, vendor_name or "Unmatched Vendor")
        status_enum = status if isinstance(status, InvoiceStatus) else InvoiceStatus(status)
        if not resolved and status_enum in _OPEN_RISK_STATUSES:
            open_flags_by_invoice[inv_id].append((rule, amt))

    total_money_at_risk = _money(
        sum(
            (
                _invoice_money_at_risk(invoice_meta[inv_id][0], flags)
                for inv_id, flags in open_flags_by_invoice.items()
            ),
            Decimal("0.00"),
        )
    )

    # Per-rule breakdown intentionally preserves each rule's overlapping total
    rule_rows = db.execute(
        select(
            Flag.rule,
            func.count(Flag.id),
            func.count(func.distinct(Flag.invoice_id)),
            func.coalesce(func.sum(Flag.amount_at_risk), 0),
        )
        .group_by(Flag.rule)
        .order_by(func.coalesce(func.sum(Flag.amount_at_risk), 0).desc(), Flag.rule.asc())
    ).all()
    by_rule = [
        RuleSummary(
            rule=rule,
            flag_count=cnt,
            invoice_count=inv_cnt,
            amount_at_risk=_money(risk),
        )
        for rule, cnt, inv_cnt, risk in rule_rows
    ]

    # Top suppliers sum deduplicated risk per invoice
    supplier_stats: dict[tuple[int | None, str], dict[str, int | Decimal]] = {}
    for inv_id, flags in all_flags_by_invoice.items():
        inv_total, vendor_id, vendor_name = invoice_meta[inv_id]
        key = (vendor_id, vendor_name)
        entry = supplier_stats.setdefault(
            key,
            {"flagged_invoices": 0, "flag_count": 0, "amount_at_risk": Decimal("0.00")},
        )
        entry["flagged_invoices"] = int(entry["flagged_invoices"]) + 1
        entry["flag_count"] = int(entry["flag_count"]) + len(flags)
        entry["amount_at_risk"] = _money(
            Decimal(entry["amount_at_risk"]) + _invoice_money_at_risk(inv_total, flags)
        )

    sorted_suppliers = sorted(
        supplier_stats.items(),
        key=lambda item: (
            -Decimal(item[1]["amount_at_risk"]),
            -int(item[1]["flag_count"]),
            item[0][1],
        ),
    )[:5]
    top_problem_suppliers = [
        ProblemSupplier(
            vendor_id=vendor_id,
            vendor_name=vendor_name,
            flagged_invoices=int(stats["flagged_invoices"]),
            flag_count=int(stats["flag_count"]),
            amount_at_risk=_money(Decimal(stats["amount_at_risk"])),
        )
        for (vendor_id, vendor_name), stats in sorted_suppliers
    ]

    return DashboardSummaryResponse(
        total_invoices=total_invoices,
        invoices_processed=invoices_processed,
        total_flagged_invoices=total_flagged_invoices,
        total_flags=total_flags,
        total_invoiced_amount=total_invoiced_amount,
        total_money_at_risk=total_money_at_risk,
        by_status=by_status,
        by_rule=by_rule,
        top_problem_suppliers=top_problem_suppliers,
    )
