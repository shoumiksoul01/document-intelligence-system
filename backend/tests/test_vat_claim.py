"""VAT credit check: is the claim still in time, and was a large invoice paid through a bank?"""
import random
from datetime import date
from decimal import Decimal as D

import pytest

from app.extraction.normalize import normalize_bin
from app.validation.vat import assess, claim_deadline
from eval import generate_mushak as gm
from fakes import sample_invoice

MINE = "9990001110101"
PROFILE = {"company_name": "Demo Buyer", "bin": MINE}


def check(today=date(2026, 12, 20), **kw):
    base = dict(is_mushak63=True, currency="BDT", invoice_date=date(2026, 11, 15), supplier_bin="9995550000202",
                supplier_address="Motijheel", customer_name="Demo Buyer", customer_bin=MINE, customer_address="Tejgaon",
                subtotal=D("1000.00"), sd_amount=None, vat_rate=D("15"), tax=D("150.00"), total=D("1150.00"),
                paid_by_bank=None)
    base.update(kw)
    out = assess(sample_invoice(**base), PROFILE, today)
    return out["status"], {r["code"]: r for r in out["reasons"]}


@pytest.mark.parametrize("bought,deadline", [
    (date(2026, 6, 1), date(2027, 1, 15)), (date(2026, 6, 30), date(2027, 1, 15)),
    (date(2026, 5, 31), date(2026, 12, 15)), (date(2026, 7, 31), date(2027, 2, 15)),
    (date(2025, 12, 31), date(2026, 7, 15)), (date(2026, 1, 1), date(2026, 8, 15)),
])
def test_the_return_for_the_sixth_following_month_is_the_last_chance(bought, deadline):
    assert claim_deadline(bought) == deadline


def test_on_the_deadline_day_it_can_still_be_claimed_and_the_next_day_it_cannot():
    status, reasons = check(today=date(2026, 12, 15), invoice_date=date(2026, 5, 31))
    assert status == "check" and "15 December 2026" in reasons["claim_last_chance"]["message"]
    status, reasons = check(today=date(2026, 12, 16), invoice_date=date(2026, 5, 31))
    assert status == "at_risk" and reasons["claim_expired"]["field"] == "invoice_date"


def test_the_warning_starts_with_the_last_tax_period():
    assert check(today=date(2026, 11, 30), invoice_date=date(2026, 6, 10))[0] == "safe"
    assert "claim_last_chance" in check(today=date(2026, 12, 1), invoice_date=date(2026, 6, 10))[1]


def test_the_result_says_when_to_claim_by():
    out = assess(sample_invoice(is_mushak63=True, invoice_date=date(2026, 11, 15)), PROFILE, date(2026, 12, 20))
    assert out["claim_by"] == date(2027, 6, 15)


@pytest.mark.parametrize("kw,code", [(dict(invoice_date=None), "no_date"), (dict(currency="USD"), "not_taka"),
                                     (dict(currency=None), "not_taka"), (dict(total=None), "no_total")])
def test_without_a_date_taka_or_a_total_it_needs_checking(kw, code):
    status, reasons = check(**kw)
    assert status == "check" and code in reasons


def test_only_invoices_above_one_lakh_need_a_bank_payment():
    large = dict(subtotal=D("100000.00"), tax=D("15000.00"), total=D("115000.00"))
    status, reasons = check(**large)
    assert status == "check" and reasons["payment_unknown"]["field"] == "paid_by_bank"
    status, reasons = check(**large, paid_by_bank=False)
    assert status == "at_risk" and list(reasons) == ["paid_cash"]
    assert check(**large, paid_by_bank=True) == ("safe", {})
    assert check(subtotal=D("86956.52"), tax=D("13043.48"), total=D("100000.00"), paid_by_bank=False) == ("safe", {})


def test_every_made_up_sample_gets_the_result_it_was_built_to_get():
    invoices = gm.make_set(random.Random(42), 144)
    profile = {"bin": normalize_bin(gm.PROFILE["bin"])}
    wrong = []
    for s in invoices:
        stored = sample_invoice(
            is_mushak63=True, currency="BDT", review_status="ok", paid_by_bank=None,
            invoice_number=s["invoice_number"], invoice_date=date.fromisoformat(s["invoice_date"]),
            supplier_name=s["supplier_name"], supplier_address=s["supplier_address"], supplier_bin=normalize_bin(s["supplier_bin"]),
            customer_name=s["customer_name"], customer_address=s["customer_address"],
            customer_bin=normalize_bin(s["customer_bin"]) if s["customer_bin"] else None,
            subtotal=D(s["subtotal"]), sd_amount=D(s["sd_amount"]), vat_rate=D(s["vat_rate"]), tax=D(s["tax"]), total=D(s["total"]),
            validation_errors=[{"rule": "duplicate_invoice", "severity": "error", "field": "invoice_number", "message": ""}]
            if s["plant"] == "duplicate" else [])
        got = assess(stored, profile, gm.AS_OF)["status"]
        if got != s["expected_status"]:
            wrong.append((s["idx"], s["plant"], s["expected_status"], got))
    assert not wrong, wrong[:5]


def test_the_result_says_whether_to_ask_how_it_was_paid():
    for total, asks in ((D("115000.00"), True), (D("100000.00"), False), (None, False)):
        out = assess(sample_invoice(is_mushak63=True, total=total, paid_by_bank=True), PROFILE, date(2026, 12, 20))
        assert out["asks_payment"] is asks
