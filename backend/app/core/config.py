"""Application configuration loaded from environment variables."""

import os
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_JWT_SECRET_KEY = "dev-only-insecure-secret-change-in-env"


class Settings(BaseSettings):
    """Runtime settings for the InvoiceGuard API."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "InvoiceGuard API"
    app_env: str = ""
    database_url: str = "postgresql+psycopg://invoiceguard:change_me_local_only@localhost:5432/invoiceguard"
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret_key: str = DEFAULT_JWT_SECRET_KEY
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60

    upload_dir: str = "./uploads"
    max_upload_size_mb: int = 10
    max_files_per_upload: int = 5
    max_uploads_per_user_per_day: int = 20

    login_rate_limit_max_attempts: int = 10
    login_rate_limit_window_seconds: int = 300

    blob_store_id: str = ""
    blob_read_write_token: str = ""
    invoice_queue_topic: str = "invoice-processing"
    use_vercel_queue: bool = False

    ai_gateway_base_url: str = "https://ai-gateway.vercel.sh/v1"
    ai_gateway_api_key: str = ""
    ai_gateway_model: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    vercel_oidc_token: str = ""
    ai_request_timeout_seconds: float = 45.0
    extraction_min_text_chars: int = 30

    price_tolerance_pct: str = "0.02"
    arithmetic_tolerance: str = "0.02"
    near_duplicate_days: int = 7

    seed_clerk_email: str = ""
    seed_clerk_password: str = ""
    seed_manager_email: str = ""
    seed_manager_password: str = ""
    seed_admin_email: str = ""
    seed_admin_password: str = ""

    @property
    def is_production(self) -> bool:
        """True when running in production (APP_ENV=production, VERCEL_ENV=production, or VERCEL=1)."""
        if self.app_env.strip().lower() in {"prod", "production"}:
            return True
        if os.getenv("VERCEL_ENV", "").strip().lower() == "production":
            return True
        return os.getenv("VERCEL", "").strip().lower() in {"1", "true"}

    @property
    def use_vercel_blob(self) -> bool:
        """Use private Vercel Blob whenever store credentials are configured."""
        return bool(self.blob_read_write_token.strip() or self.blob_store_id.strip())

    @property
    def sqlalchemy_database_url(self) -> str:
        """Normalize postgres:// or postgresql:// URLs (e.g. Neon) for psycopg3."""
        url = self.database_url.strip()
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            return "postgresql+psycopg://" + url[len("postgresql://") :]
        return url


def validate_security_settings(settings: Settings) -> None:
    """Refuse to start in production when JWT_SECRET_KEY is blank or still the default dev value."""
    if not settings.is_production:
        return
    secret = settings.jwt_secret_key.strip()
    if not secret or secret == DEFAULT_JWT_SECRET_KEY:
        raise RuntimeError("JWT_SECRET_KEY must be set to a strong non-default secret in production.")


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
