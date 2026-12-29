"""Reading a Mushak 6.3: the extra fields are asked for, checked against the page, and the sums include SD."""
from datetime import date
from decimal import Decimal

import pytest

from app.extraction.extractor import extract_invoice, is_mushak63
from app.validation.rules import validate_invoice

PAGE = """কর চালানপত্র মূসক-৬.৩
নিবন্ধিত ব্যক্তির নাম: শাপলা ডেমো ট্রেডার্স
নিবন্ধিত ব্যক্তির বিআইএন: ৯৯৯৪০৮৪৯৬-০৩০৩
চালানপত্র ইস্যুর ঠিকানা: ৪৫ পরীক্ষা এভিনিউ, ঢাকা
ক্রেতার নাম: সোনার তরী
ক্রেতার বিআইএন: 999000111 0101
ক্রেতার ঠিকানা: ১২ নমুনা সড়ক, ঢাকা
চালানপত্র নম্বর: ২০২৬/৭৫২৮
ইস্যুর তারিখ: ০৬/০৯/২০২৬
প্যাকিং কার্টন টি ২ ১০০.০০ ২০০.০০ ১০.০০ ১৯০.০০ ১০% ১৯.০০ ১৫% ৩১.৩৫ ২৪০.৩৫
সর্বমোট ১৯০.০০ ১৯.০০ ৩১.৩৫ ২৪০.৩৫"""

ANSWER = {"invoice_number": "২০২৬/৭৫২৮", "invoice_date": "০৬/০৯/২০২৬", "supplier_name": "শাপলা ডেমো ট্রেডার্স",
          "customer_name": "সোনার তরী", "subtotal": "১৯০.০০", "tax": "৩১.৩৫", "total": "২৪০.৩৫",
          "supplier_bin": "999408496-0303", "supplier_address": "৪৫ পরীক্ষা এভিনিউ, ঢাকা",
          "customer_bin": "৯৯৯০০০১১১-০১০১", "customer_address": "১২ নমুনা সড়ক, ঢাকা", "sd_amount": "১৯.০০",
          "vat_rate": "১৫%"}
LINE = {"description": "প্যাকিং কার্টন", "quantity": "২", "unit_price": "১০০.০০", "amount": "১৯০.০০"}


class Model:
    def __init__(self, **changes):
        self.answer = ANSWER | changes
        self.prompt = ""

    def complete_json(self, system, prompt):
        self.prompt = prompt
        return {k: {"value": v, "confidence": 0.9, "evidence": v} for k, v in self.answer.items()} | {"line_items": [LINE]}


@pytest.mark.parametrize("text", ["Mushak-6.3", "MUSHAK - 6.3", "Mushak-6,.3", "মূসক-৬.৩", "মুসক ৬.৩", "কর চালানপত্র"])
def test_the_form_is_recognised_from_the_page(text):
    assert is_mushak63(f"National Board of Revenue\n{text}\n")


@pytest.mark.parametrize("text", ["Tax Invoice", "Mushak-6.10", "মূসক-৯.১", "Invoice 6.3 kg"])
def test_other_documents_are_not_taken_for_it(text):
    assert not is_mushak63(text)


def test_the_extra_fields_are_asked_for_only_on_a_mushak():
    model = Model()
    extract_invoice(PAGE, 1, 1, model)
    assert "supplier_bin" in model.prompt and "sd_amount" in model.prompt
    extract_invoice("INVOICE No 42 total 10", 1, 1, model)
    assert "supplier_bin" not in model.prompt


def test_all_details_are_read():
    r = extract_invoice(PAGE, 1, 1, Model())
    assert r.warnings == [] and r.is_mushak63
    assert (r.supplier_bin, r.customer_bin) == ("9994084960303", "9990001110101")
    assert r.supplier_address == ANSWER["supplier_address"] and r.customer_address == ANSWER["customer_address"]
    assert r.sd_amount == Decimal("19.00") and r.vat_rate == Decimal("15")
    assert r.currency == "BDT"                      # not printed on the form, but it is always taka
    assert r.invoice_date == date(2026, 9, 6)       # always day first on this form, so nothing to warn about
    assert r.line_items[0].amount == Decimal("190.00")


def test_values_that_are_not_on_the_page_are_removed():
    r = extract_invoice(PAGE, 1, 1, Model(customer_bin="999000111-0909", sd_amount="500.00", vat_rate="7.5",
                                          supplier_address="1 Invented Road"))
    assert (r.customer_bin, r.sd_amount, r.vat_rate, r.supplier_address) == (None, None, None, None)
    assert len(r.warnings) == 4


def test_sums_include_supplementary_duty_and_allow_a_line_discount():
    # 190 value + 19 SD + 31.35 VAT = 240.35, and 2 x 100 less a discount of 10 is 190.
    r = extract_invoice(PAGE, 1, 1, Model())
    assert [i.rule for i in validate_invoice(r, today=date(2026, 12, 1))] == []
    r.sd_amount = Decimal("0.00")
    assert "total_mismatch" in [i.rule for i in validate_invoice(r, today=date(2026, 12, 1))]


def test_a_mushak_line_cannot_be_worth_more_than_quantity_times_price():
    r = extract_invoice(PAGE, 1, 1, Model())
    r.line_items[0].amount = Decimal("250.00")
    assert "line_item_mismatch" in [i.rule for i in validate_invoice(r, today=date(2026, 12, 1))]


# The model answers "no single rate" on some invoices that do have one, seen on the live app.
@pytest.mark.parametrize("answer", [None, ""])
def test_a_missing_rate_is_taken_from_the_sums_when_they_show_15_percent(answer):
    r = extract_invoice(PAGE, 1, 1, Model(vat_rate=answer))         # (190 + 19) x 15% = 31.35
    assert r.vat_rate == Decimal("15") and r.warnings == []


@pytest.mark.parametrize("page, changes", [
    (PAGE.replace("৩১.৩৫", "২০.৯০"), {"tax": "২০.৯০"}),      # the VAT is not 15% of value plus duty
    (PAGE.replace("১৫%", ""), {}),                            # 15% is not printed anywhere
    (PAGE.replace("১৯.০০ ", ""), {"sd_amount": None}),        # without the duty the sum does not work out
])
def test_no_rate_is_made_up(page, changes):
    assert extract_invoice(page, 1, 1, Model(vat_rate=None, **changes)).vat_rate is None
