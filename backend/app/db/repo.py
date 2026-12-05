"""Database access (psycopg 3, plain SQL that matches schema.sql)."""
import json
import os
from contextlib import contextmanager
from decimal import Decimal

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

from app.core.config import settings

EDITABLE = ("invoice_number", "invoice_date", "supplier_name", "customer_name",
            "subtotal", "tax", "total", "currency")


def _dsn() -> str:
    return settings.database_url.replace("postgresql+psycopg://", "postgresql://")


@contextmanager
def conn(vector: bool = False):
    c = psycopg.connect(_dsn(), row_factory=dict_row, autocommit=False)
    try:
        if vector:
            register_vector(c)
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


# ---------- documents ----------
def create_document(name, path, file_type, mime, size, sha):
    with conn() as c:
        return c.execute(
            """INSERT INTO documents (original_name, stored_path, file_type, mime_type, size_bytes, sha256)
               VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""", (name, path, file_type, mime, size, sha)).fetchone()


def get_document(doc_id):
    with conn() as c:
        return c.execute("SELECT * FROM documents WHERE id=%s", (doc_id,)).fetchone()


def find_by_hash(sha):
    with conn() as c:
        return c.execute("SELECT id FROM documents WHERE sha256=%s ORDER BY id LIMIT 1", (sha,)).fetchone()


def list_documents(status=None, limit=50, offset=0):
    q, args = "SELECT * FROM documents", []
    if status:
        q += " WHERE status=%s"
        args.append(status)
    q += " ORDER BY id DESC LIMIT %s OFFSET %s"
    with conn() as c:
        return c.execute(q, args + [limit, offset]).fetchall()


def set_status(doc_id, status, error=None, page_count=None, pages_done=None):
    with conn() as c:
        c.execute(
            """UPDATE documents SET status=%s, error_message=%s,
                 page_count=COALESCE(%s, page_count), pages_done=COALESCE(%s, pages_done), updated_at=now()
               WHERE id=%s""", (status, error, page_count, pages_done, doc_id))


def set_progress(doc_id, done, total):
    with conn() as c:
        c.execute("UPDATE documents SET pages_done=%s, page_count=%s, updated_at=now() WHERE id=%s", (done, total, doc_id))


def add_event(doc_id, stage, status, duration_ms=None, detail=None):
    with conn() as c:
        c.execute("INSERT INTO processing_events (document_id, stage, status, duration_ms, detail) VALUES (%s,%s,%s,%s,%s)",
                  (doc_id, stage, status, duration_ms, detail))


def get_events(doc_id):
    with conn() as c:
        return c.execute("SELECT * FROM processing_events WHERE document_id=%s ORDER BY id", (doc_id,)).fetchall()


def clear_results(doc_id):
    """Remove everything derived from a document so it can be reprocessed cleanly."""
    with conn() as c:
        for t in ("invoices", "pages", "chunks"):
            c.execute(f"DELETE FROM {t} WHERE document_id=%s", (doc_id,))


# ---------- pages & chunks ----------
def save_pages(doc_id, pages):
    with conn() as c:
        with c.cursor() as cur:
            cur.executemany(
                """INSERT INTO pages (document_id, page_number, label, text, method, ocr_confidence)
                   VALUES (%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (document_id, page_number) DO UPDATE SET text=EXCLUDED.text, method=EXCLUDED.method""",
                [(doc_id, p.page_number, p.label, p.text.replace("\x00", ""), p.method, p.ocr_confidence) for p in pages])


def save_chunks(doc_id, rows):
    """rows: list of (page_number, content, embedding list)."""
    with conn(vector=True) as c:
        with c.cursor() as cur:
            cur.executemany("INSERT INTO chunks (document_id, page_number, content, embedding) VALUES (%s,%s,%s,%s)",
                            [(doc_id, p, t, e) for p, t, e in rows])


def get_pages(doc_id):
    with conn() as c:
        return c.execute("SELECT page_number, label, text, method, ocr_confidence FROM pages WHERE document_id=%s ORDER BY page_number",
                         (doc_id,)).fetchall()


# ---------- invoices ----------
def existing_for_duplicates(exclude_document_id=None):
    with conn() as c:
        return c.execute(
            """SELECT id, invoice_number, supplier_name, total, invoice_date FROM invoices
               WHERE document_id IS DISTINCT FROM %s""", (exclude_document_id,)).fetchall()


def save_invoice(doc_id, r, issues, review_status):
    with conn() as c:
        row = c.execute(
            """INSERT INTO invoices (document_id, start_page, end_page, invoice_number, invoice_date, supplier_name,
                   customer_name, subtotal, tax, total, currency, confidence, source_snippets, review_status)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
            (doc_id, r.start_page, r.end_page, r.invoice_number, r.invoice_date, r.supplier_name, r.customer_name,
             r.subtotal, r.tax, r.total, r.currency, json.dumps(r.confidence), json.dumps(r.evidence), review_status)).fetchone()
        inv_id = row["id"]
        for pos, li in enumerate(r.line_items, start=1):
            c.execute("INSERT INTO line_items (invoice_id, position, description, quantity, unit_price, amount) VALUES (%s,%s,%s,%s,%s,%s)",
                      (inv_id, pos, li.description, li.quantity, li.unit_price, li.amount))
        _write_issues(c, inv_id, issues)
        return inv_id


def _write_issues(c, inv_id, issues):
    c.execute("DELETE FROM validation_errors WHERE invoice_id=%s", (inv_id,))
    for i in issues:
        c.execute("INSERT INTO validation_errors (invoice_id, rule, severity, field, message) VALUES (%s,%s,%s,%s,%s)",
                  (inv_id, i.rule, i.severity, i.field, i.message))


def get_invoice(inv_id):
    with conn() as c:
        inv = c.execute("SELECT * FROM invoices WHERE id=%s", (inv_id,)).fetchone()
        if not inv:
            return None
        inv["line_items"] = c.execute("SELECT position, description, quantity, unit_price, amount FROM line_items WHERE invoice_id=%s ORDER BY position", (inv_id,)).fetchall()
        inv["validation_errors"] = c.execute("SELECT rule, severity, field, message FROM validation_errors WHERE invoice_id=%s ORDER BY id", (inv_id,)).fetchall()
        inv["corrections"] = c.execute("SELECT field, old_value, new_value, created_at FROM corrections WHERE invoice_id=%s ORDER BY id", (inv_id,)).fetchall()
        return inv


def invoices_for_document(doc_id):
    with conn() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM invoices WHERE document_id=%s ORDER BY start_page, id", (doc_id,)).fetchall()]
    return [get_invoice(i) for i in ids]


def apply_correction(inv_id, changes: dict, line_items, issues, review_status):
    """changes: {field: new_value}. Logs every changed field, replaces line items if given, rewrites issues."""
    with conn() as c:
        old = c.execute("SELECT * FROM invoices WHERE id=%s", (inv_id,)).fetchone()
        for f, v in changes.items():
            if f not in EDITABLE:
                continue
            if str(old[f]) != str(v):
                c.execute("INSERT INTO corrections (invoice_id, field, old_value, new_value) VALUES (%s,%s,%s,%s)",
                          (inv_id, f, None if old[f] is None else str(old[f]), None if v is None else str(v)))
            c.execute(f"UPDATE invoices SET {f}=%s WHERE id=%s", (v, inv_id))
        if line_items is not None:
            c.execute("INSERT INTO corrections (invoice_id, field, old_value, new_value) VALUES (%s,'line_items','(replaced)','(replaced)')", (inv_id,))
            c.execute("DELETE FROM line_items WHERE invoice_id=%s", (inv_id,))
            for pos, li in enumerate(line_items, start=1):
                c.execute("INSERT INTO line_items (invoice_id, position, description, quantity, unit_price, amount) VALUES (%s,%s,%s,%s,%s,%s)",
                          (inv_id, pos, li.description, li.quantity, li.unit_price, li.amount))
        _write_issues(c, inv_id, issues)
        c.execute("UPDATE invoices SET review_status=%s, updated_at=now() WHERE id=%s", (review_status, inv_id))
        _refresh_document_status(c, inv_id)


def set_review_status(inv_id, status):
    with conn() as c:
        c.execute("UPDATE invoices SET review_status=%s, updated_at=now() WHERE id=%s", (status, inv_id))
        _refresh_document_status(c, inv_id)


def _refresh_document_status(c, inv_id):
    """After a person reviews an invoice, its document is 'needs_review' only while some invoice in it still is."""
    # Lock the document first, so two reviews of the same document at once cannot both miss each other's change.
    doc = c.execute("""SELECT d.id FROM documents d JOIN invoices i ON i.document_id=d.id
                       WHERE i.id=%s FOR UPDATE OF d""", (inv_id,)).fetchone()
    if not doc:
        return
    c.execute(
        """UPDATE documents SET updated_at=now(), status=CASE WHEN EXISTS
               (SELECT 1 FROM invoices WHERE document_id=%s AND review_status='needs_review')
               THEN 'needs_review' ELSE 'done' END
           WHERE id=%s AND status IN ('done', 'needs_review')""", (doc["id"], doc["id"]))


# ---------- search ----------
def search_invoices(q=None, supplier=None, status=None, date_from=None, date_to=None,
                    min_total=None, max_total=None, has_errors=None, limit=50, offset=0):
    where, args = ["TRUE"], []
    if q:
        where.append("""(i.invoice_number ILIKE %s OR i.supplier_name ILIKE %s OR i.customer_name ILIKE %s
                         OR to_tsvector('simple', p.text) @@ plainto_tsquery('simple', %s))""")
        like = f"%{q}%"
        args += [like, like, like, q]
    if supplier:
        where.append("i.supplier_name ILIKE %s"); args.append(f"%{supplier}%")
    if status:
        where.append("i.review_status=%s"); args.append(status)
    if date_from:
        where.append("i.invoice_date >= %s"); args.append(date_from)
    if date_to:
        where.append("i.invoice_date <= %s"); args.append(date_to)
    if min_total is not None:
        where.append("i.total >= %s"); args.append(min_total)
    if max_total is not None:
        where.append("i.total <= %s"); args.append(max_total)
    if has_errors is True:
        where.append("EXISTS (SELECT 1 FROM validation_errors v WHERE v.invoice_id=i.id AND v.severity='error' AND NOT v.resolved)")
    sql = f"""SELECT DISTINCT i.id, i.document_id, i.invoice_number, i.invoice_date, i.supplier_name, i.customer_name,
                     i.total, i.currency, i.review_status
              FROM invoices i
              LEFT JOIN pages p ON p.document_id=i.document_id AND p.page_number BETWEEN COALESCE(i.start_page,1) AND COALESCE(i.end_page,999999)
              WHERE {' AND '.join(where)} ORDER BY i.id DESC LIMIT %s OFFSET %s"""
    with conn() as c:
        return c.execute(sql, args + [limit, offset]).fetchall()


def semantic_search(embedding, limit=10):
    with conn(vector=True) as c:
        return c.execute(
            """SELECT ch.document_id, ch.page_number, ch.content, 1 - (ch.embedding <=> %s::vector) AS score,
                      d.original_name
               FROM chunks ch JOIN documents d ON d.id = ch.document_id
               ORDER BY ch.embedding <=> %s::vector LIMIT %s""", (embedding, embedding, limit)).fetchall()


def stats():
    with conn() as c:
        return {
            "documents_by_status": {r["status"]: r["n"] for r in c.execute("SELECT status, count(*) n FROM documents GROUP BY status").fetchall()},
            "invoices_needing_review": c.execute("SELECT count(*) n FROM invoices WHERE review_status='needs_review'").fetchone()["n"],
        }
