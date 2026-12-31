"""FastAPI application entrypoint for InvoiceGuard."""

from fastapi import FastAPI, Request

from app.api.admin import router as admin_router
from app.api.auth import router as auth_router
from app.api.dashboard import router as dashboard_router
from app.api.invoices import router as invoices_router
from app.api.procurement import router as procurement_router
from app.api.vendors import router as vendors_router
from app.core.config import get_settings, validate_security_settings
from app.workers.invoice_worker import register_queue_subscriber

settings = get_settings()
validate_security_settings(settings)

app = FastAPI(
    title=settings.app_name,
    version="0.5.0",
    description="AI-Assisted 3-way invoice verification platform.",
)

app.include_router(auth_router)
app.include_router(invoices_router)
app.include_router(dashboard_router)
app.include_router(vendors_router)
app.include_router(procurement_router)
app.include_router(admin_router)

_queue_registered = False


@app.post("/internal/queues/invoice-processing", include_in_schema=False)
async def invoice_queue_callback(request: Request) -> dict[str, str]:
    """Push-mode delivery endpoint for Vercel Queues."""
    global _queue_registered
    from vercel.queue import accept_and_handle

    if not _queue_registered:
        register_queue_subscriber()
        _queue_registered = True

    body = await request.body()
    await accept_and_handle(body, headers=dict(request.headers))
    return {"status": "ok"}


@app.get("/health", tags=["system"])
def health_check() -> dict[str, str]:
    """Basic liveness check."""
    return {"status": "ok"}
