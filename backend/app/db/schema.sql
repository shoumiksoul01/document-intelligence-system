-- Document Intelligence System: PostgreSQL schema (pgvector)
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE app_secrets (
    name   TEXT PRIMARY KEY,
    value  TEXT NOT NULL                -- e.g. the random key that signs login tokens
);

CREATE TABLE users (
    id             BIGSERIAL PRIMARY KEY,
    email          TEXT NOT NULL,
    password_hash  TEXT NOT NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX idx_users_email ON users (lower(email));

CREATE TABLE business_profiles (
    owner_id      BIGINT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    company_name  TEXT NOT NULL,
    bin           TEXT NOT NULL                 -- 13 digits
);

CREATE TABLE documents (
    id              BIGSERIAL PRIMARY KEY,
    owner_id        BIGINT REFERENCES users(id) ON DELETE CASCADE,
    original_name   TEXT NOT NULL,
    stored_path     TEXT NOT NULL,
    file_type       TEXT NOT NULL,              -- pdf, image, xlsx, xls, csv
    mime_type       TEXT,
    size_bytes      BIGINT NOT NULL,
    sha256          CHAR(64) NOT NULL,
    status          TEXT NOT NULL DEFAULT 'queued',  -- queued, processing, done, failed, needs_review
    page_count      INT,
    pages_done      INT NOT NULL DEFAULT 0,
    error_message   TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_documents_sha ON documents (sha256);
CREATE INDEX idx_documents_status ON documents (status);
CREATE INDEX idx_documents_owner ON documents (owner_id, id DESC);

CREATE TABLE pages (
    id              BIGSERIAL PRIMARY KEY,
    document_id     BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    page_number     INT NOT NULL,               -- 1-based; sheet index for spreadsheets
    label           TEXT,                       -- sheet name for spreadsheets
    text            TEXT NOT NULL DEFAULT '',
    method          TEXT NOT NULL,              -- text_layer, ocr, spreadsheet
    ocr_confidence  REAL,
    UNIQUE (document_id, page_number)
);
CREATE INDEX idx_pages_fts ON pages USING gin (to_tsvector('simple', text));

CREATE TABLE invoices (
    id               BIGSERIAL PRIMARY KEY,
    document_id      BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    start_page       INT,
    end_page         INT,
    invoice_number   TEXT,
    invoice_date     DATE,
    supplier_name    TEXT,
    customer_name    TEXT,
    subtotal         NUMERIC(14,2),
    tax              NUMERIC(14,2),
    total            NUMERIC(14,2),
    currency         CHAR(3),
    -- Mushak 6.3 (Bangladesh VAT invoice) details; blank on other invoices
    supplier_bin     TEXT,                          -- 13 digits, or as read when malformed
    supplier_address TEXT,
    customer_bin     TEXT,
    customer_address TEXT,
    sd_amount        NUMERIC(14,2),                 -- supplementary duty
    vat_rate         NUMERIC(5,2),                  -- percent; the VAT amount itself is "tax"
    is_mushak63      BOOLEAN NOT NULL DEFAULT FALSE,
    paid_by_bank     BOOLEAN,                       -- the person's answer; NULL = not answered
    confidence       JSONB NOT NULL DEFAULT '{}',   -- per-field confidence
    source_snippets  JSONB NOT NULL DEFAULT '{}',   -- per-field evidence text
    review_status    TEXT NOT NULL DEFAULT 'pending', -- pending, ok, needs_review, corrected
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_invoices_number ON invoices (invoice_number);
CREATE INDEX idx_invoices_supplier ON invoices USING gin (supplier_name gin_trgm_ops);
CREATE INDEX idx_invoices_date ON invoices (invoice_date);

CREATE TABLE line_items (
    id           BIGSERIAL PRIMARY KEY,
    invoice_id   BIGINT NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    position     INT NOT NULL,
    description  TEXT,
    quantity     NUMERIC(14,4),
    unit_price   NUMERIC(14,4),
    amount       NUMERIC(14,2)
);

CREATE TABLE validation_errors (
    id          BIGSERIAL PRIMARY KEY,
    invoice_id  BIGINT NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    rule        TEXT NOT NULL,                  -- missing_field, totals_mismatch, duplicate, ...
    severity    TEXT NOT NULL,                  -- error, warning
    field       TEXT,
    message     TEXT NOT NULL,
    resolved    BOOLEAN NOT NULL DEFAULT FALSE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE processing_events (
    id           BIGSERIAL PRIMARY KEY,
    document_id  BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    stage        TEXT NOT NULL,                 -- upload, extract_text, ocr, llm_extract, validate, embed
    status       TEXT NOT NULL,                 -- started, ok, failed
    duration_ms  INT,
    detail       TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_events_doc ON processing_events (document_id);

CREATE TABLE corrections (
    id           BIGSERIAL PRIMARY KEY,
    invoice_id   BIGINT NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    field        TEXT NOT NULL,
    old_value    TEXT,
    new_value    TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE chunks (
    id           BIGSERIAL PRIMARY KEY,
    document_id  BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    page_number  INT,
    content      TEXT NOT NULL,
    embedding    vector(768)                    -- must match EMBEDDING_DIM (app.db.init adjusts it)
);
CREATE INDEX idx_chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops);
