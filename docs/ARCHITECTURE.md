# Architecture

## System overview

```mermaid
flowchart LR
    U[User browser<br/>React + Vite] -->|REST + X-API-Key| API[FastAPI API]
    API -->|save file, create row| FS[(Storage volume)]
    API -->|insert document| PG[(PostgreSQL<br/>+ pgvector)]
    API -->|enqueue process_document| R[(Redis)]
    R --> W[Celery worker]
    W -->|read file| FS
    W --> P1[PDF: text layer first<br/>OCR only for pages without text]
    W --> P2[Images: preprocess + Tesseract]
    W --> P3[XLSX / XLS / CSV: pandas]
    P1 & P2 & P3 --> X[Extraction<br/>Gemini JSON mode<br/>+ grounding check]
    X --> V[Validation rules]
    V -->|invoices, line items,<br/>errors, history| PG
    W -->|chunks + embeddings<br/>MiniLM 384-d| PG
    API -->|keyword filters, semantic search| PG
```

## What happens to one uploaded file

```mermaid
sequenceDiagram
    participant UI as Browser
    participant API as FastAPI
    participant Q as Redis/Celery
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
    documents ||--o{ pages : has
    documents ||--o{ invoices : contains
    documents ||--o{ processing_events : logs
    documents ||--o{ chunks : "embedded as"
    invoices ||--o{ line_items : has
    invoices ||--o{ validation_errors : "flagged with"
    invoices ||--o{ corrections : "edited by"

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
        vector embedding "384 dims"
    }
```

## Design decisions

| Decision | Why |
|---|---|
| FastAPI + Python instead of NestJS | OCR, pandas and the ML libraries are Python. One language means no bridge between a Node API and Python workers. |
| Celery + Redis | Retries, one task per document, and more workers can be added to scale. |
| PostgreSQL + pgvector for everything | One database holds metadata, full-text search and vectors, so there is one less service to run and keep in sync. |
| Text layer first, OCR only when a page has no text | Digital PDFs are fast and exact. OCR is slow and error-prone, so it is only used where needed. |
| Pages processed one at a time | A 1000-page PDF never has to sit in memory, one bad page does not fail the document, and progress can be shown. |
| Grounding check on LLM output | The LLM can invent plausible values. Each extracted value must appear in the document text, otherwise it is removed and flagged. |
| Gemini with JSON output | Free tier, structured output, and behind a small interface (`LLMClient`) so another provider can replace it. |
| Local MiniLM embeddings (384 dims) | No API limits or cost. The `vector(384)` column must match the model size. |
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
