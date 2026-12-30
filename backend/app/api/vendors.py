"""Vendor management endpoints accessible to managers and admins."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_roles
from app.models.audit_log import AuditLog
from app.models.invoice import Invoice
from app.models.purchase_order import PurchaseOrder
from app.models.user import User
from app.models.vendor import Vendor
from app.schemas.admin import AdminVendorCreateRequest, AdminVendorResponse

router = APIRouter(
    prefix="/vendors",
    tags=["vendors"],
    dependencies=[Depends(require_roles("manager", "admin"))],
)


@router.get("", response_model=list[AdminVendorResponse])
def list_vendors(db: Session = Depends(get_db)) -> list[AdminVendorResponse]:
    """List vendors with PO and invoice counts (manager/admin)."""
    vendors = db.scalars(select(Vendor).order_by(Vendor.name.asc())).all()
    po_counts = dict(
        db.execute(select(PurchaseOrder.vendor_id, func.count(PurchaseOrder.id)).group_by(PurchaseOrder.vendor_id)).all()
    )
    inv_counts = dict(
        db.execute(
            select(Invoice.vendor_id, func.count(Invoice.id))
            .where(Invoice.vendor_id.is_not(None))
            .group_by(Invoice.vendor_id)
        ).all()
    )
    return [
        AdminVendorResponse(
            id=v.id,
            name=v.name,
            tax_id=v.tax_id,
            po_count=po_counts.get(v.id, 0),
            invoice_count=inv_counts.get(v.id, 0),
            created_at=v.created_at,
        )
        for v in vendors
    ]


@router.post("", response_model=AdminVendorResponse, status_code=status.HTTP_201_CREATED)
def create_vendor(
    payload: AdminVendorCreateRequest,
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
) -> AdminVendorResponse:
    """Create a vendor record so future invoices from that supplier match automatically."""
    name = payload.name.strip()
    tax_id = payload.tax_id.strip() if payload.tax_id else None
    if tax_id:
        existing = db.scalar(select(Vendor).where(func.lower(Vendor.tax_id) == tax_id.lower()))
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Vendor with tax ID '{tax_id}' already exists.",
            )

    vendor = Vendor(name=name, tax_id=tax_id)
    db.add(vendor)
    db.flush()

    db.add(
        AuditLog(
            user_id=current_user.id,
            invoice_id=None,
            action="vendor_created",
            old_value=None,
            new_value={"vendor_id": vendor.id, "name": vendor.name, "tax_id": vendor.tax_id},
        )
    )
    db.commit()
    db.refresh(vendor)
    return AdminVendorResponse(
        id=vendor.id,
        name=vendor.name,
        tax_id=vendor.tax_id,
        po_count=0,
        invoice_count=0,
        created_at=vendor.created_at,
    )
