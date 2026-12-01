"""Turn raw strings from OCR/LLM into clean values. Return None when unsure; never guess."""
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Optional, Tuple

CURRENCY_MAP = {
    "usd": "USD", "us$": "USD", "$": "USD", "eur": "EUR", "€": "EUR", "gbp": "GBP", "£": "GBP",
    "bdt": "BDT", "tk": "BDT", "taka": "BDT", "৳": "BDT", "inr": "INR", "₹": "INR", "rs": "INR",
    "aud": "AUD", "cad": "CAD", "sgd": "SGD", "aed": "AED", "jpy": "JPY", "¥": "JPY",
}

_NUM_TOKEN = re.compile(r"\d[\d.,]*\d|\d")


def parse_amount(raw) -> Optional[Decimal]:
    """'1,234.50' / '1.234,50' / '৳ 1 234' / '(12.00)' -> Decimal. None if not a clear number."""
    if raw is None:
        return None
    if isinstance(raw, (int, float, Decimal)):
        try:
            return Decimal(str(raw)).quantize(Decimal("0.01"))
        except InvalidOperation:
            return None
    s = str(raw).strip()
    negative = s.startswith("(") and s.endswith(")") or s.startswith("-")
    s = re.sub(r"[^\d.,]", "", s)
    if not s or not re.search(r"\d", s):
        return None
    if "," in s and "." in s:
        # whichever separator comes last is the decimal point
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        head, _, tail = s.rpartition(",")
        s = head.replace(",", "") + "." + tail if len(tail) in (1, 2) else s.replace(",", "")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    try:
        val = Decimal(s).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    return -val if negative else val


def parse_quantity(raw) -> Optional[Decimal]:
    v = parse_amount(raw)
    return v


def normalize_currency(raw) -> Optional[str]:
    if not raw:
        return None
    s = str(raw).strip().lower()
    if s in CURRENCY_MAP:
        return CURRENCY_MAP[s]
    if re.fullmatch(r"[a-z]{3}", s):
        return s.upper()
    return None


_DATE_FORMATS_DAY_FIRST = ["%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%y", "%d/%m/%y"]
_DATE_FORMATS_OTHER = ["%Y-%m-%d", "%Y/%m/%d", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y", "%d-%b-%Y", "%d-%b-%y"]


def parse_date(raw) -> Tuple[Optional[date], Optional[str]]:
    """Return (date, warning). Ambiguous dd/mm vs mm/dd is resolved day-first with a warning."""
    if not raw:
        return None, None
    s = re.sub(r"\s+", " ", str(raw).strip())
    for fmt in _DATE_FORMATS_OTHER:
        try:
            return datetime.strptime(s, fmt).date(), None
        except ValueError:
            pass
    for fmt in _DATE_FORMATS_DAY_FIRST:
        try:
            d = datetime.strptime(s, fmt).date()
        except ValueError:
            continue
        warn = None
        m = re.match(r"(\d{1,2})[-/.](\d{1,2})[-/.]\d{2,4}", s)
        if m and int(m.group(1)) <= 12 and int(m.group(2)) <= 12 and m.group(1) != m.group(2):
            warn = f"Ambiguous date '{s}' read as day-first"
        return d, warn
    return None, f"Unrecognized date format '{s}'"


def norm_text(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def numbers_in_text(text: str) -> set:
    """All amounts that appear in text, as Decimals (used to confirm extracted amounts exist)."""
    found = set()
    for m in _NUM_TOKEN.finditer(text):
        v = parse_amount(m.group(0).strip())
        if v is not None:
            found.add(v)
    return found
