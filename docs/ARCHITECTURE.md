# Architecture

## System overview

```mermaid
flowchart LR
    U[User browser<br/>React + Vite] -->|REST + Bearer token| API[FastAPI API]
    API -->|save file, create row| FS[(Storage volume)]
    API -->|insert document| PG[(PostgreSQL<br/>+ pgvector)]
    API -->|enqueue process_document| R[(In-process queue<br/>or Redis + Celery)]
    R --> W[Background job<br/>one document at a time]
    W -->|read file| FS
    W --> P1[PDF: text layer first<br/>OCR only for pages without text]
    W --> P2[Images: preprocess + Tesseract]
    W --> P3[XLSX / XLS / CSV: pandas]
    P1 & P2 & P3 --> X[Extraction<br/>Gemini JSON mode<br/>+ grounding check]
    X --> V[Validation rules]
    V -->|invoices, line items,<br/>errors, history| PG
    W -->|chunks + embeddings<br/>Gemini 768-d| PG
    API -->|keyword filters, semantic search| PG
```

## What happens to one uploaded file

```mermaid
sequenceDiagram
    participant UI as Browser
    participant API as FastAPI
    participant Q as Job queue
    participant W as Worker
    participant DB as PostgreSQL
    UI->>API: POST /documents (files)
    API->>API: check size, detect real file type, random file name, sha256
    API->>DB: insert document (queued)
    API->>Q: enqueue(doc_id)
    API-->>UI: 202 accepted
    Q->>W: process_document(doc_id)
    W->>W: page by page: text layer or OCR (progress saved every few pages)
    W->>W: split into invoices, call LLM per invoice
    W->>W: drop any value not found in the document text
    W->>W: validate (missing fields, totals, duplicates, confidence)
    W->>DB: save pages, invoices, line items, errors, events, embeddings
    UI->>API: GET /documents/{id} (polling)
    API-->>UI: status + progress + history
```

## Database schema

The SQL is in `backend/app/db/schema.sql`.

```mermaid
erDiagram
    users ||--o{ documents : owns
    users ||--o| business_profiles : "has"
    documents ||--o{ pages : has
    documents ||--o{ invoices : contains
    documents ||--o{ processing_events : logs
    documents ||--o{ chunks : "embedded as"
    invoices ||--o{ line_items : has
    invoices ||--o{ validation_errors : "flagged with"
    invoices ||--o{ corrections : "edited by"

    business_profiles {
        bigint owner_id PK
        text company_name
        text bin "13 digits"
    }
    documents {
        bigint id PK
        text original_name
        text stored_path
        text file_type
        char sha256
        text status
        int page_count
        int pages_done
        text error_message
    }
    pages {
        bigint id PK
        bigint document_id FK
        int page_number
        text text
        text method "text_layer, ocr, spreadsheet"
        real ocr_confidence
    }
    invoices {
        bigint id PK
        bigint document_id FK
        text invoice_number
        date invoice_date
        text supplier_name
        text customer_name
        numeric subtotal
        numeric tax
        numeric total
        char currency
        jsonb confidence
        jsonb source_snippets
        text review_status
        text supplier_bin "and customer_bin, both addresses"
        numeric vat_rate
        numeric sd_amount "supplementary duty"
        text doc_type "mushak_6_3 or other"
        boolean paid_by_bank "the person's answer"
    }
    line_items {
        bigint id PK
        bigint invoice_id FK
        text description
        numeric quantity
        numeric unit_price
        numeric amount
    }
    validation_errors {
        bigint id PK
        bigint invoice_id FK
        text rule
        text severity
        text field
        text message
    }
    processing_events {
        bigint id PK
        bigint document_id FK
        text stage
        text status
        int duration_ms
        text detail
    }
    corrections {
        bigint id PK
        bigint invoice_id FK
        text field
        text old_value
        text new_value
    }
    chunks {
        bigint id PK
        bigint document_id FK
        int page_number
        text content
        vector embedding "768 dims, set by EMBEDDING_DIM"
    }
```

## Design decisions

| Decision | Why |
|---|---|
| FastAPI + Python instead of NestJS | OCR, pandas and the ML libraries are Python. One language means no bridge between a Node API and Python workers. |
| In-process job thread by default, Celery + Redis optional | One thread processes one document at a time, so the API fits a 512 MB host with no Redis. `JOBS_MODE=celery` switches to separate workers for scale (`docker-compose.celery.yml`). Unfinished documents are re-queued on startup. |
| PostgreSQL + pgvector for everything | One database holds metadata, full-text search and vectors, so there is one less service to run and keep in sync. |
| Text layer first, OCR only when a page has no text | Digital PDFs are fast and exact. OCR is slow and error-prone, so it is only used where needed. |
| Pages processed one at a time | A 1000-page PDF never has to sit in memory, one bad page does not fail the document, and progress can be shown. |
| Grounding check on LLM output | The LLM can invent plausible values. Each extracted value must appear in the document text, otherwise it is removed and flagged. |
| Gemini with JSON output | Free tier, structured output, and behind a small interface (`LLMClient`) so another provider can replace it. |
| Gemini embeddings (768 dims) by default, local MiniLM optional | No model to load, so memory stays low. The vector column must match `EMBEDDING_DIM`; `app.db.init` resizes it at startup (existing chunks are cleared and rebuilt by re-processing). `EMBEDDINGS_PROVIDER=local` uses MiniLM with 384 dims. |
| Files on disk, or S3-compatible storage when configured | A free host empties its disk on restart. `app/storage.py` is the only place that knows where a file is; records keep either a path or an `s3://` address, so both kinds work side by side. |
| Delete removes files first, then records | If the storage service fails, the records stay and the person can try again. Child tables cascade from the document and the account. The database's own history can still restore deleted rows for a short window set by the host. |
| Accounts with per-user data | Sign-up and login use scrypt-hashed passwords and signed 24-hour tokens (standard library only). Every document has an `owner_id`; every query the API runs is filtered by it, so one account cannot read, change or search another's data (other accounts' ids return 404). The signing secret is created by the app and kept in `app_secrets`. Duplicate detection also only compares within one account. Sign-up is open on the demo, so there are per-IP and per-email rate limits, a per-account document cap and a daily upload cap to protect the Gemini quota. |
| Money as `Decimal` / `NUMERIC` | Floats give wrong cents. Totals are compared with a 2-cent tolerance. |
| Corrections are logged, then re-validated | Every manual change keeps the old and new value, and the invoice is checked again. |

## Validation rules

| Rule | Severity |
|---|---|
| Required field missing (number, date, supplier, total, currency) | error |
| Customer missing | warning |
| Negative amount, zero total, tax larger than subtotal | error / warning |
| Date in the future or older than 10 years | warning |
| Line quantity × unit price ≠ line amount | error |
| Line items do not add up to the subtotal | error |
| Subtotal + tax ≠ total | error |
| Same supplier and invoice number already stored | error |
| Same supplier, date and total as another invoice | warning |
| Field confidence below 0.6, or a value removed by the grounding check | warning |

Any issue sends the invoice to the review queue.

## VAT credit check

For purchase invoices on form Mushak 6.3, `app/validation/vat.py` gives a status (`safe`, `check`, `at_risk`) and the
reasons. It is a pure function of the invoice, the business profile and today's date in Bangladesh, and is worked out
on each read instead of being stored, so it changes when a deadline passes or the profile is edited.

| Checked | Result when it fails |
|---|---|
| Names, addresses and BINs of both parties are on the invoice | at risk (check, while nobody has reviewed it) |
| The buyer BIN is yours | at risk |
| The VAT amount matches the rate | at risk (check, while nobody has reviewed it) |
| VAT and its rate are on the invoice, and the rate is 15% | check |
| The claim period (six tax periods after the month of purchase) has not passed | at risk |
| Above Tk 1 lakh, payment was through a bank or mobile banking | at risk if not, check if unanswered |
| The same invoice is not already recorded | at risk (check if it only looks similar) |
| The sums add up, and a person has reviewed anything flagged | check |

The rules are a reading of adviser summaries of section 46 of the VAT and Supplementary Duty Act 2012 and need
confirmation by a VAT professional.
