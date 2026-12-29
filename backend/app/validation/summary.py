"""The VAT position across many invoices. Pure function: no database or network."""
from decimal import Decimal

from app.validation.vat import AT_RISK, CHECK, SAFE


def _month(inv):
    bought = inv.get("invoice_date")
    return f"{bought:%Y-%m}" if bought else None


def _taka(inv):
    """The invoice's VAT if it can be added to a sum in taka, else None."""
    return inv.get("tax") if inv.get("currency") == "BDT" else None


def summarize(invoices: list, today, month: str = None) -> dict:
    """invoices: Mushak invoices with "vat". month: "YYYY-MM" of the invoice date, or None for all.
    Undated invoices are in every month, as in the spreadsheet, so that none goes missing."""
    months = sorted({_month(i) for i in invoices} - {None}, reverse=True)
    if month:
        invoices = [i for i in invoices if _month(i) in (month, None)]

    totals = {s: {"count": 0, "vat": Decimal("0")} for s in (SAFE, CHECK, AT_RISK)}
    deadlines, attention, without_amount = {}, [], 0
    for inv in invoices:
        status, amount, claim_by = inv["vat"]["status"], _taka(inv), inv["vat"].get("claim_by")
        totals[status]["count"] += 1
        totals[status]["vat"] += amount or 0
        without_amount += amount is None
        if status != AT_RISK and claim_by and claim_by >= today:
            due = deadlines.setdefault(claim_by, {"claim_by": claim_by, "count": 0, "vat": Decimal("0")})
            due["count"] += 1
            due["vat"] += amount or 0
        if status != SAFE:
            reasons = inv["vat"]["reasons"]
            attention.append({**{k: inv.get(k) for k in ("id", "document_id", "supplier_name", "invoice_number",
                                                         "invoice_date", "currency")},
                              "vat": inv.get("tax"), "status": status, "claim_by": claim_by,
                              "reason": reasons[0]["message"] if reasons else "", "more_reasons": max(len(reasons) - 1, 0)})

    attention.sort(key=lambda r: (r["status"] != AT_RISK, r["claim_by"] is None, r["claim_by"] or today, r["id"]))
    return {"month": month, "months": months, "totals": totals, "without_amount": without_amount,
            "deadlines": [deadlines[d] for d in sorted(deadlines)], "attention": attention}
