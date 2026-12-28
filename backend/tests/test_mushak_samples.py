"""The made-up Mushak 6.3 samples must have correct sums, correct planted problems and honest scoring."""
import random
from datetime import date
from decimal import Decimal

from eval import generate_mushak as gm
from eval import run_eval

CENT = Decimal("0.01")


def build(n=48, seed=42):
    return gm.make_set(random.Random(seed), n)


def by_plant(invoices, plant):
    return [i for i in invoices if i["plant"] == plant]


def test_same_seed_gives_the_same_set():
    assert build() == build()


def test_every_language_gets_every_planted_problem():
    invoices = build()
    for lang in gm.LANGUAGES:
        assert {i["plant"] for i in invoices if i["language"] == lang} == set(gm.PLANTS)


def test_line_and_invoice_sums_follow_the_mushak_formula():
    for inv in build():
        if inv["plant"] == "vat_wrong":
            continue
        rate = Decimal(inv["vat_rate"])
        for li in inv["line_items"]:
            assert Decimal(li["amount"]) == Decimal(li["quantity"]) * Decimal(li["unit_price"]) - Decimal(li["discount"])
            vat = ((Decimal(li["amount"]) + Decimal(li["sd"])) * rate / 100).quantize(CENT)
            assert Decimal(li["vat"]) == vat
        assert Decimal(inv["subtotal"]) == sum(Decimal(li["amount"]) for li in inv["line_items"])
        assert Decimal(inv["sd_amount"]) == sum(Decimal(li["sd"]) for li in inv["line_items"])
        assert Decimal(inv["total"]) == Decimal(inv["subtotal"]) + Decimal(inv["sd_amount"]) + Decimal(inv["tax"])


def test_some_invoices_carry_supplementary_duty():
    assert any(Decimal(i["sd_amount"]) > 0 for i in build())


def test_planted_problems_are_really_in_the_data():
    invoices, mine = build(), gm.PROFILE["bin"]
    for i in by_plant(invoices, "none"):
        assert i["customer_bin"] == mine and i["vat_rate"] == "15" and Decimal(i["total"]) <= 100_000
        assert i["expected_status"] == "safe"
    for i in by_plant(invoices, "buyer_bin_other"):
        assert i["customer_bin"][:9] != mine[:9] and i["expected_status"] == "at_risk"
    for i in by_plant(invoices, "buyer_bin_suffix"):
        assert i["customer_bin"][:9] == mine[:9] and i["customer_bin"] != mine and i["expected_status"] == "check"
    for i in by_plant(invoices, "missing_buyer_bin"):
        assert i["customer_bin"] is None and i["expected_status"] == "at_risk"
    for i in by_plant(invoices, "missing_supplier_address"):
        assert i["supplier_address"] is None and i["expected_status"] == "at_risk"
    for i in by_plant(invoices, "vat_wrong"):
        expected = (Decimal(i["subtotal"]) + Decimal(i["sd_amount"])) * 15 / 100
        assert abs(Decimal(i["tax"]) - expected) > 1 and i["expected_status"] == "at_risk"
    for i in by_plant(invoices, "rate_not_15"):
        assert i["vat_rate"] != "15" and i["expected_status"] == "check"
    for i in by_plant(invoices, "over_100k"):
        assert Decimal(i["total"]) > 100_000 and i["expected_status"] == "check"
    for i in by_plant(invoices, "own_sale"):
        assert i["supplier_bin"] == mine and i["expected_status"] == "check"


def test_claim_deadline_cases_sit_on_the_right_side_of_the_window():
    # AS_OF is 20 Dec 2026: with six tax periods, June 2026 is the oldest month still claimable.
    assert gm.AS_OF == date(2026, 12, 20)
    for i in by_plant(build(), "too_old"):
        assert date.fromisoformat(i["invoice_date"]) < date(2026, 6, 1) and i["expected_status"] == "at_risk"
    for i in by_plant(build(), "last_period"):
        assert date.fromisoformat(i["invoice_date"]).strftime("%Y-%m") == "2026-06" and i["expected_status"] == "check"


def test_a_duplicate_repeats_an_earlier_supplier_and_serial():
    invoices = build()
    for pos, inv in enumerate(invoices):
        if inv["plant"] == "duplicate":
            assert any(e["invoice_number"] == inv["invoice_number"] and e["supplier_bin"] == inv["supplier_bin"]
                       for e in invoices[:pos])


def test_page_shows_bangla_labels_and_digits_and_is_marked_as_a_sample():
    invoices = build()
    bangla = next(i for i in invoices if i["language"] == "bn" and i["plant"] == "none")
    page = gm.render_html(bangla)
    assert "মূসক-৬.৩" in page and "ক্রেতার বিআইএন" in page and "SAMPLE" in page
    assert gm.bn_digits(bangla["customer_bin"]) in page and bangla["customer_bin"] not in page
    english = next(i for i in invoices if i["language"] == "en" and i["plant"] == "none")
    page = gm.render_html(english)
    assert "Mushak-6.3" in page and english["customer_bin"] in page


def test_bangladeshi_digit_grouping():
    assert gm.group_lakh(Decimal("12345678.50")) == "1,23,45,678.50"
    assert gm.group_lakh(Decimal("999.00")) == "999.00"


def test_scoring_does_not_count_missing_bangla_text_as_found():
    truth = build()[0] | {"supplier_name": "শাপলা ডেমো ট্রেডার্স"}
    assert run_eval.recall_checks(truth, "nothing relevant here")["supplier_name"] is False
    assert run_eval.recall_checks(truth, "নাম: শাপলা ডেমো ট্রেডার্স")["supplier_name"] is True


def test_scoring_accepts_bangla_digits_and_skips_blank_fields():
    truth = build()[0] | {"customer_bin": "999123456-0101", "supplier_address": None, "total": "1150.00"}
    checks = run_eval.recall_checks(truth, "বিআইএন ৯৯৯১২৩৪৫৬-০১০১ মোট ১,১৫০.০০")
    assert checks["customer_bin"] is True and checks["total"] is True
    assert "supplier_address" not in checks


def test_full_run_does_not_call_two_different_bangla_names_equal():
    assert run_eval.same("supplier_name", "যমুনা", "শাপলা") is False
