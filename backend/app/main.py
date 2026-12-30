"""FastAPI application entrypoint for InvoiceGuard."""

from fastapi import FastAPI

from app.api.auth import router as auth_router
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="AI-Assisted 3-way invoice verification platform (local).",
)

app.include_router(auth_router)


@app.get("/health", tags=["system"])
def health_check() -> dict[str, str]:
    """Basic liveness check."""
    return {"status": "ok"}
