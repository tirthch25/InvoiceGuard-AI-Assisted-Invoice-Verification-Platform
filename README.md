# InvoiceGuard: AI-Assisted Invoice Verification Platform

[![CI](https://github.com/tirthch25/InvoiceGuard-AI-Assisted-Invoice-Verification-Platform/actions/workflows/ci.yml/badge.svg)](https://github.com/tirthch25/InvoiceGuard-AI-Assisted-Invoice-Verification-Platform/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-0f766e.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB.svg?logo=python&logoColor=white)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg?logo=fastapi&logoColor=white)](backend/app/main.py)
[![React 19](https://img.shields.io/badge/React-19-61DAFB.svg?logo=react&logoColor=0f172a)](frontend/package.json)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1.svg?logo=postgresql&logoColor=white)](backend/alembic/versions/0001_initial_schema.py)
[![Live Demo](https://img.shields.io/badge/Live-Vercel-000000.svg?logo=vercel&logoColor=white)](https://invoiceguard-rho.vercel.app)

**InvoiceGuard** is a full-stack **3-way invoice verification** platform. It reads supplier invoices (digital PDFs and scanned images), checks them against the **Purchase Order (PO)** and **Goods Receipt Note (GRN)**, flags discrepancies with deduplicated money at risk, and lets humans approve, hold, or reject each bill with a full audit trail.

> **Core rule:** *AI reads and suggests. Code calculates. A human decides.*

---

## Problem

Finance teams lose money paying incorrect supplier bills:
- **Overbilling:** unit prices billed above the agreed PO rate.
- **Short shipments:** billing 20 units when only 15 were received (including split partial bills).
- **Duplicate bills:** the same file uploaded twice, or resubmitted within ±7 days with a new invoice number.
- **Unauthorized charges:** unapproved vendors, missing POs, or items not listed on the PO.
- **Arithmetic errors:** line totals, tax, or grand totals that don't add up.

Regex breaks on varied layouts, while letting an LLM handle math or approvals creates hallucination and audit risk. InvoiceGuard uses AI strictly for structured extraction (`pdfplumber` + Gemini / AI Gateway / Ollama), pure-Python `Decimal` code for all 8 verification rules, and human review for every final decision.

---

## Live Demo & Screenshots

- **Live Web App:** https://invoiceguard-rho.vercel.app *(React 19 + FastAPI on Vercel Services · Neon Postgres · private Vercel Blob · `gemini-3.5-flash-lite`)*
- **Interactive API Docs:** https://invoiceguard-rho.vercel.app/api/docs
- **Sample External PDFs:** [High-Quality OCR-Ready Invoice PDFs (Kaggle)](https://www.kaggle.com/datasets/devp1866/high-quality-ocr-ready-invoice-pdfs) *(external bills without a matching PO/vendor will rightly flag `missing_po` / `low_confidence`)*

### Public Demo Account (`clerk` role — synthetic data only)
- **Email:** `test@invoiceguard.local`
- **Password:** `test@ABC#`
- *Permissions:* View Dashboard, upload invoices (capped at `5` files/request, `20`/day), inspect/edit extracted fields, re-run checks, and place invoices **On Hold**. Cannot approve/reject or open the Admin Panel.

> *Screenshots and a short walkthrough video are planned for `docs/assets/` (Login, Invoice Queue, Side-by-Side Review, and Dashboard).*

---

## Measured Results

Both evaluations run on the **50 held-out test invoices** (6 unseen vendors, zero leakage from the 150-invoice `tune` split) and are reported **separately**. No answer-key hints (such as `is_poor_scan`) are passed to the rules engine, and no tuning was performed on the 50 test invoices.

### 1. Offline Deterministic Rules Engine (`evaluation/score.py`)
| Metric | Tune (150) | Held-out Test (50) |
|---|---:|---:|
| Recall (faulty caught) | **96.88%** (`93/96`) | **96.88%** (`31/32`) |
| Precision | **100.0%** (`93/93`) | **96.88%** (`31/32`) |
| F1 Score | **98.42%** | **96.88%** |
| Clean False-Positive Rate | **0.0%** (`0/54`) | **5.56%** (`1/18`) |
| Avg Rule Check Time | `17.81 ms/invoice` | `27.89 ms/invoice` |

### 2. End-to-End Pipeline with Live Gemini (`evaluation/score_e2e.py`)
| Metric | Held-out Test (50, `gemini-3.5-flash-lite`) |
|---|---:|
| Extracted / Failed | **`50/50`** (`0` failures; `37` PDF text, `13` PNG scan) |
| Header Field Accuracy (all 8 fields) | **`100.0%`** (`50/50`) |
| Line-Item Accuracy (exact count & all 4 fields) | **`100.0%`** (`171/171` lines) |
| Ungrounded Invoices (incl. line qty & price) | **`0/50`** |
| Recall (faulty caught) | **`100.0%`** (`32/32`) |
| Precision | **`86.49%`** (`32/37`) — *4 clean PNG scans flagged for manual review + 1 uncertain match* |
| F1 Score | **`92.76%`** |
| Avg Time per Invoice (excl. pacing sleep) | **`2.24 s`** (min `1.20 s`, max `4.56 s`) |

Full per-rule breakdown and methodology: [evaluation/README.md](evaluation/README.md).

---

## Limitations

- **Synthetic benchmark:** Invoices are generated with clean typography; real-world scans, skewed photos, and handwritten bills will have lower accuracy.
- **Scans require manual review:** Image uploads (`vision_llm`) and textless PDFs are always flagged `low_confidence` (`scanned document requires manual verification`), trading precision on clean scans for review safety.
- **No semantic vector search:** Line matching uses **exact code → fuzzy text**; an optional `embedding_fn` hook exists in code but is not enabled in production.
- **In-process background worker & login limiter:** Jobs run via FastAPI `BackgroundTasks` (or optional Vercel Queues push mode), not Celery/Redis. Login rate limiting is in-memory per serverless instance (pair with Vercel WAF for global enforcement). Upload caps (`5` files/request, `20`/user/UTC day) are DB-backed via `audit_log`.
- **Public demo exposure:** The public `clerk` credentials allow viewing all demo invoices and uploading files. Use synthetic data only and clear demo uploads periodically.

---

## Setup (Local Development)

### 1. Backend & PostgreSQL (Docker Compose)
```powershell
Copy-Item .env.example .env   # replace placeholders; prod refuses default JWT_SECRET_KEY
docker compose up --build -d --wait
docker compose exec backend python -m app.seed
```
- PostgreSQL: `127.0.0.1:5433`
- FastAPI: `http://127.0.0.1:8002`

### 2. Frontend (React + Vite)
```powershell
Set-Location frontend
npm install
npm run dev
```
Open `http://localhost:5173` (proxies `/api/*` → `http://127.0.0.1:8002`).

### 3. Tests, Linting & CI
```powershell
ruff check .
backend\.venv\Scripts\python.exe -m pytest -v
Set-Location frontend; npm run build
```
GitHub Actions ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs `ruff` + `pytest` on SQLite (**53 tests across 11 modules**), Alembic upgrade/downgrade + `pytest` on **PostgreSQL 16**, and `npm run build`.

---

## Documentation

- [docs/api-and-schema.md](docs/api-and-schema.md) — API endpoints, 10-table schema, roles, 8 rules, and environment variables
- [docs/architecture.md](docs/architecture.md) — Workflow flowchart, sequence diagram, state machine, project layout, and troubleshooting
- [evaluation/README.md](evaluation/README.md) — Offline rules-only and live end-to-end benchmark details

---

## License

This project is licensed under the **MIT License** — **Copyright (c) 2026 Tirth Chankeshwara**.

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

- The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.
- **THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND**, express or implied, including but not limited to the warranties of merchantability, fitness for a particular purpose, and noninfringement. In no event shall the authors or copyright holders be liable for any claim, damages, or other liability arising from the software.

See the full license text in [LICENSE](LICENSE).
