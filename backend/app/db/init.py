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
    _ensure_embedding_dim(repo)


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
