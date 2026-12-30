"""Tests for admin-only RBAC, user management, vendor/PO listing, and global audit log."""

from datetime import date
from decimal import Decimal

from app.core.security import create_access_token, hash_password
from app.models.enums import UserRole
from app.models.purchase_order import POLine, PurchaseOrder
from app.models.user import User
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


def _make_auth(db: Session, email: str, role: UserRole) -> tuple[User, dict[str, str]]:
    user = User(email=email, password_hash=hash_password("strong-pass"), role=role)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user, {"Authorization": f"Bearer {create_access_token(str(user.id), user.role.value)}"}


def test_admin_endpoints_enforce_admin_role(client: TestClient, db_session: Session) -> None:
    _, clerk_h = _make_auth(db_session, "clerk@invoiceguard.local", UserRole.CLERK)
    _, mgr_h = _make_auth(db_session, "mgr@invoiceguard.local", UserRole.MANAGER)

    for path in ("/admin/users", "/admin/vendors", "/admin/purchase-orders", "/admin/audit-log"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers=clerk_h).status_code == 403
        assert client.get(path, headers=mgr_h).status_code == 403


def test_admin_can_manage_users_vendors_pos_and_audit_log(client: TestClient, db_session: Session) -> None:
    admin, admin_h = _make_auth(db_session, "admin@invoiceguard.local", UserRole.ADMIN)

    # Create user (no password_hash leaked!)
    created = client.post(
        "/admin/users",
        headers=admin_h,
        json={"email": "NewClerk@InvoiceGuard.Local", "password": "new-password-1", "role": "clerk"},
    )
    assert created.status_code == 201
    new_user = created.json()
    assert new_user["email"] == "newclerk@invoiceguard.local"
    assert new_user["role"] == "clerk"
    assert "password_hash" not in new_user

    # Duplicate email rejected
    dup = client.post(
        "/admin/users",
        headers=admin_h,
        json={"email": "newclerk@invoiceguard.local", "password": "another-password", "role": "clerk"},
    )
    assert dup.status_code == 409

    # Update role allowed for another user, blocked for self-demotion
    promoted = client.patch(f"/admin/users/{new_user['id']}/role", headers=admin_h, json={"role": "manager"})
    assert promoted.status_code == 200
    assert promoted.json()["role"] == "manager"
    assert client.patch(f"/admin/users/{admin.id}/role", headers=admin_h, json={"role": "clerk"}).status_code == 400

    # Create vendor + PO listing
    v_resp = client.post("/admin/vendors", headers=admin_h, json={"name": "Summit Supply Co", "tax_id": "TX-SUM-1"})
    assert v_resp.status_code == 201
    vendor_id = v_resp.json()["id"]
    assert (
        client.post("/admin/vendors", headers=admin_h, json={"name": "Dup", "tax_id": "TX-SUM-1"}).status_code == 409
    )

    po = PurchaseOrder(
        po_number="PO-ADM-1",
        vendor_id=vendor_id,
        order_date=date(2026, 12, 10),
        currency="USD",
        total_amount=Decimal("100.00"),
    )
    po.lines.append(
        POLine(
            item_code="X-1",
            description="Sample Item",
            quantity=Decimal("2"),
            unit_price=Decimal("50.00"),
            line_total=Decimal("100.00"),
        )
    )
    db_session.add(po)
    db_session.commit()

    pos = client.get("/admin/purchase-orders", headers=admin_h).json()
    assert len(pos) == 1
    assert pos[0]["po_number"] == "PO-ADM-1"
    assert pos[0]["line_count"] == 1

    # Global audit log captures admin actions
    logs = client.get("/admin/audit-log", headers=admin_h).json()
    actions = {entry["action"] for entry in logs}
    assert {"admin_user_created", "admin_role_updated", "admin_vendor_created"}.issubset(actions)


def test_manager_can_add_vendors_but_clerk_cannot(client: TestClient, db_session: Session) -> None:
    _, clerk_h = _make_auth(db_session, "vclerk@invoiceguard.local", UserRole.CLERK)
    _, mgr_h = _make_auth(db_session, "vmgr@invoiceguard.local", UserRole.MANAGER)

    assert client.get("/vendors").status_code == 401
    assert client.get("/vendors", headers=clerk_h).status_code == 403
    assert (
        client.post("/vendors", headers=clerk_h, json={"name": "Nope", "tax_id": "TX-NOPE"}).status_code == 403
    )

    created = client.post(
        "/vendors",
        headers=mgr_h,
        json={"name": "TechVision Distributors Pvt Ltd", "tax_id": "27AABCT1234F1Z5"},
    )
    assert created.status_code == 201
    assert created.json()["tax_id"] == "27AABCT1234F1Z5"
    assert len(client.get("/vendors", headers=mgr_h).json()) == 1
