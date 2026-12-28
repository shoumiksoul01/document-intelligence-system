"""Live end-to-end test against the RUNNING stack (api + postgres + Gemini key; add the Celery overlay for worker + redis).

    docker compose up -d postgres api
    docker compose run --rm -e API_URL=http://api:8000 api python -m pytest tests/test_live_api.py -q -s

Skipped automatically when the API is not reachable.
"""
import os
import time

import pytest

httpx = pytest.importorskip("httpx")

API = os.getenv("API_URL", "http://localhost:8000")
EMAIL = os.getenv("TEST_EMAIL", "live-test@example.com")
PASSWORD = os.getenv("TEST_PASSWORD", "live-test-password")
TERMINAL = {"done", "needs_review", "failed"}


def _reachable():
    try:
        return httpx.get(f"{API}/health", timeout=3).status_code == 200
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _reachable(), reason=f"API not reachable at {API}")


def wait(client, doc_id, timeout=180):
    end = time.time() + timeout
    while time.time() < end:
        d = client.get(f"/documents/{doc_id}").json()
        if d["status"] in TERMINAL:
            return d
        time.sleep(2)
    pytest.fail(f"document {doc_id} did not finish in {timeout}s")


@pytest.fixture
def client():
    with httpx.Client(base_url=API, timeout=60) as c:
        r = c.post("/auth/signup", json={"email": EMAIL, "password": PASSWORD})
        if r.status_code == 409:                                   # already registered on an earlier run
            r = c.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})
        assert r.status_code in (200, 201), r.text
        c.headers["Authorization"] = "Bearer " + r.json()["token"]
        yield c


def upload(client, path, name):
    r = client.post("/documents", files=[("files", (name, open(path, "rb")))])
    assert r.status_code == 202, r.text
    return r.json()["accepted"][0]["id"]


def test_digital_pdf_full_flow(client, digital_pdf):
    doc = wait(client, upload(client, digital_pdf, "live_digital.pdf"))
    assert doc["status"] in ("done", "needs_review"), doc.get("error_message")
    invoices = client.get(f"/documents/{doc['id']}/invoices").json()
    assert invoices and invoices[0]["invoice_number"] == "INV-2026-0042"
    assert str(invoices[0]["total"]).startswith("137.5")
    stages = [e["stage"] for e in doc["events"]]
    assert "llm_extract" in stages and "validate" in stages


def test_scanned_image_uses_ocr(client, png_image):
    doc = wait(client, upload(client, png_image, "live_scan.png"))
    assert any(e["stage"] == "ocr" for e in doc["events"])


def test_corrupted_pdf_fails_cleanly_then_can_be_reprocessed(client, corrupted_pdf):
    doc = wait(client, upload(client, corrupted_pdf, "live_bad.pdf"))
    assert doc["status"] == "failed" and "Corrupted" in doc["error_message"]
    assert client.post(f"/documents/{doc['id']}/reprocess").status_code == 202


def test_search_and_semantic_search(client, digital_pdf):
    wait(client, upload(client, digital_pdf, "live_search.pdf"))
    assert client.get("/invoices", params={"q": "INV-2026-0042"}).json()
    hits = client.get("/search/semantic", params={"q": "invoice from Acme Supplies"}).json()
    assert hits and "score" in hits[0]


def test_correction_roundtrip(client, digital_pdf):
    doc = wait(client, upload(client, digital_pdf, "live_fix.pdf"))
    inv = client.get(f"/documents/{doc['id']}/invoices").json()[0]
    r = client.patch(f"/invoices/{inv['id']}", json={"customer_name": "Corrected Customer Ltd"})
    assert r.status_code == 200 and r.json()["customer_name"] == "Corrected Customer Ltd"
    assert any(c["field"] == "customer_name" for c in r.json()["corrections"])


def test_document_status_follows_review(client, digital_pdf):
    doc = wait(client, upload(client, digital_pdf, "live_status.pdf"))
    invoices = client.get(f"/documents/{doc['id']}/invoices").json()
    assert invoices

    def status():
        return client.get(f"/documents/{doc['id']}").json()["status"]

    # A correction that breaks the totals puts the document in review.
    assert client.patch(f"/invoices/{invoices[0]['id']}", json={"total": "999999.00"}).status_code == 200
    assert status() == "needs_review"
    # Once every invoice is approved, nothing is left to check.
    for inv in invoices:
        assert client.post(f"/invoices/{inv['id']}/approve").status_code == 200
    assert status() == "done"
