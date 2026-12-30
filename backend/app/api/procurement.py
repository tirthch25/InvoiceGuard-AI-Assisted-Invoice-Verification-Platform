"""Purchase Order and Goods Receipt management endpoints (manager/admin)."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.core.security import require_roles
from app.models.audit_log import AuditLog
from app.models.goods_receipt import GoodsReceipt, GRNLine
from app.models.purchase_order import POLine, PurchaseOrder
from app.models.user import User
from app.models.vendor import Vendor
from app.schemas.procurement import (
    GRNCreateRequest,
    GRNResponse,
    POCreateRequest,
    PODetailResponse,
    POLineDetail,
)

router = APIRouter(
    tags=["procurement"],
    dependencies=[Depends(require_roles("manager", "admin"))],
)


def _money(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@router.get("/purchase-orders", response_model=list[PODetailResponse])
def list_purchase_orders(
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[PODetailResponse]:
    """List purchase orders including line items for GRN entry."""
    rows = db.execute(
        select(PurchaseOrder, Vendor.name)
        .join(Vendor, PurchaseOrder.vendor_id == Vendor.id)
        .options(selectinload(PurchaseOrder.lines))
        .order_by(PurchaseOrder.order_date.desc(), PurchaseOrder.id.desc())
        .limit(limit)
    ).all()
    return [
        PODetailResponse(
            id=po.id,
            po_number=po.po_number,
            vendor_id=po.vendor_id,
            vendor_name=vname,
            order_date=po.order_date,
            currency=po.currency,
            total_amount=po.total_amount,
            lines=[
                POLineDetail(
                    id=ln.id,
                    item_code=ln.item_code,
                    description=ln.description,
                    quantity=ln.quantity,
                    unit_price=ln.unit_price,
                    line_total=ln.line_total,
                )
                for ln in po.lines
            ],
        )
        for po, vname in rows
    ]


@router.post("/purchase-orders", response_model=PODetailResponse, status_code=status.HTTP_201_CREATED)
def create_purchase_order(
    payload: POCreateRequest,
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
) -> PODetailResponse:
    """Create a PO with server-calculated Decimal totals."""
    po_number = payload.po_number.strip()
    existing = db.scalar(select(PurchaseOrder).where(func.lower(PurchaseOrder.po_number) == po_number.lower()))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Purchase order '{po_number}' already exists.",
        )

    vendor = db.get(Vendor, payload.vendor_id)
    if vendor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vendor not found.")

    po = PurchaseOrder(
        po_number=po_number,
        vendor_id=vendor.id,
        order_date=payload.order_date,
        currency=payload.currency.strip().upper(),
        total_amount=Decimal("0.00"),
    )
    total = Decimal("0.00")
    for ln in payload.lines:
        lt = _money(ln.quantity * ln.unit_price)
        total += lt
        po.lines.append(
            POLine(
                item_code=(ln.item_code or "").strip() or None,
                description=ln.description.strip(),
                quantity=ln.quantity,
                unit_price=ln.unit_price,
                line_total=lt,
            )
        )
    po.total_amount = _money(total)
    db.add(po)
    db.flush()

    db.add(
        AuditLog(
            user_id=current_user.id,
            invoice_id=None,
            action="po_created",
            old_value=None,
            new_value={
                "po_id": po.id,
                "po_number": po.po_number,
                "vendor_id": vendor.id,
                "total_amount": str(po.total_amount),
                "line_count": len(po.lines),
            },
        )
    )
    db.commit()
    db.refresh(po)
    return PODetailResponse(
        id=po.id,
        po_number=po.po_number,
        vendor_id=po.vendor_id,
        vendor_name=vendor.name,
        order_date=po.order_date,
        currency=po.currency,
        total_amount=po.total_amount,
        lines=[
            POLineDetail(
                id=ln.id,
                item_code=ln.item_code,
                description=ln.description,
                quantity=ln.quantity,
                unit_price=ln.unit_price,
                line_total=ln.line_total,
            )
            for ln in po.lines
        ],
    )


@router.get("/goods-receipts", response_model=list[GRNResponse])
def list_goods_receipts(
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[GRNResponse]:
    """List recorded goods receipt notes (GRNs)."""
    line_counts = (
        select(GRNLine.grn_id, func.count(GRNLine.id).label("cnt"))
        .group_by(GRNLine.grn_id)
        .subquery()
    )
    rows = db.execute(
        select(GoodsReceipt, PurchaseOrder.po_number, func.coalesce(line_counts.c.cnt, 0))
        .join(PurchaseOrder, GoodsReceipt.po_id == PurchaseOrder.id)
        .outerjoin(line_counts, line_counts.c.grn_id == GoodsReceipt.id)
        .order_by(GoodsReceipt.received_date.desc(), GoodsReceipt.id.desc())
        .limit(limit)
    ).all()
    return [
        GRNResponse(
            id=grn.id,
            grn_number=grn.grn_number,
            po_id=grn.po_id,
            po_number=po_num,
            received_date=grn.received_date,
            line_count=lcnt,
        )
        for grn, po_num, lcnt in rows
    ]


@router.post("/goods-receipts", response_model=GRNResponse, status_code=status.HTTP_201_CREATED)
def create_goods_receipt(
    payload: GRNCreateRequest,
    current_user: User = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_db),
) -> GRNResponse:
    """Record goods received against an existing PO."""
    grn_number = payload.grn_number.strip()
    existing = db.scalar(select(GoodsReceipt).where(func.lower(GoodsReceipt.grn_number) == grn_number.lower()))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Goods receipt '{grn_number}' already exists.",
        )

    po = db.scalar(
        select(PurchaseOrder).options(selectinload(PurchaseOrder.lines)).where(PurchaseOrder.id == payload.po_id)
    )
    if po is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found.")

    valid_po_line_ids = {ln.id for ln in po.lines}
    grn = GoodsReceipt(
        grn_number=grn_number,
        po_id=po.id,
        received_date=payload.received_date,
    )
    for ln in payload.lines:
        po_line_id = ln.po_line_id if ln.po_line_id in valid_po_line_ids else None
        grn.lines.append(
            GRNLine(
                po_line_id=po_line_id,
                item_code=(ln.item_code or "").strip() or None,
                description=ln.description.strip(),
                quantity_received=ln.quantity_received,
            )
        )
    db.add(grn)
    db.flush()

    db.add(
        AuditLog(
            user_id=current_user.id,
            invoice_id=None,
            action="grn_created",
            old_value=None,
            new_value={
                "grn_id": grn.id,
                "grn_number": grn.grn_number,
                "po_id": po.id,
                "po_number": po.po_number,
                "line_count": len(grn.lines),
            },
        )
    )
    db.commit()
    db.refresh(grn)
    return GRNResponse(
        id=grn.id,
        grn_number=grn.grn_number,
        po_id=po.id,
        po_number=po.po_number,
        received_date=grn.received_date,
        line_count=len(grn.lines),
    )
