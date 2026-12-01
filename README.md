# InvoiceFlow AI — Accounts Payable Automation

A fully functional AI-powered invoice processing application built for the Zamp AI Solutions Analyst case study. The application accepts PDF invoices, extracts structured data using an LLM (or an offline deterministic parser), validates against purchase orders, detects duplicates, and produces explainable AP decisions — all without allowing the LLM to make final approval choices.

---

## What It Does

InvoiceFlow AI automates the full Accounts Payable review workflow:

1. **PDF Ingestion** — Accepts digital PDFs (PyMuPDF native text) and scanned image PDFs (RapidOCR fallback)
2. **Structured Extraction** — LLM extracts fields into a strict Pydantic schema; missing fields remain `null` (never fabricated)
3. **Schema & Arithmetic Validation** — Required fields, date formats, positive amounts, subtotal/tax/total reconciliation
4. **Vendor Verification** — Tax ID and name/alias lookup against procurement master; active-status check
5. **PO Matching** — PO existence, vendor-to-PO ownership, currency consistency, remaining balance, line-item SKU/qty/price comparison
6. **Duplicate Detection** — SHA-256 file hash + vendor × invoice-number cross-check against historical completed runs
7. **Deterministic Decision** — APPROVED / REVIEW_REQUIRED / REJECTED decided by configurable business rules; LLM never approves
8. **Audit Trail** — Every stage log, validation result, and decision reason persisted to SQLite and exposed via REST API
9. **Live UI** — Real-time SSE-driven processing view, decision banner, field-level validation table, line-item comparison, procurement explorer

---

## Architecture

```
InvoiceAI/
├── backend/                  # Python / FastAPI backend
│   ├── app/
│   │   ├── main.py           # FastAPI app, lifespan, CORS, SPA serving
│   │   ├── config.py         # Pydantic-Settings — all config from .env
│   │   ├── database.py       # SQLAlchemy engine, session, init_db()
│   │   ├── models.py         # ORM tables: Vendor, PO, Run, Logs, Results
│   │   ├── schemas.py        # Pydantic schemas + WORKFLOW_STAGES const
│   │   ├── seed.py           # 5 vendors, 5 POs, 1 historical baseline run
│   │   ├── sample_generator.py  # Generates 6 edge-case PDF invoices via ReportLab
│   │   ├── services/
│   │   │   ├── pdf_extractor.py    # PyMuPDF text + RapidOCR fallback
│   │   │   ├── llm_provider.py     # Provider abstraction + local_structured parser
│   │   │   ├── validation_engine.py # All deterministic AP validation rules
│   │   │   ├── decision_engine.py  # Policy evaluation → APPROVED/REVIEW/REJECTED
│   │   │   └── workflow_runner.py  # 9-stage orchestrator + SSE event bus
│   │   └── api/
│   │       ├── routes_health.py    # GET /api/health
│   │       ├── routes_runs.py      # Upload, demo, detail, PDF, SSE events
│   │       └── routes_procurement.py # Vendors, POs, samples, rules, reset
│   ├── tests/
│   │   ├── test_pdf_extractor.py
│   │   ├── test_validation_and_decision.py
│   │   └── test_api_workflow.py    # Full end-to-end API test
│   ├── requirements.txt
│   ├── .env.example
│   └── .env                  # Your local config (not committed)
├── frontend/                 # React / Vite / TypeScript / Tailwind 4
│   ├── src/
│   │   ├── App.tsx           # Router + Layout wrapper
│   │   ├── main.tsx
│   │   ├── api/client.ts     # Typed API client + SSE subscription
│   │   ├── types/invoice.ts  # Full TypeScript type definitions
│   │   ├── utils/format.ts   # Currency, date, bytes, stage labels
│   │   ├── components/
│   │   │   ├── Badges.tsx    # Decision, Status, Stage, Severity badges
│   │   │   ├── Layout.tsx    # Sidebar nav + health panel + reset button
│   │   │   ├── PipelineTimeline.tsx  # 9-stage collapsible timeline
│   │   │   └── RunTables.tsx # Decision banner, extracted fields, PO panel,
│   │   │                      #   validation table, line-item comparison, duplicate panel
│   │   └── pages/
│   │       ├── DashboardPage.tsx   # KPI cards + recent run history table
│   │       ├── NewInvoicePage.tsx  # Upload + 6 demo invoice cards
│   │       ├── RunDetailPage.tsx   # Live SSE processing view + full detail
│   │       ├── RunHistoryPage.tsx  # Filterable / searchable run list
│   │       └── ProcurementPage.tsx # PO balances, vendor master, rules config
│   └── dist/                 # Built SPA (served by FastAPI in production)
├── data/
│   └── invoiceflow.db        # SQLite database (auto-created)
├── storage/
│   ├── uploads/              # Uploaded PDFs (UUID-prefixed)
│   └── samples/              # 6 generated edge-case PDF invoices
├── start.ps1                 # Production launcher (one command)
├── start-dev.ps1             # Dev mode (backend reload + Vite HMR)
└── README.md
```

---

## Workflow Stages

| # | Stage | Description |
|---|-------|-------------|
| 1 | RECEIVED | PDF ingested, SHA-256 hash computed, run record created |
| 2 | PDF_EXTRACTION | PyMuPDF native text; OCR fallback via RapidOCR if < 80 chars |
| 3 | AI_EXTRACTION | LLM/parser extracts structured JSON; Pydantic validates schema |
| 4 | DATA_VALIDATION | Required fields, date formats, positive amounts, arithmetic |
| 5 | VENDOR_VERIFICATION | Tax ID → name → alias lookup; ACTIVE status check |
| 6 | PO_MATCHING | PO existence, vendor ownership, currency, balance, line items |
| 7 | DUPLICATE_CHECK | File hash + vendor × invoice-number against completed runs |
| 8 | DECISION | Deterministic policy evaluation; PO balances updated on APPROVE |
| 9 | COMPLETED | Audit persisted; SSE subscribers notified |

---

## Decision Outcomes

| Outcome | Trigger |
|---------|---------|
| **APPROVED** | All required validations pass, invoice within configured PO tolerance |
| **REVIEW_REQUIRED** | Missing fields, arithmetic error, PO overage, vendor on-hold, low confidence |
| **REJECTED** | Hard-failure rule: confirmed duplicate, negative amounts, closed/cancelled PO |

> **The LLM never makes approval decisions.** All outcomes are determined solely by deterministic backend rules.

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Frontend | React 18, Vite 6, TypeScript 5, Tailwind CSS 4 |
| Backend | Python 3.13, FastAPI 0.165, Pydantic v2, SQLAlchemy 2 |
| Database | SQLite (WAL mode) — swap URL for PostgreSQL in production |
| PDF | PyMuPDF (text layer) + RapidOCR-ONNX (scanned fallback) |
| AI Extraction | Pluggable: `local_structured` (offline) · Google Gemini · OpenAI · OpenAI-compatible |
| PDF Generation | ReportLab (sample invoice generator) |
| Streaming | Server-Sent Events (FastAPI StreamingResponse) |
| Testing | pytest + FastAPI TestClient (6 tests, 100% pass) |

---

## Setup Instructions

### Prerequisites

- **Python 3.13** — `py -3.13 --version`
- **Node.js 18+** — `node --version`
- **npm 9+** — `npm --version`

### Quick Start (Recommended)

```powershell
# From the InvoiceAI project root:
.\start.ps1
```

This script will:
1. Create the Python virtual environment and install backend dependencies
2. Build the React frontend into `frontend/dist/`
3. Copy `.env.example` → `.env` if not already present
4. Start the FastAPI server which also serves the built SPA
5. Open `http://127.0.0.1:8000` in your browser

### Development Mode (Hot Reload)

```powershell
.\start-dev.ps1
# Backend:  http://127.0.0.1:8000  (--reload)
# Frontend: http://127.0.0.1:5173  (Vite HMR)
```

### Manual Setup

```powershell
# Backend
cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
copy .env.example .env
# Edit .env to configure LLM provider (optional — works offline by default)
$env:PYTHONPATH = "."
.\.venv\Scripts\uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Frontend (separate terminal)
cd frontend
npm install
npm run dev
```

---

## Environment Variables

All configuration is in `backend/.env`. Key variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `LLM_PROVIDER` | `local_structured` | Extraction provider (see options below) |
| `GEMINI_API_KEY` | _(empty)_ | Google Gemini API key |
| `OPENAI_API_KEY` | _(empty)_ | OpenAI API key |
| `LLM_BASE_URL` | _(empty)_ | OpenAI-compatible base URL (Ollama, Azure, etc.) |
| `LLM_ALLOW_LOCAL_FALLBACK` | `false` | Fall back to offline parser on LLM failure |
| `AMOUNT_TOLERANCE_PERCENT` | `2.0` | % overage allowed before REVIEW_REQUIRED |
| `AMOUNT_TOLERANCE_ABSOLUTE` | `50.0` | Absolute overage allowed (USD) |
| `HARD_REJECT_OVERAGE_PERCENT` | `25.0` | % overage that triggers REJECTED |
| `ARITHMETIC_TOLERANCE` | `0.05` | Max rounding error in subtotal/tax/total |
| `MIN_EXTRACTION_CONFIDENCE` | `0.65` | Min AI confidence score before flagging |
| `OCR_MIN_TEXT_CHARS` | `80` | Chars below which OCR fallback is triggered |

### LLM Provider Options

| Provider | `LLM_PROVIDER` | Required Config |
|----------|---------------|----------------|
| Offline (default) | `local_structured` | None |
| Google Gemini | `gemini` | `GEMINI_API_KEY` |
| OpenAI | `openai` | `OPENAI_API_KEY` |
| Ollama / vLLM / Azure | `openai_compatible` | `LLM_BASE_URL`, `LLM_MODEL` |

---

## Running Tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

**Test coverage:**
- `test_pdf_extractor.py` — Digital PDF text extraction + OCR fallback; corrupt/empty PDF handling
- `test_validation_and_decision.py` — All 6 edge-case scenarios end-to-end through rules pipeline; LLM failure graceful handling; arithmetic errors; negative amounts
- `test_api_workflow.py` — Full HTTP API workflow: health, procurement endpoints, all 4 decision outcomes, corrupt PDF upload, 400 for non-PDF, dashboard stats, history filtering, PDF download, SSE events

---

## Demo / Test Scenarios

Navigate to **New Invoice** → click any scenario card to process it live:

| Scenario | Expected Decision | Demonstrates |
|----------|------------------|-------------|
| Northstar Office Supplies — Clean Match | ✅ APPROVED | Happy path, digital PDF, exact PO line match |
| Meridian Logistics — Scanned OCR | ✅ APPROVED | Image-only PDF → RapidOCR fallback |
| Vanguard Security — Exceeds PO Tolerance | 🔶 REVIEW REQUIRED | 12% PO overage, QTY_EXCEEDED line item |
| Northstar — Missing Fields | 🔶 REVIEW REQUIRED | No invoice #, no PO #, ambiguous date |
| Apex Cloud — Duplicate Invoice | ❌ REJECTED | Exact vendor + invoice # match to prior approved run |
| Apex Cloud — Split PO Tranche 2 | ✅ APPROVED | Second billing against partially invoiced PO |

---

## Business Rules & Assumptions

- **Required fields**: `invoice_number`, `invoice_date`, `vendor_name`, `total_amount` — absence triggers REVIEW_REQUIRED
- **Arithmetic**: subtotal + tax = total must reconcile within `ARITHMETIC_TOLERANCE` ($0.05 default)
- **Vendor matching**: Tax ID (exact) → vendor name/aliases (normalized text overlap ≥ 45%)
- **PO status**: Only `OPEN` and `PARTIALLY_INVOICED` POs accept new invoices (when `ALLOW_SPLIT_PO_INVOICES=true`)
- **Tolerance window**: Invoice overage within both % and absolute threshold → WARNING (not failure); outside → FAIL
- **Hard reject**: Duplicates, negative amounts, vendor `SUSPENDED` status, PO `CANCELLED`/`CLOSED`
- **Duplicate check**: SHA-256 file hash OR (vendor ID + invoice number) match against `COMPLETED` runs with `APPROVED`/`REVIEW_REQUIRED` decisions
- **LLM isolation**: The LLM only extracts fields; all business logic, thresholds, and decisions are deterministic Python code

---

## Known Limitations

- **OCR line-item ordering**: For complex scanned layouts, RapidOCR column grouping may misalign multi-column rows — robust production OCR would use a layout model
- **Vendor fuzzy matching**: Currently uses token overlap; a production system would use embeddings or Levenshtein distance for more resilient alias matching
- **SQLite concurrency**: WAL mode handles moderate concurrency; replace `DATABASE_URL` with PostgreSQL for production
- **LLM context window**: Document text is truncated to 18,000 chars for API providers — large multi-page invoices may need chunking
- **Currency symbol normalization**: Handles common variants ($, USD, €, EUR, £, GBP); exotic symbols may need manual mapping

---

## Deployment Instructions

### Production (self-hosted)

```bash
# 1. Build frontend
cd frontend && npm install && npm run build

# 2. Set environment variables
cp backend/.env.example backend/.env
# Edit .env: set APP_ENV=production, DATABASE_URL, storage paths, LLM keys

# 3. Start with Gunicorn (Linux/Mac) or uvicorn (Windows)
cd backend
pip install gunicorn
gunicorn app.main:app -w 4 -k uvicorn.workers.UvicornWorker --bind 0.0.0.0:8000
```

The FastAPI app serves the built `frontend/dist/` SPA at the root path, so a single process handles both API and UI.

### Docker (optional)

```dockerfile
# backend/Dockerfile
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### Health Check Endpoint

```
GET /api/health
→ { "status": "ok", "database_ok": true, "ocr_available": true, ... }
```

Use this for load-balancer probes and uptime monitoring.
