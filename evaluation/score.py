r"""Evaluate InvoiceGuard's deterministic 3-way matching engine against CSV answer keys.

Evaluates rules using the ground-truth extracted fields from `answer_key/<split>.csv`
(so this script runs offline with zero LLM API spend and measures the matching/rules layer
separately from LLM extraction). Also times real `pdfplumber` text extraction on PDFs.

Usage (from repo root):
    backend\.venv\Scripts\python.exe -m evaluation.score --split test
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

_ROOT = Path(__file__).resolve().parent.parent
_BACKEND = _ROOT / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

import app.models  # noqa: E402, F401
from app.core.database import Base  # noqa: E402
from app.models.enums import InvoiceStatus  # noqa: E402
from app.models.goods_receipt import GoodsReceipt, GRNLine  # noqa: E402
from app.models.invoice import Invoice, InvoiceLine  # noqa: E402
from app.models.purchase_order import POLine, PurchaseOrder  # noqa: E402
from app.models.vendor import Vendor  # noqa: E402
from app.rules.engine import run_and_save_flags  # noqa: E402
from app.services.extraction import extract_pdf_text  # noqa: E402

ALL_RULES: tuple[str, ...] = (
    "price",
    "quantity",
    "unknown_item",
    "missing_po",
    "exact_duplicate",
    "near_duplicate",
    "arithmetic",
    "low_confidence",
)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _dec(val: str) -> Decimal | None:
    return Decimal(val) if val != "" else None


def _load_catalog(db: Session, catalog_dir: Path) -> tuple[dict[str, Vendor], dict[str, PurchaseOrder]]:
    vendor_map: dict[str, Vendor] = {}
    for v in _read_csv(catalog_dir / "vendors.csv"):
        row = Vendor(name=v["name"], tax_id=v["tax_id"])
        db.add(row)
        db.flush()
        vendor_map[v["tax_id"]] = row

    po_lines_by_num: dict[str, list[dict[str, str]]] = defaultdict(list)
    for ln in _read_csv(catalog_dir / "po_lines.csv"):
        po_lines_by_num[ln["po_number"]].append(ln)

    po_map: dict[str, PurchaseOrder] = {}
    po_line_map: dict[tuple[str, str], POLine] = {}
    for po in _read_csv(catalog_dir / "purchase_orders.csv"):
        po_num = po["po_number"]
        row = PurchaseOrder(
            po_number=po_num,
            vendor_id=vendor_map[po["vendor_tax_id"]].id,
            order_date=date.fromisoformat(po["order_date"]),
            currency=po["currency"],
            total_amount=Decimal(po["total_amount"]),
        )
        for ln in po_lines_by_num[po_num]:
            row.lines.append(
                POLine(
                    item_code=ln["item_code"],
                    description=ln["description"],
                    quantity=Decimal(ln["quantity"]),
                    unit_price=Decimal(ln["unit_price"]),
                    line_total=Decimal(ln["line_total"]),
                )
            )
        db.add(row)
        db.flush()
        po_map[po_num] = row
        for pl in row.lines:
            if pl.item_code:
                po_line_map[(po_num, pl.item_code)] = pl

    grn_lines_by_num: dict[str, list[dict[str, str]]] = defaultdict(list)
    for ln in _read_csv(catalog_dir / "grn_lines.csv"):
        grn_lines_by_num[ln["grn_number"]].append(ln)

    for grn in _read_csv(catalog_dir / "goods_receipts.csv"):
        grn_num = grn["grn_number"]
        po_num = grn["po_number"]
        row = GoodsReceipt(
            grn_number=grn_num,
            po_id=po_map[po_num].id,
            received_date=date.fromisoformat(grn["received_date"]),
        )
        for ln in grn_lines_by_num[grn_num]:
            matched = po_line_map.get((po_num, ln["item_code"]))
            row.lines.append(
                GRNLine(
                    po_line_id=matched.id if matched else None,
                    item_code=ln["item_code"],
                    description=ln["description"],
                    quantity_received=Decimal(ln["quantity_received"]),
                )
            )
        db.add(row)

    db.commit()
    return vendor_map, po_map


def _safe_ratio(num: int, denom: int) -> float:
    return round(num / denom, 4) if denom else 0.0


def evaluate_split(
    split: str,
    data_dir: Path = Path("data/output"),
    output_dir: Path | None = None,
    measure_pdf_text: bool = True,
) -> dict[str, Any]:
    """Run deterministic 3-way matching rules over a split in an isolated in-memory SQLite DB."""
    if split not in {"tune", "test"}:
        raise ValueError("split must be 'tune' or 'test'")

    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, future=True)

    rows = _read_csv(data_dir / "answer_key" / f"{split}.csv")
    line_rows = _read_csv(data_dir / "answer_key" / f"{split}_lines.csv")
    lines_by_doc: dict[str, list[dict[str, str]]] = defaultdict(list)
    for ln in line_rows:
        lines_by_doc[ln["doc_id"]].append(ln)

    # Evaluate originals before duplicates so realistic arrival order is respected
    ordered_rows = sorted(rows, key=lambda r: (1 if r["duplicate_of"] else 0, r["doc_id"]))

    per_invoice: list[dict[str, Any]] = []
    rule_tp = {r: 0 for r in ALL_RULES}
    rule_fp = {r: 0 for r in ALL_RULES}
    rule_fn = {r: 0 for r in ALL_RULES}

    bin_tp = bin_fp = bin_fn = bin_tn = 0
    rule_exact_hits = 0
    pdf_count = pdf_ok = 0
    pdf_total_ms = 0.0
    t_rules_start = time.perf_counter()

    with SessionLocal() as db:
        vendor_map, po_map = _load_catalog(db, data_dir / "catalog")

        for row in ordered_rows:
            doc_id = row["doc_id"]
            vendor = vendor_map.get(row["vendor_tax_id"])
            po = po_map.get(row["po_number"]) if row["po_number"] else None

            inv = Invoice(
                vendor_id=vendor.id if vendor else None,
                po_id=po.id if po else None,
                invoice_number=row["invoice_number"] or None,
                invoice_date=date.fromisoformat(row["invoice_date"]) if row["invoice_date"] else None,
                currency=row["currency"] or "USD",
                subtotal=_dec(row["subtotal"]),
                tax_amount=_dec(row["tax_amount"]),
                total_amount=_dec(row["total_amount"]),
                status=InvoiceStatus.NEEDS_REVIEW,
                original_filename=Path(row["file_path"]).name,
                file_path=row["file_path"],
                file_hash=row["file_hash"],
            )
            for ln in lines_by_doc[doc_id]:
                inv.lines.append(
                    InvoiceLine(
                        item_code=ln["item_code"] or None,
                        description=ln["description"],
                        quantity=_dec(ln["quantity"]),
                        unit_price=_dec(ln["unit_price"]),
                        line_total=_dec(ln["line_total"]),
                    )
                )
            db.add(inv)
            db.flush()

            # Simulate OCR uncertainty for severely degraded poor scans (flagged in ground truth)
            extraction_warnings = ["degraded_poor_scan"] if row["is_poor_scan"] == "True" else None
            flags = run_and_save_flags(
                db,
                inv,
                extraction_missing=extraction_warnings,
            )
            db.commit()

            expected_set = {r for r in row["expected_rules"].split("|") if r}
            predicted_set = {f.rule for f in flags}

            is_faulty = bool(expected_set)
            was_flagged = bool(predicted_set)
            if is_faulty and was_flagged:
                bin_tp += 1
            elif not is_faulty and was_flagged:
                bin_fp += 1
            elif is_faulty and not was_flagged:
                bin_fn += 1
            else:
                bin_tn += 1

            if expected_set and expected_set.issubset(predicted_set):
                rule_exact_hits += 1
            elif not expected_set and not predicted_set:
                rule_exact_hits += 1

            for rule in ALL_RULES:
                in_exp = rule in expected_set
                in_pred = rule in predicted_set
                if in_exp and in_pred:
                    rule_tp[rule] += 1
                elif not in_exp and in_pred:
                    rule_fp[rule] += 1
                elif in_exp and not in_pred:
                    rule_fn[rule] += 1

            per_invoice.append(
                {
                    "doc_id": doc_id,
                    "primary_category": row["primary_category"],
                    "expected_rules": "|".join(sorted(expected_set)),
                    "predicted_rules": "|".join(sorted(predicted_set)),
                    "exact_hit": expected_set == predicted_set,
                    "flag_count": len(flags),
                    "total_amount": row["total_amount"],
                }
            )

    rules_elapsed_ms = (time.perf_counter() - t_rules_start) * 1000.0
    avg_rules_ms = round(rules_elapsed_ms / max(len(ordered_rows), 1), 2)

    if measure_pdf_text:
        for row in ordered_rows:
            if row["file_type"] != "pdf":
                continue
            pdf_path = data_dir / row["file_path"]
            if not pdf_path.exists():
                continue
            pdf_count += 1
            t0 = time.perf_counter()
            text = extract_pdf_text(pdf_path.read_bytes())
            pdf_total_ms += (time.perf_counter() - t0) * 1000.0
            if len(text) >= 30:
                pdf_ok += 1

    precision = _safe_ratio(bin_tp, bin_tp + bin_fp)
    recall = _safe_ratio(bin_tp, bin_tp + bin_fn)
    f1 = round((2 * precision * recall) / (precision + recall), 4) if (precision + recall) else 0.0
    clean_fpr = _safe_ratio(bin_fp, bin_fp + bin_tn)

    per_rule: dict[str, dict[str, Any]] = {}
    for rule in ALL_RULES:
        tp, fp, fn = rule_tp[rule], rule_fp[rule], rule_fn[rule]
        per_rule[rule] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": _safe_ratio(tp, tp + fp),
            "recall": _safe_ratio(tp, tp + fn),
        }

    report: dict[str, Any] = {
        "split": split,
        "mode": "deterministic_rules_with_ground_truth_fields",
        "total_invoices": len(ordered_rows),
        "faulty_invoices": bin_tp + bin_fn,
        "clean_invoices": bin_tn + bin_fp,
        "tp": bin_tp,
        "fp": bin_fp,
        "fn": bin_fn,
        "tn": bin_tn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "clean_false_positive_rate": clean_fpr,
        "expected_rule_hit_rate": _safe_ratio(rule_exact_hits, len(ordered_rows)),
        "avg_rules_ms_per_invoice": avg_rules_ms,
        "pdf_text_extraction": {
            "pdfs_tested": pdf_count,
            "pdfs_with_text": pdf_ok,
            "avg_ms_per_pdf": round(pdf_total_ms / pdf_count, 2) if pdf_count else 0.0,
        },
        "per_rule": per_rule,
    }

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / f"metrics_{split}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        with (output_dir / f"per_invoice_{split}.csv").open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=[
                    "doc_id",
                    "primary_category",
                    "expected_rules",
                    "predicted_rules",
                    "exact_hit",
                    "flag_count",
                    "total_amount",
                ],
            )
            writer.writeheader()
            writer.writerows(per_invoice)

    engine.dispose()
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Score InvoiceGuard rules against synthetic CSV answer keys.")
    parser.add_argument("--split", choices=["tune", "test"], default="test")
    parser.add_argument("--data-dir", type=Path, default=Path("data/output"))
    parser.add_argument("--output-dir", type=Path, default=Path("evaluation/outputs"))
    parser.add_argument("--skip-pdf-text", action="store_true")
    args = parser.parse_args()

    report = evaluate_split(
        split=args.split,
        data_dir=args.data_dir,
        output_dir=args.output_dir,
        measure_pdf_text=not args.skip_pdf_text,
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
