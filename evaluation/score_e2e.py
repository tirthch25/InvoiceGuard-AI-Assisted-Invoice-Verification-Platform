r"""End-to-end evaluation harness running real AI extraction + 3-way matching rules.

Kept strictly separate from `evaluation/score.py` (which measures the deterministic
rules engine offline with ground-truth fields). This script reads actual invoice
files (PDFs and PNG scans), runs `extract_invoice_fields`, applies vendor/PO matching,
and evaluates all 8 rules — reporting field accuracy, line-item accuracy, detection
recall/precision, latency per invoice, and failures.

Do NOT tune on the held-out `test` split. After any tuning informed by these results,
generate a fresh held-out test set.

Usage (from repo root):
    backend\.venv\Scripts\python.exe -m evaluation.score_e2e --split test --delay-seconds 2.0
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import sys
import time
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_ROOT = Path(__file__).resolve().parent.parent
_BACKEND = _ROOT / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

import app.models  # noqa: E402, F401
from app.core.database import Base  # noqa: E402
from app.models.enums import InvoiceStatus  # noqa: E402
from app.models.invoice import Invoice  # noqa: E402
from app.rules.engine import run_and_save_flags  # noqa: E402
from app.schemas.extraction import ExtractedInvoice, ExtractedLineItem  # noqa: E402
from app.services.extraction import extract_invoice_fields  # noqa: E402
from app.workers.invoice_worker import _apply_extraction  # noqa: E402

from evaluation.score import ALL_RULES, _load_catalog, _read_csv, _safe_ratio  # noqa: E402

HEADER_FIELDS: tuple[str, ...] = (
    "vendor_tax_id",
    "po_number",
    "invoice_number",
    "invoice_date",
    "currency",
    "subtotal",
    "tax_amount",
    "total_amount",
)


def _content_type(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return "application/pdf"
    if ext == ".png":
        return "image/png"
    if ext in {".jpg", ".jpeg"}:
        return "image/jpeg"
    raise ValueError(f"Unsupported file extension: {ext}")


def _norm_str(val: str | None) -> str:
    return (val or "").strip().lower()


def _parse_dec(val: str | None) -> Decimal | None:
    if val is None or val.strip() == "":
        return None
    try:
        return Decimal(val.strip())
    except InvalidOperation:
        return None


def _compare_header_fields(extracted: ExtractedInvoice, row: dict[str, str]) -> dict[str, bool]:
    results: dict[str, bool] = {}
    results["vendor_tax_id"] = _norm_str(extracted.vendor_tax_id) == _norm_str(row["vendor_tax_id"])
    results["po_number"] = _norm_str(extracted.po_number) == _norm_str(row["po_number"])
    results["invoice_number"] = _norm_str(extracted.invoice_number) == _norm_str(row["invoice_number"])
    exp_date = row["invoice_date"].strip()
    got_date = extracted.invoice_date.isoformat() if extracted.invoice_date else ""
    results["invoice_date"] = got_date == exp_date
    results["currency"] = (extracted.currency or "").strip().upper() == row["currency"].strip().upper()

    for money_field in ("subtotal", "tax_amount", "total_amount"):
        exp_dec = _parse_dec(row[money_field])
        got_dec = getattr(extracted, money_field)
        results[money_field] = got_dec == exp_dec

    return results


def _match_line_pairs(
    expected_lines: list[dict[str, str]],
    extracted_lines: list[ExtractedLineItem],
) -> list[tuple[dict[str, str], ExtractedLineItem | None]]:
    """Pair expected lines with extracted lines by item_code first, then positional fallback."""
    remaining = list(extracted_lines)
    pairs: list[tuple[dict[str, str], ExtractedLineItem | None]] = []
    unmatched_expected: list[dict[str, str]] = []

    for exp in expected_lines:
        exp_code = _norm_str(exp.get("item_code"))
        matched_idx: int | None = None
        if exp_code:
            for idx, ext in enumerate(remaining):
                if _norm_str(ext.item_code) == exp_code:
                    matched_idx = idx
                    break
        if matched_idx is not None:
            pairs.append((exp, remaining.pop(matched_idx)))
        else:
            unmatched_expected.append(exp)

    for exp in unmatched_expected:
        ext = remaining.pop(0) if remaining else None
        pairs.append((exp, ext))

    return pairs


async def evaluate_e2e_split(
    split: str,
    data_dir: Path = Path("data/output"),
    output_dir: Path | None = None,
    delay_seconds: float = 0.0,
) -> dict[str, Any]:
    """Run full AI extraction + vendor/PO matching + 8 rules on a dataset split."""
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

    # Preserve realistic arrival order (originals before duplicates)
    ordered_rows = sorted(rows, key=lambda r: (1 if r["duplicate_of"] else 0, r["doc_id"]))

    header_hits: dict[str, int] = {f: 0 for f in HEADER_FIELDS}
    extracted_count = 0
    failed_count = 0
    failures: list[dict[str, str]] = []
    method_counts: Counter[str] = Counter()
    manual_verification_count = 0
    ungrounded_invoices = 0

    exact_line_count_hits = 0
    total_expected_lines = 0
    line_item_code_hits = 0
    line_qty_hits = 0
    line_price_hits = 0
    line_total_hits = 0
    line_all_exact_hits = 0

    rule_tp = {r: 0 for r in ALL_RULES}
    rule_fp = {r: 0 for r in ALL_RULES}
    rule_fn = {r: 0 for r in ALL_RULES}
    bin_tp = bin_fp = bin_fn = bin_tn = 0
    rule_exact_hits = 0

    durations: list[float] = []
    per_invoice: list[dict[str, Any]] = []

    with SessionLocal() as db:
        _load_catalog(db, data_dir / "catalog")

        for idx, row in enumerate(ordered_rows):
            doc_id = row["doc_id"]
            file_path = data_dir / row["file_path"]
            expected_set = {r for r in row["expected_rules"].split("|") if r}

            t0 = time.perf_counter()
            error_msg = ""
            method = "failed"
            predicted_set: set[str] = set()
            header_match_str = ""
            line_count_extracted = 0
            line_count_expected = len(lines_by_doc[doc_id])
            requires_manual = False
            ungrounded_list: list[str] = []

            try:
                file_bytes = file_path.read_bytes()
                ctype = _content_type(file_path)
                file_hash = hashlib.sha256(file_bytes).hexdigest()

                extraction = await extract_invoice_fields(file_bytes, ctype)
                method = extraction.method
                requires_manual = extraction.requires_manual_verification
                ungrounded_list = list(extraction.ungrounded_fields)

                inv = Invoice(
                    status=InvoiceStatus.NEEDS_REVIEW,
                    original_filename=file_path.name,
                    file_path=row["file_path"],
                    file_hash=file_hash,
                )
                db.add(inv)
                db.flush()

                if extraction.data is not None:
                    extracted_count += 1
                    _apply_extraction(db, inv, extraction.data)
                    line_count_extracted = len(extraction.data.lines)

                    h_res = _compare_header_fields(extraction.data, row)
                    for field, ok in h_res.items():
                        if ok:
                            header_hits[field] += 1
                    header_match_str = "|".join(f for f, ok in h_res.items() if not ok)

                    exp_lines = lines_by_doc[doc_id]
                    if line_count_extracted == len(exp_lines):
                        exact_line_count_hits += 1
                    total_expected_lines += len(exp_lines)
                    for exp_ln, got_ln in _match_line_pairs(exp_lines, extraction.data.lines):
                        if got_ln is None:
                            continue
                        code_ok = _norm_str(got_ln.item_code) == _norm_str(exp_ln.get("item_code"))
                        qty_ok = got_ln.quantity == _parse_dec(exp_ln.get("quantity"))
                        price_ok = got_ln.unit_price == _parse_dec(exp_ln.get("unit_price"))
                        tot_ok = got_ln.line_total == _parse_dec(exp_ln.get("line_total"))
                        line_item_code_hits += int(code_ok)
                        line_qty_hits += int(qty_ok)
                        line_price_hits += int(price_ok)
                        line_total_hits += int(tot_ok)
                        if code_ok and qty_ok and price_ok and tot_ok:
                            line_all_exact_hits += 1
                else:
                    failed_count += 1
                    error_msg = "; ".join(extraction.warnings) or f"No structured data returned ({method})"
                    failures.append({"doc_id": doc_id, "file_path": row["file_path"], "error": error_msg[:300]})

                manual_reasons = (
                    ["scanned document requires manual verification"]
                    if extraction.requires_manual_verification
                    else None
                )
                flags = run_and_save_flags(
                    db,
                    inv,
                    extraction_missing=extraction.missing_fields,
                    extraction_ungrounded=extraction.ungrounded_fields,
                    manual_verification_reasons=manual_reasons,
                )
                db.commit()
                predicted_set = {f.rule for f in flags}

                if requires_manual:
                    manual_verification_count += 1
                if ungrounded_list:
                    ungrounded_invoices += 1
            except Exception as exc:
                db.rollback()
                failed_count += 1
                method = "failed"
                error_msg = f"{type(exc).__name__}: {exc}"
                failures.append({"doc_id": doc_id, "file_path": row["file_path"], "error": error_msg[:300]})

            elapsed = time.perf_counter() - t0
            durations.append(elapsed)
            method_counts[method] += 1

            if method != "failed":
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
                    "file_type": row["file_type"],
                    "is_scan": row.get("is_scan", ""),
                    "is_poor_scan": row.get("is_poor_scan", ""),
                    "method": method,
                    "seconds": round(elapsed, 3),
                    "primary_category": row["primary_category"],
                    "expected_rules": "|".join(sorted(expected_set)),
                    "predicted_rules": "|".join(sorted(predicted_set)),
                    "header_mismatches": header_match_str,
                    "lines_expected": line_count_expected,
                    "lines_extracted": line_count_extracted,
                    "requires_manual_verification": requires_manual,
                    "ungrounded_fields": "|".join(ungrounded_list),
                    "error": error_msg[:200],
                }
            )

            if delay_seconds > 0 and idx < len(ordered_rows) - 1:
                await asyncio.sleep(delay_seconds)

    precision = _safe_ratio(bin_tp, bin_tp + bin_fp)
    recall = _safe_ratio(bin_tp, bin_tp + bin_fn)
    f1 = round((2 * precision * recall) / (precision + recall), 4) if (precision + recall) else 0.0
    clean_fpr = _safe_ratio(bin_fp, bin_fp + bin_tn)

    per_field_accuracy = {f: _safe_ratio(header_hits[f], extracted_count) for f in HEADER_FIELDS}
    overall_field_accuracy = (
        round(sum(per_field_accuracy.values()) / len(HEADER_FIELDS), 4) if extracted_count else 0.0
    )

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

    total_seconds = round(sum(durations), 2)
    report: dict[str, Any] = {
        "split": split,
        "mode": "end_to_end_pipeline_with_ai_extraction",
        "total_invoices": len(ordered_rows),
        "extracted_invoices": extracted_count,
        "failed_extractions": failed_count,
        "methods": dict(method_counts),
        "manual_verification_flagged": manual_verification_count,
        "ungrounded_invoices": ungrounded_invoices,
        "field_accuracy": {
            "overall": overall_field_accuracy,
            "by_field": per_field_accuracy,
        },
        "line_item_accuracy": {
            "expected_lines": total_expected_lines,
            "exact_line_count_rate": _safe_ratio(exact_line_count_hits, extracted_count),
            "item_code": _safe_ratio(line_item_code_hits, total_expected_lines),
            "quantity": _safe_ratio(line_qty_hits, total_expected_lines),
            "unit_price": _safe_ratio(line_price_hits, total_expected_lines),
            "line_total": _safe_ratio(line_total_hits, total_expected_lines),
            "all_fields_exact": _safe_ratio(line_all_exact_hits, total_expected_lines),
        },
        "detection_metrics": {
            "evaluated_invoices": bin_tp + bin_fp + bin_fn + bin_tn,
            "tp": bin_tp,
            "fp": bin_fp,
            "fn": bin_fn,
            "tn": bin_tn,
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "clean_false_positive_rate": clean_fpr,
            "expected_rule_hit_rate": _safe_ratio(rule_exact_hits, bin_tp + bin_fp + bin_fn + bin_tn),
            "per_rule": per_rule,
        },
        "total_seconds": total_seconds,
        "avg_seconds_per_invoice": round(sum(durations) / len(durations), 2) if durations else 0.0,
        "min_seconds": round(min(durations), 2) if durations else 0.0,
        "max_seconds": round(max(durations), 2) if durations else 0.0,
        "failures": failures,
    }

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / f"metrics_e2e_{split}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        with (output_dir / f"per_invoice_e2e_{split}.csv").open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=[
                    "doc_id",
                    "file_type",
                    "is_scan",
                    "is_poor_scan",
                    "method",
                    "seconds",
                    "primary_category",
                    "expected_rules",
                    "predicted_rules",
                    "header_mismatches",
                    "lines_expected",
                    "lines_extracted",
                    "requires_manual_verification",
                    "ungrounded_fields",
                    "error",
                ],
            )
            writer.writeheader()
            writer.writerows(per_invoice)

    engine.dispose()
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="End-to-end InvoiceGuard benchmark including live AI extraction.")
    parser.add_argument("--split", choices=["tune", "test"], default="test")
    parser.add_argument("--data-dir", type=Path, default=Path("data/output"))
    parser.add_argument("--output-dir", type=Path, default=Path("evaluation/outputs"))
    parser.add_argument("--delay-seconds", type=float, default=1.0)
    args = parser.parse_args()

    report = asyncio.run(
        evaluate_e2e_split(
            split=args.split,
            data_dir=args.data_dir,
            output_dir=args.output_dir,
            delay_seconds=args.delay_seconds,
        )
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
