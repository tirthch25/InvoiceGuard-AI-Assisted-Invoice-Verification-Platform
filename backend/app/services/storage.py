"""File validation, SHA-256 hashing, and dual local / private Vercel Blob storage."""

from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path

from fastapi import HTTPException, status

from app.core.config import get_settings

ALLOWED_EXTENSIONS: dict[str, str] = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}

BLOB_PREFIX = "blob://"


def compute_sha256(content: bytes) -> str:
    """Return hex-encoded SHA-256 hash of raw file bytes."""
    return hashlib.sha256(content).hexdigest()


def sanitize_filename(filename: str) -> str:
    """Strip directory parts and unsafe characters from an uploaded filename."""
    base = Path(filename or "invoice").name
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return (cleaned or "invoice")[:120]


def _matches_magic_bytes(content: bytes, ext: str) -> bool:
    if ext == ".pdf":
        return content.startswith(b"%PDF-")
    if ext == ".png":
        return content.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in (".jpg", ".jpeg"):
        return content.startswith(b"\xff\xd8\xff")
    return False


def validate_upload(filename: str, content: bytes) -> tuple[str, str]:
    """Validate uploaded file extension, size, and magic bytes.

    Returns (safe_filename, canonical_content_type).
    """
    settings = get_settings()
    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()

    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{ext or 'none'}'. Allowed: PDF, PNG, JPG, JPEG.",
        )

    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds maximum size of {settings.max_upload_size_mb} MB.",
        )

    if not _matches_magic_bytes(content, ext):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File contents do not match its declared PDF/image format.",
        )

    return safe_name, ALLOWED_EXTENSIONS[ext]


def _resolve_local_path(stored_path: str) -> Path:
    settings = get_settings()
    base_dir = Path(settings.upload_dir).resolve()
    base_dir.mkdir(parents=True, exist_ok=True)
    target = (base_dir / stored_path).resolve()
    if not target.is_relative_to(base_dir):
        raise ValueError("Invalid storage path outside upload directory.")
    return target


async def save_invoice_file(content: bytes, safe_filename: str, content_type: str) -> str:
    """Persist an invoice file to private Vercel Blob (when configured) or local disk."""
    settings = get_settings()
    unique_name = f"{uuid.uuid4().hex}_{safe_filename}"

    if settings.use_vercel_blob:
        from vercel import blob

        pathname = f"invoices/{unique_name}"
        result = await blob.put_blob(
            pathname,
            content,
            access="private",
            content_type=content_type,
        )
        return f"{BLOB_PREFIX}{result.pathname}"

    target = _resolve_local_path(unique_name)
    target.write_bytes(content)
    return unique_name


async def read_invoice_file(stored_path: str) -> tuple[bytes, str]:
    """Read stored invoice bytes and content type from private Blob or local disk."""
    if stored_path.startswith(BLOB_PREFIX):
        from vercel import blob

        pathname = stored_path[len(BLOB_PREFIX) :]
        result = await blob.get_blob(pathname, access="private")
        ext = Path(pathname).suffix.lower()
        content_type = result.metadata.content_type or ALLOWED_EXTENSIONS.get(ext, "application/octet-stream")
        return result.body, content_type

    target = _resolve_local_path(stored_path)
    if not target.is_file():
        raise FileNotFoundError(f"Stored invoice file not found: {stored_path}")
    ext = target.suffix.lower()
    return target.read_bytes(), ALLOWED_EXTENSIONS.get(ext, "application/octet-stream")
