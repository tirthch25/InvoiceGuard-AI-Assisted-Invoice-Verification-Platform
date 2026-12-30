# InvoiceGuard: AI-Assisted Invoice Verification Platform

## 1. Summary
Companies pay wrong invoices: higher prices than agreed, goods never delivered, or the same bill twice. InvoiceGuard reads supplier invoices, compares them with the **purchase order (PO)** and **goods receipt (GRN)**, flags problems, and lets a person approve or reject. This is called **3-way matching**.

**Core rule:** AI reads and suggests. Code calculates. A human decides.

## 2. Final outcome
A local web app where you can:
- Log in as a clerk, manager or admin
- Upload many invoices (PDF or image) and watch their processing status
- See extracted fields beside the original document and correct mistakes
- See each flag with its reason, expected value, actual value and money at risk
- Approve, reject or put on hold, with a full audit history
- View a dashboard: invoices processed, money at risk, top problem suppliers

## 3. Architecture
```
React UI -> FastAPI -> PostgreSQL (+ pgvector)
               |
             Redis queue -> Celery worker
                            1. read text / OCR
                            2. LLM extracts fields
                            3. validate
                            4. match PO and GRN
                            5. run rules, create flags
```
Uploads go to a local folder. Everything starts with `docker compose up`.

## 4. Tech stack
| Tool | Job | Why |
|---|---|---|
| Python, FastAPI | Backend API | Fast to build, automatic API docs |
| PostgreSQL | Main database | Relations and transactions |
| SQLAlchemy, Alembic | Data models and migrations | Safe schema changes |
| pgvector | Match differently worded item names | Semantic search inside the database |
| Redis, Celery | Background processing | Uploads don't freeze the app |
| pdfplumber, Tesseract | Read PDFs and scans | Free and local |
| LLM API or Ollama | Turn text into structured data | Handles varied layouts; Ollama stays offline |
| Pydantic | Check AI output | Rejects bad data |
| sentence-transformers | Item embeddings | Runs locally |
| React, TypeScript | Web interface | Widely used |
| JWT | Login and roles | Common API security |
| pytest, GitHub Actions | Tests and automatic checks | Shows engineering habits |
| Docker Compose | Run all services | Same setup on any machine |

## 5. Data model
| Table | Key fields |
|---|---|
| users | email, password_hash, role |
| vendors | name, tax_id |
| purchase_orders, po_lines | vendor, item, quantity, agreed price |
| goods_receipts, grn_lines | PO, item, quantity received |
| invoices, invoice_lines | vendor, number, date, total, status, file hash |
| flags | invoice, rule, expected, actual, amount at risk |
| audit_log | user, action, time, old and new value |

Store money as `NUMERIC`, never as float.

**Invoice status:** uploaded → processing → needs_review → approved / rejected / on_hold. A failed job becomes `failed` and can be retried.

## 6. Checks
| Rule | Flags when |
|---|---|
| Price | invoice price is above PO price plus tolerance |
| Quantity | billed quantity is above received quantity, counting earlier invoices |
| Unknown item | a line matches nothing on the PO |
| Missing PO | no valid purchase order |
| Exact duplicate | same file, or same vendor and invoice number |
| Near duplicate | same vendor and amount, close date |
| Arithmetic | lines, tax and total don't add up |
| Low confidence | a field is missing or not found in the source text |

Item matching order: exact code, then fuzzy text, then embeddings. Uncertain matches go to a person.

## 7. API
| Method and path | Purpose |
|---|---|
| POST /auth/login | Get a token |
| POST /invoices | Upload |
| GET /invoices, GET /invoices/{id} | List and detail |
| PATCH /invoices/{id} | Correct fields, then re-check |
| POST /invoices/{id}/decision | Approve, reject or hold |
| GET /dashboard/summary | Totals |

## 8. Folder structure
```
invoiceguard/
├── backend/app/{api,models,schemas,services,rules,workers}
├── backend/tests/
├── frontend/src/
├── data_generator/     # fake vendors, POs, GRNs, invoices
├── evaluation/         # answer key and scoring script
├── docker-compose.yml
└── .env.example
```

## 9. Build plan (about 8 weeks part-time)
| Phase | Work | Done when |
|---|---|---|
| 1 | Docker, database, models, login | You can log in and tables exist |
| 2 | Data generator | 200 invoices with an answer key |
| 3 | Upload and background worker | Status updates correctly |
| 4 | Text reading and AI extraction | Fields are saved and validated |
| 5 | Matching and rules | Every rule has tests |
| 6 | Review screen and audit log | A full review works |
| 7 | Dashboard | Totals match the database |
| 8 | Evaluation, CI, README, demo video | Results are published |

Finish phases 1-5 first. That is already a working project.

## 10. Measuring success
Generate invoices with several layouts, including poor scans. Plant known errors and keep some clean. Tune on 150 and keep 50 untouched for the final score.

| Measure | Meaning | Result |
|---|---|---|
| Field accuracy | fields extracted correctly | |
| Recall | planted errors caught | |
| Precision | flags that were real | |
| Time | seconds per invoice | |

## 11. Security and limits
- Use made-up data only. A cloud LLM receives the invoice text; use Ollama to stay offline.
- Treat invoice text as data, never as instructions to the AI.
- Limit file type and size, hash passwords, keep secrets in `.env`.
- Made-up invoices don't prove real-world accuracy.

## 12. Instructions for the coding agent
- Read this whole file, then show a plan for Phase 1 only.
- Host locally only. Do not deploy.
- Build in small steps, explain each file simply, run tests and wait for approval.
- Never invent results or commit secrets.
