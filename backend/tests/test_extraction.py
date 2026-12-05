from datetime import date
from decimal import Decimal

from app.extraction.extractor import extract_document, split_invoices
from app.extraction.normalize import normalize_currency, parse_amount, parse_date

DOC = """INVOICE
Invoice No: INV-2026-0042
Date: 2026-11-15
Supplier: Acme Supplies Ltd
Customer: Care Guide BD
Item A 2 x 50.00 100.00
Item B 1 x 25.00 25.00
Subtotal: 125.00
Tax: 12.50
Total: 137.50 USD"""


def f(value=None, conf=0.9, ev=None):
    return {"value": value, "confidence": conf, "evidence": ev}


class FakeLLM:
    def __init__(self, payload):
        self.payload, self.calls = payload, 0

    def complete_json(self, system, prompt):
        self.calls += 1
        return self.payload


GOOD = {
    "invoice_number": f("INV-2026-0042"), "invoice_date": f("2026-11-15", ev="Date: 2026-11-15"),
    "supplier_name": f("Acme Supplies Ltd"), "customer_name": f("Care Guide BD"),
    "subtotal": f("125.00"), "tax": f("12.50"), "total": f("137.50"), "currency": f("USD"),
    "line_items": [
        {"description": "Item A", "quantity": 2, "unit_price": "50.00", "amount": "100.00"},
        {"description": "Item B", "quantity": 1, "unit_price": "25.00", "amount": "25.00"},
    ],
}


# ---------- normalization ----------
def test_parse_amount_formats():
    assert parse_amount("1,234.50") == Decimal("1234.50")
    assert parse_amount("1.234,50") == Decimal("1234.50")
    assert parse_amount("৳ 12,500") == Decimal("12500.00")
    assert parse_amount("(12.00)") == Decimal("-12.00")
    assert parse_amount("abc") is None
    assert parse_amount(None) is None


def test_parse_date_iso_and_ambiguous():
    assert parse_date("2026-11-15") == (date(2026, 11, 15), None)
    d, warn = parse_date("03/04/2026")
    assert d == date(2026, 4, 3) and "Ambiguous" in warn
    assert parse_date("15 Nov 2026")[0] == date(2026, 11, 15)
    assert parse_date("not a date")[0] is None


def test_currency_normalization():
    assert normalize_currency("৳") == "BDT"
    assert normalize_currency("usd") == "USD"
    assert normalize_currency("dollars?") is None


# ---------- extraction ----------
def test_clean_extraction():
    out = extract_document([(1, DOC)], FakeLLM(GOOD))
    assert len(out) == 1
    r = out[0]
    assert r.invoice_number == "INV-2026-0042"
    assert r.invoice_date == date(2026, 11, 15)
    assert (r.subtotal, r.tax, r.total) == (Decimal("125.00"), Decimal("12.50"), Decimal("137.50"))
    assert r.currency == "USD" and len(r.line_items) == 2
    assert r.warnings == []


def test_invented_values_are_removed():
    bad = dict(GOOD, supplier_name=f("Globex Corporation"), total=f("999.00"),
               invoice_number=f("INV-9999"))
    r = extract_document([(1, DOC)], FakeLLM(bad))[0]
    assert r.supplier_name is None and r.total is None and r.invoice_number is None
    assert len([w for w in r.warnings if "not found" in w]) == 3
    assert r.subtotal == Decimal("125.00")          # grounded values are kept


def test_missing_fields_stay_none():
    sparse = {k: f(None, 0) for k in GOOD if k != "line_items"}
    sparse["line_items"] = []
    sparse["invoice_number"] = f("INV-2026-0042")
    r = extract_document([(1, DOC)], FakeLLM(sparse))[0]
    assert r.total is None and r.customer_name is None and r.invoice_number == "INV-2026-0042"


def test_garbage_llm_output_does_not_crash():
    for payload in ({}, {"invoice_number": "oops"}, {"line_items": "x"}, {"total": {"value": "abc"}}):
        extract_document([(1, DOC)], FakeLLM(payload))


def test_nothing_found_returns_no_invoice():
    empty = {k: f(None, 0) for k in GOOD if k != "line_items"}
    empty["line_items"] = []
    assert extract_document([(1, "just a letter, hello")], FakeLLM(empty)) == []


def test_split_multi_invoice_pdf():
    pages = [(1, "Invoice No: A-100\nTotal 10.00"), (2, "continued items"),
             (3, "Invoice No: B-200\nTotal 20.00"), (4, "Invoice No: B-200\nPage 2")]
    segs = split_invoices(pages)
    assert [(s, e) for s, e, _ in segs] == [(1, 2), (3, 4)]


def test_each_segment_gets_its_own_llm_call():
    pages = [(1, "Invoice No: A-100\nTotal 10.00"), (2, "Invoice No: B-200\nTotal 20.00")]
    llm = FakeLLM({"invoice_number": f("A-100"), "line_items": []})
    extract_document(pages, llm)
    assert llm.calls == 2


def test_wrapped_line_item_fields_are_unwrapped():
    """Some models wrap line-item fields like header fields; they must still parse into plain values."""
    wrapped = dict(GOOD, line_items=[
        {"description": f("Item A", 1, "Item A"), "quantity": f(2), "unit_price": f("50.00"), "amount": f("100.00")},
    ])
    r = extract_document([(1, DOC)], FakeLLM(wrapped))[0]
    li = r.line_items[0]
    assert li.description == "Item A"
    assert li.quantity == Decimal("2")
    assert (li.unit_price, li.amount) == (Decimal("50.00"), Decimal("100.00"))
