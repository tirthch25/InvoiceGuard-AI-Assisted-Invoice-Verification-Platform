"""Dashboard aggregation endpoint matching PostgreSQL/SQLite totals directly."""

from __future__ import annotations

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


def _money(val: Decimal | None) -> Decimal:
    if val is None:
        return Decimal("0.00")
    return Decimal(val).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@router.get("/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DashboardSummaryResponse:
    """Return exact aggregate invoice counts, money at risk, rule breakdown, and top problem suppliers."""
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

    # Money at risk counts open (unresolved) flags on invoices not yet approved/rejected
    open_risk_raw = db.scalar(
        select(func.coalesce(func.sum(Flag.amount_at_risk), 0))
        .join(Invoice, Flag.invoice_id == Invoice.id)
        .where(
            Flag.resolved.is_(False),
            Invoice.status.in_(_OPEN_RISK_STATUSES),
        )
    )
    total_money_at_risk = _money(open_risk_raw)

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

    supplier_rows = db.execute(
        select(
            Vendor.id,
            Vendor.name,
            func.count(func.distinct(Flag.invoice_id)),
            func.count(Flag.id),
            func.coalesce(func.sum(Flag.amount_at_risk), 0),
        )
        .select_from(Flag)
        .join(Invoice, Flag.invoice_id == Invoice.id)
        .outerjoin(Vendor, Invoice.vendor_id == Vendor.id)
        .group_by(Vendor.id, Vendor.name)
        .order_by(func.coalesce(func.sum(Flag.amount_at_risk), 0).desc(), func.count(Flag.id).desc())
        .limit(5)
    ).all()
    top_problem_suppliers = [
        ProblemSupplier(
            vendor_id=vid,
            vendor_name=vname or "Unmatched Vendor",
            flagged_invoices=inv_cnt,
            flag_count=flag_cnt,
            amount_at_risk=_money(risk),
        )
        for vid, vname, inv_cnt, flag_cnt, risk in supplier_rows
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
