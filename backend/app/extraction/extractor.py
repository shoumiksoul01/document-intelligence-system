"""Invoice extraction: split document into invoices, call the LLM, verify every value against the source text."""
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

from .llm import LLMClient
from .normalize import (ascii_digits, norm_text, normalize_currency, numbers_in_text, parse_amount, parse_date,
                        parse_quantity)
from .prompts import SYSTEM_PROMPT, USER_PROMPT

MAX_CHARS = 30000
FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name",
          "subtotal", "tax", "total", "currency"]
INVOICE_NO_RE = re.compile(
    r"(?:(?:invoice|challan)\s*(?:no\.?|number|#|num)|(?:চালানপত্র|চালান|ইনভয়েস)\s*(?:নম্বর|নাম্বার|নং\.?))"
    r"\s*[:\-ঃ]?\s*([A-Za-z0-9০-৯][A-Za-z0-9০-৯\-_/]{2,})", re.I)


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


def extract_invoice(text: str, start_page: int, end_page: int, llm: LLMClient) -> InvoiceResult:
    res = InvoiceResult(start_page, end_page)
    raw = llm.complete_json(SYSTEM_PROMPT, USER_PROMPT.format(text=text[:MAX_CHARS]))
    text_norm = norm_text(text)
    amounts_in_doc = numbers_in_text(text)

    for name in FIELDS:
        value, conf, evidence = _field(raw, name)
        if value in (None, "", "null"):
            continue
        parsed, ok = None, False

        if name in ("subtotal", "tax", "total"):
            parsed = parse_amount(value)
            ok = parsed is not None and parsed in amounts_in_doc
        elif name == "invoice_date":
            parsed, warn = parse_date(value)
            if warn:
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
            res.warnings.append(f"{name}: value '{value}' not found in document text; removed")
            continue
        setattr(res, name, parsed)
        res.confidence[name] = conf
        res.evidence[name] = evidence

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
