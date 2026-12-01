"""API tests with an in-memory repository (no Postgres or Redis needed).

Run inside the api container:  docker compose run --rm api python -m pytest tests/test_api.py -q
"""
import copy
from dataclasses import replace
from datetime import datetime

import pytest

for _pkg in ("fastapi", "httpx", "multipart", "psycopg", "pgvector", "celery"):
    pytest.importorskip(_pkg)        # skipped where the web stack is not installed (it is in the Docker image)

from fastapi.testclient import TestClient  # noqa: E402

import app.main as main  # noqa: E402
from app.core.config import settings  # noqa: E402

KEY = {"X-API-Key": settings.api_key}


class FakeRepo:
    EDITABLE = ("invoice_number", "invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency")

    def __init__(self):
        self.docs, self.invoices, self.events, self.corrections = {}, {}, [], []
        self.statuses = []

    # documents
    def create_document(self, name, path, file_type, mime, size, sha):
        doc = {"id": len(self.docs) + 1, "original_name": name, "stored_path": path, "file_type": file_type, "status": "queued",
               "page_count": None, "pages_done": 0, "error_message": None, "created_at": datetime(2026, 12, 2), "sha256": sha}
        self.docs[doc["id"]] = doc
        return dict(doc)

    def find_by_hash(self, sha): return next(({"id": d["id"]} for d in self.docs.values() if d["sha256"] == sha), None)
    def get_document(self, i): return copy.deepcopy(self.docs.get(i))
    def list_documents(self, status=None, limit=50, offset=0): return [d for d in self.docs.values() if not status or d["status"] == status]
    def set_status(self, i, s, error=None, page_count=None, pages_done=None):
        self.docs[i]["status"] = s; self.statuses.append((i, s))
    def add_event(self, i, stage, status, duration_ms=None, detail=None): self.events.append((i, stage, status))
    def get_events(self, i): return []
    def get_pages(self, i): return []
    def invoices_for_document(self, i): return [copy.deepcopy(v) for v in self.invoices.values() if v["document_id"] == i]

    # invoices
    def get_invoice(self, i): return copy.deepcopy(self.invoices.get(i))
    def existing_for_duplicates(self, doc_id): return []
    def apply_correction(self, i, changes, line_items, issues, status):
        self.corrections.append((i, changes, line_items, [x.rule for x in issues], status))
        self.invoices[i].update(changes); self.invoices[i]["review_status"] = status
        self.invoices[i]["validation_errors"] = [{"rule": x.rule, "severity": x.severity, "field": x.field, "message": x.message} for x in issues]
    def set_review_status(self, i, s): self.invoices[i]["review_status"] = s
    def search_invoices(self, *a, **k): return list(self.invoices.values())
    def stats(self): return {"documents_by_status": {}, "invoices_needing_review": 0}


def sample_invoice(**kw):
    from datetime import date
    from decimal import Decimal as D
    inv = {"id": 1, "document_id": 1, "start_page": 1, "end_page": 1, "invoice_number": "INV-1", "invoice_date": date(2026, 11, 15),
           "supplier_name": "Acme", "customer_name": "Care Guide", "subtotal": D("100.00"), "tax": D("10.00"), "total": D("110.00"),
           "currency": "USD", "review_status": "ok", "confidence": {}, "source_snippets": {},
           "line_items": [{"position": 1, "description": "A", "quantity": D("1"), "unit_price": D("100.00"), "amount": D("100.00")}],
           "validation_errors": [], "corrections": []}
    inv.update(kw)
    return inv


@pytest.fixture
def env(monkeypatch, tmp_path):
    fake = FakeRepo()
    queued = []
    monkeypatch.setattr(main, "repo", fake)
    monkeypatch.setattr(main, "enqueue", lambda doc_id: queued.append(doc_id))
    monkeypatch.setattr(main, "settings", replace(settings, storage_dir=str(tmp_path / "store"), max_upload_mb=1))
    return TestClient(main.app), fake, queued


def test_health_needs_no_key(env):
    assert env[0].get("/health").json() == {"status": "ok"}


def test_missing_or_wrong_key_is_rejected(env):
    c = env[0]
    assert c.get("/documents").status_code == 401
    assert c.get("/documents", headers={"X-API-Key": "nope"}).status_code == 401


def test_upload_multiple_files_queues_each(env, digital_pdf, png_image, multisheet_xlsx):
    c, fake, queued = env
    files = [("files", (n, open(p, "rb"))) for n, p in
             [("a.pdf", digital_pdf), ("b.png", png_image), ("c.xlsx", multisheet_xlsx)]]
    r = c.post("/documents", files=files, headers=KEY)
    assert r.status_code == 202
    body = r.json()
    assert [a["file_type"] for a in body["accepted"]] == ["pdf", "image", "xlsx"]
    assert queued == [1, 2, 3] and body["rejected"] == []


def test_upload_rejects_unsupported_and_empty_files(env, digital_pdf):
    c, _, queued = env
    files = [("files", ("bad.exe", b"MZ\x00\x00")), ("files", ("empty.pdf", b"")),
             ("files", ("good.pdf", open(digital_pdf, "rb")))]
    r = c.post("/documents", files=files, headers=KEY)
    assert r.status_code == 202
    assert {x["filename"] for x in r.json()["rejected"]} == {"bad.exe", "empty.pdf"}
    assert len(queued) == 1


def test_upload_all_rejected_returns_400(env):
    r = env[0].post("/documents", files=[("files", ("x.exe", b"MZ"))], headers=KEY)
    assert r.status_code == 400


def test_upload_too_large(env, digital_pdf):
    big = b"%PDF-1.4\n" + b"0" * (2 * 1024 * 1024)
    r = env[0].post("/documents", files=[("files", ("big.pdf", big))], headers=KEY)
    assert r.status_code == 400 and "larger" in str(r.json())


def test_stored_filename_is_random_not_client_name(env, digital_pdf):
    c, fake, _ = env
    c.post("/documents", files=[("files", ("../../etc/passwd.pdf", open(digital_pdf, "rb")))], headers=KEY)
    path = fake.docs[1]["stored_path"]
    assert "passwd" not in path and ".." not in path


def test_document_status_and_progress(env):
    c, fake, _ = env
    fake.create_document("x.pdf", "/tmp/x", "pdf", None, 10, "h")
    fake.docs[1].update(status="processing", page_count=10, pages_done=4)
    body = c.get("/documents/1", headers=KEY).json()
    assert body["progress"] == 0.4 and "stored_path" not in body
    assert c.get("/documents/99", headers=KEY).status_code == 404


def test_reprocess_rules(env):
    c, fake, queued = env
    fake.create_document("x.pdf", "/tmp/x", "pdf", None, 10, "h")
    fake.docs[1]["status"] = "processing"
    assert c.post("/documents/1/reprocess", headers=KEY).status_code == 409
    fake.docs[1]["status"] = "failed"
    assert c.post("/documents/1/reprocess", headers=KEY).status_code == 202
    assert queued == [1] and fake.docs[1]["status"] == "queued"
    assert c.post("/documents/99/reprocess", headers=KEY).status_code == 404


def test_reprocess_all_failed(env):
    c, fake, queued = env
    for h in "ab":
        fake.create_document("x.pdf", "/tmp/x", "pdf", None, 10, h)
    fake.docs[1]["status"] = "failed"
    assert c.post("/documents/reprocess-failed", headers=KEY).json() == {"queued": [1]}


def test_correction_fixes_total_and_revalidates(env):
    c, fake, _ = env
    fake.invoices[1] = sample_invoice(total=__import__("decimal").Decimal("150.00"), review_status="needs_review")
    r = c.patch("/invoices/1", json={"total": "110.00"}, headers=KEY)
    assert r.status_code == 200
    _, changes, _, rules, status = fake.corrections[0]
    assert str(changes["total"]) == "110.00" and status == "corrected" and rules == []


def test_correction_with_still_wrong_values_stays_in_review(env):
    c, fake, _ = env
    fake.invoices[1] = sample_invoice()
    c.patch("/invoices/1", json={"total": "999.00"}, headers=KEY)
    _, _, _, rules, status = fake.corrections[0]
    assert "total_mismatch" in rules and status == "needs_review"


def test_correction_rejects_invalid_values(env):
    c, fake, _ = env
    fake.invoices[1] = sample_invoice()
    assert c.patch("/invoices/1", json={"total": "abc"}, headers=KEY).status_code == 422
    assert c.patch("/invoices/1", json={"invoice_date": "not a date"}, headers=KEY).status_code == 422
    assert c.patch("/invoices/99", json={"total": "1"}, headers=KEY).status_code == 404
    assert fake.corrections == []


def test_correction_can_clear_a_field(env):
    c, fake, _ = env
    fake.invoices[1] = sample_invoice()
    c.patch("/invoices/1", json={"customer_name": ""}, headers=KEY)
    assert fake.corrections[0][1] == {"customer_name": None}


def test_approve_marks_ok(env):
    c, fake, _ = env
    fake.invoices[1] = sample_invoice(review_status="needs_review")
    assert c.post("/invoices/1/approve", headers=KEY).json()["review_status"] == "ok"
