"""Generate a labeled invoice dataset with known ground truth.

For every invoice we render several versions (digital PDF, clean scan, noisy skewed scan, XLSX) so the
same labels can be used to measure each pipeline. Seeded, so results are reproducible.

    python -m eval.generate_dataset --n 60 --out ../data/generated
"""
import argparse
import json
import os
import random
from datetime import date, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

SUPPLIERS = ["Acme Supplies Ltd", "Dhaka Office Mart", "BlueRiver Logistics", "Padma Trading Co", "Greenfield Foods",
             "Karnaphuli Tech", "Nova Print House", "Sunrise Hardware", "Meghna Stationers", "Orion Cleaning Services",
             "Jamuna Medical Supplies", "Silver Oak Furniture", "Delta Packaging", "Rupsha Electronics", "Urban Fresh Ltd"]
CUSTOMERS = ["Care Guide BD", "Cottage Home Care", "Lakeview Clinic", "Harbor Senior Living", "Maple Wellness Center",
             "Riverstone Nursing", "Pinecrest Residence", "Oakridge Care Home"]
ITEMS = ["A4 paper (500 sheets)", "Disposable gloves (box)", "Hand sanitizer 500ml", "Wheelchair maintenance", "Blood pressure monitor",
         "Cleaning service (monthly)", "Printer toner", "Office chair", "Bed linen set", "Thermometer", "Face masks (50 pcs)",
         "Laundry service", "Meal catering", "Medical waste disposal", "Internet service", "Vitamin supplements",
         "Nitrile exam gloves", "Adult diapers (pack)", "Oxygen concentrator rental", "Transport service"]
CURRENCIES = [("USD", "$"), ("EUR", "€"), ("BDT", "৳")]
FONT_CANDIDATES = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf",
                   "/Library/Fonts/Arial Unicode.ttf"]
FONT_PATH = next((p for p in FONT_CANDIDATES if os.path.exists(p)), None)


def money(v: Decimal, style: str) -> str:
    s = f"{v:,.2f}"
    return s if style == "us" else s.replace(",", "X").replace(".", ",").replace("X", ".")


def make_invoice(rng: random.Random, idx: int) -> dict:
    cur, sym = rng.choice(CURRENCIES)
    items = []
    for desc in rng.sample(ITEMS, rng.randint(1, 6)):
        qty = Decimal(rng.randint(1, 12))
        price = Decimal(rng.randint(150, 90000)) / 100
        items.append({"description": desc, "quantity": str(qty), "unit_price": f"{price:.2f}", "amount": f"{qty * price:.2f}"})
    subtotal = sum(Decimal(i["amount"]) for i in items)
    rate = Decimal(rng.choice(["0", "5", "7.5", "10", "15"]))
    tax = (subtotal * rate / 100).quantize(Decimal("0.01"))
    d = date(2026, 1, 1) + timedelta(days=rng.randint(0, 330))
    return {
        "invoice_number": rng.choice(["INV-{y}-{n:04d}", "{n:05d}", "BD/{y}/{n:03d}", "SI{n:06d}"]).format(y=2026, n=rng.randint(1, 9999)),
        "invoice_date": d.isoformat(), "supplier_name": rng.choice(SUPPLIERS), "customer_name": rng.choice(CUSTOMERS),
        "subtotal": f"{subtotal:.2f}", "tax": f"{tax:.2f}", "total": f"{subtotal + tax:.2f}", "currency": cur,
        "line_items": items, "_symbol": sym, "_money_style": rng.choice(["us", "us", "us", "eu"]),
        "_date_style": rng.choice(["iso", "long", "dmy"]), "_layout": rng.choice(["A", "B"]), "_idx": idx,
    }


def fmt_date(iso: str, style: str) -> str:
    d = date.fromisoformat(iso)
    return {"iso": iso, "long": d.strftime("%d %b %Y"), "dmy": d.strftime("%d/%m/%Y")}[style]


def render_lines(inv: dict) -> list:
    """The printed rows of an invoice as (text, indent). Two layouts with different label wording."""
    m = lambda v: money(Decimal(v), inv["_money_style"])
    dt = fmt_date(inv["invoice_date"], inv["_date_style"])
    cur = inv["currency"]
    if inv["_layout"] == "A":
        head = [("INVOICE", 0), (f"Invoice No: {inv['invoice_number']}", 0), (f"Date: {dt}", 0),
                (f"Supplier: {inv['supplier_name']}", 0), (f"Customer: {inv['customer_name']}", 0), ("", 0),
                ("Description          Qty    Unit price    Amount", 0)]
        body = [(f"{li['description']}   {li['quantity']}   {m(li['unit_price'])}   {m(li['amount'])}", 0) for li in inv["line_items"]]
        tail = [("", 0), (f"Subtotal: {m(inv['subtotal'])}", 0), (f"Tax: {m(inv['tax'])}", 0), (f"Total: {m(inv['total'])} {cur}", 0)]
    else:
        head = [("TAX INVOICE", 0), (f"Invoice # {inv['invoice_number']}", 0), (f"Issued {dt}", 0),
                (f"From: {inv['supplier_name']}", 0), (f"Bill To: {inv['customer_name']}", 0), ("", 0),
                ("Item | Qty | Price | Line total", 0)]
        body = [(f"{li['description']} | {li['quantity']} | {inv['_symbol']}{m(li['unit_price'])} | {inv['_symbol']}{m(li['amount'])}", 0)
                for li in inv["line_items"]]
        tail = [("", 0), (f"Sub-total {inv['_symbol']}{m(inv['subtotal'])}", 0), (f"VAT {inv['_symbol']}{m(inv['tax'])}", 0),
                (f"Amount due {inv['_symbol']}{m(inv['total'])} ({cur})", 0)]
    return head + body + tail


def write_pdf(inv: dict, path: str):
    font = "Helvetica"
    if FONT_PATH:
        pdfmetrics.registerFont(TTFont("Body", FONT_PATH))
        font = "Body"
    c = canvas.Canvas(path, pagesize=A4)
    c.setFont(font, 11)
    y = 790
    for text, _ in render_lines(inv):
        c.drawString(60, y, text)
        y -= 20
    c.save()


def add_noise(img: Image.Image, rng: random.Random, seed: int) -> Image.Image:
    """Make a clean page look like a poor scan: slight rotation, grain and lower resolution."""
    img = img.rotate(rng.uniform(-3, 3), fillcolor="white", resample=Image.BICUBIC)
    arr = np.array(img).astype(np.int16)
    arr = np.clip(arr + np.random.default_rng(seed).normal(0, 22, arr.shape), 0, 255).astype(np.uint8)
    return Image.fromarray(arr).resize((img.width * 11 // 15, img.height * 11 // 15))


def render_image(inv: dict, noisy: bool, rng: random.Random) -> Image.Image:
    lines = render_lines(inv)
    font = ImageFont.truetype(FONT_PATH, 30) if FONT_PATH else ImageFont.load_default()
    img = Image.new("RGB", (1500, 140 + 52 * len(lines)), "white")
    dr = ImageDraw.Draw(img)
    y = 60
    for text, _ in lines:
        dr.text((70, y), text, fill="black", font=font)
        y += 52
    if noisy:
        img = add_noise(img, rng, inv["_idx"])
    return img


def write_xlsx(inv: dict, path: str):
    rows = [["Invoice No", inv["invoice_number"]], ["Date", inv["invoice_date"]], ["Supplier", inv["supplier_name"]],
            ["Customer", inv["customer_name"]], ["Currency", inv["currency"]], [], ["Description", "Qty", "Unit price", "Amount"]]
    rows += [[li["description"], float(li["quantity"]), float(li["unit_price"]), float(li["amount"])] for li in inv["line_items"]]
    rows += [[], ["Subtotal", "", "", float(inv["subtotal"])], ["Tax", "", "", float(inv["tax"])], ["Total", "", "", float(inv["total"])]]
    pd.DataFrame(rows).to_excel(path, index=False, header=False, sheet_name="Invoice")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="../data/generated")
    ap.add_argument("--xlsx", type=int, default=10, help="how many invoices also get an XLSX version")
    a = ap.parse_args()
    rng = random.Random(a.seed)
    for sub in ("digital", "scan_clean", "scan_noisy", "xlsx"):
        os.makedirs(os.path.join(a.out, sub), exist_ok=True)

    labels = {}
    for i in range(a.n):
        inv = make_invoice(rng, i)
        truth = {k: v for k, v in inv.items() if not k.startswith("_")}
        stem = f"inv_{i:03d}"
        files = {
            f"digital/{stem}.pdf": lambda p: write_pdf(inv, p),
            f"scan_clean/{stem}.png": lambda p: render_image(inv, False, rng).save(p),
            f"scan_noisy/{stem}.jpg": lambda p: render_image(inv, True, rng).save(p, quality=50),
        }
        if i < a.xlsx:
            files[f"xlsx/{stem}.xlsx"] = lambda p: write_xlsx(inv, p)
        for rel, fn in files.items():
            fn(os.path.join(a.out, rel))
            labels[rel] = truth
    with open(os.path.join(a.out, "labels.json"), "w", encoding="utf-8") as f:
        json.dump(labels, f, indent=1, ensure_ascii=False)
    print(f"Generated {len(labels)} files for {a.n} invoices in {a.out}")


if __name__ == "__main__":
    main()
