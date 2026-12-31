# Evaluation (Phase 8 — Complete)

`score.py` evaluates InvoiceGuard's deterministic 3-way matching engine against the synthetic CSV answer keys in `data/output/answer_key/`:
- **Tune split:** `tune.csv` / `tune_lines.csv` (`150` invoices, `18` vendors) — used to tune matching thresholds and synonyms.
- **Held-out test split:** `test.csv` / `test_lines.csv` (`50` invoices, `6` unseen vendors) — kept untouched for final scoring.

## Run
```powershell
# Offline deterministic rules only (zero LLM spend)
backend\.venv\Scripts\python.exe -m evaluation.score --split tune
backend\.venv\Scripts\python.exe -m evaluation.score --split test

# Separate end-to-end pipeline including live AI extraction
backend\.venv\Scripts\python.exe -m evaluation.score_e2e --split test --delay-seconds 2.0
```
Outputs are written to `evaluation/outputs/` (gitignored):
- `metrics_<split>.json` / `per_invoice_<split>.csv` (rules-only)
- `metrics_e2e_<split>.json` / `per_invoice_e2e_<split>.csv` (end-to-end AI pipeline)

## Latest Measured Results (Deterministic Rules Engine — Offline)
Evaluated using ground-truth extracted fields from `data/output/answer_key/` (offline, zero LLM spend). No answer-key labels (such as `is_poor_scan`) are passed to the rules engine; poor-scan detection belongs in file/extraction analysis rather than the scorer.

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

## End-to-End Pipeline Results (Live AI Extraction — Held-out Test, Separate)
Evaluated on the **50 held-out test invoices** (`37` `pdf_text+llm`, `13` `vision_llm` PNG scans) through real `gemini-3.5-flash-lite` extraction, vendor/PO matching, line grounding (including line quantities & unit prices), manual-verification scan flagging, and all 8 rules. **Do not tune on these 50 invoices; after any tuning informed by them, generate a new held-out test set.**

| Metric | Held-out Test (50, E2E) |
|---|---:|
| Extracted / Failed | **`50/50`** (`0` failures) |
| Header Field Accuracy (all 8 fields) | **`100.0%`** (`50/50`) |
| Line-Item Accuracy (exact count & all 4 fields) | **`100.0%`** (`171/171` lines) |
| Ungrounded Invoices (incl. line qty & price) | **`0/50`** |
| Recall (faulty caught) | **`100.0%`** (`32/32`) |
| Precision | **`86.49%`** (`32/37`) |
| F1 Score | **`92.76%`** |
| Clean False-Positive Rate | **`27.78%`** (`5/18`) |
| Avg Time per Invoice (excl. pacing sleep) | **`2.24 s`** (min `1.20 s`, max `4.56 s`, total `111.82 s`) |

**Why precision is `86.49%` (vs. `96.88%` rules-only):**
- **4 clean PNG scans** (`test_015`, `test_019`, `test_026`, `test_048`) were intentionally flagged `low_confidence` by the manual-verification policy for image scans (`requires_manual_verification=True`).
- **1 clean PDF** (`test_044`) triggered the same `unknown_item` + `low_confidence` uncertain line match as the rules-only run.
- Overall `low_confidence` had `TP=3`, `FP=13` (`12` non-poor-scan PNG scans + `1` uncertain match), `FN=0` (`100%` recall, `18.75%` precision). All other 6 rules remained at **100%** precision and recall (`unknown_item`: `100%` recall, `80.0%` precision).
- *Note:* These are synthetic invoices with clean typography; real-world scans and arbitrary supplier formats will be harder.
