"""Shared SQLAlchemy enums and helpers."""

import enum


class UserRole(str, enum.Enum):
    """Supported user roles."""

    CLERK = "clerk"
    MANAGER = "manager"
    ADMIN = "admin"


class InvoiceStatus(str, enum.Enum):
    """Invoice lifecycle states from Section 5 of the project report."""

    UPLOADED = "uploaded"
    PROCESSING = "processing"
    NEEDS_REVIEW = "needs_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    ON_HOLD = "on_hold"
    FAILED = "failed"
