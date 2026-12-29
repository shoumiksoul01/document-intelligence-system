from app.extraction.extractor import extract_invoice


class Model:
    def __init__(self, **values):
        self.values = values

    def complete_json(self, system, prompt):
        return {k: {"value": v, "confidence": 0.95, "evidence": v} for k, v in self.values.items()}


BANGLA = "মূসক-৬.৩\nক্রেতার নাম: সোনার তরী ডেমো এন্টারপ্রাইজ\nক্রেতার বিআইএন: ৯৯৯০০০১১১-০১০১"


def test_the_buyer_name_is_taken_from_its_label_when_the_model_gives_none():
    r = extract_invoice(BANGLA, 1, 1, Model())
    assert r.customer_name == "সোনার তরী ডেমো এন্টারপ্রাইজ" and r.confidence["customer_name"] == 0.8


def test_the_english_label_works_and_the_right_hand_column_is_left_out():
    r = extract_invoice("Mushak-6.3\nName of buyer: Shonar Tori Demo Invoice No: 2026/1", 1, 1, Model())
    assert r.customer_name == "Shonar Tori Demo"


def test_the_models_own_answer_is_kept():
    r = extract_invoice(BANGLA, 1, 1, Model(customer_name="সোনার তরী"))
    assert r.customer_name == "সোনার তরী"


def test_an_empty_label_gives_no_name():
    r = extract_invoice("Mushak-6.3\nName of buyer:\nBIN of buyer: 999000111-0101", 1, 1, Model())
    assert r.customer_name is None


def test_other_invoices_are_not_touched():
    assert extract_invoice("Invoice\nName of buyer: Someone", 1, 1, Model()).customer_name is None
