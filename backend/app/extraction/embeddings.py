"""Text embeddings for semantic search, plus the chunker.

Two providers, chosen by EMBEDDINGS_PROVIDER:
  gemini  (default)  Gemini embedding API. Nothing is loaded locally, so the API fits small hosts.
  local              sentence-transformers (all-MiniLM-L6-v2, 384 dims). Needs requirements-full.txt;
                     set EMBEDDING_DIM=384 to match.

The vector size must equal chunks.embedding vector(N) in the database. app.db.init keeps them in step.
"""
import math
import os
import time
from functools import lru_cache

from app.core.config import settings

CHUNK_CHARS = 800
OVERLAP = 100
BATCH = 50          # texts per embedding request


def gemini_model() -> str:
    return os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")


@lru_cache(maxsize=1)
def _gemini_client():
    from google import genai
    return genai.Client(api_key=os.getenv("GEMINI_API_KEY"))


@lru_cache(maxsize=1)
def _local_model():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"))


def _unit(vec) -> list:
    """Shorter Gemini vectors are not unit length, so normalise (cosine search expects it)."""
    v = [float(x) for x in vec]
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _gemini_embed(texts: list, task_type: str, retries: int = 4) -> list:
    from google.genai import types
    client, out = _gemini_client(), []
    for i in range(0, len(texts), BATCH):
        batch = texts[i:i + BATCH]
        last = None
        for attempt in range(retries):
            try:
                resp = client.models.embed_content(
                    model=gemini_model(),
                    contents=batch,
                    config=types.EmbedContentConfig(task_type=task_type, output_dimensionality=settings.embedding_dim),
                )
                vectors = [_unit(e.values) for e in resp.embeddings]
                if len(vectors) != len(batch):
                    raise RuntimeError(f"expected {len(batch)} embeddings, got {len(vectors)}")
                out.extend(vectors)
                break
            except Exception as e:      # rate limit or temporary overload: wait and retry
                last = e
                time.sleep(2 ** attempt)
        else:
            raise RuntimeError(f"embedding call failed after {retries} attempts: {last}")
    return out


def _local_embed(texts: list) -> list:
    vecs = _local_model().encode(texts, normalize_embeddings=True, batch_size=32, show_progress_bar=False)
    return [v.tolist() for v in vecs]


def embed(texts: list) -> list:
    """Embed document chunks."""
    if not texts:
        return []
    if settings.embeddings_provider == "local":
        return _local_embed(texts)
    return _gemini_embed(texts, "RETRIEVAL_DOCUMENT")


def embed_query(text: str) -> list:
    """Embed a search query (Gemini uses a different task type for queries)."""
    if settings.embeddings_provider == "local":
        return _local_embed([text])[0]
    return _gemini_embed([text], "RETRIEVAL_QUERY")[0]


def chunk_text(text: str, size: int = CHUNK_CHARS, overlap: int = OVERLAP) -> list:
    text = " ".join(text.split())
    if not text:
        return []
    chunks, i = [], 0
    while i < len(text):
        chunks.append(text[i:i + size])
        if i + size >= len(text):
            break
        i += size - overlap
    return chunks
