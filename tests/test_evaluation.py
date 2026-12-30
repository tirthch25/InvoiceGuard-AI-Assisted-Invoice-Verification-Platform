"""Smoke test for the Phase 8 evaluation harness."""

from pathlib import Path

import pytest

from evaluation.score import evaluate_split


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
