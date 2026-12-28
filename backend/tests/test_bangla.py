"""Bangla text must survive normalization, grounding, date and amount parsing and duplicate matching."""
import unicodedata
from datetime import date
from decimal import Decimal

from app.extraction.extractor import extract_invoice, split_invoices
from app.extraction.normalize import norm_text, normalize_currency, numbers_in_text, parse_amount, parse_date
from app.validation.rules import validate_invoice


class Says:
    """A model that answers with the given header values."""
    def __init__(self, **values):
        self.values = values

    def complete_json(self, system, prompt):
        return {k: {"value": v, "confidence": 0.9, "evidence": v} for k, v in self.values.items()}


def test_norm_text_keeps_bangla_letters_and_vowel_signs():
    assert norm_text("সোনার তরী, ঢাকা।") == "সোনার তরী ঢাকা"


def test_two_ways_of_typing_the_same_letter_match():
    one_code_point, two_code_points = "বা\u09dcি", "বা\u09a1\u09bcি"
    assert norm_text(one_code_point) == norm_text(two_code_points)


def test_bangla_digits_match_western_digits():
    assert norm_text("চালান ২০২৬/৭৫২৮") == norm_text("চালান 2026/7528")


def test_amounts_with_taka_prefixes_and_suffixes():
    for raw in ("৳ ১,২৫,০০০/-", "Tk. 1,25,000", "Rs. 1,25,000.00", "১,২৫,০০০.০০ টাকা"):
        assert parse_amount(raw) == Decimal("125000.00"), raw
    assert parse_amount("Tk. 1,500") == Decimal("1500.00")
    assert Decimal("125000.00") in numbers_in_text("সর্বমোট: ১,২৫,০০০/-")


def test_bangla_dates():
    for raw in ("০৬/০৯/২০২৬", "০৬-০৯-২০২৬ ইং", "৬ সেপ্টেম্বর ২০২৬", "৬ই সেপ্টেম্বর, ২০২৬", "6 সেপ্টেম্বর, 2026 খ্রি."):
        assert parse_date(raw)[0] == date(2026, 9, 6), raw
    assert parse_date("১৫ ফেব্রুয়ারি ২০২৬")[0] == date(2026, 2, 15)
    assert parse_date(unicodedata.normalize("NFD", "১৫ জানুয়ারী ২০২৬"))[0] == date(2026, 1, 15)


def test_taka_written_in_bangla_is_bdt():
    for raw in ("টাকা", "Tk.", "taka", "৳"):
        assert normalize_currency(raw) == "BDT", raw


def test_bangla_values_are_kept_by_the_grounding_check():
    text = "নিবন্ধিত ব্যক্তির নাম: শাপলা ডেমো ট্রেডার্স\nচালানপত্র নম্বর: ২০২৬/৭৫২৮\nইস্যুর তারিখ: ১৬/০৯/২০২৬\nমোট টাকা ১,১৫০.০০"
    r = extract_invoice(text, 1, 1, Says(supplier_name="শাপলা ডেমো ট্রেডার্স", invoice_number="2026/7528",
                                         invoice_date="১৬/০৯/২০২৬", total="১,১৫০.০০", currency="BDT"))
    assert r.warnings == []
    assert r.supplier_name == "শাপলা ডেমো ট্রেডার্স" and r.invoice_number == "2026/7528"
    assert r.invoice_date == date(2026, 9, 16) and r.total == Decimal("1150.00") and r.currency == "BDT"


def test_a_bangla_name_that_is_not_in_the_document_is_still_removed():
    r = extract_invoice("নাম: শাপলা ডেমো ট্রেডার্স", 1, 1, Says(supplier_name="যমুনা ডেমো ট্রেডার্স"))
    assert r.supplier_name is None and r.warnings


def test_invoice_number_is_stored_with_western_digits():
    r = extract_invoice("চালানপত্র নম্বর: ২০২৬/৭৫২৮", 1, 1, Says(invoice_number="২০২৬/৭৫২৮"))
    assert r.invoice_number == "2026/7528"


def test_pages_split_on_bangla_invoice_number_labels():
    pages = [(1, "চালানপত্র নম্বর: ২০২৬/০০০১"), (2, "চালানপত্র নম্বর: ২০২৬/০০০১"), (3, "চালান নং- ২০২৬/০০০২")]
    assert [(s, e) for s, e, _ in split_invoices(pages)] == [(1, 2), (3, 3)]


def test_different_bangla_suppliers_are_not_duplicates():
    class Invoice:
        invoice_number, supplier_name, customer_name = "100", "শাপলা", "সোনার তরী"
        invoice_date, currency = date(2026, 9, 6), "BDT"
        subtotal = tax = None
        total = Decimal("10")
        line_items, confidence, warnings = [], {}, []

    other = {"id": 7, "invoice_number": "১০০", "supplier_name": "যমুনা", "total": Decimal("10"),
             "invoice_date": date(2026, 9, 6)}
    rules = [i.rule for i in validate_invoice(Invoice(), [other], today=date(2026, 12, 1))]
    assert "duplicate_invoice" not in rules and "possible_duplicate" not in rules
    same = other | {"supplier_name": "শাপলা"}
    assert "duplicate_invoice" in [i.rule for i in validate_invoice(Invoice(), [same], today=date(2026, 12, 1))]
