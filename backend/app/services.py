"""Orchestration of one document: parse -> extract -> validate -> store -> embed.

`store` is the repo module (or a fake in tests); `llm` and `embedder` are injected so the whole
flow can be tested without a database, network or model download.
"""
import time

from app import storage
from app.extraction.embeddings import chunk_text
from app.extraction.extractor import extract_document
from app.processing.pipeline import process_file
from app.processing.types import ProcessingError
from app.validation.rules import review_status, unclear_values, validate_invoice


class Timer:
    def __init__(self):
        self.t = time.perf_counter()

    def ms(self) -> int:
        return int((time.perf_counter() - self.t) * 1000)


def process_document(doc_id: int, store, llm, embedder=None) -> str:
    """Returns the final document status. Never raises: failures are recorded on the document."""
    doc = store.get_document(doc_id)
    if doc is None:
        return "missing"
    store.clear_results(doc_id)
    store.set_status(doc_id, "processing", pages_done=0)
    store.add_event(doc_id, "upload", "ok", detail=doc["original_name"])

    stage = "extract_text"
    try:
        # ---- 1. text extraction / OCR ----
        t = Timer()
        last = {"n": 0}

        def progress(done, total):
            if done == total or done - last["n"] >= 5 or done == 1:
                last["n"] = done
                store.set_progress(doc_id, done, total)

        with storage.local_copy(doc["stored_path"]) as path:
            extracted = process_file(path, on_progress=progress)
        store.save_pages(doc_id, extracted.pages)
        store.set_progress(doc_id, len(extracted.pages), len(extracted.pages))
        uses_ocr = any(p.method == "ocr" for p in extracted.pages)
        store.add_event(doc_id, "ocr" if uses_ocr else "extract_text", "ok", t.ms(),
                        "; ".join(extracted.warnings[:5]) or None)

        # ---- 2. AI extraction ----
        stage = "llm_extract"
        t = Timer()
        results = extract_document([(p.page_number, p.text) for p in extracted.pages], llm)
        store.add_event(doc_id, "llm_extract", "ok", t.ms(), f"{len(results)} invoice(s)")

        # ---- 3. validation ----
        stage = "validate"
        t = Timer()
        existing = store.existing_for_duplicates(doc_id)
        needs_review = not results
        for r in results:
            unsure = [w for p in extracted.pages if r.start_page <= p.page_number <= r.end_page for w in p.unsure]
            issues = validate_invoice(r, existing) + unclear_values(r, unsure)
            status = review_status(issues)
            store.save_invoice(doc_id, r, issues, status)
            existing.append({"id": None, "invoice_number": r.invoice_number, "supplier_name": r.supplier_name,
                             "total": r.total, "invoice_date": r.invoice_date})
            needs_review = needs_review or status != "ok"
        store.add_event(doc_id, "validate", "ok", t.ms())

        # ---- 4. embeddings for semantic search (failure here must not lose the extraction) ----
        if embedder:
            stage = "embed"
            t = Timer()
            rows = [(p.page_number, c) for p in extracted.pages for c in chunk_text(p.text)]
            if rows:
                vectors = embedder([c for _, c in rows])
                store.save_chunks(doc_id, [(n, c, v) for (n, c), v in zip(rows, vectors)])
            store.add_event(doc_id, "embed", "ok", t.ms(), f"{len(rows)} chunk(s)")

        final = "needs_review" if needs_review else "done"
        store.set_status(doc_id, final)
        return final

    except (ProcessingError, storage.FileMissing) as e:
        store.add_event(doc_id, stage, "failed", detail=str(e))
        store.set_status(doc_id, "failed", error=str(e))
        return "failed"
    except Exception as e:  # LLM outage, DB hiccup, bug: record it so the job can be reprocessed
        store.add_event(doc_id, stage, "failed", detail=f"{type(e).__name__}: {e}")
        store.set_status(doc_id, "failed", error=f"{stage} failed: {e}")
        return "failed"
