"""Runs against a real Postgres with pgvector when TEST_DATABASE_URL points at an empty or old-style database."""
import os
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")


@pytest.fixture
def repo(monkeypatch):
    from app.db import init, repo
    monkeypatch.setattr(repo, "settings", replace(repo.settings, database_url=URL))
    init.ensure_schema()
    init.ensure_schema()          # it runs on every start, so it must be safe to repeat
    return repo


def test_vat_details_are_saved_read_and_corrected(repo):
    from app.extraction.extractor import InvoiceResult
    user = repo.create_user(f"db-{os.urandom(6).hex()}@example.com", "x")
    doc = repo.create_document(user["id"], "m.pdf", "/tmp/m", "pdf", None, 1, "h" * 64)
    result = InvoiceResult(1, 1, supplier_bin="9992223330202", supplier_address="45 Test Avenue",
                           customer_bin="9990001110101", customer_address="12 Sample Road",
                           sd_amount=Decimal("10.00"), vat_rate=Decimal("15"), is_mushak63=True)
    inv_id = repo.save_invoice(doc["id"], result, [], "ok")
    saved = repo.get_invoice(inv_id, user["id"])
    assert (saved["supplier_bin"], saved["customer_bin"]) == ("9992223330202", "9990001110101")
    assert saved["supplier_address"] == "45 Test Avenue" and saved["customer_address"] == "12 Sample Road"
    assert saved["sd_amount"] == Decimal("10.00") and saved["vat_rate"] == Decimal("15.00") and saved["is_mushak63"] is True

    repo.apply_correction(inv_id, {"customer_bin": "9990001110909", "invoice_date": date(2026, 11, 1)}, None, [], "corrected")
    saved = repo.get_invoice(inv_id, user["id"])
    assert saved["customer_bin"] == "9990001110909"
    assert [c["field"] for c in saved["corrections"]] == ["customer_bin", "invoice_date"]


def test_an_ordinary_invoice_has_blank_vat_details(repo):
    from app.extraction.extractor import InvoiceResult
    user = repo.create_user(f"db-{os.urandom(6).hex()}@example.com", "x")
    doc = repo.create_document(user["id"], "g.pdf", "/tmp/g", "pdf", None, 1, "g" * 64)
    saved = repo.get_invoice(repo.save_invoice(doc["id"], InvoiceResult(1, 1), [], "ok"), user["id"])
    assert saved["is_mushak63"] is False and saved["supplier_bin"] is None and saved["sd_amount"] is None


def test_business_details_are_saved_once_per_account(repo):
    one, two = (repo.create_user(f"db-{os.urandom(6).hex()}@example.com", "x") for _ in range(2))
    assert repo.get_profile(one["id"]) is None
    repo.save_profile(one["id"], "First", "9990001110101")
    repo.save_profile(one["id"], "Renamed", "9990001110202")
    assert repo.get_profile(one["id"]) == {"company_name": "Renamed", "bin": "9990001110202"}
    assert repo.get_profile(two["id"]) is None


def test_the_payment_answer_is_stored_and_every_change_logged(repo):
    from app.extraction.extractor import InvoiceResult
    user = repo.create_user(f"db-{os.urandom(6).hex()}@example.com", "x")
    doc = repo.create_document(user["id"], "a.pdf", "p", "pdf", "application/pdf", 1, os.urandom(8).hex())
    inv_id = repo.save_invoice(doc["id"], InvoiceResult(1, 1, is_mushak63=True), [], "ok")
    assert repo.get_invoice(inv_id, user["id"])["paid_by_bank"] is None
    for answer in (True, True, False):
        repo.set_paid_by_bank(inv_id, answer)
    saved = repo.get_invoice(inv_id, user["id"])
    assert saved["paid_by_bank"] is False and saved["review_status"] == "ok"
    assert [(c["field"], c["old_value"], c["new_value"]) for c in saved["corrections"]] == [
        ("paid_by_bank", None, "yes"), ("paid_by_bank", "yes", "no")]


def test_listed_invoices_carry_what_the_vat_check_reads(repo):
    from app.extraction.extractor import InvoiceResult
    from app.validation.rules import Issue
    user = repo.create_user(f"db-{os.urandom(6).hex()}@example.com", "x")
    doc = repo.create_document(user["id"], "a.pdf", "p", "pdf", "application/pdf", 1, os.urandom(8).hex())
    result = InvoiceResult(1, 1, supplier_bin="9992223330202", vat_rate=Decimal("15"), is_mushak63=True)
    repo.save_invoice(doc["id"], result, [Issue("duplicate_invoice", "error", "invoice_number", "x")], "needs_review")
    (row,) = repo.search_invoices(user["id"])
    assert row["supplier_bin"] == "9992223330202" and row["is_mushak63"] and row["paid_by_bank"] is None
    assert [(e["rule"], e["severity"]) for e in row["validation_errors"]] == [("duplicate_invoice", "error")]


def test_the_export_reads_only_the_owners_mushak_invoices_with_their_items(repo):
    from app.extraction.extractor import InvoiceResult, LineItem
    one, two = (repo.create_user(f"db-{os.urandom(6).hex()}@example.com", "x") for _ in range(2))
    for user in (one, two):
        doc = repo.create_document(user["id"], "a.pdf", "p", "pdf", "application/pdf", 1, os.urandom(8).hex())
        repo.save_invoice(doc["id"], InvoiceResult(1, 1, is_mushak63=True, supplier_name=user["email"],
                                                   line_items=[LineItem("Paper", Decimal("1"), Decimal("2"), Decimal("2"))]), [], "ok")
        repo.save_invoice(doc["id"], InvoiceResult(1, 1), [], "ok")
    (only,) = repo.mushak_invoices(one["id"])
    assert only["supplier_name"] == one["email"] and only["line_items"][0]["description"] == "Paper"
    assert only["validation_errors"] == []


def test_deleting_an_account_leaves_nothing_of_it_behind(repo):
    from app.extraction.extractor import InvoiceResult, LineItem
    from app.validation.rules import Issue
    one, two = (repo.create_user(f"db-{os.urandom(6).hex()}@example.com", "x") for _ in range(2))
    ids = {}
    for user in (one, two):
        doc = repo.create_document(user["id"], "a.pdf", f"p{user['id']}", "pdf", None, 1, os.urandom(8).hex())
        repo.add_event(doc["id"], "upload", "ok")
        inv = repo.save_invoice(doc["id"], InvoiceResult(1, 1, line_items=[LineItem("A", Decimal(1), Decimal(2), Decimal(2))]),
                                [Issue("missing_field", "error", "total", "x")], "needs_review")
        repo.apply_correction(inv, {"supplier_name": "S"}, None, [], "corrected")
        repo.save_profile(user["id"], "Name", "9990001110101")
        ids[user["id"]] = (doc["id"], inv)

    def rows(user):
        doc, inv = ids[user["id"]]
        with repo.conn() as c:
            return sum(c.execute(f"SELECT count(*) AS n FROM {table} WHERE {column}=%s", (value,)).fetchone()["n"]
                       for table, column, value in (
                           ("users", "id", user["id"]), ("business_profiles", "owner_id", user["id"]),
                           ("documents", "id", doc), ("processing_events", "document_id", doc), ("invoices", "id", inv),
                           ("line_items", "invoice_id", inv), ("corrections", "invoice_id", inv),
                           ("validation_errors", "invoice_id", inv)))

    assert repo.stored_paths(one["id"]) == [f"p{one['id']}"]
    before = rows(two)
    repo.delete_document(two["id"], ids[one["id"]][0])          # not theirs: nothing happens
    assert rows(one) > 0
    repo.delete_user(one["id"])
    assert rows(one) == 0 and rows(two) == before
