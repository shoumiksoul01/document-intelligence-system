from celery import Celery

from app.core.config import settings

celery_app = Celery("docint", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_acks_late=True,                 # a crashed worker leaves the task to be redelivered
    worker_prefetch_multiplier=1,        # long OCR jobs: do not hoard tasks
    task_time_limit=60 * 60,
)


@celery_app.task(name="process_document", bind=True, max_retries=0)
def process_document_task(self, doc_id: int):
    from app.db import repo
    from app.extraction.embeddings import embed
    from app.extraction.llm import GeminiClient
    from app.services import process_document
    return process_document(doc_id, repo, GeminiClient(), embedder=embed)
