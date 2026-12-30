"""Pydantic schemas for admin-only user, vendor, PO, and audit management."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import UserRole


class AdminUserCreateRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=6, max_length=72)
    role: UserRole

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        local, sep, domain = cleaned.partition("@")
        if not sep or not local or "." not in domain or " " in cleaned:
            raise ValueError("Invalid email address.")
        return cleaned


class AdminUserRoleUpdateRequest(BaseModel):
    role: UserRole


class AdminUserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    role: UserRole
    created_at: datetime


class AdminVendorCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    tax_id: str | None = Field(default=None, max_length=64)


class AdminVendorResponse(BaseModel):
    id: int
    name: str
    tax_id: str | None
    po_count: int
    invoice_count: int
    created_at: datetime


class AdminPOResponse(BaseModel):
    id: int
    po_number: str
    vendor_id: int
    vendor_name: str
    order_date: date
    currency: str
    total_amount: Decimal
    line_count: int


class AdminAuditEntryResponse(BaseModel):
    id: int
    user_id: int | None
    user_email: str | None
    invoice_id: int | None
    action: str
    old_value: dict[str, Any] | None
    new_value: dict[str, Any] | None
    created_at: datetime
