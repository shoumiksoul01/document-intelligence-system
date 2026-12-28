"""The VAT result in invoice lists, and filtering by it."""
from datetime import date
from decimal import Decimal as D

import pytest

for _pkg in ("fastapi", "httpx", "multipart", "psycopg", "pgvector"):
    pytest.importorskip(_pkg)

from fastapi.testclient import TestClient  # noqa: E402

import app.main as main  # noqa: E402
from app import auth  # noqa: E402
from fakes import FakeRepo, sample_invoice  # noqa: E402

MINE = "9990001110101"
ME = {"Authorization": "Bearer " + auth.make_token(1)}


def mushak(i, **kw):
    return sample_invoice(id=i, is_mushak63=True, currency="BDT", invoice_date=date.today(), supplier_bin="9995550000202",
                          supplier_address="Motijheel", customer_bin=MINE, customer_address="Tejgaon", vat_rate=D("15"),
                          tax=D("15.00"), total=D("115.00"), **kw)


@pytest.fixture
def client(monkeypatch):
    repo = FakeRepo()
    repo.create_user("one@example.com", "x")
    repo.create_document(1, "a.pdf", "p", "pdf", "application/pdf", 1, "h")
    repo.save_profile(1, "Demo Buyer", MINE)
    repo.invoices = {1: mushak(1), 2: mushak(2, review_status="needs_review"), 3: mushak(3, customer_name=None),
                     4: sample_invoice(id=4)}
    monkeypatch.setattr(main, "repo", repo)
    return TestClient(main.app)


def test_each_listed_mushak_carries_its_result_and_other_invoices_none(client):
    rows = {r["id"]: r for r in client.get("/invoices", headers=ME).json()}
    assert [rows[i]["vat"] and rows[i]["vat"]["status"] for i in (1, 2, 3, 4)] == ["safe", "check", "at_risk", None]
    assert "validation_errors" not in rows[1] and "supplier_bin" not in rows[1]


@pytest.mark.parametrize("status,ids", [("safe", [1]), ("check", [2]), ("at_risk", [3])])
def test_the_list_can_be_filtered_by_result(client, status, ids):
    assert [r["id"] for r in client.get(f"/invoices?vat={status}", headers=ME).json()] == ids


def test_limit_applies_after_the_filter(client):
    assert [r["id"] for r in client.get("/invoices?vat=at_risk&limit=1", headers=ME).json()] == [3]


def test_an_unknown_result_name_is_refused(client):
    assert client.get("/invoices?vat=maybe", headers=ME).status_code == 422
