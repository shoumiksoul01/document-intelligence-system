"""End-to-end orchestration test with an in-memory store and a fake LLM (no DB, no network)."""
from app.services import process_document


class MemStore:
    def __init__(self, docs):
        self.docs = {d["id"]: dict(d) for d in docs}
        self.pages, self.invoices, self.events, self.chunks = {}, [], [], []

    def get_document(self, i): return self.docs.get(i)
    def clear_results(self, i): self.invoices = [x for x in self.invoices if x["doc"] != i]; self.pages.pop(i, None)
    def set_status(self, i, s, error=None, page_count=None, pages_done=None):
        self.docs[i]["status"], self.docs[i]["error_message"] = s, error
    def set_progress(self, i, d, t): self.docs[i]["pages_done"], self.docs[i]["page_count"] = d, t
    def add_event(self, i, stage, status, duration_ms=None, detail=None): self.events.append((stage, status, detail))
    def save_pages(self, i, pages): self.pages[i] = pages
    def existing_for_duplicates(self, i): return [x["row"] for x in self.invoices if x["doc"] != i]
    def save_invoice(self, i, r, issues, status):
        self.invoices.append({"doc": i, "r": r, "issues": issues, "status": status,
                              "row": {"id": len(self.invoices) + 1, "invoice_number": r.invoice_number,
                                      "supplier_name": r.supplier_name, "total": r.total, "invoice_date": r.invoice_date}})
    def save_chunks(self, i, rows): self.chunks += rows


def f(v, c=0.9):
    return {"value": v, "confidence": c, "evidence": v}


class GoodLLM:
    def complete_json(self, system, prompt):
        return {"invoice_number": f("INV-2026-0042"), "invoice_date": f("2026-11-15"), "supplier_name": f("Acme Supplies Ltd"),
                "customer_name": f("Care Guide BD"), "subtotal": f("125.00"), "tax": f("12.50"), "total": f("137.50"),
                "currency": f("USD"), "line_items": [
                    {"description": "Item A", "quantity": 2, "unit_price": "50.00", "amount": "100.00"},
                    {"description": "Item B", "quantity": 1, "unit_price": "25.00", "amount": "25.00"}]}


class DownLLM:
    def complete_json(self, system, prompt):
        raise RuntimeError("503 service unavailable")


def store_for(path):
    return MemStore([{"id": 1, "original_name": "x", "stored_path": path, "status": "queued"}])


def test_digital_pdf_end_to_end(digital_pdf):
    s = store_for(digital_pdf)
    status = process_document(1, s, GoodLLM(), embedder=lambda texts: [[0.0] * 384 for _ in texts])
    assert status in ("done", "needs_review")
    assert len(s.pages[1]) == 3 and s.docs[1]["pages_done"] == 3
    assert s.invoices and s.chunks
    stages = [e[0] for e in s.events]
    assert stages[0] == "upload" and "llm_extract" in stages and "validate" in stages


def test_scanned_image_end_to_end(png_image):
    s = store_for(png_image)
    status = process_document(1, s, GoodLLM())
    assert status in ("done", "needs_review")
    assert any(e[0] == "ocr" for e in s.events)


def test_corrupted_file_marks_failed(corrupted_pdf):
    s = store_for(corrupted_pdf)
    assert process_document(1, s, GoodLLM()) == "failed"
    assert "Corrupted" in s.docs[1]["error_message"]
    assert ("extract_text", "failed") == s.events[-1][:2]


def test_llm_outage_marks_failed_but_keeps_text(digital_pdf):
    s = store_for(digital_pdf)
    assert process_document(1, s, DownLLM()) == "failed"
    assert 1 in s.pages                         # OCR/text work is kept so a retry does not repeat it blindly
    assert s.events[-1][:2] == ("llm_extract", "failed")


def test_reprocessing_replaces_previous_results(digital_pdf):
    s = store_for(digital_pdf)
    process_document(1, s, GoodLLM())
    first = len(s.invoices)
    process_document(1, s, GoodLLM())
    assert len(s.invoices) == first


def test_duplicate_across_documents_is_flagged(digital_pdf):
    s = MemStore([{"id": 1, "original_name": "a", "stored_path": digital_pdf, "status": "queued"},
                  {"id": 2, "original_name": "b", "stored_path": digital_pdf, "status": "queued"}])
    process_document(1, s, GoodLLM())
    process_document(2, s, GoodLLM())
    second = [x for x in s.invoices if x["doc"] == 2][0]
    assert any(i.rule == "duplicate_invoice" for i in second["issues"])
    assert second["status"] == "needs_review"


def test_missing_document_is_handled():
    assert process_document(99, MemStore([]), GoodLLM()) == "missing"
