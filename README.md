# InvoiceGuard: AI-Assisted Invoice Verification Platform

InvoiceGuard reads supplier invoices, compares them against the **Purchase Order (PO)** and **Goods Receipt Note (GRN)** (**3-way matching**), flags discrepancies with money at risk, and lets a human approve, reject, or hold each invoice with a full audit trail.

> **Core rule:** AI reads and suggests. Code calculates. A human decides.

Live Phase 1 API deployment (Vercel Services Beta + Neon Postgres `pgvector`, protected by Vercel Authentication): **https://invoiceguard-rho.vercel.app** (`/health`, `/docs`, `/auth/login`). See [INVOICEGUARD_PROJECT_REPORT.md](INVOICEGUARD_PROJECT_REPORT.md) for the original blueprint.

---

## Current Status

| Phase | Scope | Status |
|---|---|---|
| 1 | Docker Compose, PostgreSQL (`pgvector`), Redis, SQLAlchemy models, Alembic migration, JWT login & roles | Complete |
| 2 | Synthetic data generator: 200 unique invoices (150 tune / 50 unseen held-out test) with answer key | Complete |
| 3 | Invoice upload API (`POST /invoices`) and Redis + Celery background worker | Planned |
| 4 | Text extraction (`pdfplumber` / Tesseract OCR) and LLM structured extraction + Pydantic validation | Planned |
| 5 | Deterministic 3-way matching (`exact → fuzzy → pgvector embeddings`) and all 8 rules + unit tests | Planned |
| 6 | React + TypeScript review UI (side-by-side document & fields, decisions, audit log) | Planned |
| 7 | Dashboard summary (`GET /dashboard/summary`) | Planned |
| 8 | Evaluation scoring script, CI checks, and final benchmark report | Planned |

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
│   │   ├── api/                      # FastAPI routers (auth.py)
│   │   ├── core/                     # Config, DB session, JWT & bcrypt security
│   │   ├── models/                   # SQLAlchemy ORM models (10 core tables)
│   │   ├── rules/                    # Phase 5: deterministic 3-way matching rules
│   │   ├── schemas/                  # Pydantic request/response schemas (auth.py)
│   │   ├── services/                 # Phase 3-5: storage, OCR, LLM, matching services
│   │   ├── workers/                  # Phase 3+: Celery worker tasks
│   │   ├── main.py                   # FastAPI entrypoint
│   │   └── seed.py                   # Idempotent dev user seeder
│   ├── tests/                        # Backend pytest suite (models, auth)
│   ├── alembic.ini
│   └── Dockerfile                    # Python 3.12 container (uses root requirements.txt)
├── data_generator/
│   ├── output/                       # Gitignored generated data (created by generate.py)
│   │   ├── answer_key/               # tune.csv (150), tune_lines.csv, test.csv (50), test_lines.csv, summary.csv
│   │   ├── catalog/                  # vendors.csv, purchase_orders.csv, po_lines.csv, goods_receipts.csv, grn_lines.csv
│   │   └── invoices/                 # tune/ (150 files) & test/ (50 files)
│   ├── catalog.py                    # 24 fictional vendors (18 tune / 6 unseen test) & items
│   ├── generate.py                   # Deterministic 200-invoice dataset generator (PDF/PNG + CSV)
│   ├── load_to_db.py                 # Loads CSV catalog (never answer_key) into DB
│   └── renderers.py                  # 4 PDF layouts (ReportLab) + scan simulator (Pillow)
├── evaluation/                       # Phase 8: scoring scripts against answer key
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
├── vercel.json                       # Vercel Services (Beta) deployment config
└── INVOICEGUARD_PROJECT_REPORT.md    # Original project specification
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

### 3. Seed local test accounts
```powershell
docker compose exec backend python -m app.seed
```
Creates the `clerk`, `manager`, and `admin` users configured via `SEED_*` variables in `.env` (idempotent).

### 4. Open API docs
- Health check: `http://127.0.0.1:8002/health`
- Interactive Swagger docs: `http://127.0.0.1:8002/docs`

---

## Implemented API Endpoints (Phase 1)

| Method & Path | Auth | Purpose |
|---|---|---|
| `GET /health` | None | Liveness check (`{"status": "ok"}`) |
| `POST /auth/login` | None | Exchange email & password for a JWT bearer token + user role |
| `GET /auth/me` | Bearer JWT | Return the currently authenticated user |

### Planned Endpoints (Phases 3–7)
- `POST /invoices` — upload invoice files
- `GET /invoices`, `GET /invoices/{id}` — list and inspect invoices
- `PATCH /invoices/{id}` — correct extracted fields and re-run checks
- `POST /invoices/{id}/decision` — approve, reject, or put on hold (audited)
- `GET /dashboard/summary` — aggregate metrics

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

All generated data is 100% fictional, stored in `data_generator/output/` (gitignored, **19.18 MB** total across 210 files — CSVs are ~0.24 MB combined), and split with **zero leakage** between tuning and held-out test sets:

- **24 unique vendors:** 18 strictly in `tune`, 6 unseen vendors strictly in `test`.
- **160 POs (572 lines) & 160 GRNs (572 lines)** with disjoint numbers and duplicate families.
- **200 invoices:** `150` tune (`14.00 MB`) / `50` test (`4.94 MB`) across **4 PDF layouts** (`classic_grid`, `modern_minimal`, `compact_sidebar`, `traditional_boxed`) plus scanned PNGs (`151` PDFs / `49` PNGs, including `4` heavily degraded poor scans).
- **Stratified balance (exact 3:1 tune:test):** `72` clean (36%) vs. `128` faulty (64%) across all 8 rules — `price` (24), `quantity` (20), `unknown_item` (16), `missing_po` (16), `arithmetic` (16), `exact_duplicate` (12), `near_duplicate` (12), and `low_confidence` (12).
  *(Faulty bills are intentionally over-represented relative to real AP so every rule has measurable recall in 200 documents; Phase 8 will also track false-positive rate on clean invoices separately.)*

**Output format:** All structured tables are flat UTF-8 **CSVs** (`catalog/*.csv` for DB loading, `answer_key/*.csv` for Phase 8 scoring only — never loaded into the database).

### Regenerate dataset
```powershell
backend\.venv\Scripts\python.exe -m data_generator.generate --seed 42
```

### Load catalog (vendors, POs, GRNs) from CSV into PostgreSQL
```powershell
$env:DATABASE_URL="postgresql+psycopg://<user>:<password>@127.0.0.1:5433/<db>"
backend\.venv\Scripts\python.exe -m data_generator.load_to_db
```
(`load_to_db.py` never loads `answer_key/` CSV files into the database.)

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
