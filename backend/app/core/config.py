import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    api_key: str = os.getenv("API_KEY", "change-me")
    database_url: str = os.getenv("DATABASE_URL", "")
    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    storage_dir: str = os.getenv("STORAGE_DIR", "./storage")
    max_upload_mb: int = int(os.getenv("MAX_UPLOAD_MB", "50"))
    ocr_langs: str = os.getenv("OCR_LANGS", "eng")
    # A PDF page with fewer characters than this is treated as scanned and sent to OCR.
    min_text_chars: int = int(os.getenv("MIN_TEXT_CHARS", "25"))
    ocr_dpi: int = int(os.getenv("OCR_DPI", "200"))
    # inline = jobs run in a background thread of the API process (no Redis or Celery needed, fits 512 MB hosts)
    # celery = jobs go to separate Celery workers through Redis (see docker-compose.celery.yml)
    jobs_mode: str = os.getenv("JOBS_MODE", "inline")
    # gemini = Gemini embedding API (no local model); local = sentence-transformers (needs requirements-full.txt)
    embeddings_provider: str = os.getenv("EMBEDDINGS_PROVIDER", "gemini")
    embedding_dim: int = int(os.getenv("EMBEDDING_DIM", "768"))


settings = Settings()
