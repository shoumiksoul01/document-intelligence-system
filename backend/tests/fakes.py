"""In-memory stand-ins for the repository, shared by the API tests (no Postgres needed)."""
import copy
from datetime import date, datetime
from decimal import Decimal as D


class FakeRepo:
    EDITABLE = ("invoice_number", "invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency",
                "supplier_bin", "supplier_address", "customer_bin", "customer_address", "sd_amount", "vat_rate")

    def __init__(self):
        self.users, self.docs, self.invoices, self.events, self.corrections = {}, {}, {}, [], []
        self.statuses = []
        self.profiles = {}
        self.chunks = []          # (owner_id, document_id, text)

    # users
    def create_user(self, email, password_hash):
        if any(u["email"].lower() == email.lower() for u in self.users.values()):
            return None
        u = {"id": len(self.users) + 1, "email": email, "password_hash": password_hash, "created_at": datetime(2026, 12, 2)}
        self.users[u["id"]] = u
        return {"id": u["id"], "email": email, "created_at": u["created_at"]}

    def get_user_by_email(self, email): return next((dict(u) for u in self.users.values() if u["email"].lower() == email.lower()), None)
    def get_user(self, i): return {k: v for k, v in self.users[i].items() if k != "password_hash"} if i in self.users else None

    # business profile
    def get_profile(self, owner_id): return dict(self.profiles[owner_id]) if owner_id in self.profiles else None
    def save_profile(self, owner_id, company_name, business_bin):
        self.profiles[owner_id] = {"company_name": company_name, "bin": business_bin}

    # documents
    def create_document(self, owner_id, name, path, file_type, mime, size, sha):
        doc = {"id": len(self.docs) + 1, "owner_id": owner_id, "original_name": name, "stored_path": path, "file_type": file_type,
               "status": "queued", "page_count": None, "pages_done": 0, "error_message": None,
               "created_at": datetime(2026, 12, 2), "sha256": sha}
        self.docs[doc["id"]] = doc
        return dict(doc)

    def find_by_hash(self, owner_id, sha):
        return next(({"id": d["id"]} for d in self.docs.values() if d["sha256"] == sha and d["owner_id"] == owner_id), None)

    def get_document(self, i): return copy.deepcopy(self.docs.get(i))

    def get_document_for(self, owner_id, i):
        d = self.docs.get(i)
        return copy.deepcopy(d) if d and d["owner_id"] == owner_id else None

    def list_documents(self, owner_id, status=None, limit=50, offset=0):
        return [dict(d) for d in self.docs.values() if d["owner_id"] == owner_id and (not status or d["status"] == status)]

    def stored_paths(self, owner_id):
        return [d["stored_path"] for d in self.docs.values() if d["owner_id"] == owner_id]

    def delete_document(self, owner_id, i):
        if self.docs.get(i, {}).get("owner_id") == owner_id:
            del self.docs[i]
            self.invoices = {k: v for k, v in self.invoices.items() if v["document_id"] != i}

    def delete_user(self, i):
        for doc in [d["id"] for d in self.docs.values() if d["owner_id"] == i]:
            self.delete_document(i, doc)
        self.profiles.pop(i, None)
        self.users.pop(i, None)

    def count_documents(self, owner_id): return sum(1 for d in self.docs.values() if d["owner_id"] == owner_id)
    def count_uploads_since_hours(self, hours): return len(self.docs)

    def set_status(self, i, s, error=None, page_count=None, pages_done=None):
        self.docs[i]["status"] = s
        self.statuses.append((i, s))

    def add_event(self, i, stage, status, duration_ms=None, detail=None): self.events.append((i, stage, status))
    def get_events(self, i): return []
    def get_pages(self, i): return []

    # invoices (an invoice belongs to whoever owns its document)
    def _owns(self, owner_id, inv): return self.docs.get(inv["document_id"], {}).get("owner_id") == owner_id

    def invoices_for_document(self, owner_id, i):
        return [copy.deepcopy(v) for v in self.invoices.values() if v["document_id"] == i and self._owns(owner_id, v)]

    def get_invoice(self, i, owner_id):
        inv = self.invoices.get(i)
        return copy.deepcopy(inv) if inv and self._owns(owner_id, inv) else None

    def existing_for_duplicates(self, doc_id): return []

    def apply_correction(self, i, changes, line_items, issues, status):
        self.corrections.append((i, changes, line_items, [x.rule for x in issues], status))
        self.invoices[i].update(changes)
        self.invoices[i]["review_status"] = status
        self.invoices[i]["validation_errors"] = [{"rule": x.rule, "severity": x.severity, "field": x.field, "message": x.message}
                                                 for x in issues]

    def mushak_invoices(self, owner_id):
        return [copy.deepcopy(v) for v in self.invoices.values() if v["is_mushak63"] and self._owns(owner_id, v)]

    def set_paid_by_bank(self, i, answer): self.invoices[i]["paid_by_bank"] = answer

    def set_review_status(self, i, s): self.invoices[i]["review_status"] = s
    def search_invoices(self, owner_id, *a, **k): return [v for v in self.invoices.values() if self._owns(owner_id, v)]

    def semantic_search(self, owner_id, embedding, limit=10):
        return [{"document_id": d, "page_number": 1, "content": t, "score": 0.5, "original_name": "x.pdf"}
                for o, d, t in self.chunks if o == owner_id][:limit]

    def stats(self, owner_id):
        return {"documents_by_status": {}, "invoices_needing_review": sum(
            1 for v in self.invoices.values() if self._owns(owner_id, v) and v["review_status"] == "needs_review")}


def sample_invoice(**kw):
    inv = {"id": 1, "document_id": 1, "start_page": 1, "end_page": 1, "invoice_number": "INV-1", "invoice_date": date(2026, 11, 15),
           "supplier_name": "Acme", "customer_name": "Care Guide", "subtotal": D("100.00"), "tax": D("10.00"), "total": D("110.00"),
           "currency": "USD", "review_status": "ok", "confidence": {}, "source_snippets": {},
           "line_items": [{"position": 1, "description": "A", "quantity": D("1"), "unit_price": D("100.00"), "amount": D("100.00")}],
           "validation_errors": [], "corrections": [], "supplier_bin": None, "supplier_address": None,
           "customer_bin": None, "customer_address": None, "sd_amount": None, "vat_rate": None, "is_mushak63": False, "paid_by_bank": None}
    inv.update(kw)
    return inv
