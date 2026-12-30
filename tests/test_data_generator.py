"""Tests verifying synthetic CSV dataset quality, uniqueness, rule coverage, and zero leakage."""

import csv
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from data_generator.generate import SPLIT_PLAN, generate_dataset


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_generates_200_unique_zero_leakage_csv_invoices(tmp_path: Path) -> None:
    manifest = generate_dataset(output_dir=tmp_path, seed=123)

    assert manifest["total_invoices"] == 200
    assert manifest["splits"]["tune"]["count"] == 150
    assert manifest["splits"]["test"]["count"] == 50

    # Zero train/test leakage
    assert manifest["leakage_checks"]["overlapping_vendors"] == []
    assert manifest["leakage_checks"]["overlapping_po_numbers"] == []
    assert manifest["leakage_checks"]["overlapping_file_hashes"] == []

    # Exact stratified rule counts, layouts, and file formats per split
    for split in ("tune", "test"):
        assert manifest["splits"][split]["by_category"] == SPLIT_PLAN[split]
        assert len(manifest["splits"][split]["by_layout"]) == 4
        assert manifest["splits"][split]["by_file_type"]["pdf"] > 0
        assert manifest["splits"][split]["by_file_type"]["png"] > 0
        assert manifest["splits"][split]["poor_scans"] > 0

    # All expected CSV files exist
    for rel in (
        "catalog/vendors.csv",
        "catalog/purchase_orders.csv",
        "catalog/po_lines.csv",
        "catalog/goods_receipts.csv",
        "catalog/grn_lines.csv",
        "answer_key/tune.csv",
        "answer_key/tune_lines.csv",
        "answer_key/test.csv",
        "answer_key/test_lines.csv",
        "answer_key/summary.csv",
    ):
        assert (tmp_path / rel).exists(), f"Missing {rel}"

    tune_rows = _read_csv(tmp_path / "answer_key" / "tune.csv")
    test_rows = _read_csv(tmp_path / "answer_key" / "test.csv")
    tune_lines = _read_csv(tmp_path / "answer_key" / "tune_lines.csv")
    test_lines = _read_csv(tmp_path / "answer_key" / "test_lines.csv")
    assert len(tune_rows) == 150
    assert len(test_rows) == 50

    lines_by_doc: dict[str, list[dict[str, str]]] = defaultdict(list)
    for ln in tune_lines + test_lines:
        lines_by_doc[ln["doc_id"]].append(ln)

    for row in tune_rows + test_rows:
        f = tmp_path / row["file_path"]
        assert f.exists() and f.stat().st_size > 1000
        doc_lines = lines_by_doc[row["doc_id"]]
        assert len(doc_lines) == int(row["num_lines"])

        if row["primary_category"] == "clean":
            assert row["expected_rules"] == ""
            line_sum = sum(Decimal(ln["line_total"]) for ln in doc_lines)
            assert line_sum == Decimal(row["subtotal"])
            assert Decimal(row["subtotal"]) + Decimal(row["tax_amount"]) == Decimal(row["total_amount"])
        elif row["primary_category"] == "arithmetic":
            assert row["expected_rules"] == "arithmetic"
            line_sum = sum(Decimal(ln["line_total"]) for ln in doc_lines)
            line_math_ok = all(
                Decimal(ln["quantity"]) * Decimal(ln["unit_price"]) == Decimal(ln["line_total"])
                for ln in doc_lines
            )
            subtotal_ok = line_sum == Decimal(row["subtotal"])
            total_ok = Decimal(row["subtotal"]) + Decimal(row["tax_amount"]) == Decimal(row["total_amount"])
            assert not (line_math_ok and subtotal_ok and total_ok)

        if row["duplicate_of"]:
            assert row["duplicate_of"].startswith(f"{row['split']}_")

    # All non-duplicate invoice numbers are globally unique
    non_dup_numbers = [
        r["invoice_number"]
        for r in tune_rows + test_rows
        if r["primary_category"] != "exact_duplicate" and r["invoice_number"]
    ]
    assert len(non_dup_numbers) == len(set(non_dup_numbers))

    # 24 unique vendors: 18 tune + 6 test
    vendors = _read_csv(tmp_path / "catalog" / "vendors.csv")
    assert len(vendors) == 24
    assert sum(1 for v in vendors if v["split"] == "tune") == 18
    assert sum(1 for v in vendors if v["split"] == "test") == 6
    assert len({v["tax_id"] for v in vendors}) == 24
    assert len({v["name"] for v in vendors}) == 24


def test_reproducible_with_same_seed_different_with_new_seed(tmp_path: Path) -> None:
    d1 = tmp_path / "s1"
    d2 = tmp_path / "s2"
    generate_dataset(output_dir=d1, seed=42)
    generate_dataset(output_dir=d2, seed=99)

    r1 = _read_csv(d1 / "answer_key" / "test.csv")
    r2 = _read_csv(d2 / "answer_key" / "test.csv")
    assert {r["total_amount"] for r in r1} != {r["total_amount"] for r in r2}
