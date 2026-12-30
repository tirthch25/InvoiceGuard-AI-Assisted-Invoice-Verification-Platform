# InvoiceGuard: AI-Assisted Invoice Verification Platform

InvoiceGuard reads supplier invoices, compares them against the **Purchase Order (PO)** and **Goods Receipt Note (GRN)** (**3-way matching**), flags discrepancies with money at risk, and lets a human approve, reject, or hold each invoice with a full audit trail.

> **Core rule:** AI reads and suggests. Code calculates. A human decides.

Live full-stack deployment (**Vercel Services Beta**: React/Vite UI at `/` + FastAPI at `/api/*` + Neon Postgres `pgvector` + private Vercel Blob `invoiceguard-uploads`): **https://invoiceguard-rho.vercel.app**.

### Public Demo Account (Synthetic Data Only)
- **Email:** `test@invoiceguard.local`
- **Password:** `test@ABC#`
- **Role:** `clerk` *(can view the Dashboard, upload invoices, inspect/edit fields & re-check rules, and place invoices on hold — cannot approve/reject or access the Admin Panel)*
- **Sample invoices to try:** Download test PDFs from [High-Quality OCR-Ready Invoice PDFs (Kaggle)](https://www.kaggle.com/datasets/devp1866/high-quality-ocr-ready-invoice-pdfs) and upload them on the **Invoices** page. *(External invoices are expected to flag `missing_po` and `vendor not found in database` unless you add a matching vendor/PO first.)*

> Note: This demo account is for fictional synthetic data only. Make sure Deployment Protection / Vercel Authentication is turned off in your Vercel project settings if you want external visitors to open the site without signing into Vercel.

### Roles (Positions)
| Role | Permissions |
|---|---|
| `clerk` | View Dashboard, upload invoices, inspect/edit extracted fields, re-run checks, place invoices on hold |
| `manager` | All `clerk` permissions + **Approve** or **Reject** invoices + **Vendors & Orders** (register vendors, create POs, log GRNs) |
| `admin` | All `manager` permissions + **Admin Panel** (create users, change roles, add vendors, view POs & global audit log) |

---

## Current Status

| Phase | Scope | Status |
|---|---|---|
| 1 | Docker Compose, PostgreSQL (`pgvector`), Redis, SQLAlchemy models, Alembic migration, JWT login & roles | Complete |
| 2 | Synthetic data generator: 200 unique invoices (150 tune / 50 unseen held-out test) with answer key | Complete |
| 3 | Invoice upload API (`POST /invoices`), list/detail/file/retry, private Vercel Blob storage, and background worker (`uploaded → processing → needs_review / failed`) | Complete |
| 4 | Text extraction (`pdfplumber`), Vercel AI Gateway / Ollama vision & structured extraction, Pydantic `Decimal` validation, prompt-injection fencing, and source-text grounding checks | Complete |
| 5 | Deterministic 3-way matching (`exact → fuzzy → embedding` hook), all 8 rules (`Decimal` math), unit tests, and `PATCH /invoices/{id}` correction + re-check | Complete |
| 6 | Decision API (`POST /invoices/{id}/decision`, RBAC + audit trail) and React + TypeScript review UI (login, upload queue, side-by-side document viewer, field correction, flags, decisions, audit history) deployed together via Vercel Services (Beta) | Complete |
| 7 | Dashboard summary API (`GET /dashboard/summary`), live React Dashboard, and admin-only **Admin Panel** (users, roles, vendors, POs, global audit log) | Complete |
| 8 | Evaluation scoring harness (`evaluation/score.py`), measured held-out results, GitHub Actions CI workflow (`.github/workflows/ci.yml`), and complete README | Complete |

---

## Architecture

```text
React UI (Phase 6) -> FastAPI -> PostgreSQL (+ pgvector)
                        |
                      Redis queue -> Celery worker (Phase 3+)
                                     1. read text / OCR
                                     2. LLM extracts fields (Ollama / API)
                                     3. validate with Pydantic
                                     4. match PO and GRN
                                     5. run deterministic rules, create flags
```

All money and quantity values are stored as PostgreSQL `NUMERIC` (Python `Decimal`), never `FLOAT`.

---

## Project Structure

```text
InvoiceGuard-AI-Assisted-Invoice-Verification-Platform/
├── backend/
│   ├── alembic/                      # Database migration config & versions
│   │   └── versions/
│   │       └── 0001_initial_schema.py
│   ├── app/
│   │   ├── api/                      # FastAPI routers (auth.py, invoices.py, dashboard.py, vendors.py, procurement.py, admin.py)
│   │   ├── core/                     # Config, DB session, JWT & bcrypt security
│   │   ├── models/                   # SQLAlchemy ORM models (10 core tables)
│   │   ├── rules/                    # 3-way matching (matching.py) & 8 deterministic rules (engine.py)
│   │   ├── schemas/                  # Pydantic schemas (auth.py, invoice.py, extraction.py, dashboard.py, procurement.py, admin.py)
│   │   ├── services/                 # Storage (local / private Vercel Blob), queue dispatch, extraction (pdfplumber + AI Gateway)
│   │   ├── workers/                  # Invoice processing lifecycle & Vercel Queues subscriber
│   │   ├── main.py                   # FastAPI entrypoint
│   │   └── seed.py                   # Idempotent dev user seeder
│   ├── tests/                        # Backend pytest suite (models, auth)
│   ├── alembic.ini
│   └── Dockerfile                    # Python 3.12 container (uses root requirements.txt)
├── data/
│   ├── output/                       # Gitignored generated data (created by generate.py)
│   │   ├── answer_key/               # tune.csv (150), tune_lines.csv, test.csv (50), test_lines.csv, summary.csv
│   │   ├── catalog/                  # vendors.csv, purchase_orders.csv, po_lines.csv, goods_receipts.csv, grn_lines.csv
│   │   └── invoices/                 # tune/ (150 files) & test/ (50 files)
│   ├── catalog.py                    # 24 fictional vendors (18 tune / 6 unseen test) & items
│   ├── generate.py                   # Deterministic 200-invoice dataset generator (PDF/PNG + CSV)
│   ├── load_to_db.py                 # Loads CSV catalog (never answer_key) into DB
│   └── renderers.py                  # 4 PDF layouts (ReportLab) + scan simulator (Pillow)
├── evaluation/                       # Scoring harness (score.py) against CSV answer keys
├── .github/workflows/                # GitHub Actions CI (ruff, pytest, tsc + vite build)
├── frontend/                         # Phase 6: React + TypeScript web interface
│   └── src/
├── tests/                            # All pytest tests (auth, models, data generator)
├── uploads/                          # Gitignored local folder for uploaded invoices
├── .dockerignore
├── .env.example                      # Safe template for local environment variables
├── .gitignore
├── .python-version                   # Pins Python 3.12 on Vercel
├── .vercelignore
├── docker-compose.yml                # Local db (pgvector), redis, and backend services
├── pyproject.toml                    # Project dependencies (Vercel uv), pytest, and ruff config
├── requirements.txt                  # Single Python requirements file for local pip / Docker
└── vercel.json                       # Vercel Services (Beta) deployment config
```

---

## Local Quick Start (Docker)

### Prerequisites
- Docker Desktop running locally
- Python 3.12+ (optional, for running tests/generator outside Docker)

### 1. Create your local `.env`
```powershell
Copy-Item .env.example .env
```
Edit `.env` to replace the placeholder passwords and `JWT_SECRET_KEY`. Never commit `.env`.

### 2. Start services
```powershell
docker compose up --build -d --wait
```
Default local host ports (bound to `127.0.0.1` only):

| Service | Host URL / Port | Container Port |
|---|---|---|
| PostgreSQL (`pgvector/pgvector:pg16`) | `127.0.0.1:5433` | `5432` |
| Redis (`redis:7-alpine`) | `127.0.0.1:6380` | `6379` |
| FastAPI (`backend`) | `http://127.0.0.1:8002` | `8000` |

Override ports in `.env` (`POSTGRES_PORT`, `REDIS_PORT`, `API_PORT`) if any conflict with other local apps.

### AI Extraction Env Vars (Optional until enabled)
- **Option 1 (direct Gemini API key):** set `GEMINI_API_KEY` (from Google AI Studio) and `GEMINI_MODEL=gemini-3.5-flash-lite` in `.env` (or in Vercel Environment Variables as a Secret).
- **Option 2 (Vercel AI Gateway):** set `AI_GATEWAY_MODEL` (e.g., `google/gemini-2.5-flash` or `openai/gpt-4o-mini`). On Vercel, OIDC authentication (`VERCEL_OIDC_TOKEN`) is injected automatically.
- **Option 3 (offline local Ollama):** set `AI_GATEWAY_BASE_URL=http://localhost:11434/v1` and `AI_GATEWAY_MODEL=<your-ollama-model>`.

### 3. Seed local test accounts
```powershell
docker compose exec backend python -m app.seed
```
Creates the `clerk`, `manager`, and `admin` users configured via `SEED_*` variables in `.env` (idempotent).

### 4. Open API docs
- Health check: `http://127.0.0.1:8002/health`
- Interactive Swagger docs: `http://127.0.0.1:8002/docs`

---

## Implemented API Endpoints (Phases 1–3)

| Method & Path | Auth | Purpose |
|---|---|---|
| `GET /health` | None | Liveness check (`{"status": "ok"}`) |
| `POST /auth/login` | None | Exchange email & password for a JWT bearer token + user role |
| `GET /auth/me` | Bearer JWT | Return the currently authenticated user |
| `POST /invoices` | Bearer JWT | Upload one or more PDF/PNG/JPG invoices (`202 Accepted`), validate magic bytes/size, hash SHA-256, store in private Vercel Blob or local disk, queue processing |
| `GET /invoices` | Bearer JWT | Paginated list of invoices (newest first) with `?status=` filter and `flag_count` |
| `GET /invoices/{id}` | Bearer JWT | Full invoice details including line items, flags, and audit history |
| `GET /invoices/{id}/file` | Bearer JWT | Stream the stored original PDF/image securely (`X-Content-Type-Options: nosniff`; never exposes a public Blob URL) |
| `POST /invoices/{id}/retry` | Bearer JWT | Reset a `failed` invoice to `uploaded` and re-enqueue processing (`409` if not failed) |
| `PATCH /invoices/{id}` | Bearer JWT | Correct extracted fields/lines, audit old/new values, and immediately re-run all 8 rules (`409` if approved/rejected) |
| `POST /invoices/{id}/decision` | Bearer JWT | Record `approved` / `rejected` (manager/admin) or `on_hold` (any role) with optional note and audit entry |
| `GET /dashboard/summary` | Bearer JWT | Exact DB aggregates: processed counts, open money at risk, rule breakdown, status distribution, and top 5 problem suppliers |
| `GET /vendors`, `POST /vendors` | Manager / Admin | List and register approved vendors so future invoices link automatically |
| `GET /purchase-orders`, `POST /purchase-orders` | Manager / Admin | List and create POs with server-computed `Decimal` line/order totals |
| `GET /goods-receipts`, `POST /goods-receipts` | Manager / Admin | List and record Goods Receipt Notes (GRNs) linked to PO lines |
| `GET /admin/users`, `POST /admin/users`, `PATCH /admin/users/{id}/role` | Admin JWT | List/create users (bcrypt-hashed, never returns hashes) and update roles (blocks self-demotion) |
| `GET /admin/vendors`, `POST /admin/vendors` | Admin JWT | List vendors with PO/invoice counts and add master vendor records |
| `GET /admin/purchase-orders` | Admin JWT | List loaded purchase orders with vendor names and line counts |
| `GET /admin/audit-log` | Admin JWT | Global audit timeline across all users/invoices with optional `?action=` filter |

---

## Database Schema

All 10 tables are managed by Alembic (`backend/alembic/versions/0001_initial_schema.py`), with the PostgreSQL `pgvector` extension enabled:

- `users` (`email`, `password_hash`, `role`: `clerk` | `manager` | `admin`)
- `vendors` (`name`, `tax_id`)
- `purchase_orders`, `po_lines` (`NUMERIC` quantities and unit/line prices)
- `goods_receipts`, `grn_lines` (`NUMERIC` received quantities)
- `invoices`, `invoice_lines` (`status`, `file_hash`, `NUMERIC` amounts)
- `flags` (`rule`, `expected`, `actual`, `amount_at_risk` as `NUMERIC`)
- `audit_log` (`user_id`, `invoice_id`, `action`, `old_value`, `new_value`, `created_at`)

Invoice statuses: `uploaded` → `processing` → `needs_review` → `approved` / `rejected` / `on_hold` (or `failed` for retryable jobs).

---

## Synthetic Dataset (Phase 2)

All generated data is 100% fictional, stored in `data/output/` (gitignored, **19.18 MB** total across 210 files — CSVs are ~0.24 MB combined), and split with **zero leakage** between tuning and held-out test sets:

- **24 unique vendors:** 18 strictly in `tune`, 6 unseen vendors strictly in `test`.
- **160 POs (572 lines) & 160 GRNs (572 lines)** with disjoint numbers and duplicate families.
- **200 invoices:** `150` tune (`14.00 MB`) / `50` test (`4.94 MB`) across **4 PDF layouts** (`classic_grid`, `modern_minimal`, `compact_sidebar`, `traditional_boxed`) plus scanned PNGs (`151` PDFs / `49` PNGs, including `4` heavily degraded poor scans).
- **Stratified balance (exact 3:1 tune:test):** `72` clean (36%) vs. `128` faulty (64%) across all 8 rules — `price` (24), `quantity` (20), `unknown_item` (16), `missing_po` (16), `arithmetic` (16), `exact_duplicate` (12), `near_duplicate` (12), and `low_confidence` (12).
  *(Faulty bills are intentionally over-represented relative to real AP so every rule has measurable recall in 200 documents; Phase 8 will also track false-positive rate on clean invoices separately.)*

**Output format:** All structured tables are flat UTF-8 **CSVs** (`catalog/*.csv` for DB loading, `answer_key/*.csv` for Phase 8 scoring only — never loaded into the database).

### Regenerate dataset
```powershell
backend\.venv\Scripts\python.exe -m data.generate --seed 42
```

### Load catalog (vendors, POs, GRNs) from CSV into PostgreSQL
```powershell
$env:DATABASE_URL="postgresql+psycopg://<user>:<password>@127.0.0.1:5433/<db>"
backend\.venv\Scripts\python.exe -m data.load_to_db
```
(`load_to_db.py` never loads `answer_key/` CSV files into the database.)

---

## Measured Results (Deterministic Rules Engine)

Evaluated with `backend\.venv\Scripts\python.exe -m evaluation.score --split test` against the **untouched 50-invoice held-out split** from 6 unseen vendors (fuzzy matcher tuned strictly on `tune`).

> **Scope note:** Rule precision/recall below are measured using **ground-truth extracted fields** from `data/output/answer_key/`. End-to-end LLM extraction field accuracy is not yet measured because `AI_GATEWAY_MODEL` is left disabled until you opt into live API spend.

| Measure | Tune (150) | Held-out Test (50, unseen vendors) |
|---|---:|---:|
| Recall (faulty invoices caught) | **100.0%** (`96/96`) | **100.0%** (`32/32`) |
| Precision (flagged invoices that were real) | **100.0%** (`96/96`) | **96.97%** (`32/33`) |
| F1 Score | **100.0%** | **98.46%** |
| Clean False-Positive Rate | **0.0%** (`0/54`) | **5.56%** (`1/18`) |
| Avg Rule Check Time | `6.72 ms/invoice` | `12.93 ms/invoice` |
| `pdfplumber` Text Extraction | `114/114 PDFs` (`22.47 ms/PDF`) | `37/37 PDFs` (`23.36 ms/PDF`) |

Per-rule recall on held-out `test` (50): **100%** across all 8 rules (`price`, `quantity`, `unknown_item`, `missing_po`, `exact_duplicate`, `near_duplicate`, `arithmetic`, `low_confidence`); precision **100%** on 6 rules, `80.0%` on `unknown_item` (`1` uncertain match FP), and `75.0%` on `low_confidence` (`1` uncertain match FP).

---

## Development, Tests & Linting

Create a local virtual environment and install all Python dependencies from the single root file:

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Run the unified test suite (backend + data generator) and linter from the repo root:

```powershell
backend\.venv\Scripts\python.exe -m pytest
ruff check .
```

---

## Security & Limits
- Local-only setup; do not deploy with default dev settings.
- Use fictional data only — a cloud LLM receives invoice text; prefer **Ollama** to stay completely offline.
- Invoice text is untrusted **data**, never instructions to an LLM.
- Passwords are hashed with `bcrypt`; secrets belong only in `.env`.
- Synthetic invoices validate pipeline behavior, not real-world accuracy.

---

## License
See [LICENSE](LICENSE).
