# Architecture, Workflow & Troubleshooting

Back to [README](../README.md) · See also [API & Schema](api-and-schema.md) · [Evaluation](../evaluation/README.md)

---

## End-to-End Workflow

```mermaid
flowchart TD
    A["User uploads PDF / PNG / JPG"] --> B["Validate limits, extension, size, magic bytes + SHA-256"]
    B --> C["Store in Private Vercel Blob (or local uploads/)"]
    C --> D["Save invoice (status: uploaded) + audit_log"]
    D --> E["Background worker (status: processing)"]
    E --> F{"PDF with text layer?"}
    F -- "Yes" --> G["pdfplumber text extraction"]
    F -- "No (scan/image)" --> H["Base64 image for Vision LLM + flag manual verification"]
    G --> I["LLM extracts JSON (fenced as untrusted data)"]
    H --> I
    I --> J["Pydantic Decimal validation + header & line grounding"]
    J --> K["Match Vendor & PO (or PO-{invoice_number} fallback)"]
    K --> L["Line match: exact code -> fuzzy text"]
    L --> M["Run all 8 deterministic rules (earlier active uploads only)"]
    M --> N["status: needs_review (or failed + Retry button)"]
    N --> O["Human reviews PDF side-by-side"]
    O --> P{"Edit fields?"}
    P -- "Yes" --> Q["PATCH /invoices/{id} -> audit + re-run 8 rules"]
    Q --> O
    P -- "No" --> R["Decision: Hold / Approve / Reject (audited)"]
    R --> S["Dashboard aggregates updated (deduplicated per invoice)"]
```

---

## Upload-to-Review Sequence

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

---

## Invoice State Machine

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

## Deployment Layout

### Production (Vercel Services Beta)
```text
Browser (React 19 + TypeScript + Vite SPA at /)
    │
    └── /api/* ──► FastAPI Serverless Service (Python 3.12)
                      ├── Neon Postgres               [10 tables, NUMERIC money]
                      ├── Private Vercel Blob         [invoiceguard-uploads]
                      ├── Gemini 3.5 Flash Lite       [or Vercel AI Gateway / Ollama]
                      └── pdfplumber + 8-rule engine  [Decimal math, ~18-28 ms/invoice]
```

### Local Development (Docker Compose)
```text
Vite Dev Server (:5173) ──► FastAPI (:8002) ──► PostgreSQL (:5433)
                                            └── Local uploads/ folder
```

Background processing runs via FastAPI `BackgroundTasks` (or optional Vercel Queues push mode when `USE_VERCEL_QUEUE=true`).

---

## Project Structure

```text
InvoiceGuard-AI-Assisted-Invoice-Verification-Platform/
├── .github/workflows/ci.yml    # CI: ruff + pytest (SQLite), Alembic + pytest (Postgres), frontend build
├── backend/
│   ├── alembic/                # Database migrations (0001_initial_schema.py)
│   ├── app/
│   │   ├── api/                # auth, invoices, dashboard, vendors, procurement, admin
│   │   ├── core/               # config, database, security, rate_limit
│   │   ├── models/             # SQLAlchemy ORM models (10 tables)
│   │   ├── rules/              # matching.py (exact -> fuzzy) & engine.py (8 rules)
│   │   ├── schemas/            # Pydantic v2 schemas
│   │   ├── services/           # storage (Blob/local), queue, extraction (pdfplumber + LLM)
│   │   ├── workers/            # invoice_worker.py (BackgroundTasks / optional Vercel Queues)
│   │   ├── main.py             # FastAPI entrypoint + prod JWT secret guard
│   │   └── seed.py             # Idempotent dev user seeder from .env
│   └── Dockerfile
├── frontend/                   # React 19 + TypeScript + Vite SPA
├── data/                       # Deterministic synthetic generator & CSV catalog loader
├── evaluation/                 # score.py (offline rules) & score_e2e.py (live AI pipeline)
├── docs/                       # api-and-schema.md & architecture.md
├── tests/                      # 53 pytest tests across 11 modules
├── docker-compose.yml          # PostgreSQL + FastAPI backend
├── pyproject.toml              # Dependencies (Vercel uv), pytest, ruff
├── requirements.txt            # Local pip / Docker dependencies
└── vercel.json                 # Vercel Services (Beta) routing
```

---

## Build Status

| Phase | Scope | Status |
|---|---|---|
| 1 | Docker Compose, PostgreSQL, models, Alembic migration, JWT auth & RBAC | Complete |
| 2 | Synthetic dataset generator (200 invoices, 150/50 split, CSV answer keys) | Complete |
| 3 | Upload API, magic-byte validation, SHA-256, private Vercel Blob storage, worker & retry | Complete |
| 4 | `pdfplumber` text extraction, Gemini / AI Gateway / Ollama extraction, Pydantic grounding | Complete |
| 5 | Line matcher (`exact_code` → `fuzzy`), 8 deterministic rules (`Decimal`), `PATCH /invoices/{id}` | Complete |
| 6 | Decision API & React/TypeScript review UI via Vercel Services | Complete |
| 7 | Dashboard summary API & UI, Vendors/PO/GRN management UI, and Admin Panel | Complete |
| 8 | Offline & E2E evaluation harnesses, security hardening, Postgres CI job & docs | Complete |

---

## Troubleshooting & FAQ

- **`Invalid or expired token.` (401):** JWT sessions expire after 60 minutes by default (`JWT_ACCESS_TOKEN_EXPIRE_MINUTES`). The UI automatically clears expired credentials and redirects to Sign in.
- **External PDF flags `missing_po` or `vendor not found in database`:** Expected for any supplier/bill without a matching vendor, PO, and GRN in Postgres. Managers/admins can register suppliers and create POs/GRNs under **Vendors & Orders**.
- **Docker port already in use (`5432` or `8000`):** InvoiceGuard defaults to `5433` and `8002` — override `POSTGRES_PORT` and `API_PORT` in `.env`.
- **Gemini `404` on `gemini-2.5-flash`:** Deprecated for new API keys; use **`gemini-3.5-flash-lite`** (default).
- **Production startup error on `JWT_SECRET_KEY`:** Intentional guard — set a strong non-default `JWT_SECRET_KEY` when `APP_ENV=production`, `VERCEL_ENV=production`, or `VERCEL=1`.
