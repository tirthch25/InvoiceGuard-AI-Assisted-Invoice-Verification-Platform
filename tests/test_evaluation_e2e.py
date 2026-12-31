"""Unit tests for the separate end-to-end evaluation harness (mocked LLM, zero API spend)."""

from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from app.schemas.extraction import ExtractedInvoice, ExtractedLineItem, ExtractionResult


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _build_tiny_dataset(root: Path) -> Path:
    catalog = root / "catalog"
    answer_key = root / "answer_key"
    inv_dir = root / "invoices" / "test"
    inv_dir.mkdir(parents=True, exist_ok=True)
    (inv_dir / "doc1.pdf").write_bytes(b"%PDF-1.4\nfake-1\n%%EOF\n")
    (inv_dir / "doc2.pdf").write_bytes(b"%PDF-1.4\nfake-2\n%%EOF\n")

    _write_csv(catalog / "vendors.csv", ["name", "tax_id"], [{"name": "Acme", "tax_id": "TX-1"}])
    _write_csv(
        catalog / "purchase_orders.csv",
        ["po_number", "vendor_tax_id", "order_date", "currency", "total_amount"],
        [
            {
                "po_number": "PO-1",
                "vendor_tax_id": "TX-1",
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
                "po_number": "PO-1",
                "item_code": "IT-1",
                "description": "Bolt",
                "quantity": "10",
                "unit_price": "10.00",
                "line_total": "100.00",
            }
        ],
    )
    _write_csv(
        catalog / "goods_receipts.csv",
        ["grn_number", "po_number", "received_date"],
        [{"grn_number": "GRN-1", "po_number": "PO-1", "received_date": "2026-01-02"}],
    )
    _write_csv(
        catalog / "grn_lines.csv",
        ["grn_number", "item_code", "description", "quantity_received"],
        [{"grn_number": "GRN-1", "item_code": "IT-1", "description": "Bolt", "quantity_received": "10"}],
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
                "file_path": "invoices/test/doc1.pdf",
                "file_type": "pdf",
                "file_hash": "hash-1",
                "vendor_tax_id": "TX-1",
                "po_number": "PO-1",
                "invoice_number": "INV-1",
                "invoice_date": "2026-01-05",
                "currency": "USD",
                "subtotal": "100.00",
                "tax_amount": "0.00",
                "total_amount": "100.00",
                "primary_category": "clean",
                "expected_rules": "",
                "duplicate_of": "",
                "is_poor_scan": "False",
            },
            {
                "doc_id": "DOC-2",
                "file_path": "invoices/test/doc2.pdf",
                "file_type": "pdf",
                "file_hash": "hash-2",
                "vendor_tax_id": "TX-1",
                "po_number": "",
                "invoice_number": "INV-2",
                "invoice_date": "2026-01-06",
                "currency": "USD",
                "subtotal": "50.00",
                "tax_amount": "0.00",
                "total_amount": "50.00",
                "primary_category": "missing_po",
                "expected_rules": "missing_po",
                "duplicate_of": "",
                "is_poor_scan": "False",
            },
        ],
    )
    _write_csv(
        answer_key / "test_lines.csv",
        ["doc_id", "item_code", "description", "quantity", "unit_price", "line_total"],
        [
            {
                "doc_id": "DOC-1",
                "item_code": "IT-1",
                "description": "Bolt",
                "quantity": "10",
                "unit_price": "10.00",
                "line_total": "100.00",
            },
            {
                "doc_id": "DOC-2",
                "item_code": "IT-1",
                "description": "Bolt",
                "quantity": "5",
                "unit_price": "10.00",
                "line_total": "50.00",
            },
        ],
    )
    return root


@pytest.mark.anyio
async def test_score_e2e_reports_field_line_detection_latency_and_failures(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from evaluation import score_e2e

    dataset = _build_tiny_dataset(tmp_path / "data")
    out_dir = tmp_path / "out"

    async def fake_extract(file_bytes: bytes, content_type: str) -> ExtractionResult:
        if b"fake-1" in file_bytes:
            return ExtractionResult(
                data=ExtractedInvoice(
                    vendor_name="Acme",
                    vendor_tax_id="TX-1",
                    po_number="PO-1",
                    invoice_number="INV-1",
                    invoice_date=date(2026, 1, 5),
                    currency="USD",
                    subtotal=Decimal("100.00"),
                    tax_amount=Decimal("0.00"),
                    total_amount=Decimal("100.00"),
                    lines=[
                        ExtractedLineItem(
                            item_code="IT-1",
                            description="Bolt",
                            quantity=Decimal("10"),
                            unit_price=Decimal("10.00"),
                            line_total=Decimal("100.00"),
                        )
                    ],
                ),
                method="pdf_text+llm",
                model="mock-model",
                source_text="Acme TX-1 PO-1 INV-1 10 10.00 100.00",
            )
        raise RuntimeError("Simulated API timeout")

    monkeypatch.setattr(score_e2e, "extract_invoice_fields", fake_extract)

    report = await score_e2e.evaluate_e2e_split(
        split="test",
        data_dir=dataset,
        output_dir=out_dir,
        delay_seconds=0.0,
    )

    assert report["mode"] == "end_to_end_pipeline_with_ai_extraction"
    assert report["total_invoices"] == 2
    assert report["failed_extractions"] == 1
    assert report["failures"][0]["doc_id"] == "DOC-2"
    assert report["field_accuracy"]["overall"] == 1.0
    assert report["line_item_accuracy"]["all_fields_exact"] == 1.0
    assert report["line_item_accuracy"]["exact_line_count_rate"] == 1.0
    assert report["avg_seconds_per_invoice"] >= 0.0
    assert (out_dir / "metrics_e2e_test.json").exists()
    assert (out_dir / "per_invoice_e2e_test.csv").exists()
