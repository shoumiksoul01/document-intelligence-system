"""VAT credit check: is it a Mushak 6.3, are both parties named on it, and is it really made out to this business?"""
from datetime import date
from decimal import Decimal as D

import pytest

from app.validation.vat import assess
from fakes import sample_invoice

TODAY = date(2026, 12, 20)
MINE = "9990001110101"
PROFILE = {"company_name": "Demo Buyer", "bin": MINE}


def mushak(**kw):
    base = dict(is_mushak63=True, currency="BDT", invoice_date=date(2026, 11, 15), supplier_name="Demo Supplier",
                supplier_bin="9995550000202", supplier_address="Motijheel, Dhaka", customer_name="Demo Buyer",
                customer_bin=MINE, customer_address="Tejgaon, Dhaka", vat_rate=D("15"), tax=D("15.00"), total=D("115.00"))
    base.update(kw)
    return sample_invoice(**base)


def check(inv, profile=PROFILE):
    out = assess(inv, profile, TODAY)
    return out["status"], {r["code"]: r for r in out["reasons"]}


def test_a_complete_invoice_to_this_business_passes():
    assert check(mushak()) == ("safe", {})


def test_other_invoices_cannot_be_judged():
    status, reasons = check(mushak(is_mushak63=False))
    assert status == "check" and list(reasons) == ["not_mushak"]


@pytest.mark.parametrize("field", ["supplier_name", "supplier_bin", "supplier_address",
                                   "customer_name", "customer_bin", "customer_address"])
def test_a_missing_party_detail_is_a_doubt_until_a_person_has_looked(field):
    status, reasons = check(mushak(**{field: None, "review_status": "needs_review"}))
    assert status == "check" and reasons["missing_party_detail"]["field"] == field
    status, reasons = check(mushak(**{field: None, "review_status": "ok"}))
    assert status == "at_risk" and reasons["missing_party_detail"]["level"] == "at_risk"


def test_an_invoice_still_waiting_for_review_is_never_safe():
    status, reasons = check(mushak(review_status="needs_review"))
    assert status == "check" and list(reasons) == ["not_reviewed"]


def test_an_invoice_made_out_to_another_bin_is_at_risk():
    status, reasons = check(mushak(customer_bin="9991112220101"))
    assert status == "at_risk" and reasons["buyer_bin_other"]["field"] == "customer_bin"


def test_only_the_last_four_digits_differing_is_a_doubt():
    status, reasons = check(mushak(customer_bin=MINE[:9] + "0909"))
    assert status == "check" and list(reasons) == ["buyer_bin_suffix"]


@pytest.mark.parametrize("field", ["supplier_bin", "customer_bin"])
def test_a_bin_without_13_digits_is_questioned_not_repaired(field):
    status, reasons = check(mushak(**{field: "12345"}))
    assert status == "check" and reasons["bin_format"]["field"] == field


def test_your_own_sales_invoice_is_recognised():
    status, reasons = check(mushak(supplier_bin=MINE, customer_bin="9991112220101"))
    assert status == "check" and list(reasons) == ["own_sale"]


def test_without_a_saved_bin_the_buyer_cannot_be_confirmed():
    status, reasons = check(mushak(), profile=None)
    assert status == "check" and list(reasons) == ["no_profile"]


def test_duplicates_are_at_risk_and_possible_duplicates_a_doubt():
    def issue(rule, severity):
        return {"rule": rule, "severity": severity, "field": "invoice_number", "message": "Same as invoice #3"}
    status, reasons = check(mushak(validation_errors=[issue("duplicate_invoice", "error")]))
    assert status == "at_risk" and list(reasons) == ["duplicate"]
    status, reasons = check(mushak(validation_errors=[issue("possible_duplicate", "warning")]))
    assert status == "check" and list(reasons) == ["possible_duplicate"]


def test_sums_that_still_do_not_add_up_are_never_safe():
    wrong = {"rule": "total_mismatch", "severity": "error", "field": "total", "message": "Total does not add up"}
    status, reasons = check(mushak(validation_errors=[wrong]))
    assert status == "check" and list(reasons) == ["sums_wrong"]


def test_one_certain_failure_outweighs_any_number_of_doubts():
    assert check(mushak(customer_bin="9991112220101", supplier_bin="12"))[0] == "at_risk"


def test_missing_party_details_also_put_a_mushak_into_review():
    from app.extraction.extractor import InvoiceResult
    from app.validation.rules import validate_invoice
    inv = InvoiceResult(1, 1, is_mushak63=True)
    flagged = {i.field for i in validate_invoice(inv) if i.rule == "missing_field" and i.severity == "warning"}
    assert {"supplier_bin", "supplier_address", "customer_bin", "customer_address"} <= flagged
    general = {i.field for i in validate_invoice(InvoiceResult(1, 1))}
    assert not general & {"supplier_bin", "supplier_address", "customer_bin", "customer_address"}


def test_the_api_returns_the_result_with_each_invoice(monkeypatch):
    for pkg in ("fastapi", "httpx", "multipart", "psycopg", "pgvector"):
        pytest.importorskip(pkg)
    from fastapi.testclient import TestClient

    import app.main as main
    from app import auth
    from fakes import FakeRepo
    repo = FakeRepo()
    repo.create_user("one@example.com", "x")
    repo.create_document(1, "a.pdf", "p", "pdf", "application/pdf", 1, "h")
    repo.invoices[1] = mushak()
    monkeypatch.setattr(main, "repo", repo)
    client, me = TestClient(main.app), {"Authorization": "Bearer " + auth.make_token(1)}
    assert client.get("/invoices/1", headers=me).json()["vat"]["reasons"][0]["code"] == "no_profile"
    repo.save_profile(1, "Demo Buyer", MINE)
    for invoice in (client.get("/invoices/1", headers=me).json(), client.get("/documents/1/invoices", headers=me).json()[0],
                    client.post("/invoices/1/approve", headers=me).json()):
        assert "no_profile" not in [r["code"] for r in invoice["vat"]["reasons"]]
