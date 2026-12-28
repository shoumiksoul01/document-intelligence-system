"""Purchase rows for Mushak 6.1: what goes in the spreadsheet, and that nobody else's invoices can."""
import io
from datetime import date
from decimal import Decimal as D

import pytest

openpyxl = pytest.importorskip("openpyxl")

from app.export.mushak61 import build  # noqa: E402
from fakes import sample_invoice  # noqa: E402


def row(status="safe", reasons=(), **kw):
    base = dict(is_mushak63=True, invoice_number="000123", invoice_date=date(2026, 11, 5), supplier_name="Demo Supplier",
                supplier_address="Motijheel", supplier_bin="0995550000202", subtotal=D("1000.00"), sd_amount=D("100.00"),
                tax=D("165.00"), total=D("1265.00"),
                line_items=[{"position": 1, "description": "Paper", "quantity": D("4.0000"), "unit_price": D("250"), "amount": D("1000")}])
    base.update(kw)
    inv = sample_invoice(**base)
    inv["vat"] = {"status": status, "reasons": [{"message": m} for m in reasons]}
    return inv


def sheets(invoices, month=None):
    book = openpyxl.load_workbook(io.BytesIO(build(invoices, month)))
    return {ws.title: [list(r) for r in ws.iter_rows(values_only=True)] for ws in book}, book


def test_safe_rows_and_rows_needing_attention_go_to_separate_sheets():
    out, _ = sheets([row(), row("at_risk", ["Wrong BIN.", "Paid in cash."]), row("check", ["Check the rate."])])
    assert list(out) == ["Safe to claim", "Needs attention"]
    assert len(out["Safe to claim"]) == 2 and len(out["Needs attention"]) == 3
    assert out["Needs attention"][1][-2:] == ["At risk", "Wrong BIN. Paid in cash."]


def test_a_row_follows_the_purchase_columns_of_the_register():
    out, book = sheets([row()])
    head, first = out["Safe to claim"]
    assert head == ["Invoice no.", "Invoice date", "Supplier name", "Supplier address", "Supplier BIN", "Description",
                    "Quantity", "Value without tax", "Supplementary duty", "VAT", "Total"]
    assert first[:7] == ["000123", book.active["B2"].value, "Demo Supplier", "Motijheel", "0995550000202", "Paper", 4]
    assert book.active["B2"].value.date() == date(2026, 11, 5)
    assert first[7:] == [1000, 100, 165, 1265]


def test_several_items_are_named_together_without_a_made_up_quantity():
    items = [{"position": n, "description": d, "quantity": D("2"), "unit_price": D("1"), "amount": D("2")}
             for n, d in ((1, "Paper"), (2, "Toner"))]
    first = sheets([row(line_items=items)])[0]["Safe to claim"][1]
    assert first[5:7] == ["Paper; Toner", None]


def test_text_from_an_invoice_can_never_run_as_a_formula():
    nasty = "=HYPERLINK(\"http://example.com\")"
    out, book = sheets([row(supplier_name=nasty, supplier_address="+1", invoice_number="-5", supplier_bin="@x\x07")])
    ws = book["Safe to claim"]
    for cell in ("A2", "C2", "D2", "E2"):
        assert ws[cell].data_type == "s" and ws[cell].quotePrefix
    assert ws["C2"].value == nasty and ws["E2"].value == "@x"


def test_a_month_keeps_its_own_invoices_and_never_hides_undated_ones():
    invoices = [row(), row(invoice_date=date(2026, 10, 30)), row("check", invoice_date=None)]
    out, _ = sheets(invoices, "2026-11")
    assert len(out["Safe to claim"]) == 2 and len(out["Needs attention"]) == 2
    assert len(sheets(invoices)[0]["Safe to claim"]) == 3


def test_the_download_has_only_my_mushak_invoices(monkeypatch):
    for pkg in ("fastapi", "httpx", "multipart", "psycopg", "pgvector"):
        pytest.importorskip(pkg)
    from fastapi.testclient import TestClient

    import app.main as main
    from app import auth
    from fakes import FakeRepo
    repo = FakeRepo()
    for who in ("one", "two"):
        repo.create_user(f"{who}@example.com", "x")
    repo.create_document(1, "a.pdf", "p", "pdf", "application/pdf", 1, "h")
    repo.create_document(2, "b.pdf", "p", "pdf", "application/pdf", 1, "i")
    repo.invoices = {1: row(), 2: row(id=2, document_id=2, supplier_name="Theirs"), 3: sample_invoice(id=3)}
    monkeypatch.setattr(main, "repo", repo)
    client, me = TestClient(main.app), {"Authorization": "Bearer " + auth.make_token(1)}
    r = client.get("/export/mushak61?month=2026-11", headers=me)
    assert r.status_code == 200 and 'filename="mushak-6.1-purchase-rows-2026-11.xlsx"' in r.headers["content-disposition"]
    text = str([[c.value for c in line] for ws in openpyxl.load_workbook(io.BytesIO(r.content)) for line in ws.iter_rows()])
    assert "Demo Supplier" in text and "Theirs" not in text and "Acme" not in text
    assert client.get("/export/mushak61").status_code == 401
    for bad in ("2026-13", "november", '2026-11"'):
        assert client.get("/export/mushak61", params={"month": bad}, headers=me).status_code == 422
