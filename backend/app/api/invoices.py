"""Invoice upload, listing, detail, file download, and retry endpoints."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.audit_log import AuditLog
from app.models.enums import InvoiceStatus
from app.models.flag import Flag
from app.models.invoice import Invoice, InvoiceLine
from app.models.purchase_order import PurchaseOrder
from app.models.user import User
from app.rules.engine import run_and_save_flags
from app.schemas.invoice import (
    DecisionRequest,
    InvoiceCorrectionRequest,
    InvoiceDetailResponse,
    InvoiceListResponse,
    InvoiceSummaryResponse,
    InvoiceUploadResponse,
)
from app.services.queue import enqueue_invoice_processing
from app.services.storage import (
    compute_sha256,
    read_invoice_file,
    sanitize_filename,
    save_invoice_file,
    validate_upload,
)

router = APIRouter(prefix="/invoices", tags=["invoices"])


def _to_summary(invoice: Invoice, flag_count: int) -> InvoiceSummaryResponse:
    return InvoiceSummaryResponse(
        id=invoice.id,
        original_filename=invoice.original_filename,
        status=invoice.status,
        file_hash=invoice.file_hash,
        vendor_id=invoice.vendor_id,
        po_id=invoice.po_id,
        invoice_number=invoice.invoice_number,
        invoice_date=invoice.invoice_date,
        currency=invoice.currency,
        total_amount=invoice.total_amount,
        flag_count=flag_count,
        error_message=invoice.error_message,
        created_at=invoice.created_at,
        updated_at=invoice.updated_at,
    )


@router.post("", response_model=list[InvoiceUploadResponse], status_code=status.HTTP_202_ACCEPTED)
async def upload_invoices(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[InvoiceUploadResponse]:
    """Upload one or more PDF/image invoices and queue background processing."""
    if not files:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No files provided.")

    settings = get_settings()
    if len(files) > settings.max_files_per_upload:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Too many files in one request (max {settings.max_files_per_upload}).",
        )

    start_of_day = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    used_today = (
        db.scalar(
            select(func.count(AuditLog.id)).where(
                AuditLog.user_id == current_user.id,
                AuditLog.action == "invoice_uploaded",
                AuditLog.created_at >= start_of_day,
            )
        )
        or 0
    )
    if used_today + len(files) > settings.max_uploads_per_user_per_day:
        remaining = max(0, settings.max_uploads_per_user_per_day - used_today)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"Daily upload limit reached ({settings.max_uploads_per_user_per_day} files/user/day). "
                f"Remaining today: {remaining}."
            ),
        )

    results: list[InvoiceUploadResponse] = []
    for upload in files:
        content = await upload.read()
        safe_name, content_type = validate_upload(upload.filename or "invoice", content)
        file_hash = compute_sha256(content)
        stored_path = await save_invoice_file(content, safe_name, content_type)

        invoice = Invoice(
            original_filename=safe_name,
            file_path=stored_path,
            file_hash=file_hash,
            status=InvoiceStatus.UPLOADED,
        )
        db.add(invoice)
        db.flush()

        db.add(
            AuditLog(
                user_id=current_user.id,
                invoice_id=invoice.id,
                action="invoice_uploaded",
                old_value=None,
                new_value={
                    "filename": safe_name,
                    "file_hash": file_hash,
                    "size_bytes": len(content),
                    "status": InvoiceStatus.UPLOADED.value,
                },
            )
        )
        db.commit()
        db.refresh(invoice)

        dispatch_mode = await enqueue_invoice_processing(invoice.id, background_tasks, attempt=1)
        results.append(
            InvoiceUploadResponse(
                invoice=_to_summary(invoice, flag_count=0),
                dispatch_mode=dispatch_mode,
            )
        )

    return results


@router.get("", response_model=InvoiceListResponse)
def list_invoices(
    status_filter: InvoiceStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InvoiceListResponse:
    """List invoices ordered newest first, with optional status filtering."""
    base_stmt = select(Invoice)
    count_stmt = select(func.count(Invoice.id))
    if status_filter is not None:
        base_stmt = base_stmt.where(Invoice.status == status_filter)
        count_stmt = count_stmt.where(Invoice.status == status_filter)

    total = db.scalar(count_stmt) or 0
    invoices = db.scalars(
        base_stmt.order_by(Invoice.created_at.desc(), Invoice.id.desc()).limit(limit).offset(offset)
    ).all()

    flag_counts: dict[int, int] = {}
    if invoices:
        inv_ids = [inv.id for inv in invoices]
        rows = db.execute(
            select(Flag.invoice_id, func.count(Flag.id))
            .where(Flag.invoice_id.in_(inv_ids))
            .group_by(Flag.invoice_id)
        ).all()
        flag_counts = {inv_id: cnt for inv_id, cnt in rows}

    return InvoiceListResponse(
        total=total,
        items=[_to_summary(inv, flag_count=flag_counts.get(inv.id, 0)) for inv in invoices],
    )


def _to_detail(invoice: Invoice) -> InvoiceDetailResponse:
    return InvoiceDetailResponse(
        id=invoice.id,
        original_filename=invoice.original_filename,
        status=invoice.status,
        file_hash=invoice.file_hash,
        vendor_id=invoice.vendor_id,
        po_id=invoice.po_id,
        invoice_number=invoice.invoice_number,
        invoice_date=invoice.invoice_date,
        currency=invoice.currency,
        subtotal=invoice.subtotal,
        tax_amount=invoice.tax_amount,
        total_amount=invoice.total_amount,
        flag_count=len(invoice.flags),
        error_message=invoice.error_message,
        created_at=invoice.created_at,
        updated_at=invoice.updated_at,
        lines=invoice.lines,
        flags=invoice.flags,
        audit_entries=sorted(invoice.audit_entries, key=lambda e: e.created_at),
    )


@router.get("/{invoice_id}", response_model=InvoiceDetailResponse)
def get_invoice(
    invoice_id: int,
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InvoiceDetailResponse:
    """Return full details for a single invoice including lines, flags, and audit log."""
    invoice = db.scalar(
        select(Invoice)
        .options(
            selectinload(Invoice.lines),
            selectinload(Invoice.flags),
            selectinload(Invoice.audit_entries),
        )
        .where(Invoice.id == invoice_id)
    )
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found.")

    return _to_detail(invoice)


@router.patch("/{invoice_id}", response_model=InvoiceDetailResponse)
def correct_invoice(
    invoice_id: int,
    payload: InvoiceCorrectionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InvoiceDetailResponse:
    """Apply human corrections to extracted fields, audit old/new values, and re-run rules."""
    invoice = db.scalar(
        select(Invoice)
        .options(
            selectinload(Invoice.lines),
            selectinload(Invoice.flags),
            selectinload(Invoice.audit_entries),
        )
        .where(Invoice.id == invoice_id)
    )
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found.")
    if invoice.status in {InvoiceStatus.APPROVED, InvoiceStatus.REJECTED}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot edit an invoice that is already {invoice.status.value}.",
        )

    updates = payload.model_dump(exclude_unset=True)
    old_values: dict[str, str | int | None] = {}
    new_values: dict[str, str | int | None] = {}

    if "po_number" in updates:
        raw_po = updates.pop("po_number")
        old_values["po_id"] = invoice.po_id
        if raw_po:
            po = db.scalar(
                select(PurchaseOrder).where(func.lower(PurchaseOrder.po_number) == raw_po.strip().lower())
            )
            if po is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Purchase order '{raw_po}' not found.",
                )
            invoice.po_id = po.id
        else:
            invoice.po_id = None
        new_values["po_id"] = invoice.po_id

    for field in (
        "vendor_id",
        "po_id",
        "invoice_number",
        "invoice_date",
        "currency",
        "subtotal",
        "tax_amount",
        "total_amount",
    ):
        if field in updates:
            prev = getattr(invoice, field)
            val = updates[field]
            if field == "currency" and isinstance(val, str):
                val = val.strip().upper()
            old_values[field] = str(prev) if prev is not None else None
            new_values[field] = str(val) if val is not None else None
            setattr(invoice, field, val)

    if "lines" in updates and payload.lines is not None:
        old_values["line_count"] = len(invoice.lines)
        invoice.lines.clear()
        for ln in payload.lines:
            invoice.lines.append(
                InvoiceLine(
                    item_code=ln.item_code,
                    description=ln.description,
                    quantity=ln.quantity,
                    unit_price=ln.unit_price,
                    line_total=ln.line_total,
                )
            )
        new_values["line_count"] = len(payload.lines)

    flags = run_and_save_flags(db, invoice)
    invoice.status = InvoiceStatus.NEEDS_REVIEW
    invoice.updated_at = datetime.now(timezone.utc)
    new_values["flag_rules"] = ",".join(sorted({f.rule for f in flags}))

    db.add(
        AuditLog(
            user_id=current_user.id,
            invoice_id=invoice.id,
            action="invoice_corrected",
            old_value=old_values,
            new_value=new_values,
        )
    )
    db.commit()

    refreshed = db.scalar(
        select(Invoice)
        .options(
            selectinload(Invoice.lines),
            selectinload(Invoice.flags),
            selectinload(Invoice.audit_entries),
        )
        .where(Invoice.id == invoice_id)
        .execution_options(populate_existing=True)
    )
    assert refreshed is not None
    return _to_detail(refreshed)


@router.post("/{invoice_id}/decision", response_model=InvoiceDetailResponse)
def decide_invoice(
    invoice_id: int,
    payload: DecisionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InvoiceDetailResponse:
    """Record a human decision (approved, rejected, or on_hold) with full audit history."""
    if payload.decision in {"approved", "rejected"} and current_user.role.value not in {"manager", "admin"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only managers or admins can approve or reject invoices.",
        )

    invoice = db.scalar(
        select(Invoice)
        .options(
            selectinload(Invoice.lines),
            selectinload(Invoice.flags),
            selectinload(Invoice.audit_entries),
        )
        .where(Invoice.id == invoice_id)
    )
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found.")

    if invoice.status not in {InvoiceStatus.NEEDS_REVIEW, InvoiceStatus.ON_HOLD}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot decide an invoice in status '{invoice.status.value}'.",
        )

    previous_status = invoice.status.value
    new_status = InvoiceStatus(payload.decision)
    invoice.status = new_status
    invoice.updated_at = datetime.now(timezone.utc)

    db.add(
        AuditLog(
            user_id=current_user.id,
            invoice_id=invoice.id,
            action=f"invoice_{payload.decision}",
            old_value={"status": previous_status},
            new_value={
                "status": new_status.value,
                "note": (payload.note or "").strip() or None,
                "actor_email": current_user.email,
            },
        )
    )
    db.commit()

    refreshed = db.scalar(
        select(Invoice)
        .options(
            selectinload(Invoice.lines),
            selectinload(Invoice.flags),
            selectinload(Invoice.audit_entries),
        )
        .where(Invoice.id == invoice_id)
        .execution_options(populate_existing=True)
    )
    assert refreshed is not None
    return _to_detail(refreshed)


@router.get("/{invoice_id}/file")
async def get_invoice_file(
    invoice_id: int,
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Stream the original invoice PDF/image securely (never exposes a public Blob URL)."""
    invoice = db.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found.")

    try:
        content, content_type = await read_invoice_file(invoice.file_path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored file not found.") from exc

    safe_name = sanitize_filename(invoice.original_filename)
    return Response(
        content=content,
        media_type=content_type,
        headers={
            "Content-Disposition": f'inline; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/{invoice_id}/retry", response_model=InvoiceUploadResponse, status_code=status.HTTP_202_ACCEPTED)
async def retry_invoice(
    invoice_id: int,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InvoiceUploadResponse:
    """Retry processing for an invoice currently in the 'failed' state."""
    invoice = db.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found.")
    if invoice.status != InvoiceStatus.FAILED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only failed invoices can be retried (current status: {invoice.status.value}).",
        )

    prior_retries = (
        db.scalar(
            select(func.count(AuditLog.id)).where(
                AuditLog.invoice_id == invoice.id,
                AuditLog.action == "invoice_retried",
            )
        )
        or 0
    )
    attempt = prior_retries + 2

    invoice.status = InvoiceStatus.UPLOADED
    invoice.error_message = None
    db.add(
        AuditLog(
            user_id=current_user.id,
            invoice_id=invoice.id,
            action="invoice_retried",
            old_value={"status": InvoiceStatus.FAILED.value},
            new_value={"status": InvoiceStatus.UPLOADED.value, "attempt": attempt},
        )
    )
    db.commit()
    db.refresh(invoice)

    dispatch_mode = await enqueue_invoice_processing(invoice.id, background_tasks, attempt=attempt)
    flag_count = db.scalar(select(func.count(Flag.id)).where(Flag.invoice_id == invoice.id)) or 0
    return InvoiceUploadResponse(
        invoice=_to_summary(invoice, flag_count=flag_count),
        dispatch_mode=dispatch_mode,
    )
