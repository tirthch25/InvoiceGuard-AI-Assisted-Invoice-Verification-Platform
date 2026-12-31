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
Evaluated using ground-truth extracted fields from `data/output/answer_key/` (offline, zero LLM spend). No answer-key labels (such as `is_poor_scan`) are passed to the rules engine; poor-scan detection belongs in file/extraction analysis rather than the scorer. End-to-end LLM extraction field accuracy is measured separately when live extraction is enabled.

| Metric | Tune (150) | Held-out Test (50, unseen vendors) |
|---|---:|---:|
| Recall (faulty caught) | **96.88%** (`93/96`) | **96.88%** (`31/32`) |
| Precision | **100.0%** (`93/93`) | **96.88%** (`31/32`) |
| F1 Score | **98.42%** | **96.88%** |
| Clean False-Positive Rate | **0.0%** (`0/54`) | **5.56%** (`1/18`) |
| Expected Rule Hit Rate | `98.0%` | `96.0%` |
| Avg Rule Check Time | `17.81 ms/invoice` | `27.89 ms/invoice` |
| `pdfplumber` PDF Text | `114/114` (`79.44 ms/PDF`) | `37/37` (`83.4 ms/PDF`) |

Per-rule note: `price`, `quantity`, `missing_po`, `exact_duplicate`, `near_duplicate`, and `arithmetic` remain at **100%** precision and recall on both splits. `low_confidence` recall is **66.67%** on `tune` (`6/9`, missing `3` poor-scan invoices) and **66.67%** on `test` (`2/3`, missing `1` poor-scan invoice), with `66.67%` precision on `test` (`1` uncertain match FP). `unknown_item` on `test` is **100%** recall (`4/4`) and **80.0%** precision (`4/5`).
