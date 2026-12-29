"""Values a person should compare with the paper: hard to read on the scan, or not checkable by any sum."""
from datetime import date
from decimal import Decimal

from app import services
from app.extraction.extractor import InvoiceResult, LineItem
from app.processing.types import ExtractedDocument, PageResult
from app.validation.rules import unclear_values, validate_invoice
from app.validation.vat import assess
from tests.test_services import GoodLLM, f, store_for


def invoice(**values):
    r = InvoiceResult(1, 1, invoice_number="CH-2026-0042", invoice_date=date(2026, 11, 5),
                      supplier_bin="0001112220101", customer_bin="0003334440202", total=Decimal("115.00"))
    for k, v in values.items():
        setattr(r, k, v)
    return r


def fields(issues):
    return [i.field for i in issues]


def test_a_number_read_from_an_unsure_word_is_pointed_out():
    issues = unclear_values(invoice(), ["CH-২০২৬-০০৪২"])
    assert fields(issues) == ["invoice_number"]
    assert issues[0].rule == "unclear_scan" and issues[0].severity == "warning"


def test_unsure_bins_and_dates_are_pointed_out():
    issues = unclear_values(invoice(), ["000111222-0101,", "০৫/১১/২০২৬", "০০০৩৩৩৪৪৪-০২০২"])
    assert fields(issues) == ["invoice_date", "supplier_bin", "customer_bin"]


def test_an_iso_date_is_recognised_too():
    assert fields(unclear_values(invoice(), ["2026-11-05"])) == ["invoice_date"]


def test_other_unsure_words_and_amounts_are_not_reported():
    # Amounts are checked by the sums; their reading confidence says little about whether they are right.
    assert unclear_values(invoice(), ["115.00", "2026", "42", "১৫%"]) == []


def test_a_mushak_total_that_no_sum_can_check_is_pointed_out():
    r = invoice(is_mushak63=True, subtotal=None, tax=None)
    assert "unchecked_total" in [i.rule for i in validate_invoice(r)]


def test_a_total_that_the_sums_can_check_is_not():
    r = invoice(is_mushak63=True, subtotal=Decimal("100.00"), tax=Decimal("15.00"))
    assert "unchecked_total" not in [i.rule for i in validate_invoice(r)]
    lines = [LineItem("a", Decimal(1), Decimal("100.00"), Decimal("100.00"))]
    r = invoice(is_mushak63=True, subtotal=None, tax=Decimal("15.00"), line_items=lines)
    assert "unchecked_total" not in [i.rule for i in validate_invoice(r)]


def test_an_ordinary_receipt_with_only_a_total_is_left_alone():
    assert "unchecked_total" not in [i.rule for i in validate_invoice(invoice(subtotal=None, tax=None))]


def stored(status, rule):
    return {"is_mushak63": True, "review_status": status, "currency": "BDT", "total": Decimal("115.00"),
            "validation_errors": [{"rule": rule, "severity": "warning", "field": "supplier_bin", "message": "m"}]}


def test_an_unread_value_keeps_the_vat_verdict_from_passing():
    for rule in ("unclear_scan", "unchecked_total"):
        out = assess(stored("needs_review", rule))
        assert out["status"] != "safe"
        assert [r["field"] for r in out["reasons"] if r["code"] == "unread_values"] == ["supplier_bin"]


def test_after_a_person_approves_it_is_not_repeated():
    codes = [r["code"] for r in assess(stored("approved", "unclear_scan"))["reasons"]]
    assert "unread_values" not in codes


def test_unsure_words_reach_the_stored_invoice(monkeypatch, tmp_path):
    text = "Invoice INV-2026-0042 2026-11-15 Acme Supplies Ltd Care Guide BD USD 125.00 12.50 137.50 50.00 100.00 25.00"
    page = PageResult(page_number=1, text=text, method="ocr", unsure=["INV-2026-0042"])
    monkeypatch.setattr(services, "process_file", lambda *a, **k: ExtractedDocument("image", [page]))
    upload = tmp_path / "x.png"
    upload.write_bytes(b"not read: process_file is replaced")
    store = store_for(str(upload))
    assert services.process_document(1, store, GoodLLM()) == "needs_review"
    assert [(i.rule, i.field) for i in store.invoices[0]["issues"]] == [("unclear_scan", "invoice_number")]


def line(price, amount):
    return invoice(is_mushak63=True, subtotal=Decimal(amount), tax=Decimal("0"), total=Decimal(amount),
                   line_items=[LineItem("a", Decimal(2), Decimal(price), Decimal(amount))])


def test_a_price_far_above_what_the_line_is_worth_is_pointed_out():
    issues = [i for i in validate_invoice(line("9020.92", "2041.44")) if i.rule == "unlikely_price"]
    assert [(i.severity, i.field) for i in issues] == [("warning", "line_items[1]")]
    codes = [r["code"] for r in assess(dict(stored("needs_review", "unlikely_price")))["reasons"]]
    assert "unread_values" in codes


def test_an_ordinary_discount_is_not():
    for price, amount in (("100.00", "180.00"), ("100.00", "100.00")):
        assert "unlikely_price" not in [i.rule for i in validate_invoice(line(price, amount))]
