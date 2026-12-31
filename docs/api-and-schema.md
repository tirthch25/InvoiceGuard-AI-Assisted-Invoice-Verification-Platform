# API Reference, Database Schema & Configuration

Back to [README](../README.md) · See also [Architecture & Workflow](architecture.md) · [Evaluation](../evaluation/README.md)

---

## API Reference

| Method & Path | Auth | Purpose |
|---|---|---|
| `GET /health` | None | Liveness check (`{"status": "ok"}`) |
| `POST /auth/login` | None | Exchange email & password for a JWT bearer token + user role (rate-limited; returns `429` + `Retry-After` on repeated failures) |
| `GET /auth/me` | Bearer JWT | Return the currently authenticated user |
| `POST /invoices` | Bearer JWT | Batch upload PDF/PNG/JPG (`202 Accepted`), validate, hash SHA-256, store, and queue processing (capped by `MAX_FILES_PER_UPLOAD` and `MAX_UPLOADS_PER_USER_PER_DAY`) |
| `GET /invoices` | Bearer JWT | Paginated list (newest first) with `?status=` filter and `flag_count` |
| `GET /invoices/{id}` | Bearer JWT | Full invoice detail (extracted fields, lines, flags, audit history) |
| `GET /invoices/{id}/file` | Bearer JWT | Authenticated stream of original PDF/image (`X-Content-Type-Options: nosniff`) |
| `POST /invoices/{id}/retry` | Bearer JWT | Reset a `failed` invoice and re-run extraction + matching (`409` if not failed) |
| `PATCH /invoices/{id}` | Bearer JWT | Save human corrections, audit old/new values, and re-run all 8 rules (`409` if finalized) |
| `POST /invoices/{id}/decision` | Bearer JWT | `approved` / `rejected` (`manager`/`admin`) or `on_hold` (any role) with audit note |
| `GET /dashboard/summary` | Bearer JWT | Aggregate counts, **per-invoice deduplicated** open money at risk, **overlapping** per-rule breakdown, status breakdown, and top 5 problem suppliers |
| `GET /vendors`, `POST /vendors` | Manager / Admin | List and register approved suppliers |
| `GET /purchase-orders`, `POST /purchase-orders` | Manager / Admin | List and create POs with server-computed `Decimal` totals |
| `GET /goods-receipts`, `POST /goods-receipts` | Manager / Admin | List and record GRNs linked to PO lines |
| `GET /admin/users`, `POST /admin/users`, `PATCH /admin/users/{id}/role` | Admin JWT | Manage accounts and roles (bcrypt-hashed, never returns hashes, blocks self-demotion) |
| `GET /admin/vendors`, `POST /admin/vendors` | Admin JWT | Manage master vendors with PO/invoice counts |
| `GET /admin/purchase-orders` | Admin JWT | View loaded purchase orders |
| `GET /admin/audit-log` | Admin JWT | Global audit timeline with optional `?action=` filter |

---

## Database Schema

All 10 tables are managed by Alembic (`backend/alembic/versions/0001_initial_schema.py`), with every money/quantity column stored as `NUMERIC` (never `FLOAT`):

- `users` (`email`, `password_hash`, `role`)
- `vendors` (`name`, `tax_id`)
- `purchase_orders`, `po_lines`
- `goods_receipts`, `grn_lines`
- `invoices`, `invoice_lines` (`status`, `file_hash`, matched PO line, match method & confidence)
- `flags` (`rule`, `expected`, `actual`, `amount_at_risk`, `resolved`)
- `audit_log` (`user_id`, `invoice_id`, `action`, `old_value`, `new_value`, `created_at`)

*(Note: `0001_initial_schema.py` runs `CREATE EXTENSION IF NOT EXISTS vector` on PostgreSQL for historical compatibility, but no table stores vectors and the app does not run embedding queries.)*

---

## Roles & Permissions

| Role | Permissions |
|---|---|
| `clerk` | View Dashboard, upload invoices, inspect/edit extracted fields, re-run checks, place invoices **On Hold** |
| `manager` | All `clerk` permissions + **Approve** or **Reject** invoices + **Vendors & Orders** (register vendors, create POs, log GRNs) |
| `admin` | All `manager` permissions + **Admin Panel** (create users, change roles, inspect global audit log) |

No public self-signup is exposed — admins provision employee accounts inside the Admin Panel.

---

## The 8 Deterministic Verification Rules

| Rule | Flags When | Money at Risk |
|---|---|---|
| `exact_duplicate` | Earlier active invoice (by `created_at`, `id`; excludes `rejected` and `failed`) has same SHA-256 hash or same vendor + invoice number | Full invoice total |
| `near_duplicate` | Earlier active invoice has same vendor + same total within ±7 days (different invoice #) | Full invoice total |
| `missing_po` | No valid matching Purchase Order in the database | Full invoice total |
| `unknown_item` | An invoice line cannot be matched confidently to any PO line | Line total |
| `price` | Unit price exceeds PO unit price + tolerance (default `2%`) | `(invoice_price - po_price) × qty` |
| `quantity` | Cumulative billed qty across **earlier** active non-duplicate invoices + current invoice exceeds GRN received qty | `excess_qty × po_unit_price` |
| `arithmetic` | Line total, subtotal, or `subtotal + tax` differs by more than `$0.02` | Largest discrepancy |
| `low_confidence` | Vendor not found in DB, missing required field, ungrounded header/line value, uncertain match, or scanned document requiring manual verification | Full invoice total |

- **Line matching order:** exact normalized item code → fuzzy description (unit/plural/synonym normalization + token-sort ratio). *(An optional `embedding_fn` hook exists in `matching.py`, but is not wired in the worker or production.)*
- **Duplicate isolation:** flagged duplicates skip cumulative quantity checks so a duplicate bill is never double-counted as a quantity overbill.
- **Dashboard risk deduplication:** overall open money at risk and Top Problem Suppliers count each invoice once (largest flag when whole-invoice flags exist, else `min(invoice_total, sum_of_flags)`). Per-rule totals in **Flags by Rule** intentionally remain overlapping.

---

## Environment Variables

| Variable | Purpose | Default / Example |
|---|---|---|
| `DATABASE_URL` | PostgreSQL connection string (auto-normalized for `psycopg3`) | `postgresql+psycopg://...` |
| `APP_ENV` | Set `production` to enforce strict startup checks | `development` |
| `JWT_SECRET_KEY` | Signing secret for JWT tokens (default refused when `APP_ENV=production`, `VERCEL_ENV=production`, or `VERCEL=1`) | *required in prod* |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | JWT session lifetime | `60` |
| `UPLOAD_DIR` | Local disk directory when Vercel Blob is not configured | `./uploads` |
| `MAX_UPLOAD_SIZE_MB` | Upload size cap per file | `10` |
| `MAX_FILES_PER_UPLOAD` | Maximum files accepted per `POST /invoices` request | `5` |
| `MAX_UPLOADS_PER_USER_PER_DAY` | Per-user daily upload cap (UTC day, persisted in `audit_log`) | `20` |
| `LOGIN_RATE_LIMIT_MAX_ATTEMPTS` | Failed login attempts allowed per sliding window | `10` |
| `LOGIN_RATE_LIMIT_WINDOW_SECONDS` | Sliding window duration for login throttling | `300` |
| `BLOB_READ_WRITE_TOKEN` / `BLOB_STORE_ID` | Auto-provisioned by Vercel for private Blob storage | *(empty locally)* |
| `GEMINI_API_KEY` | Google AI Studio key for direct Gemini extraction | *(optional)* |
| `GEMINI_MODEL` | Gemini model ID | `gemini-3.5-flash-lite` |
| `AI_GATEWAY_BASE_URL` | Vercel AI Gateway or local Ollama `/v1` URL | `https://ai-gateway.vercel.sh/v1` |
| `AI_GATEWAY_MODEL` / `AI_GATEWAY_API_KEY` | Optional AI Gateway routing (OIDC auto-injected on Vercel) | *(empty)* |
| `PRICE_TOLERANCE_PCT` | Allowed invoice price variance above PO price | `0.02` (`2%`) |
| `ARITHMETIC_TOLERANCE` | Rounding slack for line/subtotal/total math | `0.02` |
| `NEAR_DUPLICATE_DAYS` | Date window (`±days`) for near-duplicate checks | `7` |
| `SEED_*_EMAIL` / `SEED_*_PASSWORD` | Initial `clerk`, `manager`, `admin` accounts for `app.seed` | *(see `.env.example`)* |
| `TEST_DATABASE_URL` | Optional PostgreSQL URL for running `pytest` against Alembic-migrated Postgres (CI) | *(empty = SQLite)* |
