"""The details a Mushak 6.3 carries beyond an ordinary invoice can be stored and corrected."""
from decimal import Decimal

import pytest

from app.extraction.normalize import normalize_bin, parse_rate
from fakes import sample_invoice


def test_a_bin_is_kept_as_thirteen_digits_however_it_is_written():
    for raw in ("999000111-0101", "999000111 0101", "৯৯৯০০০১১১-০১০১", "9990001110101"):
        assert normalize_bin(raw) == "9990001110101", raw


def test_a_bin_that_is_not_thirteen_digits_is_kept_as_read():
    # Never repaired or guessed: the checks will flag it for a person.
    assert normalize_bin("99900011-0101") == "99900011-0101"
    assert normalize_bin("  ") is None and normalize_bin(None) is None


def test_vat_rates():
    assert parse_rate("15%") == Decimal("15") and parse_rate("৭.৫ %") == Decimal("7.5") and parse_rate(15) == Decimal("15")
    for bad in ("abc", "150", "-5", "", None):
        assert parse_rate(bad) is None, bad


@pytest.fixture
def api(monkeypatch):
    for package in ("fastapi", "httpx", "multipart", "psycopg", "pgvector"):
        pytest.importorskip(package)
    from fastapi.testclient import TestClient

    import app.main as main
    from app import auth
    from fakes import FakeRepo

    fake = FakeRepo()
    fake.create_user("one@example.com", "x")
    fake.create_document(1, "x.pdf", "/tmp/x", "pdf", None, 10, "h")
    fake.invoices[1] = sample_invoice(is_mushak63=True)
    monkeypatch.setattr(main, "repo", fake)
    return TestClient(main.app, headers={"Authorization": "Bearer " + auth.make_token(1)}), fake


def test_vat_details_can_be_corrected(api):
    client, fake = api
    r = client.patch("/invoices/1", json={"supplier_bin": "৯৯৯২২২৩৩৩-০২০২", "customer_bin": "999000111-0101",
                                          "supplier_address": "45 Test Avenue", "customer_address": "12 Sample Road",
                                          "sd_amount": "1,000.00", "vat_rate": "15%"})
    assert r.status_code == 200
    changes = fake.corrections[0][1]
    assert changes["supplier_bin"] == "9992223330202" and changes["customer_bin"] == "9990001110101"
    assert changes["sd_amount"] == Decimal("1000.00") and changes["vat_rate"] == Decimal("15")


def test_an_impossible_vat_rate_is_refused(api):
    client, fake = api
    assert client.patch("/invoices/1", json={"vat_rate": "150"}).status_code == 422
    assert fake.corrections == []
