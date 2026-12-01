"""Local sentence-transformer embeddings (384 dims, matches chunks.embedding vector(384))."""
import os
from functools import lru_cache

CHUNK_CHARS = 800
OVERLAP = 100


@lru_cache(maxsize=1)
def _model():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"))


def embed(texts: list) -> list:
    vecs = _model().encode(texts, normalize_embeddings=True, batch_size=32, show_progress_bar=False)
    return [v.tolist() for v in vecs]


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
