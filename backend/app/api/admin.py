"""Admin-only endpoints for user management, vendors, POs, and global audit log."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import hash_password, require_roles
from app.models.audit_log import AuditLog
from app.models.invoice import Invoice
from app.models.purchase_order import POLine, PurchaseOrder
from app.models.user import User
from app.models.vendor import Vendor
from app.schemas.admin import (
    AdminAuditEntryResponse,
    AdminPOResponse,
    AdminUserCreateRequest,
    AdminUserResponse,
    AdminUserRoleUpdateRequest,
    AdminVendorCreateRequest,
    AdminVendorResponse,
)

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_roles("admin"))],
)


@router.get("/users", response_model=list[AdminUserResponse])
def list_users(db: Session = Depends(get_db)) -> list[AdminUserResponse]:
    """List all user accounts (never returns password hashes)."""
    users = db.scalars(select(User).order_by(User.id.asc())).all()
    return [AdminUserResponse.model_validate(u) for u in users]


@router.post("/users", response_model=AdminUserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: AdminUserCreateRequest,
    current_admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> AdminUserResponse:
    """Create a new user account with bcrypt-hashed password."""
    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"User with email '{payload.email}' already exists.",
        )

    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        role=payload.role,
    )
    db.add(user)
    db.flush()

    db.add(
        AuditLog(
            user_id=current_admin.id,
            invoice_id=None,
            action="admin_user_created",
            old_value=None,
            new_value={"created_user_id": user.id, "email": user.email, "role": user.role.value},
        )
    )
    db.commit()
    db.refresh(user)
    return AdminUserResponse.model_validate(user)


@router.patch("/users/{user_id}/role", response_model=AdminUserResponse)
def update_user_role(
    user_id: int,
    payload: AdminUserRoleUpdateRequest,
    current_admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> AdminUserResponse:
    """Change a user's role; prevents an admin from demoting themselves."""
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if target.id == current_admin.id and payload.role.value != "admin":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot remove your own admin role.",
        )

    old_role = target.role.value
    target.role = payload.role
    db.add(
        AuditLog(
            user_id=current_admin.id,
            invoice_id=None,
            action="admin_role_updated",
            old_value={"target_user_id": target.id, "email": target.email, "role": old_role},
            new_value={"target_user_id": target.id, "email": target.email, "role": payload.role.value},
        )
    )
    db.commit()
    db.refresh(target)
    return AdminUserResponse.model_validate(target)


@router.get("/vendors", response_model=list[AdminVendorResponse])
def list_vendors(db: Session = Depends(get_db)) -> list[AdminVendorResponse]:
    """List vendors with PO and invoice counts."""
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


@router.post("/vendors", response_model=AdminVendorResponse, status_code=status.HTTP_201_CREATED)
def create_vendor(
    payload: AdminVendorCreateRequest,
    current_admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> AdminVendorResponse:
    """Create a new master vendor record."""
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
            user_id=current_admin.id,
            invoice_id=None,
            action="admin_vendor_created",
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


@router.get("/purchase-orders", response_model=list[AdminPOResponse])
def list_purchase_orders(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[AdminPOResponse]:
    """List purchase orders with vendor name and line counts."""
    line_counts = (
        select(POLine.po_id, func.count(POLine.id).label("cnt"))
        .group_by(POLine.po_id)
        .subquery()
    )
    rows = db.execute(
        select(PurchaseOrder, Vendor.name, func.coalesce(line_counts.c.cnt, 0))
        .join(Vendor, PurchaseOrder.vendor_id == Vendor.id)
        .outerjoin(line_counts, line_counts.c.po_id == PurchaseOrder.id)
        .order_by(PurchaseOrder.order_date.desc(), PurchaseOrder.id.desc())
        .limit(limit)
    ).all()
    return [
        AdminPOResponse(
            id=po.id,
            po_number=po.po_number,
            vendor_id=po.vendor_id,
            vendor_name=vname,
            order_date=po.order_date,
            currency=po.currency,
            total_amount=po.total_amount,
            line_count=lcnt,
        )
        for po, vname, lcnt in rows
    ]


@router.get("/audit-log", response_model=list[AdminAuditEntryResponse])
def list_audit_log(
    action: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=300),
    db: Session = Depends(get_db),
) -> list[AdminAuditEntryResponse]:
    """Return global platform audit history, newest first."""
    stmt = (
        select(AuditLog, User.email)
        .outerjoin(User, AuditLog.user_id == User.id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit)
    )
    if action:
        stmt = stmt.where(AuditLog.action == action.strip())

    rows = db.execute(stmt).all()
    return [
        AdminAuditEntryResponse(
            id=entry.id,
            user_id=entry.user_id,
            user_email=email,
            invoice_id=entry.invoice_id,
            action=entry.action,
            old_value=entry.old_value,
            new_value=entry.new_value,
            created_at=entry.created_at,
        )
        for entry, email in rows
    ]
