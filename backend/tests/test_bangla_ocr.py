"""A page is read in English first, and again with Bangla only when it looks like it needs it."""
import os

import numpy as np
import pytest
import pytesseract
from PIL import Image, ImageDraw, ImageFont

from app.processing import image_ocr

PAGE = np.full((1100, 1100, 3), 255, np.uint8)


def reader(monkeypatch, answers, installed=("eng", "ben")):
    """Replace Tesseract: answers maps a language string to (text, confidence[, words]). Returns the calls made."""
    calls = []

    def read(prepared, lang, page_mode=6):
        calls.append(lang)
        text, conf, *words = answers[lang]
        return text, conf, words[0] if words else []

    monkeypatch.setattr(image_ocr, "_read", read)
    monkeypatch.setattr(image_ocr, "installed_languages", lambda: set(installed))
    return calls


def test_a_confident_english_page_is_read_once(monkeypatch):
    calls = reader(monkeypatch, {"eng": ("Invoice 42 total 100.00", 91.0)})
    assert image_ocr.ocr_array(PAGE).text == "Invoice 42 total 100.00"
    assert calls == ["eng"]


def test_an_unsure_page_that_turns_out_to_be_bangla_uses_the_bangla_reading(monkeypatch):
    calls = reader(monkeypatch, {"eng": ("fe ficouane ds", 28.0), "ben+eng": ("মোট মূল্য ১,১৫০.০০", 84.0)})
    page = image_ocr.ocr_array(PAGE)
    assert page.text == "মোট মূল্য ১,১৫০.০০" and page.ocr_confidence == 84.0 and page.warnings == []
    assert calls == ["eng", "ben+eng"]


def test_a_poor_english_scan_keeps_its_english_reading(monkeypatch):
    calls = reader(monkeypatch, {"eng": ("Total 100.00", 55.0), "ben+eng": ("Total 1০0.00 Tota1", 70.0)})
    assert image_ocr.ocr_array(PAGE).text == "Total 100.00"
    assert calls == ["eng", "ben+eng"]


def test_without_the_bangla_pack_the_page_is_read_once(monkeypatch):
    calls = reader(monkeypatch, {"eng": ("fe ficouane ds", 28.0)}, installed=("eng",))
    assert image_ocr.ocr_array(PAGE).text == "fe ficouane ds"
    assert calls == ["eng"]


def word(text, conf=50.0, box=(10, 10, 200, 30)):
    return image_ocr.Word(text, conf, box)


def bangla_page(monkeypatch, serial, crop_reads_as):
    """A Bangla page holding `serial`; reading that word again in English gives `crop_reads_as`."""
    text = f"চালানপত্র নম্বর {serial}"
    reader(monkeypatch, {"eng": ("fe ds", 28.0), "ben+eng": (text, 84.0, [word("চালানপত্র"), word(serial)])})
    crops = []

    def read_word(prepared, box, lang):
        crops.append(lang)
        return crop_reads_as

    monkeypatch.setattr(image_ocr, "_read_word", read_word)
    return image_ocr.ocr_array(PAGE).text, crops


def test_latin_letters_in_front_of_bangla_digits_are_taken_from_an_english_reading(monkeypatch):
    text, crops = bangla_page(monkeypatch, "07-২০২৬-২৭২৫", "CH-202U-292¢")
    assert text == "চালানপত্র নম্বর CH-২০২৬-২৭২৫"
    assert crops == ["eng"]


def test_a_serial_that_english_does_not_see_letters_in_is_left_alone(monkeypatch):
    text, _ = bangla_page(monkeypatch, "07-২০২৬-২৭২৫", "07-202U-292¢")
    assert text == "চালানপত্র নম্বর 07-২০২৬-২৭২৫"


@pytest.mark.parametrize("serial", ["২০২৬/৭৫২৮", "৯৯৯৭০৪৭৪০-০১০১", "ঢাকা-১২৩৪", "১,১৫০.০০"])
def test_words_written_fully_in_bangla_are_not_read_again(monkeypatch, serial):
    text, crops = bangla_page(monkeypatch, serial, "DIA-0000")
    assert serial in text and crops == []


FONT = "/usr/share/fonts/truetype/noto/NotoSansBengali-Regular.ttf"


@pytest.mark.skipif(not os.path.exists(FONT) or "ben" not in pytesseract.get_languages(),
                    reason="needs the Bangla OCR pack and Noto Sans Bengali")
def test_real_bangla_page_is_read():
    img = Image.new("RGB", (1400, 400), "white")
    draw, font = ImageDraw.Draw(img), ImageFont.truetype(FONT, 40)
    for y, line in enumerate(["কর চালানপত্র মূসক-৬.৩", "ক্রেতার নাম: সোনার তরী", "সর্বমোট ১,১৫০.০০ টাকা"]):
        draw.text((60, 60 + y * 90), line, fill="black", font=font)
    text = image_ocr.ocr_array(np.array(img)[:, :, ::-1]).text
    assert "চালানপত্র" in text and "১,১৫০.০০" in text, text


def test_the_top_bar_of_a_long_bangla_word_is_not_mistaken_for_a_table_border():
    gray = np.full((600, 1400), 255, np.uint8)
    gray[100:104, 60:240] = 0        # the joined headline of a long word
    gray[300:302, 30:1370] = 0       # a table rule
    cleaned = image_ocr._remove_ruling_lines(gray)
    assert cleaned[101, 150] == 0 and cleaned[300, 700] == 255


def test_words_with_digits_that_were_read_with_doubt_are_listed(monkeypatch):
    words = [word("BIN", 30.0), word("000111222-0101", 62.0), word("115.00", 95.0), word("2026-11-05", 79.9)]
    reader(monkeypatch, {"eng": ("BIN 000111222-0101 115.00 2026-11-05", 91.0, words)})
    assert image_ocr.ocr_array(PAGE).unsure == ["000111222-0101", "2026-11-05"]


def test_a_repaired_serial_is_listed_as_repaired(monkeypatch):
    text = "চালানপত্র 07-২০২৬-২৭২৫"
    reader(monkeypatch, {"eng": ("fe ds", 28.0),
                         "ben+eng": (text, 84.0, [word("চালানপত্র"), word("07-২০২৬-২৭২৫", 60.0)])})
    monkeypatch.setattr(image_ocr, "_read_word", lambda *a: "CH-202U-292¢")
    assert image_ocr.ocr_array(PAGE).unsure == ["CH-২০২৬-২৭২৫"]


@pytest.mark.parametrize("misread", ["|৬-২০২৬-০০৪২", "৬//২০২৬-০০৪২", "||৬/-২০২৬-০০৪২", "/৪-২০২৬-০০৪২", "॥৬-২০২৬-০০৪২"])
def test_a_prefix_misread_as_symbols_is_repaired_too(monkeypatch, misread):
    text, _ = bangla_page(monkeypatch, misread, "INV-202U-00¢>")
    assert text == "চালানপত্র নম্বর INV-২০২৬-০০৪২"
