"""Can the VAT on a purchase invoice be claimed? Pure functions: no database or network.

The result is worked out each time an invoice is read and is never stored, because it depends on today's date, the
business profile and what the person has told us. It is a screening aid, not tax advice.

The rules follow section 46 of the VAT and Supplementary Duty Act 2012 as summarised by Bangladeshi VAT advisers
(read December 2026, e.g. https://trw.co/vat-in-bangladesh/). They have not been checked against the gazette:
confirm each one with a VAT professional before relying on it.
"""
import re
from datetime import date
from decimal import Decimal

from app.validation.supplier import supplier_message

STANDARD_RATE = Decimal("15")        # percent. Reduced rates carry restrictions on credit, so they need checking.
ROUNDING_TK = Decimal("1")           # accepted difference between the VAT printed and the VAT worked out
CLAIM_PERIODS_AFTER = 6              # tax periods (months) after the month of purchase; 4 before Finance Ordinance 2025
RETURN_DUE_DAY = 15                  # the monthly return is due by this day of the following month
BANK_PAYMENT_ABOVE = Decimal("100000")      # a larger invoice must be paid through a bank or mobile banking

SAFE, CHECK, AT_RISK = "safe", "check", "at_risk"

# The two parties must be named, located and numbered on the invoice: s.46(1)(f).
PARTY_FIELDS = (("supplier_name", "Supplier name"), ("supplier_bin", "Supplier BIN"), ("supplier_address", "Supplier address"),
                ("customer_name", "Buyer name"), ("customer_bin", "Buyer BIN"), ("customer_address", "Buyer address"))
SUM_RULES = ("total_mismatch", "subtotal_mismatch", "line_item_mismatch", "negative_amount")


def _reason(code, level, field, message):
    return {"code": code, "level": level, "field": field, "message": message}


def _result(reasons):
    levels = {r["level"] for r in reasons}
    status = AT_RISK if AT_RISK in levels else CHECK if levels else SAFE
    return {"status": status, "reasons": sorted(reasons, key=lambda r: r["level"] != AT_RISK)}


def _is_bin(value) -> bool:
    return bool(re.fullmatch(r"[0-9]{13}", value or ""))


def _parties(inv, profile, reviewed):
    out = []
    for field, label in PARTY_FIELDS:
        if not inv.get(field):
            if reviewed:
                out.append(_reason("missing_party_detail", AT_RISK, field,
                                   f"{label} is not on the invoice. VAT cannot be claimed without it."))
            else:
                out.append(_reason("missing_party_detail", CHECK, field, f"{label} was not found. Look at the invoice."))
    for field, label in (("supplier_bin", "Supplier BIN"), ("customer_bin", "Buyer BIN")):
        if inv.get(field) and not _is_bin(inv[field]):
            out.append(_reason("bin_format", CHECK, field, f"{label} does not have 13 digits."))

    mine = (profile or {}).get("bin")
    theirs = inv.get("customer_bin")
    if not mine:
        out.append(_reason("no_profile", CHECK, None, "Add your BIN under My business so the buyer can be confirmed."))
    elif inv.get("supplier_bin") == mine:
        out.append(_reason("own_sale", CHECK, "supplier_bin",
                           "The supplier BIN is yours. This looks like your own sales invoice, not a purchase."))
    elif _is_bin(theirs) and theirs != mine:
        if theirs[:9] != mine[:9]:
            out.append(_reason("buyer_bin_other", AT_RISK, "customer_bin", "The invoice is made out to a different BIN."))
        else:
            out.append(_reason("buyer_bin_suffix", CHECK, "customer_bin",
                               "Only the last four digits of the buyer BIN differ from yours. Confirm your current BIN."))
    return out


def _expected_vat(inv):
    value, rate = inv.get("subtotal"), inv.get("vat_rate")
    if value is None or rate is None:
        return None
    return ((value + (inv.get("sd_amount") or 0)) * rate / 100).quantize(Decimal("0.01"))


def _amount(inv, reviewed):
    """VAT = (value + supplementary duty) x rate."""
    rate, vat, value = inv.get("vat_rate"), inv.get("tax"), inv.get("subtotal")
    if vat is None or vat <= 0:
        return [_reason("no_vat", CHECK, "tax", "No VAT amount was found, so there may be nothing to claim.")]
    if rate is None:
        return [_reason("rate_missing", CHECK, "vat_rate",
                        "No single VAT rate was found. Check the rate on each line.")]
    out = []
    if rate != STANDARD_RATE:
        out.append(_reason("rate_not_standard", CHECK, "vat_rate",
                           f"The VAT rate is {rate.normalize():f}%, not {STANDARD_RATE}%. Check that this VAT can be claimed."))
    if value is None:
        out.append(_reason("vat_unchecked", CHECK, "subtotal",
                           "The value before VAT was not found, so the VAT amount could not be checked."))
        return out
    expected = _expected_vat(inv)
    if abs(vat - expected) > ROUNDING_TK:
        message = f"VAT should be {expected:,} at {rate.normalize():f}%, but the invoice says {vat:,.2f}."
        out.append(_reason("vat_amount", AT_RISK if reviewed else CHECK, "tax", message))
    return out


def _record(inv, reviewed):
    """What the general checks already found on this invoice."""
    issues = inv.get("validation_errors") or []
    rules = {i["rule"] for i in issues}
    out = []
    if "duplicate_invoice" in rules:
        out.append(_reason("duplicate", AT_RISK, "invoice_number", "This invoice is already recorded. Claim it only once."))
    elif "possible_duplicate" in rules:
        out.append(_reason("possible_duplicate", CHECK, "invoice_number",
                           "Another invoice has the same supplier, date and total."))
    if any(i["rule"] in SUM_RULES and i["severity"] == "error" for i in issues):
        out.append(_reason("sums_wrong", CHECK, "total", "The figures on this invoice do not add up."))
    unread = [i for i in issues if i["rule"] in ("unclear_scan", "unchecked_total", "unlikely_price")]
    if unread and not reviewed:              # one line here: the list of things to check names each value
        out.append(_reason("unread_values", CHECK, unread[0]["field"], "Compare some values with the paper invoice first."))
    return out


def _months_later(day: date, months: int) -> date:
    """The first day of the month that is `months` after the month of `day`."""
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    return date(year, month + 1, 1)


def claim_deadline(invoice_date: date) -> date:
    """When the return for the last tax period that may claim this purchase is due."""
    return _months_later(invoice_date, CLAIM_PERIODS_AFTER + 1).replace(day=RETURN_DUE_DAY)


def _claim(inv, today):
    """Still in time, in taka, and paid the way a large invoice must be."""
    out = []
    bought, total = inv.get("invoice_date"), inv.get("total")
    if bought is None:
        out.append(_reason("no_date", CHECK, "invoice_date", "No invoice date was found, so the claim deadline is unknown."))
    else:
        deadline = claim_deadline(bought)
        shown = f"{deadline.day} {deadline:%B %Y}"
        if today > deadline:
            out.append(_reason("claim_expired", AT_RISK, "invoice_date", f"Too late: this had to be claimed by {shown}."))
        elif today >= _months_later(bought, CLAIM_PERIODS_AFTER):
            out.append(_reason("claim_last_chance", CHECK, "invoice_date",
                               f"Last chance: claim this in the return due by {shown}."))
    if inv.get("currency") != "BDT":
        out.append(_reason("not_taka", CHECK, "currency", "The amounts are not marked as taka."))
    if total is None:
        out.append(_reason("no_total", CHECK, "total", "No total was found."))
    elif total > BANK_PAYMENT_ABOVE:
        paid = inv.get("paid_by_bank")
        if paid is None:
            out.append(_reason("payment_unknown", CHECK, "paid_by_bank",
                               f"Above Tk {BANK_PAYMENT_ABOVE:,}: was it paid through a bank or mobile banking?"))
        elif not paid:
            out.append(_reason("paid_cash", AT_RISK, "paid_by_bank",
                               f"Above Tk {BANK_PAYMENT_ABOVE:,} and not paid through a bank or mobile banking."))
    return out


def assess(inv: dict, profile: dict = None, today=None) -> dict:
    """inv: a stored invoice. profile: {"company_name", "bin"} or None. Returns {"status", "reasons"}."""
    if not inv.get("is_mushak63"):
        return _result([_reason("not_mushak", CHECK, None,
                                "This is not a Mushak 6.3 VAT invoice, so its VAT credit cannot be checked.")])
    reviewed = inv.get("review_status") not in ("needs_review", "pending")       # nothing is waiting for a person
    reasons = _parties(inv, profile, reviewed) + _amount(inv, reviewed) + _claim(inv, today or date.today()) + _record(inv, reviewed)
    if not reviewed and not reasons:
        reasons.append(_reason("not_reviewed", CHECK, None, "This invoice is still waiting for you to check it."))
    out = _result(reasons)
    out["asks_payment"] = inv.get("total") is not None and inv["total"] > BANK_PAYMENT_ABOVE
    if inv.get("invoice_date"):
        out["claim_by"] = claim_deadline(inv["invoice_date"])
    # Only once nothing is waiting for a person: a misread value must not reach a supplier.
    message = supplier_message(inv, profile, reasons, _expected_vat(inv)) if reviewed else None
    if message:
        out["supplier_message"] = message
    return out
