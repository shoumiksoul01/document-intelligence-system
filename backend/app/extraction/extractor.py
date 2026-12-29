"""Invoice extraction: split document into invoices, call the LLM, verify every value against the source text."""
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

from app.validation.vat import STANDARD_RATE
from .llm import LLMClient
from .normalize import (ascii_digits, norm_text, normalize_bin, parse_rate, normalize_currency, numbers_in_text, parse_amount, parse_date,
                        parse_quantity)
from .prompts import MUSHAK_EXTRA, SYSTEM_PROMPT, USER_PROMPT

MAX_CHARS = 30000
FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name",
          "subtotal", "tax", "total", "currency"]
MUSHAK_FIELDS = ["supplier_bin", "supplier_address", "customer_bin", "customer_address", "sd_amount", "vat_rate"]
# The form number as printed or as OCR tends to read it, or the Bangla title of the form. "Tax Invoice" is too general.
MUSHAK_RE = re.compile(r"(?:mus[h]?[ao]k|মূসক|মুসক)\s*[-–—:]?\s*[6৬]\s*[.,·]{0,2}\s*[3৩](?![0-9০-৯])|কর\s+চালানপত্র",
                       re.IGNORECASE)
INVOICE_NO_RE = re.compile(
    r"(?:(?:invoice|challan)\s*(?:no\.?|number|#|num)|(?:চালানপত্র|চালান|ইনভয়েস)\s*(?:নম্বর|নাম্বার|নং\.?))"
    r"\s*[:\-ঃ]?\s*([A-Za-z0-9০-৯][A-Za-z0-9০-৯\-_/]{2,})", re.I)
# The buyer's line on a Mushak 6.3, cut before anything from the right-hand column that OCR put on the same line.
BUYER_NAME_RE = re.compile(r"^[ \t]*(?:ক্রেতার[ \t]+নাম|name[ \t]+of[ \t]+(?:the[ \t]+)?buyer)[ \t]*[:ঃ][ \t]*"
                           r"(.*?)[ \t]*(?=$|চালান|ইস্যু|invoice[ \t]+no|date[ \t]+of|time[ \t]+of)", re.I | re.M)


@dataclass
class LineItem:
    description: Optional[str]
    quantity: Optional[Decimal]
    unit_price: Optional[Decimal]
    amount: Optional[Decimal]


@dataclass
class InvoiceResult:
    start_page: int
    end_page: int
    invoice_number: Optional[str] = None
    invoice_date: Optional[object] = None
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    subtotal: Optional[Decimal] = None
    tax: Optional[Decimal] = None
    total: Optional[Decimal] = None
    currency: Optional[str] = None
    line_items: list = field(default_factory=list)
    confidence: dict = field(default_factory=dict)
    evidence: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)       # e.g. ungrounded values that were removed
    # Mushak 6.3 (Bangladesh VAT invoice) details
    supplier_bin: Optional[str] = None
    supplier_address: Optional[str] = None
    customer_bin: Optional[str] = None
    customer_address: Optional[str] = None
    sd_amount: Optional[Decimal] = None
    vat_rate: Optional[Decimal] = None
    is_mushak63: bool = False


def is_mushak63(text: str) -> bool:
    return bool(MUSHAK_RE.search(text))


def _bin_on_page(value: str, text: str) -> bool:
    if not re.fullmatch(r"[0-9]{13}", value):                  # malformed: look for it as written
        return _grounded_text(value, norm_text(text))
    # OCR sometimes leaves a space inside a run of digits, so single spaces are allowed between them.
    printed = re.findall(r"(?<!\d)\d(?:[ \t]?\d){8}[ \t]*[-–]?[ \t]*\d(?:[ \t]?\d){3}(?!\d)", ascii_digits(text))
    return value in {re.sub(r"\D", "", p) for p in printed}


def split_invoices(pages: list) -> list:
    """Group pages into invoice segments: a new segment starts when a different invoice number appears.
    pages: list of (page_number, text). Returns list of (start, end, text)."""
    segments, current, current_no = [], [], None
    for number, text in pages:
        m = INVOICE_NO_RE.search(text or "")
        page_no = ascii_digits(m.group(1)).upper() if m else None
        if page_no and current and current_no and page_no != current_no:
            segments.append(current)
            current = []
        if page_no:
            current_no = page_no
        current.append((number, text or ""))
    if current:
        segments.append(current)
    return [(seg[0][0], seg[-1][0], "\n\n".join(t for _, t in seg)) for seg in segments if any(t.strip() for _, t in seg)]


def _field(raw: dict, name: str):
    f = raw.get(name) if isinstance(raw, dict) else None
    if not isinstance(f, dict):
        return None, 0.0, None
    try:
        conf = max(0.0, min(1.0, float(f.get("confidence") or 0)))
    except (TypeError, ValueError):
        conf = 0.0
    return f.get("value"), conf, f.get("evidence")


def _plain(v):
    """Models sometimes wrap a line-item field like a header field: {"value": ..., "confidence": ...}. Unwrap it."""
    if isinstance(v, dict):
        return v.get("value")
    return v


def _grounded_text(value: str, text_norm: str) -> bool:
    v = norm_text(str(value))
    return bool(v) and v in text_norm


def _printed_rates(text: str) -> set:
    return {Decimal(p) for p in re.findall(r"(\d{1,3}(?:\.\d+)?)\s*%", ascii_digits(text))}


def _sums_show_standard_rate(res: InvoiceResult, text: str) -> bool:
    """The page prints 15% and the VAT is 15% of value plus supplementary duty, to within Tk 1."""
    if res.tax is None or res.tax <= 0 or res.subtotal is None or STANDARD_RATE not in _printed_rates(text):
        return False
    return abs((res.subtotal + (res.sd_amount or 0)) * STANDARD_RATE / 100 - res.tax) <= 1


def extract_invoice(text: str, start_page: int, end_page: int, llm: LLMClient) -> InvoiceResult:
    res = InvoiceResult(start_page, end_page)
    res.is_mushak63 = is_mushak63(text)
    prompt = USER_PROMPT.format(text=text[:MAX_CHARS])
    if res.is_mushak63:
        prompt = prompt.replace("DOCUMENT TEXT:", MUSHAK_EXTRA + "DOCUMENT TEXT:", 1)
    raw = llm.complete_json(SYSTEM_PROMPT, prompt)
    text_norm = norm_text(text)
    amounts_in_doc = numbers_in_text(text)

    for name in FIELDS + (MUSHAK_FIELDS if res.is_mushak63 else []):
        value, conf, evidence = _field(raw, name)
        if value in (None, "", "null"):
            continue
        parsed, ok = None, False

        if name in ("subtotal", "tax", "total", "sd_amount"):
            parsed = parse_amount(value)
            ok = parsed is not None and parsed in amounts_in_doc
        elif name in ("supplier_bin", "customer_bin"):
            parsed = normalize_bin(value)
            ok = parsed is not None and _bin_on_page(parsed, text)
        elif name == "vat_rate":
            parsed = parse_rate(value)
            ok = parsed is not None and parsed in _printed_rates(text)
        elif name == "invoice_date":
            parsed, warn = parse_date(value)
            if warn and not res.is_mushak63:       # Bangladeshi forms are always day first
                res.warnings.append(f"invoice_date: {warn}")
            # date text may be formatted differently from the ISO value, so ground on the evidence snippet
            ok = parsed is not None and (_grounded_text(str(value), text_norm) or
                                         (evidence and _grounded_text(evidence, text_norm)))
        elif name == "currency":
            parsed = normalize_currency(value)
            ok = parsed is not None and (parsed.lower() in text_norm.split() or str(value).lower() in text.lower()
                                         or (parsed == "BDT" and any(w in text_norm.split() for w in ("টাকা", "tk", "taka")))
                                         or any(sym in text for sym in ("$", "€", "£", "৳", "₹")))
        else:  # invoice_number, supplier_name, customer_name
            parsed = str(value).strip()
            ok = _grounded_text(parsed, text_norm)
            if name == "invoice_number":
                parsed = ascii_digits(parsed)

        if not ok:
            # The model gave a value the document does not contain: drop it instead of keeping an invention.
            # (A Mushak 6.3 is always in taka, so its currency is set below and needs no warning.)
            if not (name == "currency" and res.is_mushak63):
                res.warnings.append(f"{name}: value '{value}' not found in document text; removed")
            continue
        setattr(res, name, parsed)
        res.confidence[name] = conf
        res.evidence[name] = evidence

    if res.is_mushak63:
        res.currency = "BDT"
        printed = BUYER_NAME_RE.search(text)
        if res.customer_name is None and printed and norm_text(printed.group(1)):
            # Gemini tends to leave a Bangla buyer name out although the form prints it under its own label.
            res.customer_name = res.evidence["customer_name"] = printed.group(1)
            res.confidence["customer_name"] = 0.8
        if res.vat_rate is None and _sums_show_standard_rate(res, text):
            res.vat_rate = STANDARD_RATE
            res.confidence["vat_rate"] = res.confidence.get("tax", 0.0)

    for item in raw.get("line_items") or []:
        if not isinstance(item, dict):
            continue
        desc = _plain(item.get("description"))
        li = LineItem(
            description=(str(desc).strip() if desc else None),
            quantity=parse_quantity(_plain(item.get("quantity"))),
            unit_price=parse_amount(_plain(item.get("unit_price"))),
            amount=parse_amount(_plain(item.get("amount"))),
        )
        # Amounts on a line item must also exist in the document.
        for attr in ("unit_price", "amount"):
            v = getattr(li, attr)
            if v is not None and v not in amounts_in_doc:
                res.warnings.append(f"line item '{li.description}': {attr} {v} not found in text; removed")
                setattr(li, attr, None)
        if any(x is not None for x in (li.description, li.quantity, li.unit_price, li.amount)):
            res.line_items.append(li)
    return res


def extract_document(pages: list, llm: LLMClient) -> list:
    """pages: list of (page_number, text). Returns one InvoiceResult per invoice found."""
    results = []
    for start, end, text in split_invoices(pages):
        r = extract_invoice(text, start, end, llm)
        # Skip segments where the model found nothing at all.
        if any(getattr(r, f) is not None for f in FIELDS) or r.line_items:
            results.append(r)
    return results
