"""Create the schema on first start and keep chunks.embedding the same size as EMBEDDING_DIM.

This lets the API start against an empty hosted database (Neon, Supabase, ...) with no manual SQL step.
"""
import logging
import os

from app.core.config import settings

log = logging.getLogger("docint.db")
SCHEMA_FILE = os.path.join(os.path.dirname(__file__), "schema.sql")


def ensure_schema():
    from app.db import repo
    with repo.conn() as c:
        exists = c.execute("SELECT to_regclass('public.documents') AS t").fetchone()["t"]
        if not exists:
            log.warning("empty database: creating schema")
            with open(SCHEMA_FILE, encoding="utf-8") as f:
                c.execute(f.read())
    _ensure_accounts(repo)
    _ensure_vat_details(repo)
    _ensure_embedding_dim(repo)


def _ensure_accounts(repo):
    """Add accounts to a database created before sign-up existed. Safe to run on every start."""
    with repo.conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS users (
                         id BIGSERIAL PRIMARY KEY, email TEXT NOT NULL, password_hash TEXT NOT NULL,
                         created_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email ON users (lower(email))")
        c.execute("CREATE TABLE IF NOT EXISTS app_secrets (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
        c.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS owner_id BIGINT REFERENCES users(id) ON DELETE CASCADE")
        c.execute("CREATE INDEX IF NOT EXISTS idx_documents_owner ON documents (owner_id, id DESC)")


def _ensure_vat_details(repo):
    """Add the Mushak 6.3 columns to an invoices table made before them. Safe to run on every start."""
    with repo.conn() as c:
        c.execute("""ALTER TABLE invoices
                         ADD COLUMN IF NOT EXISTS supplier_bin TEXT,
                         ADD COLUMN IF NOT EXISTS supplier_address TEXT,
                         ADD COLUMN IF NOT EXISTS customer_bin TEXT,
                         ADD COLUMN IF NOT EXISTS customer_address TEXT,
                         ADD COLUMN IF NOT EXISTS sd_amount NUMERIC(14,2),
                         ADD COLUMN IF NOT EXISTS vat_rate NUMERIC(5,2),
                         ADD COLUMN IF NOT EXISTS is_mushak63 BOOLEAN NOT NULL DEFAULT FALSE,
                         ADD COLUMN IF NOT EXISTS paid_by_bank BOOLEAN""")
        c.execute("""CREATE TABLE IF NOT EXISTS business_profiles (
                         owner_id BIGINT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                         company_name TEXT NOT NULL, bin TEXT NOT NULL)""")


def _ensure_embedding_dim(repo):
    want = settings.embedding_dim
    with repo.conn() as c:
        row = c.execute(
            """SELECT a.atttypmod AS dim FROM pg_attribute a
               WHERE a.attrelid = 'public.chunks'::regclass AND a.attname = 'embedding' AND NOT a.attisdropped""").fetchone()
        have = row["dim"] if row else None
        if have == want:
            return
        # Vectors of a different size cannot be converted. Chunks are rebuilt by re-processing the documents.
        log.warning("embedding size changed (%s -> %s): clearing chunks; re-process documents to rebuild search", have, want)
        c.execute("DELETE FROM chunks")
        c.execute("DROP INDEX IF EXISTS idx_chunks_embedding")
        c.execute(f"ALTER TABLE chunks ALTER COLUMN embedding TYPE vector({int(want)})")
        c.execute("CREATE INDEX idx_chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops)")
