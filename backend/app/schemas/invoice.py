"""Pydantic schemas for invoice upload, listing, detail, and retry endpoints."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import InvoiceStatus


class DecisionRequest(BaseModel):
    decision: Literal["approved", "rejected", "on_hold"]
    note: str | None = Field(default=None, max_length=500)


class InvoiceLineCorrection(BaseModel):
    item_code: str | None = Field(default=None, max_length=64)
    description: str = Field(min_length=1, max_length=500)
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    line_total: Decimal | None = None


class InvoiceCorrectionRequest(BaseModel):
    vendor_id: int | None = None
    po_id: int | None = None
    po_number: str | None = Field(default=None, max_length=64)
    invoice_number: str | None = Field(default=None, max_length=128)
    invoice_date: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    subtotal: Decimal | None = None
    tax_amount: Decimal | None = None
    total_amount: Decimal | None = None
    lines: list[InvoiceLineCorrection] | None = None


class InvoiceLineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    item_code: str | None
    description: str
    quantity: Decimal | None
    unit_price: Decimal | None
    line_total: Decimal | None
    matched_po_line_id: int | None
    match_method: str | None
    confidence: Decimal | None


class FlagResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rule: str
    expected: str | None
    actual: str | None
    amount_at_risk: Decimal
    resolved: bool
    created_at: datetime


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int | None
    action: str
    old_value: dict[str, Any] | None
    new_value: dict[str, Any] | None
    created_at: datetime


class InvoiceSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    original_filename: str
    status: InvoiceStatus
    file_hash: str
    vendor_id: int | None
    po_id: int | None
    invoice_number: str | None
    invoice_date: date | None
    currency: str
    total_amount: Decimal | None
    flag_count: int = 0
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class InvoiceListResponse(BaseModel):
    total: int
    items: list[InvoiceSummaryResponse]


class InvoiceUploadResponse(BaseModel):
    invoice: InvoiceSummaryResponse
    dispatch_mode: str


class InvoiceDetailResponse(InvoiceSummaryResponse):
    subtotal: Decimal | None
    tax_amount: Decimal | None
    lines: list[InvoiceLineResponse]
    flags: list[FlagResponse]
    audit_entries: list[AuditLogResponse]
