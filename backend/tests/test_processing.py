from decimal import Decimal

import pytest

from app.processing.detect import detect_file_type
from app.processing.pipeline import process_file
from app.processing.types import ProcessingError


# ---------- file type detection ----------
def test_detects_by_content(digital_pdf, png_image, multisheet_xlsx, csv_semicolon_latin1):
    assert detect_file_type(digital_pdf) == "pdf"
    assert detect_file_type(png_image) == "image"
    assert detect_file_type(multisheet_xlsx) == "xlsx"
    assert detect_file_type(csv_semicolon_latin1) == "csv"


def test_rejects_wrong_extension(tmp_path):
    p = tmp_path / "script.exe"
    p.write_bytes(b"MZ....")
    with pytest.raises(ProcessingError):
        detect_file_type(str(p))


def test_rejects_content_extension_mismatch(tmp_path, digital_pdf):
    p = tmp_path / "renamed.png"
    p.write_bytes(open(digital_pdf, "rb").read())
    # PDF content is detected as PDF regardless of extension
    assert detect_file_type(str(p)) == "pdf"


def test_rejects_empty_file(tmp_path):
    p = tmp_path / "empty.pdf"
    p.write_bytes(b"")
    with pytest.raises(ProcessingError):
        detect_file_type(str(p))


# ---------- PDF ----------
def test_digital_pdf_uses_text_layer(digital_pdf):
    doc = process_file(digital_pdf)
    assert len(doc.pages) == 3
    assert all(p.method == "text_layer" for p in doc.pages)
    assert "INV-2026-0042" in doc.pages[0].text


def test_scanned_pdf_falls_back_to_ocr(scanned_pdf):
    doc = process_file(scanned_pdf)
    assert doc.pages[0].method == "ocr"
    assert "INV-2026-0042" in doc.full_text.replace(" ", "")  or "137.50" in doc.full_text


def test_mixed_pdf_chooses_method_per_page(mixed_pdf):
    doc = process_file(mixed_pdf)
    assert [p.method for p in doc.pages] == ["text_layer", "text_layer", "ocr"]


def test_pdf_progress_callback(digital_pdf):
    seen = []
    process_file(digital_pdf, on_progress=lambda done, total: seen.append((done, total)))
    assert seen == [(1, 3), (2, 3), (3, 3)]


def test_corrupted_pdf_raises(corrupted_pdf):
    with pytest.raises(ProcessingError):
        process_file(corrupted_pdf)


# ---------- images / OCR ----------
def test_png_ocr_reads_key_values(png_image):
    doc = process_file(png_image)
    text = doc.full_text
    assert "137.50" in text
    assert "Acme" in text
    assert doc.pages[0].ocr_confidence > 60


def test_noisy_skewed_jpg_still_readable(noisy_skewed_image):
    text = process_file(noisy_skewed_image).full_text
    assert "137.50" in text or "125.00" in text


def test_multipage_tiff(multipage_tiff):
    doc = process_file(multipage_tiff)
    assert len(doc.pages) == 2
    assert "Green" in doc.pages[1].text


def test_corrupted_image_raises(fake_png):
    with pytest.raises(ProcessingError):
        process_file(fake_png)


def test_blank_image_is_rejected(tmp_path):
    from PIL import Image
    p = tmp_path / "blank.png"
    Image.new("RGB", (800, 800), "white").save(p)
    with pytest.raises(ProcessingError):
        process_file(str(p))


# ---------- spreadsheets ----------
def test_xlsx_multiple_sheets(multisheet_xlsx):
    doc = process_file(multisheet_xlsx)
    assert set(doc.tables) == {"Invoices", "Suppliers"}        # empty sheet has no table
    assert doc.tables["Invoices"][0]["invoice_no"] == "INV-1"
    assert any("Empty sheet" in w for w in doc.warnings)
    assert len(doc.pages) == 3


def test_csv_semicolon_and_latin1(csv_semicolon_latin1):
    doc = process_file(csv_semicolon_latin1)
    rows = doc.tables["csv"]
    assert rows[0]["supplier"] == "Café Müller"
    assert len(rows) == 2


def test_corrupted_xlsx_raises(corrupted_xlsx):
    with pytest.raises(ProcessingError):
        process_file(corrupted_xlsx)


# ---------- ruled tables ----------
def test_ocr_reads_amounts_inside_a_bordered_table():
    """Invoice forms such as Mushak 6.3 are ruled tables; the borders must not hide the figures."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    from app.extraction.normalize import numbers_in_text
    from app.processing.image_ocr import ocr_array

    font = ImageFont.load_default(size=26)
    img = Image.new("RGB", (1400, 420), "white")
    dr = ImageDraw.Draw(img)
    rows = [["SL", "Description", "Qty", "Unit price", "Value", "VAT", "Total"],
            ["1", "LED light", "2", "906.96", "1,813.92", "272.09", "2,086.01"],
            ["2", "Printer toner", "9", "133.95", "1,205.55", "180.83", "1,386.38"],
            ["3", "Electric cable", "1", "59.05", "59.05", "8.86", "67.91"]]
    xs = [30, 100, 430, 540, 750, 950, 1120, 1370]
    for r, row in enumerate(rows):
        top = 40 + r * 60
        for c, cell in enumerate(row):
            dr.rectangle([xs[c], top, xs[c + 1], top + 60], outline="black", width=2)
            dr.text((xs[c] + 10, top + 14), cell, fill="black", font=font)

    page = ocr_array(np.array(img)[:, :, ::-1])
    found = numbers_in_text(page.text)
    for value in ("906.96", "1813.92", "272.09", "2086.01", "1205.55", "1386.38", "67.91"):
        assert Decimal(value) in found, page.text
    # One printed row stays one line of text, so line items keep their columns together.
    assert any("1,813.92" in line and "2,086.01" in line for line in page.text.splitlines())


# ---------- preprocessing ----------
def _page_with_text():
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1200, 300), "white")
    ImageDraw.Draw(img).text((60, 110), "Total amount 1,813.92 Invoice 2026/9864", fill="black",
                             font=ImageFont.load_default(size=40))
    return img


def test_preprocessing_keeps_the_grey_edges_of_letters():
    """Reducing the page to pure black and white loses the thin strokes that Bangla letters depend on."""
    import numpy as np

    from app.processing.image_ocr import preprocess

    page = preprocess(np.array(_page_with_text())[:, :, ::-1])
    assert len(np.unique(page)) > 2


def test_ocr_reads_a_page_with_a_strong_shadow():
    import numpy as np

    from app.extraction.normalize import numbers_in_text
    from app.processing.image_ocr import ocr_array

    img = np.array(_page_with_text())[:, :, ::-1]
    ramp = np.linspace(0.3, 1.0, img.shape[1])[None, :, None]     # a phone photo lit from one side
    page = ocr_array((img * ramp).astype(np.uint8))
    assert Decimal("1813.92") in numbers_in_text(page.text), page.text
