"""Invoice processing worker (Phase 3 lifecycle; Phases 4-5 plug in OCR, LLM, and rules)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.core.database import SessionLocal
from app.models.audit_log import AuditLog
from app.models.enums import InvoiceStatus
from app.models.invoice import Invoice
from app.services.storage import read_invoice_file

TERMINAL_STATUSES = frozenset(
    {
        InvoiceStatus.APPROVED,
        InvoiceStatus.REJECTED,
        InvoiceStatus.ON_HOLD,
    }
)


async def process_invoice(
    invoice_id: int,
    session_factory: sessionmaker[Session] | None = None,
) -> InvoiceStatus | None:
    """Run the invoice lifecycle: uploaded -> processing -> needs_review (or failed).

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

            # Phases 4 & 5 will plug text/OCR extraction, LLM parsing, and 3-way rules here.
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
