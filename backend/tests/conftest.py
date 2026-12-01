import io
import os
import sys

import numpy as np
import pandas as pd
import pytest
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

INVOICE_LINES = [
    "INVOICE",
    "Invoice No: INV-2026-0042",
    "Date: 2026-11-15",
    "Supplier: Acme Supplies Ltd",
    "Customer: Care Guide BD",
    "Item A    2 x 50.00    100.00",
    "Item B    1 x 25.00     25.00",
    "Subtotal: 125.00",
    "Tax: 12.50",
    "Total: 137.50 USD",
]


def _font(size=34):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def make_invoice_image(lines=INVOICE_LINES, size=(1240, 1000)) -> Image.Image:
    img = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(img)
    f = _font()
    y = 60
    for line in lines:
        d.text((80, y), line, fill="black", font=f)
        y += 70
    return img


@pytest.fixture
def digital_pdf(tmp_path):
    p = tmp_path / "digital.pdf"
    c = canvas.Canvas(str(p), pagesize=A4)
    for page in range(3):
        y = 780
        for line in INVOICE_LINES:
            c.drawString(60, y, line if page == 0 else f"{line} (page {page + 1})")
            y -= 22
        c.showPage()
    c.save()
    return str(p)


@pytest.fixture
def scanned_pdf(tmp_path):
    """A PDF containing only an image (no text layer)."""
    p = tmp_path / "scanned.pdf"
    make_invoice_image().save(str(p), "PDF", resolution=150)
    return str(p)


@pytest.fixture
def mixed_pdf(tmp_path, digital_pdf, scanned_pdf):
    from pypdf import PdfWriter
    w = PdfWriter()
    w.append(digital_pdf, pages=(0, 2))
    w.append(scanned_pdf)
    p = tmp_path / "mixed.pdf"
    with open(p, "wb") as f:
        w.write(f)
    return str(p)


@pytest.fixture
def png_image(tmp_path):
    p = tmp_path / "invoice.png"
    make_invoice_image().save(p)
    return str(p)


@pytest.fixture
def noisy_skewed_image(tmp_path):
    img = make_invoice_image().rotate(2.5, expand=False, fillcolor="white")
    arr = np.array(img).astype(np.int16)
    rng = np.random.default_rng(0)
    arr = np.clip(arr + rng.normal(0, 18, arr.shape), 0, 255).astype(np.uint8)
    p = tmp_path / "noisy.jpg"
    Image.fromarray(arr).save(p, quality=45)
    return str(p)


@pytest.fixture
def multipage_tiff(tmp_path):
    p = tmp_path / "multi.tiff"
    a = make_invoice_image()
    b = make_invoice_image(["Receipt", "Store: Green Mart", "Total: 9.99 USD"])
    a.save(p, save_all=True, append_images=[b])
    return str(p)


@pytest.fixture
def multisheet_xlsx(tmp_path):
    p = tmp_path / "multi.xlsx"
    with pd.ExcelWriter(p) as w:
        pd.DataFrame({"invoice_no": ["INV-1", "INV-2"], "total": [10.5, 20.0]}).to_excel(w, sheet_name="Invoices", index=False)
        pd.DataFrame({"supplier": ["Acme"], "country": ["BD"]}).to_excel(w, sheet_name="Suppliers", index=False)
        pd.DataFrame().to_excel(w, sheet_name="Empty", index=False)
    return str(p)


@pytest.fixture
def csv_semicolon_latin1(tmp_path):
    p = tmp_path / "ledger.csv"
    p.write_bytes("invoice_no;supplier;total\nINV-1;Café Müller;10,50\nINV-2;Acme;20,00\n".encode("latin-1"))
    return str(p)


@pytest.fixture
def corrupted_pdf(tmp_path):
    p = tmp_path / "bad.pdf"
    p.write_bytes(b"%PDF-1.7\n" + os.urandom(300))
    return str(p)


@pytest.fixture
def corrupted_xlsx(tmp_path):
    p = tmp_path / "bad.xlsx"
    p.write_bytes(b"PK\x03\x04" + os.urandom(200))
    return str(p)


@pytest.fixture
def fake_png(tmp_path):
    p = tmp_path / "fake.png"
    p.write_bytes(b"\x89PNG\r\n\x1a\n" + os.urandom(100))
    return str(p)
