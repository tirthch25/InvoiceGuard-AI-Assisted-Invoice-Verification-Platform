"""Strict Pydantic schemas validating untrusted LLM invoice extraction output."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

_CURRENCY_CLEAN = re.compile(r"[^0-9.\-]")


def _parse_decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        raise ValueError("Boolean is not a valid numeric amount.")
    if isinstance(value, (int, float)):
        # Convert through str to avoid binary float representation artifacts
        return Decimal(str(value))
    if isinstance(value, str):
        cleaned = _CURRENCY_CLEAN.sub("", value.strip().replace(",", ""))
        if not cleaned or cleaned in {"-", ".", "-."}:
            raise ValueError(f"Cannot parse decimal from '{value}'.")
        try:
            return Decimal(cleaned)
        except InvalidOperation as exc:
            raise ValueError(f"Invalid decimal value '{value}'.") from exc
    raise ValueError(f"Unsupported numeric type: {type(value).__name__}")


class ExtractedLineItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    item_code: str | None = Field(default=None, max_length=64)
    description: str = Field(min_length=1, max_length=500)
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    line_total: Decimal | None = None

    @field_validator("quantity", "unit_price", "line_total", mode="before")
    @classmethod
    def coerce_decimal(cls, value: Any) -> Decimal | None:
        return _parse_decimal(value)

    @field_validator("item_code", "description", mode="before")
    @classmethod
    def strip_strings(cls, value: Any) -> Any:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value


class ExtractedInvoice(BaseModel):
    model_config = ConfigDict(extra="ignore")

    vendor_name: str | None = Field(default=None, max_length=255)
    vendor_tax_id: str | None = Field(default=None, max_length=64)
    po_number: str | None = Field(default=None, max_length=64)
    invoice_number: str | None = Field(default=None, max_length=128)
    invoice_date: date | None = None
    currency: str = Field(default="USD", min_length=3, max_length=3)
    subtotal: Decimal | None = None
    tax_amount: Decimal | None = None
    total_amount: Decimal | None = None
    lines: list[ExtractedLineItem] = Field(default_factory=list)

    @field_validator("subtotal", "tax_amount", "total_amount", mode="before")
    @classmethod
    def coerce_money(cls, value: Any) -> Decimal | None:
        return _parse_decimal(value)

    @field_validator("currency", mode="before")
    @classmethod
    def normalize_currency(cls, value: Any) -> str:
        if not value or not isinstance(value, str):
            return "USD"
        cleaned = value.strip().upper()
        return cleaned if len(cleaned) == 3 else "USD"

    @field_validator("invoice_date", mode="before")
    @classmethod
    def parse_iso_date(cls, value: Any) -> date | None:
        if value is None or value == "":
            return None
        if isinstance(value, date):
            return value
        if isinstance(value, str):
            return date.fromisoformat(value.strip())
        raise ValueError(f"Unsupported date value: {value!r}")

    @field_validator("vendor_name", "vendor_tax_id", "po_number", "invoice_number", mode="before")
    @classmethod
    def strip_optional_str(cls, value: Any) -> str | None:
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return str(value).strip() or None


class ExtractionResult(BaseModel):
    data: ExtractedInvoice | None = None
    method: str
    model: str | None = None
    source_text: str = ""
    missing_fields: list[str] = Field(default_factory=list)
    ungrounded_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    requires_manual_verification: bool = False
