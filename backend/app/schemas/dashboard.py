"""Pydantic schemas for dashboard summary metrics."""

from decimal import Decimal

from pydantic import BaseModel


class RuleSummary(BaseModel):
    rule: str
    flag_count: int
    invoice_count: int
    amount_at_risk: Decimal


class ProblemSupplier(BaseModel):
    vendor_id: int | None
    vendor_name: str
    flagged_invoices: int
    flag_count: int
    amount_at_risk: Decimal


class DashboardSummaryResponse(BaseModel):
    total_invoices: int
    invoices_processed: int
    total_flagged_invoices: int
    total_flags: int
    total_invoiced_amount: Decimal
    total_money_at_risk: Decimal
    by_status: dict[str, int]
    by_rule: list[RuleSummary]
    top_problem_suppliers: list[ProblemSupplier]
