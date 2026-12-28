"""Many PDFs store Bangla in the order it is drawn, not typed. That text is useless, so the page is read by OCR."""
import pytest

from app.processing import pdf
from app.processing.types import PageResult

GOOD = "ক্রেতার নাম: সোনার তরী ডেমো এন্টারপ্রাইজ\nচালানপত্র নম্বর: ২০২৬/৭৫২৮\nসর্বমোট মূল্য ১৫,১৭৬.১৭ টাকা"
# What pypdf returns for such a page: vowel signs at the start of words.
BROKEN = "ক্রতার নাম: ােসানার তরী  েডমা\nিনবি ত ব র িবআইএন: ৯৯৯\nিপরমাণ   েমাট"


def test_ordinary_bangla_and_english_are_not_broken():
    assert not pdf.has_broken_bangla(GOOD)
    assert not pdf.has_broken_bangla("Invoice No: INV-42\nTotal 100.00")
    assert not pdf.has_broken_bangla("")


def test_vowel_signs_at_the_start_of_words_are_broken():
    assert pdf.has_broken_bangla(BROKEN)


class Reader:
    def __init__(self, text):
        class Page:
            def extract_text(_):
                return text
        self.pages = [Page()]


@pytest.fixture
def fake_ocr(monkeypatch):
    monkeypatch.setattr(pdf, "render_page", lambda path, n: None)
    monkeypatch.setattr(pdf, "ocr_array", lambda img, n: PageResult(page_number=n, text=GOOD, method="ocr"))


def test_a_page_with_broken_bangla_is_read_by_ocr(monkeypatch, fake_ocr):
    monkeypatch.setattr(pdf, "installed_languages", lambda: {"eng", "ben"})
    page = pdf.process_page(Reader(BROKEN), "x.pdf", 1)
    assert page.method == "ocr" and page.text == GOOD


def test_without_the_bangla_pack_the_text_layer_is_kept(monkeypatch, fake_ocr):
    monkeypatch.setattr(pdf, "installed_languages", lambda: {"eng"})
    assert pdf.process_page(Reader(BROKEN), "x.pdf", 1).method == "text_layer"


def test_a_good_bangla_text_layer_is_used_as_it_is(monkeypatch, fake_ocr):
    monkeypatch.setattr(pdf, "installed_languages", lambda: {"eng", "ben"})
    assert pdf.process_page(Reader(GOOD), "x.pdf", 1).method == "text_layer"
