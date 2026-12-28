"""Validation rules for extracted invoices. Pure functions: no database or network."""
import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from app.extraction.normalize import ascii_digits, norm_text

TOLERANCE = Decimal("0.02")         # allowed rounding difference on a single comparison
LOW_CONFIDENCE = 0.6
REQUIRED = ["invoice_number", "invoice_date", "supplier_name", "total", "currency"]
RECOMMENDED = ["customer_name"]
# A Mushak 6.3 must also identify both parties, or its VAT cannot be claimed.
MUSHAK_RECOMMENDED = ["supplier_bin", "supplier_address", "customer_bin", "customer_address"]


@dataclass
class Issue:
    rule: str
    severity: str            # error | warning
    field: Optional[str]
    message: str


def _close(a: Decimal, b: Decimal, extra: Decimal = Decimal("0")) -> bool:
    return abs(a - b) <= TOLERANCE + extra


def _norm(s) -> str:
    return norm_text(str(s or "")).replace(" ", "")


def validate_invoice(inv, existing: list = None, today: date = None) -> list:
    """inv: InvoiceResult-like object. existing: list of dicts with
    id, invoice_number, supplier_name, total, invoice_date for already-stored invoices."""
    issues = []
    today = today or date.today()
    mushak = getattr(inv, "is_mushak63", False)
    sd = getattr(inv, "sd_amount", None) or Decimal("0")         # supplementary duty, on Mushak invoices

    # 1. missing fields
    for name in REQUIRED:
        if getattr(inv, name, None) in (None, ""):
            issues.append(Issue("missing_field", "error", name, f"Required field '{name}' is missing"))
    for name in RECOMMENDED + (MUSHAK_RECOMMENDED if mushak else []):
        if getattr(inv, name, None) in (None, ""):
            issues.append(Issue("missing_field", "warning", name, f"Field '{name}' is missing"))

    # 2. invalid numeric values
    for name in ("subtotal", "tax", "total"):
        v = getattr(inv, name, None)
        if v is not None and v < 0:
            issues.append(Issue("negative_amount", "error", name, f"{name} is negative ({v})"))
    if sd < 0:
        issues.append(Issue("negative_amount", "error", "sd_amount", f"sd_amount is negative ({sd})"))
    if inv.total is not None and inv.total == 0:
        issues.append(Issue("zero_total", "warning", "total", "Total is zero"))
    if inv.tax is not None and inv.subtotal is not None and inv.subtotal > 0 and inv.tax > inv.subtotal:
        issues.append(Issue("tax_exceeds_subtotal", "warning", "tax", "Tax is larger than the subtotal"))

    # 3. date sanity
    if inv.invoice_date is not None:
        if inv.invoice_date > today + timedelta(days=1):
            issues.append(Issue("future_date", "warning", "invoice_date", f"Invoice date {inv.invoice_date} is in the future"))
        elif inv.invoice_date < today - timedelta(days=3650):
            issues.append(Issue("old_date", "warning", "invoice_date", f"Invoice date {inv.invoice_date} is over 10 years old"))

    # 4. line item arithmetic
    line_sum = Decimal("0")
    line_amounts = 0
    for i, li in enumerate(inv.line_items, start=1):
        if li.quantity is not None and li.unit_price is not None and li.amount is not None:
            expected = (li.quantity * li.unit_price).quantize(Decimal("0.01"))
            # A Mushak line may carry a discount, so it can be worth less than quantity x price, never more.
            if not _close(expected, li.amount) and not (mushak and li.amount < expected):
                issues.append(Issue("line_item_mismatch", "error", f"line_items[{i}]",
                                    f"Line {i}: {li.quantity} x {li.unit_price} = {expected}, but amount is {li.amount}"))
            elif li.amount > 0 and expected > 2 * li.amount:       # more than a half-price discount: likely misread
                issues.append(Issue("unlikely_price", "warning", f"line_items[{i}]",
                                    f"Line {i}: {li.quantity} x {li.unit_price} = {expected}, far above the amount "
                                    f"{li.amount}. Check the price."))
        if li.amount is not None:
            line_sum += li.amount
            line_amounts += 1
        for attr in ("quantity", "unit_price", "amount"):
            v = getattr(li, attr)
            if v is not None and v < 0:
                issues.append(Issue("negative_amount", "warning", f"line_items[{i}]", f"Line {i}: {attr} is negative"))

    # 5. line items vs subtotal (rounding may add up per line)
    if line_amounts and inv.subtotal is not None:
        slack = Decimal("0.01") * line_amounts
        if not _close(line_sum, inv.subtotal, slack):
            issues.append(Issue("subtotal_mismatch", "error", "subtotal",
                                f"Line items add up to {line_sum}, but subtotal is {inv.subtotal}"))

    # 6. subtotal + supplementary duty + tax vs total
    if inv.subtotal is not None and inv.total is not None:
        tax = inv.tax if inv.tax is not None else Decimal("0")
        parts = f"Subtotal {inv.subtotal} + SD {sd} + tax {tax}" if sd else f"Subtotal {inv.subtotal} + tax {tax}"
        if not _close(inv.subtotal + sd + tax, inv.total):
            issues.append(Issue("total_mismatch", "error", "total",
                                f"{parts} = {inv.subtotal + sd + tax}, but total is {inv.total}"))
    elif inv.subtotal is None and inv.total is not None and line_amounts and inv.tax is not None:
        if not _close(line_sum + sd + inv.tax, inv.total, Decimal("0.01") * line_amounts):
            issues.append(Issue("total_mismatch", "error", "total",
                                f"Line items {line_sum} + duties and tax {sd + inv.tax} = {line_sum + sd + inv.tax}, but total is {inv.total}"))

    # A VAT claim rests on the total, so say so when no sum could test it.
    lines_can_test = line_amounts and inv.tax is not None
    if mushak and inv.total is not None and (inv.subtotal is None or inv.tax is None) and not lines_can_test:
        issues.append(Issue("unchecked_total", "warning", "total",
                            "The total could not be checked against the other figures. Compare it with the invoice."))

    # 7. duplicates
    num, sup = _norm(inv.invoice_number), _norm(inv.supplier_name)
    for other in existing or []:
        if num and sup and _norm(other.get("invoice_number")) == num and _norm(other.get("supplier_name")) == sup:
            issues.append(Issue("duplicate_invoice", "error", "invoice_number",
                                f"Same supplier and invoice number as invoice #{other.get('id')}"))
            break
        if (inv.total is not None and sup and other.get("total") == inv.total
                and other.get("invoice_date") == inv.invoice_date and _norm(other.get("supplier_name")) == sup):
            issues.append(Issue("possible_duplicate", "warning", "total",
                                f"Same supplier, date and total as invoice #{other.get('id')}"))
            break

    # 8. confidence and grounding
    for name, conf in (inv.confidence or {}).items():
        if conf < LOW_CONFIDENCE:
            issues.append(Issue("low_confidence", "warning", name, f"Low confidence for '{name}' ({conf:.2f})"))
    for w in inv.warnings:
        issues.append(Issue("extraction_warning", "warning", None, w))
    return issues


def _letters_and_digits(value) -> str:
    return re.sub(r"[^0-9a-z]", "", ascii_digits(str(value)).lower())


def unclear_values(inv, unsure: list) -> list:
    """Warnings for values that no sum can test and that the scan showed unclearly.

    unsure: the words with digits that OCR read with doubt. Amounts are left to the sum checks: the reading
    confidence of an amount says little about whether it is right.
    """
    read = [_letters_and_digits(w) for w in unsure]
    day = inv.invoice_date
    looked_for = [
        ("invoice_number", "invoice number", [_letters_and_digits(inv.invoice_number or "")]),
        ("invoice_date", "invoice date", [f"{day:%d%m%Y}", f"{day:%Y%m%d}"] if day else []),
        ("supplier_bin", "supplier BIN", [inv.supplier_bin or ""]),
        ("customer_bin", "customer BIN", [inv.customer_bin or ""]),
    ]
    return [Issue("unclear_scan", "warning", name, f"The {label} was hard to read. Compare it with the invoice.")
            for name, label, forms in looked_for
            if any(len(form) >= 3 and form in word for form in forms for word in read)]


def review_status(issues: list) -> str:
    """Any error or warning means a person should look at it; otherwise it is ok."""
    return "needs_review" if issues else "ok"
