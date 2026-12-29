from datetime import date
from decimal import Decimal

from app.validation.vat import assess

PROFILE = {"company_name": "Shonar Tori Demo Enterprise", "bin": "9990001110101"}
TODAY = date(2026, 12, 29)


def invoice(**changes):
    inv = {"is_mushak63": True, "review_status": "ok", "invoice_number": "SI-77", "invoice_date": date(2026, 12, 1),
           "supplier_name": "Padma Demo Traders", "supplier_bin": "9990002220202", "supplier_address": "Motijheel, Dhaka",
           "customer_name": "Shonar Tori Demo Enterprise", "customer_bin": "9990001110101", "customer_address": "Mirpur, Dhaka",
           "subtotal": Decimal("1000"), "sd_amount": Decimal("0"), "vat_rate": Decimal("15"), "tax": Decimal("150"),
           "total": Decimal("1150"), "currency": "BDT", "paid_by_bank": None, "validation_errors": []}
    return inv | changes


def message(inv, profile=PROFILE):
    return assess(inv, profile, TODAY).get("supplier_message")


def test_a_good_invoice_needs_no_message():
    assert message(invoice()) is None


def test_it_names_the_challan_and_asks_for_a_corrected_one():
    m = message(invoice(supplier_bin=None))
    assert "SI-77" in m["en"] and "1 December 2026" in m["en"]
    assert "- The supplier BIN is missing." in m["en"]
    assert "corrected Mushak 6.3" in m["en"]
    assert m["en"].endswith("Shonar Tori Demo Enterprise")
    assert "SI-77" in m["bn"] and "সরবরাহকারীর BIN নেই" in m["bn"] and "মূসক-৬.৩" in m["bn"]


def test_a_wrong_buyer_bin_gives_both_the_printed_and_the_right_one():
    m = message(invoice(customer_bin="1112223330404"))
    assert "111222333-0404" in m["en"] and "999000111-0101" in m["en"]
    assert "111222333-0404" in m["bn"] and "999000111-0101" in m["bn"]


def test_wrong_vat_gives_the_figures():
    m = message(invoice(tax=Decimal("100")))
    assert "VAT at 15% should be Tk 150.00, but the challan says Tk 100.00." in m["en"]
    assert "150.00" in m["bn"] and "100.00" in m["bn"]


def test_nothing_is_written_while_values_are_still_unchecked():
    """A misread value must not end up in a message to a supplier."""
    assert message(invoice(supplier_bin=None, review_status="needs_review")) is None


def test_problems_the_supplier_cannot_fix_give_no_message():
    assert message(invoice(total=Decimal("200000"), subtotal=Decimal("173913.04"), tax=Decimal("26086.96"),
                           paid_by_bank=False)) is None


def test_your_own_sales_invoice_gives_no_message():
    assert message(invoice(supplier_bin=PROFILE["bin"], supplier_address=None)) is None


def test_without_a_business_profile_it_still_works_and_is_unsigned():
    m = message(invoice(supplier_address=None), profile=None)
    assert "supplier address is missing" in m["en"] and m["en"].endswith("Thank you.")
