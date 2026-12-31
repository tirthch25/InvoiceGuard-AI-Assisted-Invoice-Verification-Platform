# InvoiceGuard: AI-Assisted Invoice Verification Platform

[![CI](https://github.com/tirthch25/InvoiceGuard-AI-Assisted-Invoice-Verification-Platform/actions/workflows/ci.yml/badge.svg)](https://github.com/tirthch25/InvoiceGuard-AI-Assisted-Invoice-Verification-Platform/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-0f766e.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB.svg?logo=python&logoColor=white)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg?logo=fastapi&logoColor=white)](backend/app/main.py)
[![React 19](https://img.shields.io/badge/React-19-61DAFB.svg?logo=react&logoColor=0f172a)](frontend/package.json)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.9-3178C6.svg?logo=typescript&logoColor=white)](frontend/tsconfig.json)
[![PostgreSQL pgvector](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1.svg?logo=postgresql&logoColor=white)](backend/alembic/versions/0001_initial_schema.py)
[![Live Demo](https://img.shields.io/badge/Live-Vercel-000000.svg?logo=vercel&logoColor=white)](https://invoiceguard-rho.vercel.app)

**InvoiceGuard** is a full-stack **3-way invoice verification** platform. It reads supplier invoices (digital PDFs and scanned images), compares them against the **Purchase Order (PO)** and **Goods Receipt Note (GRN)**, flags discrepancies with exact money at risk, and lets a human approve, hold, or reject each bill with a complete audit trail.

> **Core rule:** *AI reads and suggests. Code calculates. A human decides.*

---

## Table of Contents

1. [Why InvoiceGuard?](#why-invoiceguard)
2. [Live Demo & Public Test Account](#live-demo--public-test-account)
3. [Key Features](#key-features)
4. [End-to-End Workflow](#end-to-end-workflow)
5. [Request Sequence & Invoice Lifecycle](#request-sequence--invoice-lifecycle)
6. [Architecture](#architecture)
7. [Roles & Permissions](#roles--permissions)
8. [The 8 Deterministic Verification Rules](#the-8-deterministic-verification-rules)
9. [Project Structure](#project-structure)
10. [API Reference](#api-reference)
11. [Database Schema](#database-schema)
12. [Environment Variables](#environment-variables)
13. [Quick Start (Local Development)](#quick-start-local-development)
14. [Synthetic Dataset & Evaluation](#synthetic-dataset--evaluation)
15. [Testing & CI](#testing--ci)
16. [Build Status](#build-status)
17. [Troubleshooting & FAQ](#troubleshooting--faq)
18. [Security & Limits](#security--limits)
19. [License](#license)

---

## Why InvoiceGuard?

Companies lose money paying incorrect supplier bills:
- **Overbilling:** unit price silently billed above the agreed PO rate.
- **Short shipments:** supplier bills for 20 units when the warehouse only received 15 (often split across two invoices).
- **Duplicate bills:** the exact same PDF submitted twice, or resubmitted a few days later with a new invoice number.
- **Unauthorized charges:** extra freight fees or invoices arriving with no PO or from an unapproved vendor.
- **Arithmetic errors:** line totals, tax, or grand totals that don't add up.

Pure regex breaks on varied supplier layouts, while letting an LLM handle money math or approvals introduces hallucination and compliance risk. **InvoiceGuard separates the responsibilities cleanly:**
- **AI** reads messy layouts and scans into structured JSON.
- **Deterministic `Decimal` code** validates, grounds, matches, and calculates money at risk.
- **Humans** review side-by-side evidence and make every approval, hold, or rejection decision.

---

## Live Demo & Public Test Account

- **Web App (Vercel Services Beta):** **https://invoiceguard-rho.vercel.app**  
  *(React 19 + TypeScript SPA at `/` · FastAPI backend at `/api/*` · Neon Postgres with `pgvector` · Private Vercel Blob storage · Gemini `gemini-3.5-flash-lite` extraction)*
- **Interactive API Docs:** `https://invoiceguard-rho.vercel.app/api/docs`

### Public Demo Account (`clerk` role — synthetic data only)
- **Email:** `test@invoiceguard.local`
- **Password:** `test@ABC#`
- *Permissions:* View Dashboard, upload invoices, inspect/edit extracted fields, re-run all 8 checks, and place invoices **On Hold**. Cannot approve/reject or open the Admin Panel.

### Sample Invoices to Test
- Download external test PDFs from [High-Quality OCR-Ready Invoice PDFs (Kaggle)](https://www.kaggle.com/datasets/devp1866/high-quality-ocr-ready-invoice-pdfs) and upload them on the **Invoices** page.
- *Note:* External invoices without a matching PO/vendor in the database are expected to flag `missing_po` and/or `vendor not found in database`.

> **Deployment Protection note:** If **Vercel Authentication** is enabled on the project, disable it under **Vercel Dashboard → Project Settings → Deployment Protection** so external visitors can open the login screen directly.

---

## Key Features

- **Role-Based Access Control (RBAC):** `clerk`, `manager`, and `admin` roles enforced on both API and UI with `bcrypt` password hashing and JWT bearer auth.
- **Secure Invoice Uploads:** Single or batch PDF/PNG/JPG/JPEG uploads (10 MB max) with extension allowlist, magic-byte sniffing, filename sanitization, SHA-256 deduplication hash, and **private Vercel Blob** storage (never exposes public URLs; streamed back with `X-Content-Type-Options: nosniff`).
- **Hardened AI Extraction:** Extracts embedded PDF text locally with `pdfplumber` and sends either text or base64 scan images to **Google Gemini** (`gemini-3.5-flash-lite`), **Vercel AI Gateway** (OIDC), or **local Ollama**. Untrusted invoice text is fenced inside `<untrusted_invoice_document>` delimiters to defend against prompt injection, validated strictly with Pydantic `Decimal` models, and grounded against source text.
- **Deterministic 3-Way Matching:** Pure-Python `Decimal` math (never `float`) runs **all 8 rules** in milliseconds with 3-tier line matching (**exact code → fuzzy text → optional embeddings**).
- **Side-by-Side Review UI:** Original PDF/image viewer next to editable fields and line items, **Save & Re-Check** (`PATCH /invoices/{id}`), **Approve / Hold / Reject** buttons, **Retry** for failed jobs, auto-polling while processing, and an old → new audit timeline.
- **Live Dashboard:** Real-time SQL aggregates for invoices processed, flagged count, open money at risk, rule breakdown bars, status distribution, and top 5 problem suppliers.
- **Vendors & Orders (`manager` / `admin`):** Register approved suppliers (`Name` + `Tax ID / GSTIN`), create POs with server-computed `Decimal` totals, and record GRNs with **auto-filled PO lines**.
- **Admin Panel (`admin` only):** Create employee accounts, update roles (with self-demotion guard), manage master vendors, inspect POs, and filter the global audit log.
- **Graceful Session Handling:** Expired JWTs (`401`) automatically clear credentials and redirect to Sign in with a friendly session-expired banner.

---

## End-to-End Workflow

```mermaid
flowchart TD
    A["User uploads PDF / PNG / JPG"] --> B["Validate extension, size, magic bytes + SHA-256"]
    B --> C["Store in Private Vercel Blob (or local uploads/)"]
    C --> D["Save invoice (status: uploaded) + audit_log"]
    D --> E["Background worker (status: processing)"]
    E --> F{"PDF with text layer?"}
    F -- "Yes" --> G["pdfplumber text extraction"]
    F -- "No (scan/image)" --> H["Base64 image for Vision LLM"]
    G --> I["LLM extracts JSON (fenced as untrusted data)"]
    H --> I
    I --> J["Pydantic Decimal validation + source-text grounding"]
    J --> K["Match Vendor & PO (or PO-{invoice_number} fallback)"]
    K --> L["3-tier line match: exact code -> fuzzy -> embeddings"]
    L --> M["Run all 8 deterministic rules -> create flags"]
    M --> N["status: needs_review (or failed + Retry button)"]
    N --> O["Human reviews PDF side-by-side"]
    O --> P{"Edit fields?"}
    P -- "Yes" --> Q["PATCH /invoices/{id} -> audit + re-run 8 rules"]
    Q --> O
    P -- "No" --> R["Decision: Hold / Approve / Reject (audited)"]
    R --> S["Live Dashboard aggregates updated"]
```

---

## Request Sequence & Invoice Lifecycle

### Upload-to-Review Sequence
```mermaid
sequenceDiagram
    actor U as User (Browser)
    participant FE as React SPA
    participant API as FastAPI Service
    participant BLOB as Private Vercel Blob
    participant DB as Neon Postgres
    participant LLM as Gemini / Gateway / Ollama

    U->>FE: Drop invoice PDF / PNG
    FE->>API: POST /api/invoices (Bearer JWT)
    API->>BLOB: put_blob (access="private")
    API->>DB: INSERT invoice (status="uploaded") + audit_log
    API-->>FE: 202 Accepted (invoice id)
    API->>DB: UPDATE status="processing"
    API->>BLOB: get_blob (private bytes)
    API->>LLM: Extract JSON (untrusted data block)
    LLM-->>API: Structured invoice fields & lines
    API->>DB: Save fields, match PO/GRN, run 8 rules, save flags
    API->>DB: UPDATE status="needs_review" + audit_log
    FE->>API: Poll GET /api/invoices/{id} (every 1.5-3s)
    API-->>FE: Extracted fields, flags & audit trail
    FE->>API: GET /api/invoices/{id}/file (Bearer JWT)
    API-->>FE: Stream PDF/image (inline, nosniff)
```

### Invoice State Machine
```mermaid
stateDiagram-v2
    [*] --> uploaded
    uploaded --> processing
    processing --> needs_review
    processing --> failed
    failed --> uploaded: Retry
    needs_review --> on_hold: Clerk / Manager / Admin
    on_hold --> needs_review: Edit & Re-Check
    on_hold --> approved: Manager / Admin
    on_hold --> rejected: Manager / Admin
    needs_review --> approved: Manager / Admin
    needs_review --> rejected: Manager / Admin
    approved --> [*]
    rejected --> [*]
```

---

## Architecture

### Production (Vercel Services Beta)
```text
Browser (React 19 + TypeScript + Vite SPA at /)
    │
    └── /api/* ──► FastAPI Serverless Service (Python 3.12)
                      ├── Neon Postgres (+ pgvector)  [10 tables, NUMERIC money]
                      ├── Private Vercel Blob         [invoiceguard-uploads]
                      ├── Gemini 3.5 Flash Lite       [or Vercel AI Gateway / Ollama]
                      └── pdfplumber + 8-rule engine  [Decimal math, ~18-28 ms/invoice]
```

### Local Development (Docker Compose)
```text
Vite Dev Server (:5173) ──► FastAPI (:8002) ──► PostgreSQL + pgvector (:5433)
                                            ├── Redis (:6380)
                                            └── Local uploads/ folder
```

---

## Roles & Permissions

| Role | Permissions |
|---|---|
| `clerk` | View Dashboard, upload invoices, inspect/edit extracted fields, re-run checks, place invoices **On Hold** |
| `manager` | All `clerk` permissions + **Approve** or **Reject** invoices + **Vendors & Orders** (register vendors, create POs, log GRNs) |
| `admin` | All `manager` permissions + **Admin Panel** (create users, change roles, inspect global audit log) |

*(No public self-signup is exposed — admins provision employee accounts inside the Admin Panel.)*

---

## The 8 Deterministic Verification Rules

| Rule | Flags When | Money at Risk |
|---|---|---|
| `exact_duplicate` | Same SHA-256 file hash, or same vendor + invoice number (non-rejected) | Full invoice total |
| `near_duplicate` | Same vendor + same total within ±7 days (different invoice #) | Full invoice total |
| `missing_po` | No valid matching Purchase Order in the database | Full invoice total |
| `unknown_item` | An invoice line cannot be matched confidently to any PO line | Line total |
| `price` | Unit price exceeds PO unit price + tolerance (default `2%`) | `(invoice_price - po_price) × qty` |
| `quantity` | Cumulative billed qty across non-rejected, non-duplicate invoices exceeds GRN received qty | `excess_qty × po_unit_price` |
| `arithmetic` | Line total, subtotal, or `subtotal + tax` differs by more than `$0.02` | Largest discrepancy |
| `low_confidence` | Vendor not found in DB, missing required field, ungrounded value, or uncertain match | Full invoice total |

- **Line matching order:** exact normalized item code → fuzzy description (unit/plural/synonym normalization + token-sort ratio) → optional semantic embedding hook.
- **Duplicate isolation:** flagged duplicates skip cumulative quantity checks so a duplicate bill is never double-counted as a quantity overbill.

---

## Project Structure

```text
InvoiceGuard-AI-Assisted-Invoice-Verification-Platform/
├── .github/workflows/
│   └── ci.yml                        # GitHub Actions CI (ruff, pytest, tsc + vite build)
├── backend/
│   ├── alembic/
│   │   └── versions/
│   │       └── 0001_initial_schema.py # Enables pgvector + creates all 10 tables
│   ├── app/
│   │   ├── api/                      # auth.py, invoices.py, dashboard.py, vendors.py, procurement.py, admin.py
│   │   ├── core/                     # config.py, database.py, security.py (JWT + bcrypt + RBAC)
│   │   ├── models/                   # SQLAlchemy ORM models (users, vendors, POs, GRNs, invoices, flags, audit_log)
│   │   ├── rules/                    # matching.py (3-tier) & engine.py (all 8 rules)
│   │   ├── schemas/                  # Pydantic v2 schemas (auth, invoice, extraction, dashboard, procurement, admin)
│   │   ├── services/                 # storage.py (Blob/local), queue.py, extraction.py (pdfplumber + LLM)
│   │   ├── workers/                  # invoice_worker.py (lifecycle + extraction + rules + Vercel Queues hook)
│   │   ├── main.py                   # FastAPI entrypoint (v0.5.0)
│   │   └── seed.py                   # Idempotent dev user seeder from .env
│   ├── alembic.ini
│   └── Dockerfile                    # Python 3.12 container (uses root requirements.txt)
├── frontend/                         # React 19 + TypeScript + Vite SPA
│   ├── src/
│   │   ├── App.tsx                   # Shell, nav tabs, 401 session-expired redirect
│   │   ├── api.ts                    # Typed /api/* client + authenticated Blob preview loader
│   │   ├── types.ts                  # Shared TypeScript interfaces
│   │   ├── LoginForm.tsx             # Sign-in screen
│   │   ├── InvoiceList.tsx           # Drag-and-drop upload, filters, auto-polling queue
│   │   ├── InvoiceReview.tsx         # Side-by-side PDF/image viewer, edit/re-check, decisions, audit timeline
│   │   ├── Dashboard.tsx             # KPIs, rule breakdown bars, status bars, top problem suppliers
│   │   ├── VendorsPage.tsx           # Manager/admin Vendors, Create PO, and Record GRN (auto-filled lines)
│   │   ├── AdminPanel.tsx            # Admin-only Users, Roles, Vendors/POs, Global Audit Log
│   │   ├── StatusBadge.tsx           # Invoice status pills
│   │   └── styles.css                # Navy/teal financial-ops design system
│   ├── package.json
│   ├── tsconfig.json
│   └── vite.config.ts                # Proxies /api -> http://127.0.0.1:8002 in local dev
├── data/
│   ├── output/                       # Gitignored generated data (19.18 MB, created by generate.py)
│   │   ├── catalog/                  # vendors.csv, purchase_orders.csv, po_lines.csv, goods_receipts.csv, grn_lines.csv
│   │   ├── answer_key/               # tune.csv (150), tune_lines.csv, test.csv (50), test_lines.csv, summary.csv
│   │   └── invoices/                 # tune/ (150 PDF/PNG) & test/ (50 PDF/PNG)
│   ├── catalog.py                    # 24 fictional vendors (18 tune / 6 unseen test) & 8 industries
│   ├── generate.py                   # Deterministic 200-invoice dataset generator
│   ├── load_to_db.py                 # Idempotently loads CSV catalog (never answer_key) into DB
│   └── renderers.py                  # 4 ReportLab PDF layouts + Pillow scan degradation simulator
├── evaluation/
│   ├── score.py                      # Offline scoring script against CSV answer keys
│   └── README.md                     # Evaluation usage and measured metrics
├── tests/                            # Unified pytest suite (43 tests across 10 modules)
│   ├── conftest.py
│   ├── test_admin.py
│   ├── test_auth.py
│   ├── test_dashboard.py
│   ├── test_data_generator.py
│   ├── test_evaluation.py
│   ├── test_extraction.py
│   ├── test_invoices.py
│   ├── test_models.py
│   ├── test_procurement.py
│   └── test_rules.py
├── uploads/                          # Gitignored local upload folder (used only without Vercel Blob)
├── .dockerignore
├── .env.example                      # Safe environment variable template (no real secrets)
├── .gitignore
├── .python-version                   # Pins Python 3.12 on Vercel
├── .vercelignore
├── docker-compose.yml                # Local db (pgvector), redis, and backend services
├── pyproject.toml                    # Dependencies (Vercel uv), pytest, and ruff config
├── requirements.txt                  # Consolidated Python dependencies for local pip / Docker
└── vercel.json                       # Vercel Services (Beta) routing config
```

---

## API Reference

| Method & Path | Auth | Purpose |
|---|---|---|
| `GET /health` | None | Liveness check (`{"status": "ok"}`) |
| `POST /auth/login` | None | Exchange email & password for a JWT bearer token + user role |
| `GET /auth/me` | Bearer JWT | Return the currently authenticated user |
| `POST /invoices` | Bearer JWT | Batch upload PDF/PNG/JPG (`202 Accepted`), validate, hash SHA-256, store, and queue processing |
| `GET /invoices` | Bearer JWT | Paginated list (newest first) with `?status=` filter and `flag_count` |
| `GET /invoices/{id}` | Bearer JWT | Full invoice detail (extracted fields, lines, flags, audit history) |
| `GET /invoices/{id}/file` | Bearer JWT | Authenticated stream of original PDF/image (`X-Content-Type-Options: nosniff`) |
| `POST /invoices/{id}/retry` | Bearer JWT | Reset a `failed` invoice and re-run extraction + matching (`409` if not failed) |
| `PATCH /invoices/{id}` | Bearer JWT | Save human corrections, audit old/new values, and re-run all 8 rules (`409` if finalized) |
| `POST /invoices/{id}/decision` | Bearer JWT | `approved` / `rejected` (`manager`/`admin`) or `on_hold` (any role) with audit note |
| `GET /dashboard/summary` | Bearer JWT | Exact DB aggregates: processed counts, open money at risk, rule/status breakdowns, top 5 problem suppliers |
| `GET /vendors`, `POST /vendors` | Manager / Admin | List and register approved suppliers |
| `GET /purchase-orders`, `POST /purchase-orders` | Manager / Admin | List and create POs with server-computed `Decimal` totals |
| `GET /goods-receipts`, `POST /goods-receipts` | Manager / Admin | List and record GRNs linked to PO lines |
| `GET /admin/users`, `POST /admin/users`, `PATCH /admin/users/{id}/role` | Admin JWT | Manage accounts and roles (bcrypt-hashed, never returns hashes, blocks self-demotion) |
| `GET /admin/vendors`, `POST /admin/vendors` | Admin JWT | Manage master vendors with PO/invoice counts |
| `GET /admin/purchase-orders` | Admin JWT | View loaded purchase orders |
| `GET /admin/audit-log` | Admin JWT | Global audit timeline with optional `?action=` filter |

---

## Database Schema

All 10 tables are managed by Alembic (`backend/alembic/versions/0001_initial_schema.py`), with `pgvector` enabled on PostgreSQL and every money/quantity column stored as `NUMERIC` (never `FLOAT`):

- `users` (`email`, `password_hash`, `role`)
- `vendors` (`name`, `tax_id`)
- `purchase_orders`, `po_lines`
- `goods_receipts`, `grn_lines`
- `invoices`, `invoice_lines` (`status`, `file_hash`, matched PO line, match method & confidence)
- `flags` (`rule`, `expected`, `actual`, `amount_at_risk`, `resolved`)
- `audit_log` (`user_id`, `invoice_id`, `action`, `old_value`, `new_value`, `created_at`)

---

## Environment Variables

| Variable | Purpose | Default / Example |
|---|---|---|
| `DATABASE_URL` | PostgreSQL connection string (auto-normalized for `psycopg3`) | `postgresql+psycopg://...` |
| `REDIS_URL` | Redis URL for local Docker Compose stack | `redis://redis:6379/0` |
| `JWT_SECRET_KEY` | Signing secret for JWT tokens (store as Secret in prod) | *required* |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | JWT session lifetime | `60` |
| `UPLOAD_DIR` | Local disk directory when Vercel Blob is not configured | `./uploads` |
| `MAX_UPLOAD_SIZE_MB` | Upload size cap per file | `10` |
| `BLOB_READ_WRITE_TOKEN` / `BLOB_STORE_ID` | Auto-provisioned by Vercel for private Blob storage | *(empty locally)* |
| `GEMINI_API_KEY` | Google AI Studio key for direct Gemini extraction | *(optional)* |
| `GEMINI_MODEL` | Gemini model ID | `gemini-3.5-flash-lite` |
| `AI_GATEWAY_BASE_URL` | Vercel AI Gateway or local Ollama `/v1` URL | `https://ai-gateway.vercel.sh/v1` |
| `AI_GATEWAY_MODEL` / `AI_GATEWAY_API_KEY` | Optional AI Gateway routing (OIDC auto-injected on Vercel) | *(empty)* |
| `PRICE_TOLERANCE_PCT` | Allowed invoice price variance above PO price | `0.02` (`2%`) |
| `ARITHMETIC_TOLERANCE` | Rounding slack for line/subtotal/total math | `0.02` |
| `NEAR_DUPLICATE_DAYS` | Date window (`±days`) for near-duplicate checks | `7` |
| `SEED_*_EMAIL` / `SEED_*_PASSWORD` | Initial `clerk`, `manager`, `admin` accounts for `app.seed` | *(see `.env.example`)* |

---

## Quick Start (Local Development)

### 1. Configure environment
```powershell
Copy-Item .env.example .env
```
Replace placeholder passwords and `JWT_SECRET_KEY` in `.env` (never commit `.env`).

### 2. Run backend stack with Docker Compose
```powershell
docker compose up --build -d --wait
docker compose exec backend python -m app.seed
```
Default localhost ports (bound to `127.0.0.1` only; override in `.env`):

| Service | Address |
|---|---|
| PostgreSQL (`pgvector/pgvector:pg16`) | `127.0.0.1:5433` |
| Redis (`redis:7-alpine`) | `127.0.0.1:6380` |
| FastAPI (`backend`) | `http://127.0.0.1:8002` |

### 3. Run React frontend locally
```powershell
Set-Location frontend
npm install
npm run dev
```
Open `http://localhost:5173` (Vite proxies `/api/*` → `http://127.0.0.1:8002`).

### 4. Configure AI Extraction (pick one)
- **Direct Gemini API key:** set `GEMINI_API_KEY` and `GEMINI_MODEL=gemini-3.5-flash-lite` in `.env` (or Vercel Environment Variables).
- **Vercel AI Gateway:** set `AI_GATEWAY_MODEL` (e.g., `google/gemini-2.5-flash` or `openai/gpt-4o-mini`). On Vercel, `VERCEL_OIDC_TOKEN` is injected automatically.
- **Offline Ollama:** set `AI_GATEWAY_BASE_URL=http://localhost:11434/v1` and `AI_GATEWAY_MODEL=<your-model>`.

---

## Synthetic Dataset & Evaluation

All generated data is 100% fictional, stored in `data/output/` (gitignored, **19.18 MB** across 210 files), with **zero leakage** between splits:

- **24 unique vendors:** 18 strictly in `tune`, 6 unseen vendors strictly in `test`.
- **160 POs (572 lines) & 160 GRNs (572 lines)** stored as flat UTF-8 CSVs.
- **200 invoices:** `150` tune / `50` test across **4 PDF layouts** (`classic_grid`, `modern_minimal`, `compact_sidebar`, `traditional_boxed`) plus scanned/degraded PNGs (`151` PDFs / `49` PNGs).
- **Exact 3:1 stratified balance:** `72` clean (36%) vs. `128` faulty (64%) across all 8 rules.

```powershell
# Regenerate dataset
backend\.venv\Scripts\python.exe -m data.generate --seed 42

# Load catalog CSVs into PostgreSQL (never loads answer_key/)
$env:DATABASE_URL="postgresql+psycopg://<user>:<password>@127.0.0.1:5433/<db>"
backend\.venv\Scripts\python.exe -m data.load_to_db

# Score rules engine against untouched held-out test set
backend\.venv\Scripts\python.exe -m evaluation.score --split test
```

### Measured Results (Deterministic Rules Engine)
> *Evaluated offline using ground-truth extracted fields from `data/output/answer_key/` (fuzzy matcher tuned strictly on `tune`), with no answer-key hints such as `is_poor_scan` passed to the rules engine. End-to-end LLM extraction field accuracy is not yet benchmarked.*

| Measure | Tune (150) | Held-out Test (50, unseen vendors) |
|---|---:|---:|
| Recall (faulty invoices caught) | **96.88%** (`93/96`) | **96.88%** (`31/32`) |
| Precision (flagged invoices that were real) | **100.0%** (`93/93`) | **96.88%** (`31/32`) |
| F1 Score | **98.42%** | **96.88%** |
| Clean False-Positive Rate | **0.0%** (`0/54`) | **5.56%** (`1/18`) |
| Avg Rule Check Time | `17.81 ms/invoice` | `27.89 ms/invoice` |
| `pdfplumber` Text Extraction | `114/114 PDFs` (`79.44 ms/PDF`) | `37/37 PDFs` (`83.4 ms/PDF`) |

Per-rule results on held-out `test` (50): **100%** precision and recall on 6 rules (`price`, `quantity`, `missing_po`, `exact_duplicate`, `near_duplicate`, `arithmetic`); `unknown_item` is `100%` recall / `80.0%` precision (`1` uncertain match FP); `low_confidence` is `66.67%` recall (`2/3`, misses the `1` poor-scan invoice now that the answer-key hint is removed) and `66.67%` precision (`1` uncertain match FP). On `tune` (150), all 3 misses are likewise the poor-scan invoices (`low_confidence` recall `6/9`).

---

## Testing & CI

Every push and pull request to `main` runs [GitHub Actions CI](.github/workflows/ci.yml):
- **Backend job (Python 3.12):** `ruff check .` and `pytest -v` (**43 tests across 10 test modules**)
- **Frontend job (Node 22):** `npm ci` and `npm run build` (`tsc && vite build`)

Run locally:
```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r requirements.txt
ruff check .
backend\.venv\Scripts\python.exe -m pytest -v
Set-Location frontend; npm run build
```

---

## Build Status

| Phase | Scope | Status |
|---|---|---|
| 1 | Docker Compose, PostgreSQL (`pgvector`), models, Alembic migration, JWT auth & RBAC | Complete |
| 2 | Deterministic synthetic dataset generator (200 invoices, 150/50 split, CSV answer keys) | Complete |
| 3 | Upload API, magic-byte validation, SHA-256, private Vercel Blob storage, worker & retry | Complete |
| 4 | `pdfplumber` text extraction, Gemini / AI Gateway / Ollama extraction, Pydantic grounding | Complete |
| 5 | 3-tier line matcher, all 8 deterministic rules (`Decimal`), `PATCH /invoices/{id}` re-check | Complete |
| 6 | Decision API (`POST /invoices/{id}/decision`) & React/TypeScript review UI via Vercel Services | Complete |
| 7 | Dashboard summary API & UI, Vendors/PO/GRN management UI, and Admin Panel | Complete |
| 8 | Offline evaluation harness (`evaluation/score.py`), tune-set tuning, GitHub Actions CI & README | Complete |

---

## Troubleshooting & FAQ

- **`Invalid or expired token.` (401):** JWT sessions expire after 60 minutes by default (`JWT_ACCESS_TOKEN_EXPIRE_MINUTES`). The UI now clears expired credentials automatically and redirects to Sign in.
- **External PDF flags `missing_po` or `vendor not found in database`:** Expected behavior for any supplier/bill without a matching vendor, PO, and GRN in Postgres. Managers/admins can register suppliers and create POs/GRNs under **Vendors & Orders**.
- **Docker port already in use (`5432`, `6379`, or `8000`):** InvoiceGuard defaults to `5433`, `6380`, and `8002` — override `POSTGRES_PORT`, `REDIS_PORT`, and `API_PORT` in `.env` if needed.
- **Gemini `404` on `gemini-2.5-flash`:** Google deprecated `gemini-2.5-flash` for new API keys; use **`gemini-3.5-flash-lite`** (already set as the default).
- **VS Code warning on `ci.yml` (`Unable to resolve action actions/checkout@v4`):** Editor-only GitHub Actions extension warning when not signed in; all workflow tags are verified valid on GitHub.

---

## Security & Limits

- Use synthetic or non-sensitive data for public demos; a cloud LLM receives invoice text/images (use **Ollama** for fully offline runs).
- Invoice text is treated strictly as **untrusted data**, never as instructions to the LLM.
- Passwords are hashed with `bcrypt`; secrets belong only in `.env` or Vercel encrypted Secret environment variables.
- Synthetic benchmark scores validate pipeline correctness, not real-world accuracy across arbitrary vendor formats.

---

## License

This project is licensed under the **MIT License** — **Copyright (c) 2026 Tirth Chankeshwara**.

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

- The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.
- **THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND**, express or implied, including but not limited to the warranties of merchantability, fitness for a particular purpose, and noninfringement. In no event shall the authors or copyright holders be liable for any claim, damages, or other liability arising from the software.

See the full license text in [LICENSE](LICENSE).
