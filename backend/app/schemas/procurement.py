"""Pydantic schemas for Purchase Order (PO) and Goods Receipt Note (GRN) creation."""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field


class POLineCreate(BaseModel):
    item_code: str | None = Field(default=None, max_length=64)
    description: str = Field(min_length=1, max_length=500)
    quantity: Decimal = Field(gt=0)
    unit_price: Decimal = Field(ge=0)


class POCreateRequest(BaseModel):
    po_number: str = Field(min_length=1, max_length=64)
    vendor_id: int
    order_date: date
    currency: str = Field(default="USD", min_length=3, max_length=3)
    lines: list[POLineCreate] = Field(min_length=1)


class POLineDetail(BaseModel):
    id: int
    item_code: str | None
    description: str
    quantity: Decimal
    unit_price: Decimal
    line_total: Decimal


class PODetailResponse(BaseModel):
    id: int
    po_number: str
    vendor_id: int
    vendor_name: str
    order_date: date
    currency: str
    total_amount: Decimal
    lines: list[POLineDetail]


class GRNLineCreate(BaseModel):
    po_line_id: int | None = None
    item_code: str | None = Field(default=None, max_length=64)
    description: str = Field(min_length=1, max_length=500)
    quantity_received: Decimal = Field(gt=0)


class GRNCreateRequest(BaseModel):
    grn_number: str = Field(min_length=1, max_length=64)
    po_id: int
    received_date: date
    lines: list[GRNLineCreate] = Field(min_length=1)


class GRNResponse(BaseModel):
    id: int
    grn_number: str
    po_id: int
    po_number: str
    received_date: date
    line_count: int
