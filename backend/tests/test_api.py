"""API tests with an in-memory repository (no Postgres or Redis needed).

Run inside the api container:  docker compose run --rm api python -m pytest tests/test_api.py -q
Every request here is made as user 1; tests/test_accounts.py covers sign-up, login and separation between users.
"""
from dataclasses import replace

import pytest

for _pkg in ("fastapi", "httpx", "multipart", "psycopg", "pgvector"):
    pytest.importorskip(_pkg)        # skipped where the web stack is not installed (it is in the Docker image)

from fastapi.testclient import TestClient  # noqa: E402

import app.main as main  # noqa: E402
from app import auth  # noqa: E402
from app.core.config import settings  # noqa: E402
from fakes import FakeRepo, sample_invoice  # noqa: E402

KEY = {"Authorization": "Bearer " + auth.make_token(1)}


@pytest.fixture
def env(monkeypatch, tmp_path):
    fake = FakeRepo()
    fake.create_user("one@example.com", "x")
    fake.create_user("two@example.com", "x")
    queued = []
    monkeypatch.setattr(main, "repo", fake)
    monkeypatch.setattr(main, "enqueue", lambda doc_id: queued.append(doc_id))
    monkeypatch.setattr(main, "settings", replace(settings, storage_dir=str(tmp_path / "store"), max_upload_mb=1))
    return TestClient(main.app), fake, queued


def test_health_needs_no_key(env):
    assert env[0].get("/health").json() == {"status": "ok"}


def test_missing_or_bad_token_is_rejected(env):
    c = env[0]
    assert c.get("/documents").status_code == 401
    assert c.get("/documents", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert c.get("/documents", headers={"X-API-Key": "anything"}).status_code == 401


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
    fake.create_document(1, "x.pdf", "/tmp/x", "pdf", None, 10, "h")
    fake.docs[1].update(status="processing", page_count=10, pages_done=4)
    body = c.get("/documents/1", headers=KEY).json()
    assert body["progress"] == 0.4 and "stored_path" not in body
    assert c.get("/documents/99", headers=KEY).status_code == 404


def test_reprocess_rules(env):
    c, fake, queued = env
    fake.create_document(1, "x.pdf", "/tmp/x", "pdf", None, 10, "h")
    fake.docs[1]["status"] = "processing"
    assert c.post("/documents/1/reprocess", headers=KEY).status_code == 409
    fake.docs[1]["status"] = "failed"
    assert c.post("/documents/1/reprocess", headers=KEY).status_code == 202
    assert queued == [1] and fake.docs[1]["status"] == "queued"
    assert c.post("/documents/99/reprocess", headers=KEY).status_code == 404


def test_reprocess_all_failed(env):
    c, fake, queued = env
    for h in "ab":
        fake.create_document(1, "x.pdf", "/tmp/x", "pdf", None, 10, h)
    fake.docs[1]["status"] = "failed"
    assert c.post("/documents/reprocess-failed", headers=KEY).json() == {"queued": [1]}


def test_correction_fixes_total_and_revalidates(env):
    c, fake, _ = env
    fake.create_document(1, "x.pdf", "/tmp/x", "pdf", None, 10, "h")
    fake.invoices[1] = sample_invoice(total=__import__("decimal").Decimal("150.00"), review_status="needs_review")
    r = c.patch("/invoices/1", json={"total": "110.00"}, headers=KEY)
    assert r.status_code == 200
    _, changes, _, rules, status = fake.corrections[0]
    assert str(changes["total"]) == "110.00" and status == "corrected" and rules == []


def test_correction_with_still_wrong_values_stays_in_review(env):
    c, fake, _ = env
    fake.create_document(1, "x.pdf", "/tmp/x", "pdf", None, 10, "h")
    fake.invoices[1] = sample_invoice()
    c.patch("/invoices/1", json={"total": "999.00"}, headers=KEY)
    _, _, _, rules, status = fake.corrections[0]
    assert "total_mismatch" in rules and status == "needs_review"


def test_correction_rejects_invalid_values(env):
    c, fake, _ = env
    fake.create_document(1, "x.pdf", "/tmp/x", "pdf", None, 10, "h")
    fake.invoices[1] = sample_invoice()
    assert c.patch("/invoices/1", json={"total": "abc"}, headers=KEY).status_code == 422
    assert c.patch("/invoices/1", json={"invoice_date": "not a date"}, headers=KEY).status_code == 422
    assert c.patch("/invoices/99", json={"total": "1"}, headers=KEY).status_code == 404
    assert fake.corrections == []


def test_correction_can_clear_a_field(env):
    c, fake, _ = env
    fake.create_document(1, "x.pdf", "/tmp/x", "pdf", None, 10, "h")
    fake.invoices[1] = sample_invoice()
    c.patch("/invoices/1", json={"customer_name": ""}, headers=KEY)
    assert fake.corrections[0][1] == {"customer_name": None}


def test_approve_marks_ok(env):
    c, fake, _ = env
    fake.create_document(1, "x.pdf", "/tmp/x", "pdf", None, 10, "h")
    fake.invoices[1] = sample_invoice(review_status="needs_review")
    assert c.post("/invoices/1/approve", headers=KEY).json()["review_status"] == "ok"
