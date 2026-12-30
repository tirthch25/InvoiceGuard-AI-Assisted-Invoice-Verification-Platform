"""Background job dispatch using Vercel Queues (cloud) or FastAPI BackgroundTasks (local)."""

from __future__ import annotations

from fastapi import BackgroundTasks

from app.core.config import get_settings
from app.workers.invoice_worker import process_invoice_sync


async def enqueue_invoice_processing(
    invoice_id: int,
    background_tasks: BackgroundTasks,
    attempt: int = 1,
) -> str:
    """Enqueue invoice verification and return the dispatch mode used."""
    settings = get_settings()

    if settings.use_vercel_queue:
        from vercel.queue import send

        await send(
            settings.invoice_queue_topic,
            {"invoice_id": invoice_id, "attempt": attempt},
            idempotency_key=f"invoice-{invoice_id}-attempt-{attempt}",
        )
        return "vercel_queue"

    background_tasks.add_task(process_invoice_sync, invoice_id)
    return "background_task"
