"""Turn raw strings from OCR/LLM into clean values. Return None when unsure; never guess."""
import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Optional, Tuple

CURRENCY_MAP = {
    "usd": "USD", "us$": "USD", "$": "USD", "eur": "EUR", "€": "EUR", "gbp": "GBP", "£": "GBP",
    "bdt": "BDT", "tk": "BDT", "taka": "BDT", "৳": "BDT", "inr": "INR", "₹": "INR", "rs": "INR",
    "টাকা": "BDT",
    "aud": "AUD", "cad": "CAD", "sgd": "SGD", "aed": "AED", "jpy": "JPY", "¥": "JPY",
}

_BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
# Bangla month names as written on invoices, including the common spelling variants.
_BANGLA_MONTHS = {unicodedata.normalize("NFC", bangla): english for english, names in (
    ("January", ("জানুয়ারি", "জানুয়ারী")), ("February", ("ফেব্রুয়ারি", "ফেব্রুয়ারী")), ("March", ("মার্চ",)),
    ("April", ("এপ্রিল",)), ("May", ("মে",)), ("June", ("জুন",)), ("July", ("জুলাই",)),
    ("August", ("আগস্ট", "অগাস্ট", "আগষ্ট")), ("September", ("সেপ্টেম্বর",)), ("October", ("অক্টোবর",)),
    ("November", ("নভেম্বর",)), ("December", ("ডিসেম্বর",))) for bangla in names}
_NUM_TOKEN = re.compile(r"\d[\d.,]*\d|\d")


def ascii_digits(s: str) -> str:
    """০-৯ -> 0-9."""
    return s.translate(_BANGLA_DIGITS)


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
    s = re.sub(r"[^\d.,]", "", ascii_digits(s)).strip(".,")     # the dot of "Tk." or "Rs." is not a decimal point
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


def normalize_bin(raw) -> Optional[str]:
    """A Business Identification Number as 13 digits. Anything else is returned as read, for a person to check."""
    if raw is None or not str(raw).strip():
        return None
    text = str(raw).strip()
    compact = re.sub(r"[\s\-–]", "", ascii_digits(text))
    return compact if re.fullmatch(r"[0-9]{13}", compact) else text


def parse_rate(raw) -> Optional[Decimal]:
    """'15%' -> 15. None when it is not a percentage between 0 and 100."""
    if raw is None:
        return None
    s = ascii_digits(str(raw)).replace("%", "").strip()
    if not re.fullmatch(r"\d{1,3}(\.\d{1,2})?", s):
        return None
    value = Decimal(s)
    return value if value <= 100 else None


def parse_quantity(raw) -> Optional[Decimal]:
    v = parse_amount(raw)
    return v


def normalize_currency(raw) -> Optional[str]:
    if not raw:
        return None
    s = str(raw).strip().lower().rstrip(".")
    if s in CURRENCY_MAP:
        return CURRENCY_MAP[s]
    if re.fullmatch(r"[a-z]{3}", s):
        return s.upper()
    return None


_DATE_FORMATS_DAY_FIRST = ["%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%y", "%d/%m/%y"]
_DATE_FORMATS_OTHER = ["%Y-%m-%d", "%Y/%m/%d", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y", "%d-%b-%Y", "%d-%b-%y"]


def _plain_date(raw: str) -> str:
    """Western digits, English month names and no Bangla era suffix or ordinal."""
    s = ascii_digits(unicodedata.normalize("NFC", raw))
    s = re.sub(r"\s*(?:ইং|খ্রিঃ|খ্রি\.?|খ্রিস্টাব্দ)\s*$", "", s.strip())
    s = re.sub(r"(\d)(?:লা|রা|ঠা|ই|শে)(?=\s)", r"\1", s)
    words = re.split(r"[\s,]+", s)
    if any(w in _BANGLA_MONTHS for w in words):
        s = " ".join(_BANGLA_MONTHS.get(w, w) for w in words)
    return re.sub(r"\s+", " ", s).strip()


def parse_date(raw) -> Tuple[Optional[date], Optional[str]]:
    """Return (date, warning). Ambiguous dd/mm vs mm/dd is resolved day-first with a warning."""
    if not raw:
        return None, None
    s = _plain_date(str(raw))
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
    """Lower-cased words of any script, for comparing a value with the document it came from."""
    # NFC: letters such as য় can be typed two ways. The zero-width joiners only change how a letter is drawn.
    s = ascii_digits(unicodedata.normalize("NFC", s)).replace("\u200c", "").replace("\u200d", "").lower()
    # Marks (M) must stay: Bangla vowel signs are not "alphanumeric" to str.isalnum() or \w.
    return " ".join("".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in s).split())


def numbers_in_text(text: str) -> set:
    """All amounts that appear in text, as Decimals (used to confirm extracted amounts exist)."""
    found = set()
    for m in _NUM_TOKEN.finditer(text):
        v = parse_amount(m.group(0).strip())
        if v is not None:
            found.add(v)
    return found
