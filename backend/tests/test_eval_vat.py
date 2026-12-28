"""Scoring the full run on Mushak samples: the extra fields and whether the VAT result came out as planted."""
import random

from eval import generate_mushak as gm
from eval import run_eval


def sample(plant):
    return next(i for i in gm.make_set(random.Random(42), 48) if i["plant"] == plant and i["language"] == "en")


def extracted(truth):
    r = run_eval.truth_to_result(truth)
    r.is_mushak63 = True
    for f in ("supplier_bin", "customer_bin"):
        setattr(r, f, run_eval.normalize_bin(truth[f]) if truth[f] else None)
    r.supplier_address, r.customer_address = truth["supplier_address"], truth["customer_address"]
    r.sd_amount, r.vat_rate = run_eval.Decimal(truth["sd_amount"]), run_eval.Decimal(truth["vat_rate"])
    return r


def test_a_perfect_reading_scores_every_field_and_the_planted_result():
    for plant in ("none", "buyer_bin_other", "vat_wrong", "too_old", "missing_buyer_bin"):
        truth = sample(plant)
        fields, expected, _, approved = run_eval.mushak_score(truth, extracted(truth), [])
        assert all(fields.values()) and approved == expected == truth["expected_status"], (plant, fields, approved)


def test_a_misread_bin_counts_against_the_field():
    truth = sample("none")
    result = extracted(truth)
    result.supplier_bin = "0000000000000"
    fields, _, _, _ = run_eval.mushak_score(truth, result, [])
    assert fields["supplier_bin"] is False and fields["customer_bin"] is True


def test_a_repeat_of_an_earlier_invoice_is_scored_as_a_duplicate():
    truth = sample("none")
    result = extracted(truth)
    earlier = [{"id": 1, "invoice_number": result.invoice_number, "supplier_name": result.supplier_name,
                "total": result.total, "invoice_date": result.invoice_date}]
    assert run_eval.mushak_score(truth | {"expected_status": "at_risk"}, result, earlier)[3] == "at_risk"


def test_the_answer_key_stands_in_for_the_model_with_the_expected_shape():
    truth = sample("none")
    raw = run_eval.AnswerKey().use(truth).complete_json("system", "prompt")
    assert raw["total"] == {"value": truth["total"], "confidence": 1, "evidence": truth["total"]}
    year, month, day = truth["invoice_date"].split("-")
    assert raw["invoice_date"]["evidence"] == f"{day}/{month}/{year}"
    assert raw["line_items"][0]["amount"] == truth["line_items"][0]["amount"]


def test_a_value_the_scan_showed_unclearly_is_counted_as_sent_to_a_person():
    truth = sample("none")
    result = extracted(truth)
    _, _, before, _ = run_eval.mushak_score(truth, result, [], unsure=[truth["invoice_number"]])
    assert before == "check"
