"""Background jobs. One entry point, `enqueue(doc_id)`, with two back ends chosen by JOBS_MODE:

inline  A single background thread inside the API process. Documents are processed one at a time, which
        keeps memory low (OCR is the heavy part). The queue lives in memory, so after a restart
        `recover_pending()` puts unfinished documents back (their status is stored in the database).
celery  Hands the document to a Celery worker through Redis (see docker-compose.celery.yml).
"""
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from app.core.config import settings

log = logging.getLogger("docint.jobs")

_executor = None
_lock = threading.Lock()


def _get_executor() -> ThreadPoolExecutor:
    global _executor
    with _lock:
        if _executor is None:
            _executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="docint-job")
        return _executor


def _run(doc_id: int):
    """Process one document. Never raises: a failure is recorded on the document instead."""
    try:
        from app.db import repo
        from app.extraction.embeddings import embed
        from app.extraction.llm import GeminiClient
        from app.services import process_document
        process_document(doc_id, repo, GeminiClient(), embedder=embed)
    except Exception as e:       # for example a missing GEMINI_API_KEY
        log.exception("job for document %s crashed", doc_id)
        try:
            from app.db import repo
            repo.set_status(doc_id, "failed", error=f"Job crashed: {e}")
        except Exception:
            log.exception("could not record the failure for document %s", doc_id)


def enqueue(doc_id: int):
    if settings.jobs_mode == "celery":
        from app.worker import process_document_task
        process_document_task.delay(doc_id)
    else:
        _get_executor().submit(_run, doc_id)


def recover_pending(store=None) -> list:
    """Re-queue documents left 'queued' or 'processing' by an earlier run of this process (inline mode only)."""
    if settings.jobs_mode == "celery":
        return []
    if store is None:
        from app.db import repo as store
    ids = []
    pending = store.list_documents("queued", limit=1000) + store.list_documents("processing", limit=1000)
    for doc in sorted(pending, key=lambda d: d["id"]):
        store.set_status(doc["id"], "queued", pages_done=0)
        store.add_event(doc["id"], "recover", "ok", detail=f"re-queued after restart (was {doc['status']})")
        enqueue(doc["id"])
        ids.append(doc["id"])
    if ids:
        log.warning("re-queued %d unfinished document(s): %s", len(ids), ids)
    return ids
