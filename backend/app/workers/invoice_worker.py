"""Invoice processing worker (Phase 3 lifecycle + Phase 4 PDF/LLM extraction)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import SessionLocal
from app.models.audit_log import AuditLog
from app.models.enums import InvoiceStatus
from app.models.invoice import Invoice, InvoiceLine
from app.models.purchase_order import PurchaseOrder
from app.models.vendor import Vendor
from app.rules.engine import run_and_save_flags
from app.schemas.extraction import ExtractedInvoice
from app.services.extraction import extract_invoice_fields
from app.services.storage import read_invoice_file

TERMINAL_STATUSES = frozenset(
    {
        InvoiceStatus.APPROVED,
        InvoiceStatus.REJECTED,
        InvoiceStatus.ON_HOLD,
    }
)


def _match_vendor(db: Session, extracted: ExtractedInvoice) -> Vendor | None:
    if extracted.vendor_tax_id:
        by_tax = db.scalar(
            select(Vendor).where(func.lower(Vendor.tax_id) == extracted.vendor_tax_id.strip().lower())
        )
        if by_tax is not None:
            return by_tax
    if extracted.vendor_name:
        return db.scalar(
            select(Vendor).where(func.lower(Vendor.name) == extracted.vendor_name.strip().lower())
        )
    return None


def _match_po(
    db: Session,
    extracted: ExtractedInvoice,
    vendor: Vendor | None = None,
) -> PurchaseOrder | None:
    if extracted.po_number:
        return db.scalar(
            select(PurchaseOrder).where(func.lower(PurchaseOrder.po_number) == extracted.po_number.strip().lower())
        )
    # Fallback for supplier invoices that omit a PO number: match exact PO-{invoice_number} for the same vendor.
    if vendor is not None and extracted.invoice_number:
        ref_po = f"PO-{extracted.invoice_number.strip()}"
        return db.scalar(
            select(PurchaseOrder).where(
                PurchaseOrder.vendor_id == vendor.id,
                func.lower(PurchaseOrder.po_number) == ref_po.lower(),
            )
        )
    return None


def _apply_extraction(db: Session, invoice: Invoice, extracted: ExtractedInvoice) -> None:
    vendor = _match_vendor(db, extracted)
    po = _match_po(db, extracted, vendor=vendor)

    invoice.vendor_id = vendor.id if vendor is not None else None
    invoice.po_id = po.id if po is not None else None
    invoice.invoice_number = extracted.invoice_number
    invoice.invoice_date = extracted.invoice_date
    invoice.currency = extracted.currency
    invoice.subtotal = extracted.subtotal
    invoice.tax_amount = extracted.tax_amount
    invoice.total_amount = extracted.total_amount

    # Replace existing lines idempotently on retry
    invoice.lines.clear()
    for ln in extracted.lines:
        invoice.lines.append(
            InvoiceLine(
                item_code=ln.item_code,
                description=ln.description,
                quantity=ln.quantity,
                unit_price=ln.unit_price,
                line_total=ln.line_total,
            )
        )


async def process_invoice(
    invoice_id: int,
    session_factory: sessionmaker[Session] | None = None,
) -> InvoiceStatus | None:
    """Run the invoice lifecycle: uploaded -> processing -> extract -> needs_review (or failed).

    Idempotent: ignores missing invoices and invoices already in a human decision state.
    """
    maker = session_factory or SessionLocal

    with maker() as db:
        invoice = db.get(Invoice, invoice_id)
        if invoice is None:
            return None
        if invoice.status in TERMINAL_STATUSES:
            return invoice.status

        previous_status = invoice.status.value
        invoice.status = InvoiceStatus.PROCESSING
        invoice.error_message = None
        invoice.updated_at = datetime.now(timezone.utc)
        db.commit()

        try:
            file_bytes, content_type = await read_invoice_file(invoice.file_path)
            if not file_bytes:
                raise ValueError("Stored invoice file is empty.")

            extraction = await extract_invoice_fields(file_bytes, content_type)
            if extraction.data is not None:
                _apply_extraction(db, invoice, extraction.data)

            db.add(
                AuditLog(
                    user_id=None,
                    invoice_id=invoice.id,
                    action="invoice_extracted",
                    old_value=None,
                    new_value={
                        "method": extraction.method,
                        "model": extraction.model,
                        "source_text_chars": len(extraction.source_text),
                        "line_count": len(extraction.data.lines) if extraction.data else 0,
                        "missing_fields": extraction.missing_fields,
                        "ungrounded_fields": extraction.ungrounded_fields,
                        "requires_manual_verification": extraction.requires_manual_verification,
                        "warnings": extraction.warnings,
                    },
                )
            )

            # Phase 5: run all 8 deterministic 3-way matching rules and save flags.
            manual_reasons = (
                ["scanned document requires manual verification"]
                if extraction.requires_manual_verification
                else None
            )
            saved_flags = run_and_save_flags(
                db,
                invoice,
                extraction_missing=extraction.missing_fields,
                extraction_ungrounded=extraction.ungrounded_fields,
                manual_verification_reasons=manual_reasons,
            )

            invoice.status = InvoiceStatus.NEEDS_REVIEW
            invoice.updated_at = datetime.now(timezone.utc)
            db.add(
                AuditLog(
                    user_id=None,
                    invoice_id=invoice.id,
                    action="invoice_processed",
                    old_value={"status": previous_status},
                    new_value={
                        "status": InvoiceStatus.NEEDS_REVIEW.value,
                        "bytes_verified": len(file_bytes),
                        "content_type": content_type,
                        "flag_count": len(saved_flags),
                        "flag_rules": sorted({f.rule for f in saved_flags}),
                    },
                )
            )
            db.commit()
            return invoice.status
        except Exception as exc:
            db.rollback()
            failed = db.get(Invoice, invoice_id)
            if failed is not None:
                failed.status = InvoiceStatus.FAILED
                failed.error_message = str(exc)[:500]
                failed.updated_at = datetime.now(timezone.utc)
                db.add(
                    AuditLog(
                        user_id=None,
                        invoice_id=failed.id,
                        action="invoice_processing_failed",
                        old_value={"status": InvoiceStatus.PROCESSING.value},
                        new_value={"status": InvoiceStatus.FAILED.value, "error": str(exc)[:500]},
                    )
                )
                db.commit()
            return InvoiceStatus.FAILED


def process_invoice_sync(
    invoice_id: int,
    session_factory: sessionmaker[Session] | None = None,
) -> InvoiceStatus | None:
    """Synchronous wrapper used by FastAPI BackgroundTasks."""
    return asyncio.run(process_invoice(invoice_id, session_factory=session_factory))


def register_queue_subscriber() -> None:
    """Register the Vercel Queues subscriber only when queue push mode is active."""
    from vercel.queue import subscribe

    @subscribe(topic="invoice-processing", max_attempts=3)
    async def handle_invoice_processing(payload: dict[str, Any]) -> None:
        invoice_id = int(payload["invoice_id"])
        await process_invoice(invoice_id)
