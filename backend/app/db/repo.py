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
            "subtotal", "tax", "total", "currency",
            "supplier_bin", "supplier_address", "customer_bin", "customer_address", "sd_amount", "vat_rate")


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


# ---------- app secret ----------
def get_or_create_secret(name="token_secret"):
    """A random secret created on first use and then kept in the database. Concurrent starts all end up with one value."""
    import secrets
    with conn() as c:
        c.execute("INSERT INTO app_secrets (name, value) VALUES (%s,%s) ON CONFLICT (name) DO NOTHING", (name, secrets.token_hex(32)))
        return c.execute("SELECT value FROM app_secrets WHERE name=%s", (name,)).fetchone()["value"]


# ---------- users ----------
def create_user(email, password_hash):
    """Returns the new user row, or None when the email is already registered."""
    with conn() as c:
        return c.execute(
            """INSERT INTO users (email, password_hash) VALUES (%s,%s)
               ON CONFLICT (lower(email)) DO NOTHING RETURNING id, email, created_at""", (email, password_hash)).fetchone()


def get_user_by_email(email):
    with conn() as c:
        return c.execute("SELECT * FROM users WHERE lower(email)=lower(%s)", (email,)).fetchone()


def get_user(user_id):
    with conn() as c:
        return c.execute("SELECT id, email, created_at FROM users WHERE id=%s", (user_id,)).fetchone()


# ---------- business profile ----------
def get_profile(owner_id):
    with conn() as c:
        return c.execute("SELECT company_name, bin FROM business_profiles WHERE owner_id=%s", (owner_id,)).fetchone()


def save_profile(owner_id, company_name, business_bin):
    with conn() as c:
        c.execute("""INSERT INTO business_profiles (owner_id, company_name, bin) VALUES (%s,%s,%s)
                     ON CONFLICT (owner_id) DO UPDATE SET company_name=EXCLUDED.company_name, bin=EXCLUDED.bin""",
                  (owner_id, company_name, business_bin))


# ---------- documents ----------
# Functions used by the API take an owner id and only ever see that person's data. The two getters without an owner
# (get_document, existing_for_duplicates' own lookup) are for the background job, which already has a document id.
def create_document(owner_id, name, path, file_type, mime, size, sha):
    with conn() as c:
        return c.execute(
            """INSERT INTO documents (owner_id, original_name, stored_path, file_type, mime_type, size_bytes, sha256)
               VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *""", (owner_id, name, path, file_type, mime, size, sha)).fetchone()


def get_document(doc_id):
    """Internal (background job). The API uses get_document_for."""
    with conn() as c:
        return c.execute("SELECT * FROM documents WHERE id=%s", (doc_id,)).fetchone()


def get_document_for(owner_id, doc_id):
    with conn() as c:
        return c.execute("SELECT * FROM documents WHERE id=%s AND owner_id=%s", (doc_id, owner_id)).fetchone()


def find_by_hash(owner_id, sha):
    with conn() as c:
        return c.execute("SELECT id FROM documents WHERE sha256=%s AND owner_id=%s ORDER BY id LIMIT 1", (sha, owner_id)).fetchone()


def list_documents(owner_id, status=None, limit=50, offset=0):
    q, args = "SELECT * FROM documents WHERE owner_id=%s", [owner_id]
    if status:
        q += " AND status=%s"
        args.append(status)
    q += " ORDER BY id DESC LIMIT %s OFFSET %s"
    with conn() as c:
        return c.execute(q, args + [limit, offset]).fetchall()


def list_by_status(status, limit=1000):
    """Internal (startup recovery): documents in a given status across all owners, oldest first."""
    with conn() as c:
        return c.execute("SELECT * FROM documents WHERE status=%s ORDER BY id LIMIT %s", (status, limit)).fetchall()


def stored_paths(owner_id):
    """Where each of this person's files is kept."""
    with conn() as c:
        return [r["stored_path"] for r in c.execute("SELECT stored_path FROM documents WHERE owner_id=%s", (owner_id,))]


def delete_document(owner_id, doc_id):
    """Everything read from the document goes with it (ON DELETE CASCADE)."""
    with conn() as c:
        c.execute("DELETE FROM documents WHERE id=%s AND owner_id=%s", (doc_id, owner_id))


def delete_user(user_id):
    """The account and, by ON DELETE CASCADE, everything that belongs to it."""
    with conn() as c:
        c.execute("DELETE FROM users WHERE id=%s", (user_id,))


def count_documents(owner_id):
    with conn() as c:
        return c.execute("SELECT count(*) AS n FROM documents WHERE owner_id=%s", (owner_id,)).fetchone()["n"]


def count_uploads_since_hours(hours):
    with conn() as c:
        return c.execute("SELECT count(*) AS n FROM documents WHERE created_at > now() - make_interval(hours => %s)",
                         (hours,)).fetchone()["n"]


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
def existing_for_duplicates(exclude_document_id):
    """Invoices of the same owner in other documents (a duplicate is only a duplicate within one person's data)."""
    with conn() as c:
        return c.execute(
            """SELECT i.id, i.invoice_number, i.supplier_name, i.total, i.invoice_date
               FROM invoices i JOIN documents d ON d.id = i.document_id
               WHERE i.document_id <> %s
                 AND d.owner_id = (SELECT owner_id FROM documents WHERE id = %s)""",
            (exclude_document_id, exclude_document_id)).fetchall()


def save_invoice(doc_id, r, issues, review_status):
    with conn() as c:
        row = c.execute(
            """INSERT INTO invoices (document_id, start_page, end_page, invoice_number, invoice_date, supplier_name,
                   customer_name, subtotal, tax, total, currency, confidence, source_snippets, review_status,
                   supplier_bin, supplier_address, customer_bin, customer_address, sd_amount, vat_rate, is_mushak63)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
            (doc_id, r.start_page, r.end_page, r.invoice_number, r.invoice_date, r.supplier_name, r.customer_name,
             r.subtotal, r.tax, r.total, r.currency, json.dumps(r.confidence), json.dumps(r.evidence), review_status,
             r.supplier_bin, r.supplier_address, r.customer_bin, r.customer_address, r.sd_amount, r.vat_rate,
             r.is_mushak63)).fetchone()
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


def get_invoice(inv_id, owner_id):
    with conn() as c:
        inv = c.execute("""SELECT i.* FROM invoices i JOIN documents d ON d.id = i.document_id
                           WHERE i.id=%s AND d.owner_id=%s""", (inv_id, owner_id)).fetchone()
        if not inv:
            return None
        inv["line_items"] = c.execute("SELECT position, description, quantity, unit_price, amount FROM line_items WHERE invoice_id=%s ORDER BY position", (inv_id,)).fetchall()
        inv["validation_errors"] = c.execute("SELECT rule, severity, field, message FROM validation_errors WHERE invoice_id=%s ORDER BY id", (inv_id,)).fetchall()
        inv["corrections"] = c.execute("SELECT field, old_value, new_value, created_at FROM corrections WHERE invoice_id=%s ORDER BY id", (inv_id,)).fetchall()
        return inv


def invoices_for_document(owner_id, doc_id):
    with conn() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM invoices WHERE document_id=%s ORDER BY start_page, id", (doc_id,)).fetchall()]
    return [x for x in (get_invoice(i, owner_id) for i in ids) if x]


def mushak_invoices(owner_id):
    """Every Mushak 6.3 invoice of one person, with items and issues, for the VAT export."""
    with conn() as c:
        rows = c.execute("""SELECT i.* FROM invoices i JOIN documents d ON d.id = i.document_id
                            WHERE d.owner_id=%s AND i.is_mushak63 ORDER BY i.invoice_date, i.id""", (owner_id,)).fetchall()
        _add_issues(c, rows)
        items = {r["id"]: r.setdefault("line_items", []) for r in rows}
        for li in c.execute("""SELECT invoice_id, position, description, quantity, unit_price, amount FROM line_items
                               WHERE invoice_id = ANY(%s) ORDER BY invoice_id, position""", (list(items),)).fetchall():
            items[li.pop("invoice_id")].append(li)
        return rows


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


def set_paid_by_bank(inv_id, answer):
    """The person's answer (True, False or None). Logged like a correction; the review status is not touched."""
    words = {True: "yes", False: "no", None: None}
    with conn() as c:
        old = c.execute("SELECT paid_by_bank FROM invoices WHERE id=%s FOR UPDATE", (inv_id,)).fetchone()
        if not old or old["paid_by_bank"] is answer:
            return
        c.execute("INSERT INTO corrections (invoice_id, field, old_value, new_value) VALUES (%s,'paid_by_bank',%s,%s)",
                  (inv_id, words[old["paid_by_bank"]], words[answer]))
        c.execute("UPDATE invoices SET paid_by_bank=%s, updated_at=now() WHERE id=%s", (answer, inv_id))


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
def search_invoices(owner_id, q=None, supplier=None, status=None, date_from=None, date_to=None,
                    min_total=None, max_total=None, has_errors=None, limit=50, offset=0):
    where, args = ["d.owner_id=%s"], [owner_id]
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
                     i.total, i.currency, i.review_status, i.is_mushak63, i.subtotal, i.tax, i.sd_amount, i.vat_rate,
                     i.supplier_bin, i.supplier_address, i.customer_bin, i.customer_address, i.paid_by_bank
              FROM invoices i
              JOIN documents d ON d.id = i.document_id
              LEFT JOIN pages p ON p.document_id=i.document_id AND p.page_number BETWEEN COALESCE(i.start_page,1) AND COALESCE(i.end_page,999999)
              WHERE {' AND '.join(where)} ORDER BY i.id DESC LIMIT %s OFFSET %s"""
    with conn() as c:
        rows = c.execute(sql, args + [limit, offset]).fetchall()
        _add_issues(c, rows)
        return rows


def _add_issues(c, rows):
    """Give each listed invoice its validation issues, in one query."""
    found = {r["id"]: r.setdefault("validation_errors", []) for r in rows}
    for e in c.execute("""SELECT invoice_id, rule, severity, field, message FROM validation_errors
                          WHERE invoice_id = ANY(%s) ORDER BY id""", (list(found),)).fetchall():
        found[e.pop("invoice_id")].append(e)


def semantic_search(owner_id, embedding, limit=10):
    with conn(vector=True) as c:
        # The HNSW index returns its nearest candidates first and the owner filter is applied afterwards, so with many
        # users a person could get too few results. Iterative scan (pgvector 0.8+) keeps scanning until enough rows
        # pass the filter. On older versions the setting does not exist, so this is tried inside a savepoint.
        try:
            with c.transaction():
                c.execute("SET LOCAL hnsw.iterative_scan = relaxed_order")
        except Exception:
            pass
        return c.execute(
            """WITH r AS MATERIALIZED (
                   SELECT ch.document_id, ch.page_number, ch.content, ch.embedding <=> %s::vector AS dist, d.original_name
                   FROM chunks ch JOIN documents d ON d.id = ch.document_id
                   WHERE d.owner_id = %s
                   ORDER BY ch.embedding <=> %s::vector LIMIT %s)
               SELECT document_id, page_number, content, 1 - dist AS score, original_name FROM r ORDER BY dist""",
            (embedding, owner_id, embedding, limit)).fetchall()


def stats(owner_id):
    with conn() as c:
        return {
            "documents_by_status": {r["status"]: r["n"] for r in c.execute(
                "SELECT status, count(*) n FROM documents WHERE owner_id=%s GROUP BY status", (owner_id,)).fetchall()},
            "invoices_needing_review": c.execute(
                """SELECT count(*) n FROM invoices i JOIN documents d ON d.id=i.document_id
                   WHERE d.owner_id=%s AND i.review_status='needs_review'""", (owner_id,)).fetchone()["n"],
        }
