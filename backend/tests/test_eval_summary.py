from eval.summary import summary

RESULT = {"model": "gemini-x", "errors": [{"file": "bn_scan_noisy/mk_003.pdf", "error": "LLMError: rejected | 429"}],
          "variants": {"en_digital": {"files": 16, "success_rate_pct": 93.8, "overall_field_accuracy_pct": 99.1,
                                      "field_accuracy_pct": {"invoice_number": 100.0, "tax": 93.3},
                                      "mushak_field_accuracy_pct": {"vat_rate": 40.0, "supplier_bin": 100.0},
                                      "vat_result_correct_pct": 86.7, "shown_safe_but_should_not_be": 0,
                                      "should_be_safe": 5, "safe_without_a_person": 2}}}


def test_the_table_leads_with_what_a_person_needs():
    text = summary(RESULT)
    assert "gemini-x" in text
    assert "| en_digital | 16 | 93.8 | 99.1 | 86.7 | 0 | 2 of 5 |" in text


def test_every_field_below_100_is_listed_weakest_first():
    text = summary(RESULT)
    assert "en_digital: vat_rate 40.0, tax 93.3" in text and "supplier_bin" not in text


def test_failures_are_shown():
    assert "bn_scan_noisy/mk_003.pdf" in summary(RESULT)


def test_a_variant_where_nothing_was_read_still_prints():
    empty = {"model": "m", "errors": [], "variants": {"en_digital": {"files": 16, "success_rate_pct": 0.0,
             "overall_field_accuracy_pct": 0.0, "field_accuracy_pct": {}}}}
    assert "| en_digital | 16 | 0.0 |" in summary(empty)


def test_each_wrong_value_is_shown_with_what_was_expected():
    result = RESULT | {"wrong_values": [{"file": "bn_digital/mk_001.pdf", "field": "customer_name",
                                         "expected": "সোনার তরী", "got": None}]}
    assert "- bn_digital/mk_001.pdf, customer_name: expected `সোনার তরী`, got `nothing`" in summary(result)


def test_the_run_records_what_came_back_for_a_wrong_field(tmp_path, monkeypatch):
    from eval import run_eval

    class Blank(run_eval.AnswerKey):
        def complete_json(self, system, prompt):
            out = super().complete_json(system, prompt)
            del out["customer_name"]
            return out

    truth = {"invoice_number": "A-1", "invoice_date": "2026-11-01", "supplier_name": "Padma Demo", "customer_name": "Tori Demo",
             "subtotal": "100", "tax": "15", "total": "115", "currency": "BDT",
             "line_items": [{"description": "Pen", "quantity": "1", "unit_price": "100", "amount": "100"}]}
    text = "Invoice A-1 01/11/2026 Padma Demo Tori Demo Pen 1 100 100 15 115 BDT"

    class Doc:
        pages = [type("Page", (), {"page_number": 1, "text": text, "unsure": []})()]

    monkeypatch.setattr(run_eval, "load", lambda data: {"en_digital/a.pdf": truth})
    monkeypatch.setattr(run_eval, "process_file", lambda path: Doc())
    monkeypatch.setattr(run_eval, "RESULTS_DIR", str(tmp_path))
    out = run_eval.run_full("unused", sleep=0, llm=Blank())
    assert out["wrong_values"] == [{"file": "en_digital/a.pdf", "field": "customer_name", "expected": "Tori Demo", "got": None, "note": None}]


def test_a_value_the_app_threw_away_is_said_to_be_so():
    result = RESULT | {"wrong_values": [{"file": "a.png", "field": "customer_name", "expected": "X", "got": None,
                                         "note": "customer_name: value 'Y' not found in document text; removed"}]}
    assert "got `nothing` (customer_name: value 'Y' not found in document text; removed)" in summary(result)
