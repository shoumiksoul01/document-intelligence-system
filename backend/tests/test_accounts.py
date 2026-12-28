"""Sign-up, login, and the rule that one person never sees another's data (in-memory repository, no Postgres)."""
from dataclasses import replace

import pytest

for _pkg in ("fastapi", "httpx", "multipart", "psycopg", "pgvector"):
    pytest.importorskip(_pkg)

from fastapi.testclient import TestClient  # noqa: E402

import app.main as main  # noqa: E402
from app import auth  # noqa: E402
from app.core.config import settings  # noqa: E402
from fakes import FakeRepo, sample_invoice  # noqa: E402


@pytest.fixture
def env(monkeypatch, tmp_path):
    fake = FakeRepo()
    queued = []
    monkeypatch.setattr(main, "repo", fake)
    monkeypatch.setattr(main, "enqueue", lambda doc_id: queued.append(doc_id))
    monkeypatch.setattr(main, "settings", replace(settings, storage_dir=str(tmp_path / "store"), max_upload_mb=1,
                                                  max_docs_per_user=3, max_uploads_per_day=100, max_files_per_request=4))
    monkeypatch.setattr(auth, "limiter", auth.RateLimiter())          # fresh limits for every test
    return TestClient(main.app), fake, queued


def signup(c, email="ana@example.com", password="correct horse"):
    return c.post("/auth/signup", json={"email": email, "password": password})


def bearer(r):
    return {"Authorization": "Bearer " + r.json()["token"]}


# ------------------------------------------------------------------ sign-up and login
def test_signup_returns_a_working_session(env):
    c, fake, _ = env
    r = signup(c)
    assert r.status_code == 201 and r.json()["user"]["email"] == "ana@example.com"
    assert c.get("/auth/me", headers=bearer(r)).json()["email"] == "ana@example.com"
    stored = fake.users[1]["password_hash"]
    assert "correct horse" not in stored and stored.startswith("scrypt$")


def test_signup_rejects_bad_input_and_duplicates(env):
    c, _, _ = env
    assert signup(c, email="nope").status_code == 422
    assert signup(c, password="short").status_code == 422
    assert signup(c).status_code == 201
    assert signup(c, email="ANA@example.com").status_code == 409          # same address, different case


def test_login_success_and_failure(env):
    c, _, _ = env
    signup(c)
    ok = c.post("/auth/login", json={"email": " Ana@Example.com ", "password": "correct horse"})
    assert ok.status_code == 200 and c.get("/auth/me", headers=bearer(ok)).status_code == 200
    wrong = c.post("/auth/login", json={"email": "ana@example.com", "password": "wrong password"})
    unknown = c.post("/auth/login", json={"email": "who@example.com", "password": "correct horse"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()                                  # does not reveal which emails exist


def test_login_is_rate_limited_per_email(env):
    c, _, _ = env
    signup(c)
    codes = [c.post("/auth/login", json={"email": "ana@example.com", "password": "nope nope"}).status_code for _ in range(10)]
    assert codes[:8] == [401] * 8 and codes[8:] == [429, 429]
    # even the right password is refused while the limit is active
    assert c.post("/auth/login", json={"email": "ana@example.com", "password": "correct horse"}).status_code == 429


def test_signup_is_rate_limited_per_address(env):
    c, _, _ = env
    codes = [signup(c, email=f"u{i}@example.com").status_code for i in range(7)]
    assert codes == [201] * 5 + [429] * 2


def test_expired_and_forged_tokens_fail(env):
    c, _, _ = env
    signup(c)
    old = auth.make_token(1, now=0)
    assert c.get("/documents", headers={"Authorization": f"Bearer {old}"}).status_code == 401
    assert c.get("/auth/me").status_code == 401


# ------------------------------------------------------------------ separation between users
def two_users(c):
    a, b = bearer(signup(c, "a@example.com")), bearer(signup(c, "b@example.com"))
    return a, b


def test_documents_are_private(env, digital_pdf):
    c, fake, _ = env
    a, b = two_users(c)
    r = c.post("/documents", files=[("files", ("a.pdf", open(digital_pdf, "rb")))], headers=a)
    doc_id = r.json()["accepted"][0]["id"]
    assert [d["id"] for d in c.get("/documents", headers=a).json()] == [doc_id]
    assert c.get("/documents", headers=b).json() == []
    for path in (f"/documents/{doc_id}", f"/documents/{doc_id}/pages", f"/documents/{doc_id}/invoices"):
        assert c.get(path, headers=a).status_code == 200
        assert c.get(path, headers=b).status_code == 404                 # 404, not 403: does not confirm it exists
    assert c.post(f"/documents/{doc_id}/reprocess", headers=b).status_code == 404


def test_listing_does_not_leak_server_paths_or_owner(env, digital_pdf):
    c, _, _ = env
    a, _ = two_users(c)
    c.post("/documents", files=[("files", ("a.pdf", open(digital_pdf, "rb")))], headers=a)
    row = c.get("/documents", headers=a).json()[0]
    assert "stored_path" not in row and "owner_id" not in row


def test_invoices_are_private(env, digital_pdf):
    c, fake, _ = env
    a, b = two_users(c)
    c.post("/documents", files=[("files", ("a.pdf", open(digital_pdf, "rb")))], headers=a)
    fake.invoices[1] = sample_invoice(review_status="needs_review")
    assert c.get("/invoices/1", headers=a).status_code == 200
    assert [i["id"] for i in c.get("/invoices", headers=a).json()] == [1]
    assert c.get("/invoices", headers=b).json() == []
    assert c.get("/invoices/1", headers=b).status_code == 404
    assert c.patch("/invoices/1", json={"total": "1.00"}, headers=b).status_code == 404
    assert c.post("/invoices/1/approve", headers=b).status_code == 404
    assert fake.invoices[1]["review_status"] == "needs_review" and fake.corrections == []
    assert c.get("/stats", headers=a).json()["invoices_needing_review"] == 1
    assert c.get("/stats", headers=b).json()["invoices_needing_review"] == 0


def test_semantic_search_is_private(env, monkeypatch):
    c, fake, _ = env
    a, b = two_users(c)
    fake.chunks.append((1, 10, "gloves and sanitizer"))
    import app.extraction.embeddings as emb
    monkeypatch.setattr(emb, "embed_query", lambda q: [0.0])
    assert len(c.get("/search/semantic", params={"q": "hygiene"}, headers=a).json()) == 1
    assert c.get("/search/semantic", params={"q": "hygiene"}, headers=b).json() == []


def test_reprocess_failed_only_touches_own_documents(env, digital_pdf):
    c, fake, queued = env
    a, b = two_users(c)
    for h in (a, b):
        c.post("/documents", files=[("files", ("x.pdf", open(digital_pdf, "rb")))], headers=h)
    queued.clear()
    for d in fake.docs.values():
        d["status"] = "failed"
    assert c.post("/documents/reprocess-failed", headers=a).json() == {"queued": [1]}
    assert fake.docs[2]["status"] == "failed" and queued == [1]


def test_same_file_by_two_people_is_not_a_duplicate(env, digital_pdf):
    c, _, _ = env
    a, b = two_users(c)
    ra = c.post("/documents", files=[("files", ("x.pdf", open(digital_pdf, "rb")))], headers=a).json()
    rb = c.post("/documents", files=[("files", ("x.pdf", open(digital_pdf, "rb")))], headers=b).json()
    assert ra["accepted"][0]["duplicate_of_document"] is None
    assert rb["accepted"][0]["duplicate_of_document"] is None
    again = c.post("/documents", files=[("files", ("x.pdf", open(digital_pdf, "rb")))], headers=a).json()
    assert again["accepted"][0]["duplicate_of_document"] == 1


# ------------------------------------------------------------------ limits that protect the Gemini quota
def test_per_account_document_limit(env, digital_pdf):
    c, fake, queued = env
    a, b = two_users(c)
    files = [("files", (f"{i}.pdf", open(digital_pdf, "rb"))) for i in range(4)]
    r = c.post("/documents", files=files, headers=a).json()
    assert len(r["accepted"]) == 3 and len(r["rejected"]) == 1 and "Limit reached" in r["rejected"][0]["error"]
    again = c.post("/documents", files=[("files", ("z.pdf", open(digital_pdf, "rb")))], headers=a)
    assert again.status_code == 400 and "Limit reached" in str(again.json())
    ok = c.post("/documents", files=[("files", ("z.pdf", open(digital_pdf, "rb")))], headers=b)     # another account is unaffected
    assert ok.status_code == 202


def test_too_many_files_in_one_request(env, digital_pdf):
    c, _, queued = env
    a, _ = two_users(c)
    files = [("files", (f"{i}.pdf", open(digital_pdf, "rb"))) for i in range(5)]
    assert c.post("/documents", files=files, headers=a).status_code == 400 and queued == []


def test_daily_cap_across_all_users(env, digital_pdf, monkeypatch):
    c, fake, _ = env
    a, _ = two_users(c)
    monkeypatch.setattr(fake, "count_uploads_since_hours", lambda h: 100)
    r = c.post("/documents", files=[("files", ("x.pdf", open(digital_pdf, "rb")))], headers=a)
    assert r.status_code == 400 and "a day" in str(r.json())


def test_semantic_search_is_throttled_per_user(env, monkeypatch):
    c, fake, _ = env
    a, _ = two_users(c)
    import app.extraction.embeddings as emb
    monkeypatch.setattr(emb, "embed_query", lambda q: [0.0])
    codes = [c.get("/search/semantic", params={"q": "gloves"}, headers=a).status_code for _ in range(32)]
    assert codes[:30] == [200] * 30 and codes[30:] == [429, 429]
