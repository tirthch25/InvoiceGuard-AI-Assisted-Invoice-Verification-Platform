"""Pydantic schemas for dashboard summary metrics."""

from decimal import Decimal

from pydantic import BaseModel, Field


class RuleSummary(BaseModel):
    rule: str
    flag_count: int
    invoice_count: int
    amount_at_risk: Decimal = Field(
        description="Per-rule sum; may overlap with other rules when an invoice triggers multiple flags."
    )


class ProblemSupplier(BaseModel):
    vendor_id: int | None
    vendor_name: str
    flagged_invoices: int
    flag_count: int
    amount_at_risk: Decimal = Field(
        description="Deduplicated per invoice (largest flag when whole-invoice flags exist, else capped at invoice total)."
    )


class DashboardSummaryResponse(BaseModel):
    total_invoices: int
    invoices_processed: int
    total_flagged_invoices: int
    total_flags: int
    total_invoiced_amount: Decimal
    total_money_at_risk: Decimal = Field(
        description="Deduplicated per invoice across open unresolved flags."
    )
    by_status: dict[str, int]
    by_rule: list[RuleSummary] = Field(
        description="Per-rule breakdown (totals may overlap across rules)."
    )
    top_problem_suppliers: list[ProblemSupplier]
