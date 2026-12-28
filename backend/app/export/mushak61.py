"""Purchase rows for Mushak 6.1 as a spreadsheet. Pure function: no database or network.

Mushak 6.1 is a stock register with 21 columns. This gives its purchase columns (5 to 14) in order, plus a total, to
copy from. It is not the official form.
"""
import io
from datetime import date

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font

COLUMNS = (("Invoice no.", 18), ("Invoice date", 13), ("Supplier name", 30), ("Supplier address", 34), ("Supplier BIN", 17),
           ("Description", 40), ("Quantity", 10), ("Value without tax", 17), ("Supplementary duty", 18), ("VAT", 13), ("Total", 15))
STATUS_WORDS = {"safe": "Safe to claim", "check": "Needs checking", "at_risk": "At risk"}
MONEY = "#,##0.00"


def _row(inv):
    items = inv.get("line_items") or []
    return [inv.get("invoice_number"), inv.get("invoice_date"), inv.get("supplier_name"), inv.get("supplier_address"),
            inv.get("supplier_bin"), "; ".join(i["description"] for i in items if i.get("description")) or None,
            items[0].get("quantity") if len(items) == 1 else None,      # several items have no single quantity
            inv.get("subtotal"), inv.get("sd_amount"), inv.get("tax"), inv.get("total")]


def _write(ws, row_number, values):
    for column, value in enumerate(values, start=1):
        cell = ws.cell(row=row_number, column=column)
        if isinstance(value, str):
            # Text comes from uploaded files: keep it as text, so it is never run as a formula.
            cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
            cell.data_type = "s"
            cell.quotePrefix = cell.value.startswith(("=", "+", "-", "@", "\t", "\r")) or column in (1, 5)
        elif isinstance(value, date):
            cell.value, cell.number_format = value, "dd/mm/yyyy"
        elif value is not None:
            cell.value = float(value)
            if column >= 8:
                cell.number_format = MONEY


def _sheet(ws, extra, rows):
    columns = COLUMNS + extra
    _write(ws, 1, [name for name, _ in columns])
    for n, (name, width) in enumerate(columns, start=1):
        ws.cell(row=1, column=n).font = Font(bold=True)
        ws.column_dimensions[ws.cell(row=1, column=n).column_letter].width = width
    ws.freeze_panes = "A2"
    for n, values in enumerate(rows, start=2):
        _write(ws, n, values)


def build(invoices: list, month: str = None) -> bytes:
    """invoices: Mushak invoices with "line_items" and "vat". month: "YYYY-MM" or None for all.
    Undated invoices are always included, so that none goes missing."""
    if month:
        invoices = [i for i in invoices if i.get("invoice_date") is None or f"{i['invoice_date']:%Y-%m}" == month]
    invoices = sorted(invoices, key=lambda i: (i.get("invoice_date") or date.max, i.get("id") or 0))
    book = Workbook()
    book.active.title = "Safe to claim"
    _sheet(book.active, (), [_row(i) for i in invoices if i["vat"]["status"] == "safe"])
    _sheet(book.create_sheet("Needs attention"), (("Result", 16), ("Reasons", 80)),
           [_row(i) + [STATUS_WORDS[i["vat"]["status"]], " ".join(r["message"] for r in i["vat"]["reasons"])]
            for i in invoices if i["vat"]["status"] != "safe"])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
