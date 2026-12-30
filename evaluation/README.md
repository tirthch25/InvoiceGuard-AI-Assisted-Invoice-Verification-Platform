# Evaluation (Phase 8 — Complete)

`score.py` evaluates InvoiceGuard's deterministic 3-way matching engine against the synthetic CSV answer keys in `data/output/answer_key/`:
- **Tune split:** `tune.csv` / `tune_lines.csv` (`150` invoices, `18` vendors) — used to tune matching thresholds and synonyms.
- **Held-out test split:** `test.csv` / `test_lines.csv` (`50` invoices, `6` unseen vendors) — kept untouched for final scoring.

## Run
```powershell
backend\.venv\Scripts\python.exe -m evaluation.score --split tune
backend\.venv\Scripts\python.exe -m evaluation.score --split test
```
Outputs are written to `evaluation/outputs/` (gitignored):
- `metrics_<split>.json`
- `per_invoice_<split>.csv`

## Latest Measured Results (Deterministic Rules Engine)
Evaluated using ground-truth extracted fields from `data/output/answer_key/` (offline, zero LLM spend). End-to-end LLM extraction field accuracy is measured separately when live extraction is enabled.

| Metric | Tune (150) | Held-out Test (50, unseen vendors) |
|---|---:|---:|
| Recall (faulty caught) | **100.0%** (`96/96`) | **100.0%** (`32/32`) |
| Precision | **100.0%** (`96/96`) | **96.97%** (`32/33`) |
| F1 Score | **100.0%** | **98.46%** |
| Clean False-Positive Rate | **0.0%** (`0/54`) | **5.56%** (`1/18`) |
| Avg Rule Check Time | `6.72 ms/invoice` | `12.93 ms/invoice` |
| `pdfplumber` PDF Text | `114/114` (`22.47 ms/PDF`) | `37/37` (`23.36 ms/PDF`) |
