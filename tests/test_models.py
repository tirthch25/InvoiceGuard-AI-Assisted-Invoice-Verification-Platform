"""Tests verifying database schema rules from Section 5."""

from decimal import Decimal

from app.core.database import Base
from app.models import (
    GoodsReceipt,
    Invoice,
    InvoiceLine,
    InvoiceStatus,
    POLine,
    PurchaseOrder,
    UserRole,
    Vendor,
)
from sqlalchemy import Float, Numeric
from sqlalchemy.orm import Session


def test_all_core_tables_are_registered() -> None:
    expected = {
        "users",
        "vendors",
        "purchase_orders",
        "po_lines",
        "goods_receipts",
        "grn_lines",
        "invoices",
        "invoice_lines",
        "flags",
        "audit_log",
    }
    assert expected.issubset(set(Base.metadata.tables.keys()))


def test_money_and_quantity_columns_use_numeric_never_float() -> None:
    money_columns = [
        ("purchase_orders", "total_amount"),
        ("po_lines", "quantity"),
        ("po_lines", "unit_price"),
        ("po_lines", "line_total"),
        ("grn_lines", "quantity_received"),
        ("invoices", "subtotal"),
        ("invoices", "tax_amount"),
        ("invoices", "total_amount"),
        ("invoice_lines", "quantity"),
        ("invoice_lines", "unit_price"),
        ("invoice_lines", "line_total"),
        ("flags", "amount_at_risk"),
    ]
    for table_name, column_name in money_columns:
        column = Base.metadata.tables[table_name].c[column_name]
        assert isinstance(column.type, Numeric), f"{table_name}.{column_name} must be Numeric"
        assert not isinstance(column.type, Float), f"{table_name}.{column_name} must never be Float"


def test_invoice_statuses_and_roles_match_report() -> None:
    assert {s.value for s in InvoiceStatus} == {
        "uploaded",
        "processing",
        "needs_review",
        "approved",
        "rejected",
        "on_hold",
        "failed",
    }
    assert {r.value for r in UserRole} == {"clerk", "manager", "admin"}


def test_database_url_normalization_for_neon() -> None:
    from app.core.config import Settings

    s1 = Settings(database_url="postgres://user:pass@ep-demo.neon.tech/neondb?sslmode=require")
    s2 = Settings(database_url="postgresql://user:pass@ep-demo.neon.tech/neondb?sslmode=require")
    s3 = Settings(database_url="postgresql+psycopg://user:pass@localhost:5432/invoiceguard")
    assert s1.sqlalchemy_database_url == "postgresql+psycopg://user:pass@ep-demo.neon.tech/neondb?sslmode=require"
    assert s2.sqlalchemy_database_url == "postgresql+psycopg://user:pass@ep-demo.neon.tech/neondb?sslmode=require"
    assert s3.sqlalchemy_database_url == "postgresql+psycopg://user:pass@localhost:5432/invoiceguard"


def test_can_persist_vendor_po_grn_invoice_chain(db_session: Session) -> None:
    from datetime import date

    vendor = Vendor(name="Acme Supplies", tax_id="TAX-001")
    db_session.add(vendor)
    db_session.flush()

    po = PurchaseOrder(
        po_number="PO-1001",
        vendor_id=vendor.id,
        order_date=date(2026, 12, 1),
        currency="USD",
        total_amount=Decimal("250.00"),
    )
    po.lines.append(
        POLine(
            item_code="BOLT-10",
            description="Steel bolts pack",
            quantity=Decimal("10.0000"),
            unit_price=Decimal("25.0000"),
            line_total=Decimal("250.00"),
        )
    )
    db_session.add(po)
    db_session.flush()

    grn = GoodsReceipt(grn_number="GRN-1001", po_id=po.id, received_date=date(2026, 12, 3))
    db_session.add(grn)

    invoice = Invoice(
        vendor_id=vendor.id,
        po_id=po.id,
        invoice_number="INV-1001",
        total_amount=Decimal("250.00"),
        status=InvoiceStatus.UPLOADED,
        original_filename="inv-1001.pdf",
        file_path="/app/uploads/inv-1001.pdf",
        file_hash="a" * 64,
    )
    invoice.lines.append(
        InvoiceLine(
            item_code="BOLT-10",
            description="Steel bolts pack",
            quantity=Decimal("10.0000"),
            unit_price=Decimal("25.0000"),
            line_total=Decimal("250.00"),
        )
    )
    db_session.add(invoice)
    db_session.commit()

    saved = db_session.get(Invoice, invoice.id)
    assert saved is not None
    assert saved.status == InvoiceStatus.UPLOADED
    assert saved.total_amount == Decimal("250.00")
    assert len(saved.lines) == 1
