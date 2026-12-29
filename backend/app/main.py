"""REST API. Heavy work (OCR, LLM, embeddings) runs as a background job (app.jobs), never inside a request."""
import hashlib
import logging
import mimetypes
import os
import re
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import List, Literal, Optional
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, StrictBool

from app import auth, storage
from app.core.config import settings
from app.db import repo
from app.export import mushak61
from app.extraction.extractor import InvoiceResult, LineItem
from app.extraction.normalize import (normalize_bin, normalize_currency, parse_amount, parse_date, parse_quantity,
                                      parse_rate)
from app.processing.detect import detect_file_type
from app.processing.types import ProcessingError
from app.validation.rules import review_status, validate_invoice
from app.validation.summary import summarize
from app.validation.vat import assess

log = logging.getLogger("docint.api")


@asynccontextmanager
async def lifespan(_app):
    """On start: make sure the schema exists, then re-queue documents an earlier run left unfinished."""
    try:
        from app import jobs
        from app.db import init
        init.ensure_schema()
        auth.configure_secret(repo.get_or_create_secret())
        jobs.recover_pending()
    except Exception:
        log.exception("startup tasks failed (is the database reachable?)")
    yield


app = FastAPI(title="Document Intelligence API", version="1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:5173").split(","),
                   allow_methods=["*"], allow_headers=["*"])


def current_user(authorization: str = Header(default="")) -> int:
    """The signed-in user's id, from an `Authorization: Bearer <token>` header."""
    scheme, _, token = authorization.partition(" ")
    uid = auth.read_token(token.strip()) if scheme.lower() == "bearer" else None
    # A token outlives its account, so the account has to be looked up.
    if uid is None or not repo.get_user(uid):
        raise HTTPException(401, "Please sign in again.")
    return uid


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return (fwd.split(",")[0].strip() if fwd else "") or (request.client.host if request.client else "unknown")


def _too_many(msg="Too many attempts. Wait a few minutes and try again."):
    return HTTPException(429, msg)


def enqueue(doc_id: int):
    from app import jobs
    jobs.enqueue(doc_id)


@app.get("/health")
def health():
    return {"status": "ok"}


# ---------------------------------------------------------------- accounts
class Credentials(BaseModel):
    email: str
    password: str


def _session(user) -> dict:
    return {"token": auth.make_token(user["id"]), "user": {"id": user["id"], "email": user["email"]}}


@app.post("/auth/signup", status_code=201)
def signup(body: Credentials, request: Request):
    ip = _client_ip(request)
    if not (auth.limiter.allow(f"signup:{ip}", 5, 3600) and auth.limiter.allow("signup:all", 100, 3600)):
        raise _too_many("Too many new accounts right now. Try again later.")
    email = auth.normalize_email(body.email)
    problem = auth.check_credentials_shape(email, body.password)
    if problem:
        raise HTTPException(422, problem)
    user = repo.create_user(email, auth.hash_password(body.password))
    if user is None:
        raise HTTPException(409, "An account with this email already exists. Sign in instead.")
    return _session(user)


@app.post("/auth/login")
def login(body: Credentials, request: Request):
    email = auth.normalize_email(body.email)
    if not (auth.limiter.allow(f"login-ip:{_client_ip(request)}", 20, 900) and auth.limiter.allow(f"login:{email}", 8, 900)):
        raise _too_many()
    user = repo.get_user_by_email(email) if len(email) <= 254 and len(body.password) <= auth.MAX_PASSWORD else None
    ok = auth.verify_password(body.password, user["password_hash"] if user else auth.DUMMY_HASH)
    if not (user and ok):
        raise HTTPException(401, "Incorrect email or password.")
    return _session(user)


@app.get("/auth/me")
def me(uid: int = Depends(current_user)):
    user = repo.get_user(uid)
    return {"id": user["id"], "email": user["email"]}


class PasswordCheck(BaseModel):
    password: str


def _delete_files(paths: list):
    """Files go before their records: if one cannot be removed, the person can still see it and try again."""
    try:
        for path in paths:
            storage.delete(path)
    except Exception:
        log.exception("could not delete a stored file")
        raise HTTPException(502, "The file could not be deleted. Try again in a minute.")


@app.post("/auth/delete-account", status_code=204)
def delete_account(body: PasswordCheck, uid: int = Depends(current_user)):
    if not auth.limiter.allow(f"delete-account:{uid}", 5, 900):
        raise _too_many()
    user = repo.get_user_by_email(repo.get_user(uid)["email"])
    if len(body.password) > auth.MAX_PASSWORD or not auth.verify_password(body.password, user["password_hash"]):
        raise HTTPException(403, "That is not your password.")
    _delete_files(repo.stored_paths(uid))
    repo.delete_user(uid)


# ---------------------------------------------------------------- business details
class Profile(BaseModel):
    company_name: str
    bin: str


@app.get("/profile")
def get_profile(uid: int = Depends(current_user)):
    return repo.get_profile(uid) or {"company_name": None, "bin": None}


@app.put("/profile")
def save_profile(body: Profile, uid: int = Depends(current_user)):
    name = body.company_name.strip()
    number = normalize_bin(body.bin)
    if not name or len(name) > 200:
        raise HTTPException(422, "Type your business name (at most 200 characters).")
    if not number or not re.fullmatch(r"[0-9]{13}", number):
        raise HTTPException(422, "A BIN has 13 digits, written like 000000000-0000.")
    repo.save_profile(uid, name, number)
    return {"company_name": name, "bin": number}


# ---------------------------------------------------------------- uploads
@app.post("/documents", status_code=202)
async def upload_documents(files: List[UploadFile] = File(...), uid: int = Depends(current_user)):
    """Accept several files at once. Each one is checked, stored and queued independently."""
    if len(files) > settings.max_files_per_request:
        raise HTTPException(400, f"Upload at most {settings.max_files_per_request} files at a time.")
    os.makedirs(settings.storage_dir, exist_ok=True)
    limit = settings.max_upload_mb * 1024 * 1024
    accepted, rejected = [], []
    # Room left for this person, and in the demo as a whole today (each document costs Gemini calls).
    room = min(settings.max_docs_per_user - repo.count_documents(uid),
               settings.max_uploads_per_day - repo.count_uploads_since_hours(24))
    for f in files:
        name = os.path.basename(f.filename or "unnamed")
        if len(accepted) >= room:
            rejected.append({"filename": name, "error": (
                f"Limit reached: at most {settings.max_docs_per_user} documents per account, "
                f"and {settings.max_uploads_per_day} uploads a day across the demo.")})
            continue
        ext = os.path.splitext(name)[1].lower()
        stored = os.path.join(settings.storage_dir, f"{uuid.uuid4().hex}{ext}")   # never trust the client's name
        h, size = hashlib.sha256(), 0
        try:
            with open(stored, "wb") as out:
                while chunk := await f.read(1024 * 1024):
                    size += len(chunk)
                    if size > limit:
                        raise ValueError(f"File larger than {settings.max_upload_mb} MB")
                    h.update(chunk)
                    out.write(chunk)
            file_type = detect_file_type(stored)
        except (ValueError, ProcessingError) as e:
            if os.path.exists(stored):
                os.remove(stored)
            rejected.append({"filename": name, "error": str(e)})
            continue
        try:
            stored = storage.keep(stored)
        except Exception:
            log.exception("could not store an upload")
            if os.path.exists(stored):
                os.remove(stored)
            rejected.append({"filename": name, "error": "The file could not be stored. Try again in a minute."})
            continue
        dup = repo.find_by_hash(uid, h.hexdigest())
        doc = repo.create_document(uid, name, stored, file_type, mimetypes.guess_type(name)[0], size, h.hexdigest())
        repo.add_event(doc["id"], "upload", "ok", detail=f"{size} bytes")
        enqueue(doc["id"])
        accepted.append({"id": doc["id"], "filename": name, "file_type": file_type,
                         "duplicate_of_document": dup["id"] if dup else None})
    if not accepted and rejected:
        raise HTTPException(400, {"rejected": rejected})
    return {"accepted": accepted, "rejected": rejected}


# ---------------------------------------------------------------- documents
@app.get("/documents")
def list_documents(status: Optional[str] = None, limit: int = Query(50, le=200), offset: int = 0,
                   uid: int = Depends(current_user)):
    return [{k: v for k, v in d.items() if k not in ("stored_path", "owner_id")}
            for d in repo.list_documents(uid, status, limit, offset)]


@app.get("/documents/{doc_id}")
def document_status(doc_id: int, uid: int = Depends(current_user)):
    doc = repo.get_document_for(uid, doc_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    doc.pop("stored_path", None)
    doc.pop("owner_id", None)
    total = doc.get("page_count") or 0
    doc["progress"] = round(doc["pages_done"] / total, 3) if total else (1.0 if doc["status"] in ("done", "needs_review") else 0.0)
    doc["events"] = repo.get_events(doc_id)
    return doc


@app.delete("/documents/{doc_id}", status_code=204)
def delete_document(doc_id: int, uid: int = Depends(current_user)):
    doc = repo.get_document_for(uid, doc_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    if doc["status"] == "processing":
        raise HTTPException(409, "This document is being read. Delete it when that has finished.")
    _delete_files([doc["stored_path"]])
    repo.delete_document(uid, doc_id)


# What a kept file is served as. Taken from the type found in the file, never from the name the browser sent.
MEDIA_TYPES = {"pdf": "application/pdf", "csv": "text/csv", "xls": "application/vnd.ms-excel",
               "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
IMAGE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".tif": "image/tiff", ".tiff": "image/tiff"}


@app.get("/documents/{doc_id}/file")
def original_file(doc_id: int, uid: int = Depends(current_user)):
    doc = repo.get_document_for(uid, doc_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    try:
        with storage.local_copy(doc["stored_path"]) as path, open(path, "rb") as f:
            data = f.read()
    except storage.FileMissing as e:
        raise HTTPException(404, str(e))
    ext = os.path.splitext(doc["stored_path"])[1].lower()
    media = MEDIA_TYPES.get(doc["file_type"]) or IMAGE_TYPES.get(ext) or "application/octet-stream"
    return Response(data, media_type=media, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(doc['original_name'])}",
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


@app.get("/documents/{doc_id}/pages")
def document_pages(doc_id: int, uid: int = Depends(current_user)):
    if not repo.get_document_for(uid, doc_id):
        raise HTTPException(404, "Document not found")
    return repo.get_pages(doc_id)


@app.get("/documents/{doc_id}/invoices")
def document_invoices(doc_id: int, uid: int = Depends(current_user)):
    if not repo.get_document_for(uid, doc_id):
        raise HTTPException(404, "Document not found")
    return _with_vat(uid, repo.invoices_for_document(uid, doc_id))


@app.post("/documents/{doc_id}/reprocess", status_code=202)
def reprocess(doc_id: int, uid: int = Depends(current_user)):
    doc = repo.get_document_for(uid, doc_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    if doc["status"] in ("queued", "processing"):
        raise HTTPException(409, "Document is already being processed")
    repo.set_status(doc_id, "queued", pages_done=0)
    repo.add_event(doc_id, "reprocess", "ok", detail=f"previous status: {doc['status']}")
    enqueue(doc_id)
    return {"id": doc_id, "status": "queued"}


@app.post("/documents/reprocess-failed", status_code=202)
def reprocess_all_failed(uid: int = Depends(current_user)):
    ids = []
    for doc in repo.list_documents(uid, "failed", limit=200):
        repo.set_status(doc["id"], "queued", pages_done=0)
        enqueue(doc["id"])
        ids.append(doc["id"])
    return {"queued": ids}


# ---------------------------------------------------------------- invoices
BANGLADESH = timezone(timedelta(hours=6))       # VAT deadlines are counted in local dates, not the server's


def _with_vat(uid: int, invoices: list) -> list:
    """Add the VAT credit result to each invoice. Worked out now, never stored."""
    profile = repo.get_profile(uid)
    today = datetime.now(BANGLADESH).date()
    for inv in invoices:
        inv["vat"] = assess(inv, profile, today)
    return invoices


ALL_INVOICES = 100_000
LIST_FIELDS = ("id", "document_id", "invoice_number", "invoice_date", "supplier_name", "customer_name", "total",
               "currency", "review_status")


def _listed(uid: int, rows: list) -> list:
    """Rows for a list: the short fields, and the VAT result for Mushak invoices."""
    return [{**{k: inv.get(k) for k in LIST_FIELDS}, "vat": inv["vat"] if inv.get("is_mushak63") else None}
            for inv in _with_vat(uid, rows)]


@app.get("/invoices")
def search_invoices(q: Optional[str] = None, supplier: Optional[str] = None, status: Optional[str] = None,
                    date_from: Optional[date] = None, date_to: Optional[date] = None,
                    min_total: Optional[Decimal] = None, max_total: Optional[Decimal] = None,
                    has_errors: Optional[bool] = None, vat: Optional[Literal["safe", "check", "at_risk"]] = None,
                    limit: int = Query(50, le=200), offset: int = 0, uid: int = Depends(current_user)):
    filters = (uid, q, supplier, status, date_from, date_to, min_total, max_total, has_errors)
    if vat is None:
        return _listed(uid, repo.search_invoices(*filters, limit, offset))
    # The result is worked out on reading, not stored, so it is filtered here and paged afterwards.
    rows = _listed(uid, repo.search_invoices(*filters, ALL_INVOICES, 0))
    return [r for r in rows if r["vat"] and r["vat"]["status"] == vat][offset:offset + limit]


@app.get("/invoices/{inv_id}")
def get_invoice(inv_id: int, uid: int = Depends(current_user)):
    inv = repo.get_invoice(inv_id, uid)
    if not inv:
        raise HTTPException(404, "Invoice not found")
    return _with_vat(uid, [inv])[0]


class LineItemIn(BaseModel):
    description: Optional[str] = None
    quantity: Optional[str] = None
    unit_price: Optional[str] = None
    amount: Optional[str] = None


class InvoicePatch(BaseModel):
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    subtotal: Optional[str] = None
    tax: Optional[str] = None
    total: Optional[str] = None
    currency: Optional[str] = None
    supplier_bin: Optional[str] = None
    supplier_address: Optional[str] = None
    customer_bin: Optional[str] = None
    customer_address: Optional[str] = None
    sd_amount: Optional[str] = None
    vat_rate: Optional[str] = None
    line_items: Optional[List[LineItemIn]] = None


def _parse_field(name: str, raw):
    if raw is None or str(raw).strip() == "":
        return None
    if name in ("subtotal", "tax", "total", "sd_amount"):
        v = parse_amount(raw)
    elif name == "vat_rate":
        v = parse_rate(raw)
    elif name in ("supplier_bin", "customer_bin"):
        v = normalize_bin(raw)
    elif name == "invoice_date":
        v = parse_date(raw)[0]
    elif name == "currency":
        v = normalize_currency(raw)
    else:
        v = str(raw).strip()
    if v is None:
        raise HTTPException(422, f"Invalid value for {name}: {raw!r}")
    return v


@app.patch("/invoices/{inv_id}")
def correct_invoice(inv_id: int, patch: InvoicePatch, uid: int = Depends(current_user)):
    """Manual correction. Every change is logged, then validation runs again on the corrected data."""
    inv = repo.get_invoice(inv_id, uid)
    if not inv:
        raise HTTPException(404, "Invoice not found")
    changes = {f: _parse_field(f, getattr(patch, f)) for f in repo.EDITABLE if f in patch.model_fields_set}
    new_items = None
    if patch.line_items is not None:
        new_items = [LineItem(li.description, parse_quantity(li.quantity), parse_amount(li.unit_price), parse_amount(li.amount))
                     for li in patch.line_items]

    merged = InvoiceResult(inv["start_page"] or 1, inv["end_page"] or 1, is_mushak63=inv["is_mushak63"])
    for f in repo.EDITABLE:
        setattr(merged, f, changes[f] if f in changes else inv[f])
    merged.line_items = new_items if new_items is not None else [
        LineItem(li["description"], li["quantity"], li["unit_price"], li["amount"]) for li in inv["line_items"]]
    # A person has checked these values, so old model confidence/warnings no longer apply.
    existing = [e for e in repo.existing_for_duplicates(inv["document_id"]) if e["id"] != inv_id]
    issues = validate_invoice(merged, existing)
    status = "corrected" if not issues else "needs_review"
    repo.apply_correction(inv_id, changes, new_items, issues, status)
    return _with_vat(uid, [repo.get_invoice(inv_id, uid)])[0]


class PaymentAnswer(BaseModel):
    paid_by_bank: Optional[StrictBool]          # true, false, or null for "not answered"


@app.put("/invoices/{inv_id}/payment")
def answer_payment(inv_id: int, body: PaymentAnswer, uid: int = Depends(current_user)):
    if not repo.get_invoice(inv_id, uid):
        raise HTTPException(404, "Invoice not found")
    repo.set_paid_by_bank(inv_id, body.paid_by_bank)
    return _with_vat(uid, [repo.get_invoice(inv_id, uid)])[0]


@app.post("/invoices/{inv_id}/approve")
def approve_invoice(inv_id: int, uid: int = Depends(current_user)):
    if not repo.get_invoice(inv_id, uid):
        raise HTTPException(404, "Invoice not found")
    repo.set_review_status(inv_id, "ok")
    return _with_vat(uid, [repo.get_invoice(inv_id, uid)])[0]


@app.get("/vat/summary")
def vat_summary(month: Optional[str] = Query(None, pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$"), uid: int = Depends(current_user)):
    return summarize(_with_vat(uid, repo.mushak_invoices(uid)), datetime.now(BANGLADESH).date(), month)


# ---------------------------------------------------------------- export
@app.get("/export/mushak61")
def export_mushak61(month: Optional[str] = Query(None, pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$"), uid: int = Depends(current_user)):
    data = mushak61.build(_with_vat(uid, repo.mushak_invoices(uid)), month)
    name = f"mushak-6.1-purchase-rows-{month or 'all'}.xlsx"
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ---------------------------------------------------------------- search & stats
@app.get("/search/semantic")
def semantic_search(q: str = Query(..., min_length=2, max_length=500), limit: int = Query(10, le=50),
                    uid: int = Depends(current_user)):
    if not auth.limiter.allow(f"semantic:{uid}", 30, 60):          # each search is one Gemini embedding call
        raise _too_many("Searching too fast. Wait a moment.")
    from app.extraction.embeddings import embed_query
    return repo.semantic_search(uid, embed_query(q), limit)


@app.get("/stats")
def stats(uid: int = Depends(current_user)):
    return repo.stats(uid)
