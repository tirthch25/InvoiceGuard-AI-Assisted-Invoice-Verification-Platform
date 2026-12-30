"""Seed local development user accounts from environment variables.

Run inside the backend container with:
    python -m app.seed
"""

from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.enums import UserRole
from app.models.user import User


def seed_users() -> list[str]:
    """Create configured dev users if they do not already exist."""
    settings = get_settings()
    candidates = [
        (settings.seed_clerk_email, settings.seed_clerk_password, UserRole.CLERK),
        (settings.seed_manager_email, settings.seed_manager_password, UserRole.MANAGER),
        (settings.seed_admin_email, settings.seed_admin_password, UserRole.ADMIN),
    ]

    created: list[str] = []
    with SessionLocal() as db:
        for raw_email, password, role in candidates:
            email = raw_email.strip().lower()
            if not email or not password:
                continue
            existing = db.scalar(select(User).where(User.email == email))
            if existing is not None:
                continue
            db.add(
                User(
                    email=email,
                    password_hash=hash_password(password),
                    role=role,
                )
            )
            created.append(f"{email} ({role.value})")
        db.commit()
    return created


if __name__ == "__main__":
    added = seed_users()
    if added:
        print("Seeded users:", ", ".join(added))
    else:
        print("No new users seeded (either already present or env vars empty).")
