import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    # Optional secret that signs login tokens. When unset the app creates a random one and keeps it in the database
    # (see app.auth), so nobody has to choose or know it.
    secret_key: str = os.getenv("SECRET_KEY", "")
    database_url: str = os.getenv("DATABASE_URL", "")
    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    storage_dir: str = os.getenv("STORAGE_DIR", "./storage")
    # S3-style storage for uploaded files (see app.storage). Leave the bucket empty to keep them on the local disk.
    s3_bucket: str = os.getenv("STORAGE_S3_BUCKET", "")
    s3_endpoint: str = os.getenv("STORAGE_S3_ENDPOINT", "")
    s3_region: str = os.getenv("STORAGE_S3_REGION", "")
    s3_access_key_id: str = os.getenv("STORAGE_S3_ACCESS_KEY_ID", "")
    s3_secret_access_key: str = os.getenv("STORAGE_S3_SECRET_ACCESS_KEY", "")
    max_upload_mb: int = int(os.getenv("MAX_UPLOAD_MB", "50"))
    ocr_langs: str = os.getenv("OCR_LANGS", "eng")
    # A page read with low confidence is read again with these, and that reading is used if it is Bangla.
    # Set to empty to turn the second reading off.
    ocr_bangla_langs: str = os.getenv("OCR_BANGLA_LANGS", "ben+eng")
    # A PDF page with fewer characters than this is treated as scanned and sent to OCR.
    min_text_chars: int = int(os.getenv("MIN_TEXT_CHARS", "25"))
    ocr_dpi: int = int(os.getenv("OCR_DPI", "200"))
    # inline = jobs run in a background thread of the API process (no Redis or Celery needed, fits 512 MB hosts)
    # celery = jobs go to separate Celery workers through Redis (see docker-compose.celery.yml)
    jobs_mode: str = os.getenv("JOBS_MODE", "inline")
    # gemini = Gemini embedding API (no local model); local = sentence-transformers (needs requirements-full.txt)
    embeddings_provider: str = os.getenv("EMBEDDINGS_PROVIDER", "gemini")
    embedding_dim: int = int(os.getenv("EMBEDDING_DIM", "768"))
    # Limits that protect the Gemini quota on an open sign-up
    max_docs_per_user: int = int(os.getenv("MAX_DOCS_PER_USER", "30"))
    max_uploads_per_day: int = int(os.getenv("MAX_UPLOADS_PER_DAY", "300"))
    max_files_per_request: int = int(os.getenv("MAX_FILES_PER_REQUEST", "10"))


settings = Settings()
