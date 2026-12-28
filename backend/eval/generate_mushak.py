"""Made-up Mushak 6.3 (Bangladesh VAT invoice) samples with known answers and planted VAT problems.

Every firm, BIN and figure is invented and each page says it is a sample. Pages are laid out in HTML and printed by
Chrome, because Chrome shapes Bangla correctly. Scans are rasterised from the same PDF.

    python -m eval.generate_mushak --n 48 --out ../data/mushak

Needs Chrome or Chromium (set CHROME_BIN if it is not on PATH), poppler and a Bangla font such as Noto Sans Bengali.
"""
import argparse
import copy
import html
import json
import os
import random
import shutil
import subprocess
import tempfile
from datetime import date, timedelta
from decimal import Decimal

from PIL import Image

from eval.generate_dataset import add_noise

LANGUAGES = ("en", "bn", "mixed")
PLANTS = ("none", "buyer_bin_other", "buyer_bin_suffix", "missing_buyer_bin", "missing_supplier_address", "vat_wrong",
          "rate_not_15", "too_old", "last_period", "over_100k", "own_sale", "duplicate")
_CYCLE = ("none",) * 5 + PLANTS[1:]          # "duplicate" stays last so there is an earlier invoice to copy
AS_OF = date(2026, 12, 20)                   # the "today" the expected statuses are written for
CENT = Decimal("0.01")

PROFILE = {"company_name": "Shonar Tori Demo Enterprise", "company_name_bn": "সোনার তরী ডেমো এন্টারপ্রাইজ",
           "bin": "999000111-0101", "address": "12 Sample Road, Tejgaon, Dhaka",
           "address_bn": "১২ নমুনা সড়ক, তেজগাঁও, ঢাকা"}

# (English name, Bangla name, English address, Bangla address)
SUPPLIERS = [
    ("Shapla Demo Traders Ltd", "শাপলা ডেমো ট্রেডার্স লিমিটেড", "45 Test Avenue, Motijheel, Dhaka", "৪৫ পরীক্ষা এভিনিউ, মতিঝিল, ঢাকা"),
    ("Doel Sample Stationers", "দোয়েল নমুনা স্টেশনার্স", "7 Mock Lane, Uttara, Dhaka", "৭ নমুনা গলি, উত্তরা, ঢাকা"),
    ("Padmaful Test Supplies", "পদ্মফুল টেস্ট সাপ্লাইজ", "88 Demo Street, Agrabad, Chattogram", "৮৮ ডেমো স্ট্রিট, আগ্রাবাদ, চট্টগ্রাম"),
    ("Krishnochura Mock Industries", "কৃষ্ণচূড়া নমুনা ইন্ডাস্ট্রিজ", "3 Trial Road, Gazipur", "৩ পরীক্ষা সড়ক, গাজীপুর"),
    ("Joba Demo Electric House", "জবা ডেমো ইলেকট্রিক হাউস", "21 Sample Bazar, Khulna", "২১ নমুনা বাজার, খুলনা"),
]
ITEMS = [("A4 paper", "এ৪ কাগজ", "ream", "রিম"), ("Printer toner", "প্রিন্টার টোনার", "pcs", "টি"),
         ("Office chair", "অফিস চেয়ার", "pcs", "টি"), ("LED light", "এলইডি বাতি", "pcs", "টি"),
         ("Packing carton", "প্যাকিং কার্টন", "pcs", "টি"), ("Cleaning liquid", "পরিষ্কারক তরল", "litre", "লিটার"),
         ("Electric cable", "বৈদ্যুতিক তার", "coil", "কয়েল"), ("Hand gloves", "হাত মোজা", "box", "বাক্স")]

LABELS = {
    "en": {"gov": "Government of the People's Republic of Bangladesh", "nbr": "National Board of Revenue",
           "title": "Tax Invoice", "form": "Mushak-6.3", "supplier": "Name of registered person",
           "supplier_bin": "BIN of registered person", "supplier_address": "Address of invoice issue",
           "customer": "Name of buyer", "customer_bin": "BIN of buyer", "customer_address": "Address of buyer",
           "serial": "Invoice No", "date": "Date of issue", "time": "Time of issue", "total": "Total",
           "cols": ["SL", "Description of goods or service", "Unit", "Quantity", "Unit price", "Total price", "Discount",
                    "Value", "SD rate", "SD amount", "VAT rate", "VAT amount", "Price with all taxes"],
           "sample": "SAMPLE - invented data for software testing, not a real invoice"},
    "bn": {"gov": "গণপ্রজাতন্ত্রী বাংলাদেশ সরকার", "nbr": "জাতীয় রাজস্ব বোর্ড", "title": "কর চালানপত্র", "form": "মূসক-৬.৩",
           "supplier": "নিবন্ধিত ব্যক্তির নাম", "supplier_bin": "নিবন্ধিত ব্যক্তির বিআইএন",
           "supplier_address": "চালানপত্র ইস্যুর ঠিকানা", "customer": "ক্রেতার নাম", "customer_bin": "ক্রেতার বিআইএন",
           "customer_address": "ক্রেতার ঠিকানা", "serial": "চালানপত্র নম্বর", "date": "ইস্যুর তারিখ", "time": "ইস্যুর সময়",
           "total": "সর্বমোট",
           "cols": ["ক্রমিক", "পণ্য বা সেবার বর্ণনা", "একক", "পরিমাণ", "একক মূল্য", "মোট মূল্য", "বাট্টা", "মূল্য",
                    "সম্পূরক শুল্কের হার", "সম্পূরক শুল্কের পরিমাণ", "মূসক হার", "মূসকের পরিমাণ", "সকল শুল্ক ও করসহ মূল্য"],
           "sample": "নমুনা (SAMPLE) - সফটওয়্যার পরীক্ষার জন্য বানানো তথ্য, আসল চালান নয়"},
}
_BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def bn_digits(s: str) -> str:
    return s.translate(_BN_DIGITS)


def group_lakh(value: Decimal) -> str:
    """12345678.50 -> '1,23,45,678.50', the grouping used on Bangladeshi invoices."""
    whole, frac = f"{value:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ",".join(([head] if head else []) + groups + [tail]) + "." + frac


def _bin(rng) -> str:
    return f"999{rng.randint(200000, 999999)}-{rng.choice(['0101', '0202', '0303'])}"


def _date_between(rng, start: date, end: date) -> str:
    return (start + timedelta(days=rng.randint(0, (end - start).days))).isoformat()


def make_invoice(rng: random.Random, idx: int, language: str, plant: str) -> dict:
    local = 1 if language == "bn" else 0
    supplier = rng.choice(SUPPLIERS)
    buyer_name = PROFILE["company_name_bn" if local else "company_name"]
    buyer_address = PROFILE["address_bn" if local else "address"]
    sd_rate = Decimal("10") if rng.random() < 0.25 else Decimal("0")
    vat_rate = Decimal(rng.choice(["5", "7.5", "10"])) if plant == "rate_not_15" else Decimal("15")

    lines = []
    for item in rng.sample(ITEMS, rng.randint(1, 4)):
        qty = Decimal(rng.randint(1, 10))
        price = Decimal(rng.randint(2000, 120000)) / 100
        if plant == "over_100k":
            qty, price = qty + 20, price + 4000
        gross = qty * price
        discount = (gross * 5 / 100).quantize(CENT) if rng.random() < 0.15 else Decimal("0.00")
        net = gross - discount
        sd = (net * sd_rate / 100).quantize(CENT)
        vat = ((net + sd) * vat_rate / 100).quantize(CENT)
        lines.append({"description": item[local], "unit": item[2 + local], "quantity": str(qty),
                      "unit_price": f"{price:.2f}", "gross": f"{gross:.2f}", "discount": f"{discount:.2f}",
                      "amount": f"{net:.2f}", "sd": f"{sd:.2f}", "vat": f"{vat:.2f}"})
    if plant == "vat_wrong":
        lines[-1]["vat"] = f"{Decimal(lines[-1]['vat']) + rng.randint(40, 400):.2f}"

    if plant == "too_old":
        issued = _date_between(rng, date(2026, 1, 1), date(2026, 5, 31))
    elif plant == "last_period":
        issued = _date_between(rng, date(2026, 6, 1), date(2026, 6, 30))
    else:
        issued = _date_between(rng, date(2026, 9, 1), date(2026, 11, 30))

    total_of = lambda key: sum(Decimal(li[key]) for li in lines)
    subtotal, sd_amount, tax = total_of("amount"), total_of("sd"), total_of("vat")
    inv = {
        "invoice_number": rng.choice(["CH-2026-{n:04d}", "{n:06d}", "2026/{n:04d}"]).format(n=rng.randint(1, 9999)),
        "invoice_date": issued, "issue_time": f"{rng.randint(9, 18):02d}:{rng.randint(0, 59):02d}",
        "supplier_name": supplier[local], "supplier_bin": _bin(rng), "supplier_address": supplier[2 + local],
        "customer_name": buyer_name, "customer_bin": PROFILE["bin"], "customer_address": buyer_address,
        "subtotal": f"{subtotal:.2f}", "sd_amount": f"{sd_amount:.2f}", "sd_rate": str(sd_rate),
        "vat_rate": str(vat_rate), "tax": f"{tax:.2f}", "total": f"{subtotal + sd_amount + tax:.2f}",
        "currency": "BDT", "is_mushak63": True, "language": language, "plant": plant, "line_items": lines, "idx": idx,
    }

    if plant == "buyer_bin_other":
        inv["customer_bin"] = _bin(rng)
    elif plant == "buyer_bin_suffix":
        inv["customer_bin"] = PROFILE["bin"][:10] + "0909"
    elif plant == "missing_buyer_bin":
        inv["customer_bin"] = None
    elif plant == "missing_supplier_address":
        inv["supplier_address"] = None
    elif plant == "own_sale":
        inv.update(supplier_name=buyer_name, supplier_bin=PROFILE["bin"], supplier_address=buyer_address,
                   customer_name=supplier[local], customer_bin=_bin(rng), customer_address=supplier[2 + local])

    at_risk = {"buyer_bin_other", "missing_buyer_bin", "missing_supplier_address", "vat_wrong", "too_old", "duplicate"}
    inv["expected_status"] = "safe" if plant == "none" else "at_risk" if plant in at_risk else "check"
    return inv


def make_set(rng: random.Random, n: int) -> list:
    invoices = []
    for i in range(n):
        language = LANGUAGES[i % len(LANGUAGES)]
        plant = _CYCLE[(i // len(LANGUAGES)) % len(_CYCLE)]
        if plant == "duplicate":
            original = next(e for e in invoices if e["language"] == language and e["plant"] == "none")
            inv = copy.deepcopy(original) | {"plant": plant, "expected_status": "at_risk", "idx": i}
        else:
            inv = make_invoice(rng, i, language, plant)
        invoices.append(inv)
    return invoices


def render_html(inv: dict) -> str:
    words = LABELS["en" if inv["language"] == "en" else "bn"]
    local_digits = bn_digits if inv["language"] == "bn" else (lambda s: s)
    money = lambda v: local_digits(group_lakh(Decimal(v)))
    esc = lambda v: html.escape(v or "")
    day = date.fromisoformat(inv["invoice_date"]).strftime("%d/%m/%Y")

    def row(label, value):
        return f"<p><b>{label}:</b> {esc(value)}</p>"

    body = "".join(
        "<tr>" + "".join(f"<td>{c}</td>" for c in [
            local_digits(str(n)), esc(li["description"]), esc(li["unit"]), local_digits(li["quantity"]),
            money(li["unit_price"]), money(li["gross"]), money(li["discount"]), money(li["amount"]),
            local_digits(inv["sd_rate"]) + "%", money(li["sd"]), local_digits(inv["vat_rate"]) + "%", money(li["vat"]),
            money(Decimal(li["amount"]) + Decimal(li["sd"]) + Decimal(li["vat"])),
        ]) + "</tr>"
        for n, li in enumerate(inv["line_items"], 1))
    foot = (f'<tr><th colspan="7">{words["total"]}</th><th>{money(inv["subtotal"])}</th><th></th>'
            f'<th>{money(inv["sd_amount"])}</th><th></th><th>{money(inv["tax"])}</th><th>{money(inv["total"])}</th></tr>')
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
@page {{ size: A4 landscape; margin: 12mm; }}
body {{ font-family: 'Noto Sans Bengali', 'Noto Sans', 'DejaVu Sans', sans-serif; font-size: 11pt; }}
h1, h2 {{ text-align: center; margin: 2px; font-size: 13pt; }}
.form {{ text-align: right; font-weight: bold; }} p {{ margin: 3px 0; }}
.parties {{ display: flex; justify-content: space-between; margin: 10px 0; }}
table {{ width: 100%; border-collapse: collapse; }} td, th {{ border: 1px solid #000; padding: 4px; font-size: 9.5pt; }}
footer {{ margin-top: 18px; text-align: center; font-size: 9pt; }}
</style></head><body>
<h2>{words["gov"]}</h2><h2>{words["nbr"]}</h2><h1>{words["title"]}</h1><div class="form">{words["form"]}</div>
<div class="parties"><div>
{row(words["supplier"], inv["supplier_name"])}
{row(words["supplier_bin"], local_digits(inv["supplier_bin"] or ""))}
{row(words["supplier_address"], inv["supplier_address"])}
{row(words["customer"], inv["customer_name"])}
{row(words["customer_bin"], local_digits(inv["customer_bin"] or ""))}
{row(words["customer_address"], inv["customer_address"])}
</div><div>
{row(words["serial"], local_digits(inv["invoice_number"]))}
{row(words["date"], local_digits(day))}
{row(words["time"], local_digits(inv["issue_time"]))}
</div></div>
<table><tr>{"".join(f"<th>{c}</th>" for c in words["cols"])}</tr>{body}{foot}</table>
<footer>{words["sample"]}</footer></body></html>"""


def find_chrome() -> str:
    for name in (os.getenv("CHROME_BIN"), "google-chrome", "chromium", "chromium-browser", "chrome"):
        if name and shutil.which(name):
            return shutil.which(name)
    raise SystemExit("Chrome or Chromium not found. Set CHROME_BIN to its full path.")


def write_files(invoices: list, out: str):
    chrome, labels = find_chrome(), {}
    for inv in invoices:
        stem = f"mk_{inv['idx']:03d}"
        truth = {k: v for k, v in inv.items() if k not in ("idx", "issue_time", "sd_rate")}
        folders = {kind: f"{inv['language']}_{kind}" for kind in ("digital", "scan_clean", "scan_noisy")}
        for folder in folders.values():
            os.makedirs(os.path.join(out, folder), exist_ok=True)
        pdf = os.path.abspath(os.path.join(out, folders["digital"], stem + ".pdf"))
        with tempfile.TemporaryDirectory() as tmp:
            page = os.path.join(tmp, "invoice.html")
            with open(page, "w", encoding="utf-8") as f:
                f.write(render_html(inv))
            subprocess.run([chrome, "--headless=new", "--no-sandbox", "--no-pdf-header-footer",
                            f"--print-to-pdf={pdf}", "file://" + page], check=True, capture_output=True, timeout=120)
            prefix = os.path.join(tmp, "page")
            subprocess.run(["pdftoppm", "-r", "200", "-f", "1", "-l", "1", "-png", "-singlefile", pdf, prefix],
                           check=True, capture_output=True, timeout=120)
            clean = Image.open(prefix + ".png").convert("RGB")
        clean.save(os.path.join(out, folders["scan_clean"], stem + ".png"))
        noisy = add_noise(clean, random.Random(inv["idx"]), inv["idx"])
        noisy.save(os.path.join(out, folders["scan_noisy"], stem + ".jpg"), quality=50)
        for kind, ext in (("digital", "pdf"), ("scan_clean", "png"), ("scan_noisy", "jpg")):
            labels[f"{folders[kind]}/{stem}.{ext}"] = truth
    with open(os.path.join(out, "labels.json"), "w", encoding="utf-8") as f:
        json.dump(labels, f, indent=1, ensure_ascii=False)
    with open(os.path.join(out, "profile.json"), "w", encoding="utf-8") as f:
        json.dump(PROFILE | {"as_of": AS_OF.isoformat()}, f, indent=1, ensure_ascii=False)
    return labels


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=48, help="48 gives every language every planted problem")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="../data/mushak")
    a = ap.parse_args()
    labels = write_files(make_set(random.Random(a.seed), a.n), a.out)
    print(f"Generated {len(labels)} files for {a.n} invoices in {a.out}")


if __name__ == "__main__":
    main()
