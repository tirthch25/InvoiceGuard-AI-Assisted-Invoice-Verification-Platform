"""Tests for the Phase 8 evaluation harness."""

import csv
from pathlib import Path

import pytest

from evaluation.score import evaluate_split


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _build_minimal_eval_dir(root: Path, *, is_poor_scan: str) -> Path:
    catalog = root / "catalog"
    answer_key = root / "answer_key"

    _write_csv(
        catalog / "vendors.csv",
        ["name", "tax_id"],
        [{"name": "Acme Supply", "tax_id": "TAX-ACME-1"}],
    )
    _write_csv(
        catalog / "purchase_orders.csv",
        ["po_number", "vendor_tax_id", "order_date", "currency", "total_amount"],
        [
            {
                "po_number": "PO-100",
                "vendor_tax_id": "TAX-ACME-1",
                "order_date": "2026-01-01",
                "currency": "USD",
                "total_amount": "100.00",
            }
        ],
    )
    _write_csv(
        catalog / "po_lines.csv",
        ["po_number", "item_code", "description", "quantity", "unit_price", "line_total"],
        [
            {
                "po_number": "PO-100",
                "item_code": "ITEM-1",
                "description": "Steel Bolt",
                "quantity": "10",
                "unit_price": "10.00",
                "line_total": "100.00",
            }
        ],
    )
    _write_csv(
        catalog / "goods_receipts.csv",
        ["grn_number", "po_number", "received_date"],
        [{"grn_number": "GRN-100", "po_number": "PO-100", "received_date": "2026-01-02"}],
    )
    _write_csv(
        catalog / "grn_lines.csv",
        ["grn_number", "item_code", "description", "quantity_received"],
        [
            {
                "grn_number": "GRN-100",
                "item_code": "ITEM-1",
                "description": "Steel Bolt",
                "quantity_received": "10",
            }
        ],
    )
    _write_csv(
        answer_key / "test.csv",
        [
            "doc_id",
            "file_path",
            "file_type",
            "file_hash",
            "vendor_tax_id",
            "po_number",
            "invoice_number",
            "invoice_date",
            "currency",
            "subtotal",
            "tax_amount",
            "total_amount",
            "primary_category",
            "expected_rules",
            "duplicate_of",
            "is_poor_scan",
        ],
        [
            {
                "doc_id": "DOC-1",
                "file_path": "invoices/test/doc1.png",
                "file_type": "png",
                "file_hash": "hash-doc-1",
                "vendor_tax_id": "TAX-ACME-1",
                "po_number": "PO-100",
                "invoice_number": "INV-100",
                "invoice_date": "2026-01-05",
                "currency": "USD",
                "subtotal": "100.00",
                "tax_amount": "0.00",
                "total_amount": "100.00",
                "primary_category": "clean",
                "expected_rules": "",
                "duplicate_of": "",
                "is_poor_scan": is_poor_scan,
            }
        ],
    )
    _write_csv(
        answer_key / "test_lines.csv",
        ["doc_id", "item_code", "description", "quantity", "unit_price", "line_total"],
        [
            {
                "doc_id": "DOC-1",
                "item_code": "ITEM-1",
                "description": "Steel Bolt",
                "quantity": "10",
                "unit_price": "10.00",
                "line_total": "100.00",
            }
        ],
    )
    return root


def test_evaluation_does_not_leak_is_poor_scan_answer_key_hint(tmp_path: Path) -> None:
    clean_dir = _build_minimal_eval_dir(tmp_path / "clean", is_poor_scan="False")
    poor_dir = _build_minimal_eval_dir(tmp_path / "poor", is_poor_scan="True")

    report_clean = evaluate_split(
        split="test",
        data_dir=clean_dir,
        output_dir=tmp_path / "out_clean",
        measure_pdf_text=False,
    )
    report_poor = evaluate_split(
        split="test",
        data_dir=poor_dir,
        output_dir=tmp_path / "out_poor",
        measure_pdf_text=False,
    )

    assert report_clean["fp"] == 0
    assert report_poor["fp"] == 0
    assert report_poor["per_rule"]["low_confidence"] == report_clean["per_rule"]["low_confidence"]

    with (tmp_path / "out_poor" / "per_invoice_test.csv").open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert rows[0]["predicted_rules"] == ""


def test_evaluation_scores_held_out_test_split(tmp_path: Path) -> None:
    data_dir = Path("data/output")
    if not (data_dir / "answer_key" / "test.csv").exists():
        pytest.skip("Generated dataset not present locally.")

    report = evaluate_split(
        split="test",
        data_dir=data_dir,
        output_dir=tmp_path,
        measure_pdf_text=False,
    )
    assert report["total_invoices"] == 50
    assert 0.0 <= report["precision"] <= 1.0
    assert 0.0 <= report["recall"] <= 1.0
    assert (tmp_path / "metrics_test.json").exists()
    assert (tmp_path / "per_invoice_test.csv").exists()
