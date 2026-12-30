"""Idempotently load generated CSV catalog data (vendors, POs, GRNs) into PostgreSQL/SQLite.

Never loads answer_key data into the database.

Usage (from repo root):
    python -m data_generator.load_to_db --data-dir data_generator/output
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def load_catalog_to_db(data_dir: Path) -> dict[str, int]:
    """Insert missing vendors, purchase orders, and goods receipts from CSV files."""
    backend_path = Path(__file__).resolve().parent.parent / "backend"
    if str(backend_path) not in sys.path:
        sys.path.insert(0, str(backend_path))

    from app.core.database import SessionLocal
    from app.models.goods_receipt import GoodsReceipt, GRNLine
    from app.models.purchase_order import POLine, PurchaseOrder
    from app.models.vendor import Vendor

    catalog_dir = data_dir / "catalog"
    vendors_data = _read_csv(catalog_dir / "vendors.csv")
    pos_data = _read_csv(catalog_dir / "purchase_orders.csv")
    po_lines_data = _read_csv(catalog_dir / "po_lines.csv")
    grns_data = _read_csv(catalog_dir / "goods_receipts.csv")
    grn_lines_data = _read_csv(catalog_dir / "grn_lines.csv")

    po_lines_by_num: dict[str, list[dict[str, str]]] = defaultdict(list)
    for ln in po_lines_data:
        po_lines_by_num[ln["po_number"]].append(ln)

    grn_lines_by_num: dict[str, list[dict[str, str]]] = defaultdict(list)
    for ln in grn_lines_data:
        grn_lines_by_num[ln["grn_number"]].append(ln)

    counts = {"vendors": 0, "purchase_orders": 0, "goods_receipts": 0}

    with SessionLocal() as db:
        vendor_map: dict[str, Vendor] = {}
        for v in vendors_data:
            existing = db.scalar(select(Vendor).where(Vendor.tax_id == v["tax_id"]))
            if existing is None:
                existing = Vendor(name=v["name"], tax_id=v["tax_id"])
                db.add(existing)
                db.flush()
                counts["vendors"] += 1
            vendor_map[v["tax_id"]] = existing

        po_map: dict[str, PurchaseOrder] = {}
        po_line_map: dict[tuple[str, str], POLine] = {}
        for po in pos_data:
            po_num = po["po_number"]
            existing_po = db.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == po_num))
            if existing_po is None:
                existing_po = PurchaseOrder(
                    po_number=po_num,
                    vendor_id=vendor_map[po["vendor_tax_id"]].id,
                    order_date=date.fromisoformat(po["order_date"]),
                    currency=po["currency"],
                    total_amount=Decimal(po["total_amount"]),
                )
                for ln in po_lines_by_num[po_num]:
                    existing_po.lines.append(
                        POLine(
                            item_code=ln["item_code"],
                            description=ln["description"],
                            quantity=Decimal(ln["quantity"]),
                            unit_price=Decimal(ln["unit_price"]),
                            line_total=Decimal(ln["line_total"]),
                        )
                    )
                db.add(existing_po)
                db.flush()
                counts["purchase_orders"] += 1
            po_map[po_num] = existing_po
            for ln in existing_po.lines:
                if ln.item_code:
                    po_line_map[(po_num, ln.item_code)] = ln

        for grn in grns_data:
            grn_num = grn["grn_number"]
            existing_grn = db.scalar(select(GoodsReceipt).where(GoodsReceipt.grn_number == grn_num))
            if existing_grn is None:
                existing_grn = GoodsReceipt(
                    grn_number=grn_num,
                    po_id=po_map[grn["po_number"]].id,
                    received_date=date.fromisoformat(grn["received_date"]),
                )
                for ln in grn_lines_by_num[grn_num]:
                    matched = po_line_map.get((grn["po_number"], ln["item_code"]))
                    existing_grn.lines.append(
                        GRNLine(
                            po_line_id=matched.id if matched else None,
                            item_code=ln["item_code"],
                            description=ln["description"],
                            quantity_received=Decimal(ln["quantity_received"]),
                        )
                    )
                db.add(existing_grn)
                counts["goods_receipts"] += 1

        db.commit()
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Load synthetic CSV catalog into PostgreSQL.")
    parser.add_argument("--data-dir", type=Path, default=Path("data_generator/output"))
    args = parser.parse_args()
    added = load_catalog_to_db(args.data_dir)
    print("Loaded new records:", added)


if __name__ == "__main__":
    main()
