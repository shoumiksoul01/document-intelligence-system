from datetime import date
from decimal import Decimal as D

from app.extraction.extractor import InvoiceResult, LineItem
from app.validation.rules import review_status, validate_invoice


def make(**kw):
    base = dict(invoice_number="INV-1", invoice_date=date(2026, 11, 15), supplier_name="Acme Ltd",
                customer_name="Care Guide", subtotal=D("125.00"), tax=D("12.50"), total=D("137.50"),
                currency="USD",
                line_items=[LineItem("A", D("2"), D("50.00"), D("100.00")), LineItem("B", D("1"), D("25.00"), D("25.00"))],
                confidence={"total": 0.95})
    base.update(kw)
    r = InvoiceResult(1, 1)
    for k, v in base.items():
        setattr(r, k, v)
    return r


def rules(issues):
    return {i.rule for i in issues}


TODAY = date(2026, 12, 2)


def test_clean_invoice_passes():
    issues = validate_invoice(make(), today=TODAY)
    assert issues == [] and review_status(issues) == "ok"


def test_missing_required_fields():
    issues = validate_invoice(make(invoice_number=None, total=None, currency=None), today=TODAY)
    missing = {i.field for i in issues if i.rule == "missing_field" and i.severity == "error"}
    assert missing == {"invoice_number", "total", "currency"}
    assert review_status(issues) == "needs_review"


def test_total_mismatch():
    issues = validate_invoice(make(total=D("150.00")), today=TODAY)
    assert "total_mismatch" in rules(issues)


def test_rounding_within_tolerance_is_ok():
    assert validate_invoice(make(total=D("137.51")), today=TODAY) == []


def test_subtotal_vs_line_items():
    issues = validate_invoice(make(subtotal=D("130.00"), total=D("142.50")), today=TODAY)
    assert "subtotal_mismatch" in rules(issues)


def test_line_item_arithmetic():
    items = [LineItem("A", D("2"), D("50.00"), D("90.00"))]
    issues = validate_invoice(make(line_items=items, subtotal=D("90.00"), total=D("102.50")), today=TODAY)
    assert "line_item_mismatch" in rules(issues)


def test_negative_and_zero_amounts():
    assert "negative_amount" in rules(validate_invoice(make(tax=D("-5.00")), today=TODAY))
    assert "zero_total" in rules(validate_invoice(make(total=D("0.00"), subtotal=D("0.00"), tax=D("0.00"), line_items=[]), today=TODAY))


def test_future_date():
    assert "future_date" in rules(validate_invoice(make(invoice_date=date(2027, 6, 1)), today=TODAY))


def test_exact_duplicate_detected_ignoring_case_and_punctuation():
    existing = [{"id": 7, "invoice_number": "inv 1", "supplier_name": "ACME LTD.", "total": D("1.00"), "invoice_date": None}]
    issues = validate_invoice(make(), existing=existing, today=TODAY)
    dup = [i for i in issues if i.rule == "duplicate_invoice"]
    assert dup and dup[0].severity == "error" and "#7" in dup[0].message


def test_possible_duplicate_same_total_date_supplier():
    existing = [{"id": 3, "invoice_number": "OTHER-9", "supplier_name": "Acme Ltd", "total": D("137.50"),
                 "invoice_date": date(2026, 11, 15)}]
    assert "possible_duplicate" in rules(validate_invoice(make(), existing=existing, today=TODAY))


def test_different_supplier_same_number_is_not_duplicate():
    existing = [{"id": 3, "invoice_number": "INV-1", "supplier_name": "Globex", "total": D("5.00"), "invoice_date": None}]
    assert "duplicate_invoice" not in rules(validate_invoice(make(), existing=existing, today=TODAY))


def test_low_confidence_and_warnings_flag_review():
    inv = make(confidence={"total": 0.3}, warnings=["supplier_name: value 'X' not found in document text; removed"])
    issues = validate_invoice(inv, today=TODAY)
    assert {"low_confidence", "extraction_warning"} <= rules(issues)
    assert review_status(issues) == "needs_review"
