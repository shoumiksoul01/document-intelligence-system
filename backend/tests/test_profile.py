"""Each person's own business name and BIN, which purchase invoices are checked against."""
import pytest

for _pkg in ("fastapi", "httpx", "multipart", "psycopg", "pgvector"):
    pytest.importorskip(_pkg)

from fastapi.testclient import TestClient  # noqa: E402

import app.main as main  # noqa: E402
from app import auth  # noqa: E402
from fakes import FakeRepo  # noqa: E402


def signed_in(uid):
    return {"Authorization": "Bearer " + auth.make_token(uid)}


@pytest.fixture
def client(monkeypatch):
    fake = FakeRepo()
    fake.create_user("one@example.com", "x")
    fake.create_user("two@example.com", "x")
    monkeypatch.setattr(main, "repo", fake)
    return TestClient(main.app)


def test_a_new_account_has_no_business_details(client):
    assert client.get("/profile", headers=signed_in(1)).json() == {"company_name": None, "bin": None}


def test_saving_keeps_the_bin_as_digits(client):
    r = client.put("/profile", json={"company_name": "  সোনার তরী  ", "bin": "৯৯৯০০০১১১-০১০১"}, headers=signed_in(1))
    assert r.status_code == 200 and r.json() == {"company_name": "সোনার তরী", "bin": "9990001110101"}
    client.put("/profile", json={"company_name": "New name", "bin": "999000111-0202"}, headers=signed_in(1))
    assert client.get("/profile", headers=signed_in(1)).json() == {"company_name": "New name", "bin": "9990001110202"}


@pytest.mark.parametrize("body", [{"company_name": "A", "bin": "12345"}, {"company_name": "A", "bin": ""},
                                  {"company_name": "  ", "bin": "999000111-0101"}, {"company_name": "A" * 201, "bin": "999000111-0101"}])
def test_incomplete_or_wrong_details_are_refused(client, body):
    assert client.put("/profile", json=body, headers=signed_in(1)).status_code == 422


def test_details_are_private_to_their_account(client):
    client.put("/profile", json={"company_name": "Mine", "bin": "999000111-0101"}, headers=signed_in(1))
    assert client.get("/profile", headers=signed_in(2)).json() == {"company_name": None, "bin": None}
    assert client.get("/profile").status_code == 401
    assert client.put("/profile", json={"company_name": "x", "bin": "999000111-0101"}).status_code == 401
