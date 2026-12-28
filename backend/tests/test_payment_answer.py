"""The person's answer to "was this paid through a bank or mobile banking?"."""
import pytest

for _pkg in ("fastapi", "httpx", "multipart", "psycopg", "pgvector"):
    pytest.importorskip(_pkg)

from fastapi.testclient import TestClient  # noqa: E402

import app.main as main  # noqa: E402
from app import auth  # noqa: E402
from fakes import FakeRepo, sample_invoice  # noqa: E402


def signed_in(uid):
    return {"Authorization": "Bearer " + auth.make_token(uid)}


@pytest.fixture
def setup(monkeypatch):
    repo = FakeRepo()
    repo.create_user("one@example.com", "x")
    repo.create_user("two@example.com", "x")
    repo.create_document(1, "a.pdf", "p", "pdf", "application/pdf", 1, "h")
    repo.invoices[1] = sample_invoice(review_status="needs_review", paid_by_bank=None, is_mushak63=True)
    monkeypatch.setattr(main, "repo", repo)
    return TestClient(main.app), repo


def test_the_answer_is_saved_without_approving_the_invoice(setup):
    client, repo = setup
    for answer in (True, False, None):
        r = client.put("/invoices/1/payment", json={"paid_by_bank": answer}, headers=signed_in(1))
        assert r.status_code == 200 and r.json()["paid_by_bank"] is answer and "vat" in r.json()
    assert repo.invoices[1]["review_status"] == "needs_review"


@pytest.mark.parametrize("body", [{}, {"paid_by_bank": "maybe"}, {"paid_by_bank": 7}])
def test_only_yes_no_or_not_answered_is_accepted(setup, body):
    assert setup[0].put("/invoices/1/payment", json=body, headers=signed_in(1)).status_code == 422


def test_nobody_else_can_answer(setup):
    client, repo = setup
    assert client.put("/invoices/1/payment", json={"paid_by_bank": True}, headers=signed_in(2)).status_code == 404
    assert client.put("/invoices/1/payment", json={"paid_by_bank": True}).status_code == 401
    assert repo.invoices[1]["paid_by_bank"] is None
