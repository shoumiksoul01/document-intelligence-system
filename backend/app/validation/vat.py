"""Can the VAT on a purchase invoice be claimed? Pure functions: no database or network.

The result is worked out each time an invoice is read and is never stored, because it depends on today's date, the
business profile and what the person has told us. It is a screening aid, not tax advice.

The rules follow section 46 of the VAT and Supplementary Duty Act 2012 as summarised by Bangladeshi VAT advisers
(read December 2026, e.g. https://trw.co/vat-in-bangladesh/). They have not been checked against the gazette:
confirm each one with a VAT professional before relying on it.
"""
import re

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


def _record(inv):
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
    return out


def assess(inv: dict, profile: dict = None, today=None) -> dict:
    """inv: a stored invoice. profile: {"company_name", "bin"} or None. Returns {"status", "reasons"}."""
    if not inv.get("is_mushak63"):
        return _result([_reason("not_mushak", CHECK, None,
                                "This is not a Mushak 6.3 VAT invoice, so its VAT credit cannot be checked.")])
    reviewed = inv.get("review_status") not in ("needs_review", "pending")       # nothing is waiting for a person
    reasons = _parties(inv, profile, reviewed) + _record(inv)
    if not reviewed and not reasons:
        reasons.append(_reason("not_reviewed", CHECK, None, "This invoice is still waiting for you to check it."))
    return _result(reasons)
