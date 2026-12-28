"""VAT credit check: is the VAT charged the right amount at the standard rate?"""
from datetime import date
from decimal import Decimal as D

import pytest

from app.validation.vat import assess
from fakes import sample_invoice

TODAY = date(2026, 12, 20)
MINE = "9990001110101"


def check(**kw):
    base = dict(is_mushak63=True, currency="BDT", supplier_bin="9995550000202", supplier_address="Motijheel",
                customer_name="Demo Buyer", customer_bin=MINE, customer_address="Tejgaon",
                subtotal=D("1000.00"), sd_amount=None, vat_rate=D("15"), tax=D("150.00"), total=D("1150.00"))
    base.update(kw)
    out = assess(sample_invoice(**base), {"bin": MINE}, TODAY)
    return out["status"], {r["code"]: r for r in out["reasons"]}


def test_fifteen_percent_of_the_value_passes():
    assert check() == ("safe", {})


def test_vat_is_charged_on_value_plus_supplementary_duty():
    assert check(sd_amount=D("100.00"), tax=D("165.00"), total=D("1265.00")) == ("safe", {})
    assert "vat_amount" in check(sd_amount=D("100.00"), tax=D("150.00"))[1]


def test_up_to_one_taka_of_rounding_is_accepted():
    assert check(tax=D("151.00"))[0] == "safe"
    assert check(tax=D("148.99"))[0] == "at_risk"


def test_a_wrong_amount_is_a_doubt_until_a_person_has_looked():
    status, reasons = check(tax=D("300.00"), review_status="needs_review")
    assert status == "check" and reasons["vat_amount"]["field"] == "tax" and "150.00" in reasons["vat_amount"]["message"]
    assert check(tax=D("300.00"), review_status="corrected")[0] == "at_risk"


@pytest.mark.parametrize("rate,tax", [("7.5", "75.00"), ("5", "50.00"), ("10", "100.00")])
def test_a_reduced_rate_needs_checking(rate, tax):
    status, reasons = check(vat_rate=D(rate), tax=D(tax))
    assert status == "check" and list(reasons) == ["rate_not_standard"]


@pytest.mark.parametrize("kw", [dict(vat_rate=None), dict(tax=None), dict(tax=D("0")), dict(subtotal=None)])
def test_what_cannot_be_worked_out_is_never_safe(kw):
    status, reasons = check(**kw)
    assert status == "check" and reasons
