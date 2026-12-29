"""The VAT summary: how much is safe to claim, what needs attention and by when."""
from datetime import date
from decimal import Decimal as D

from app.validation.summary import summarize
from fakes import sample_invoice

TODAY = date(2026, 12, 29)


def inv(i, status="safe", vat="15.00", claim_by=date(2027, 5, 15), bought=date(2026, 11, 5), reasons=(), **kw):
    base = dict(id=i, is_mushak63=True, currency="BDT", invoice_date=bought, tax=D(vat) if vat else None)
    base.update(kw)
    out = sample_invoice(**base)
    out["vat"] = {"status": status, "reasons": [{"message": m} for m in reasons]}
    if claim_by:
        out["vat"]["claim_by"] = claim_by
    return out


def test_the_vat_is_added_up_by_result():
    out = summarize([inv(1, vat="100.00"), inv(2, vat="50.50"), inv(3, "check", "20.00"), inv(4, "at_risk", "7.00")], TODAY)

    assert out["totals"] == {"safe": {"count": 2, "vat": D("150.50")}, "check": {"count": 1, "vat": D("20.00")},
                             "at_risk": {"count": 1, "vat": D("7.00")}}


def test_amounts_not_in_taka_or_not_found_are_counted_but_not_added():
    out = summarize([inv(1, "check", "9.00", currency="USD"), inv(2, "check", None)], TODAY)

    assert out["totals"]["check"] == {"count": 2, "vat": D("0")}
    assert out["without_amount"] == 2


def test_attention_lists_what_is_not_safe_with_at_risk_first_then_the_nearest_deadline():
    out = summarize([inv(1), inv(2, "check", claim_by=date(2027, 6, 15), reasons=["Check the rate."]),
                     inv(3, "check", claim_by=date(2027, 2, 15)), inv(4, "at_risk", reasons=["Paid in cash.", "Other."])], TODAY)

    assert [r["id"] for r in out["attention"]] == [4, 3, 2]
    assert out["attention"][0]["reason"] == "Paid in cash." and out["attention"][0]["more_reasons"] == 1
    assert out["attention"][2]["claim_by"] == date(2027, 6, 15) and out["attention"][2]["vat"] == D("15.00")


def test_deadlines_group_what_can_still_be_claimed():
    out = summarize([inv(1, claim_by=date(2027, 2, 15)), inv(2, "check", "5.00", claim_by=date(2027, 2, 15)),
                     inv(3, claim_by=date(2027, 1, 15)), inv(4, "at_risk", claim_by=date(2027, 1, 15)),
                     inv(5, claim_by=date(2026, 12, 15)), inv(6, "check", claim_by=None, bought=None)], TODAY)

    assert out["deadlines"] == [{"claim_by": date(2027, 1, 15), "count": 1, "vat": D("15.00")},
                                {"claim_by": date(2027, 2, 15), "count": 2, "vat": D("20.00")}]


def test_one_month_keeps_undated_invoices_and_every_month_is_offered():
    invoices = [inv(1, bought=date(2026, 10, 2)), inv(2, bought=date(2026, 11, 3)), inv(3, "check", bought=None, claim_by=None)]

    out = summarize(invoices, TODAY, "2026-10")

    assert out["totals"]["safe"]["count"] == 1 and out["totals"]["check"]["count"] == 1
    assert out["months"] == ["2026-11", "2026-10"]
