"""Evaluation harness. Every number in the report comes from running this script.

    python -m eval.generate_dataset --n 60 --out ../data/generated
    python -m eval.run_eval ocr        --data ../data/generated        # no API key needed
    python -m eval.run_eval validation --data ../data/generated        # no API key needed
    python -m eval.run_eval full       --data ../data/generated        # needs GEMINI_API_KEY
    python -m eval.run_eval report                                     # writes ../docs/EVALUATION.md
    python -m eval.run_eval ocr --data ../data/mushak --name ocr_mushak   # Mushak samples (eval.generate_mushak)
    python -m eval.run_eval full --data ../data/mushak --name full_mushak # adds the Mushak fields and VAT results
    python -m eval.run_eval ceiling --data ../data/mushak --name vat_ceiling  # the same without a model or key
"""
import argparse
import copy
import json
import os
import random
import statistics
import time
import unicodedata
from collections import defaultdict
from datetime import date
from decimal import Decimal

from app.extraction.extractor import InvoiceResult, LineItem, extract_document
from app.extraction.normalize import normalize_bin, numbers_in_text
from app.processing.pipeline import process_file
from app.validation.rules import review_status, validate_invoice, unclear_values
from app.validation.vat import assess
from eval import generate_mushak

RESULTS_DIR = os.path.join(os.path.dirname(__file__), "results")
FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency"]
AMOUNTS = {"subtotal", "tax", "total"}
RECALL_TEXT = ("invoice_number", "supplier_name", "customer_name", "supplier_bin", "customer_bin",
               "supplier_address", "customer_address")
RECALL_AMOUNTS = ("subtotal", "total")
MUSHAK_AMOUNTS = ("tax", "sd_amount")
_ASCII_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def plain(text) -> str:
    """For scoring: letters, marks and digits of any script, Bangla digits written as 0-9.
    (The app's norm_text keeps only a-z and 0-9, which would score every Bangla value as found.)"""
    text = unicodedata.normalize("NFC", str(text)).translate(_ASCII_DIGITS).lower()
    return "".join(c for c in text if unicodedata.category(c)[0] in "LMN")


def recall_checks(truth: dict, text: str) -> dict:
    """Which of the labelled values can be found in the extracted text. Blank labels are not counted."""
    haystack, numbers = plain(text), numbers_in_text(text.translate(_ASCII_DIGITS))
    checks = {f: plain(truth[f]) in haystack for f in RECALL_TEXT if truth.get(f)}
    amounts = RECALL_AMOUNTS + (MUSHAK_AMOUNTS if truth.get("is_mushak63") else ())
    checks |= {f: Decimal(truth[f]) in numbers for f in amounts if Decimal(truth.get(f) or 0)}
    return checks


def variant(rel: str) -> str:
    return rel.split("/")[0]


def pct(x, n):
    return round(100 * x / n, 1) if n else 0.0


def timing(ms: list) -> dict:
    if not ms:
        return {}
    s = sorted(ms)
    return {"mean_s": round(statistics.mean(s) / 1000, 2), "p50_s": round(s[len(s) // 2] / 1000, 2),
            "p95_s": round(s[min(len(s) - 1, int(len(s) * 0.95))] / 1000, 2), "total_s": round(sum(s) / 1000, 1)}


def load(data):
    with open(os.path.join(data, "labels.json"), encoding="utf-8") as f:
        return json.load(f)


def save(name, payload):
    os.makedirs(RESULTS_DIR, exist_ok=True)
    with open(os.path.join(RESULTS_DIR, f"{name}.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=1)


# ---------------------------------------------------------------- OCR / parsing only
def run_ocr(data, limit=None, name="ocr"):
    labels = load(data)
    per_variant = defaultdict(lambda: {"files": 0, "ok": 0, "failed": 0, "ms": [], "fields": defaultdict(lambda: [0, 0]), "ocr_conf": []})
    errors = []
    for rel, truth in list(labels.items())[:limit]:
        v = per_variant[variant(rel)]
        v["files"] += 1
        t = time.perf_counter()
        try:
            doc = process_file(os.path.join(data, rel))
        except Exception as e:
            v["failed"] += 1
            errors.append({"file": rel, "error": str(e)})
            continue
        v["ms"].append((time.perf_counter() - t) * 1000)
        v["ok"] += 1
        v["ocr_conf"] += [p.ocr_confidence for p in doc.pages if p.ocr_confidence is not None]
        for field, found in recall_checks(truth, doc.full_text).items():
            v["fields"][field][0] += found
            v["fields"][field][1] += 1
    out = {"mode": "ocr", "variants": {}, "errors": errors}
    for variant_name, v in per_variant.items():
        out["variants"][variant_name] = {"files": v["files"], "success_rate_pct": pct(v["ok"], v["files"]),
                                 "failure_rate_pct": pct(v["failed"], v["files"]),
                                 "key_value_recall_pct": pct(sum(h for h, _ in v["fields"].values()), sum(n for _, n in v["fields"].values())),
                                 "field_recall_pct": {f: pct(h, n) for f, (h, n) in v["fields"].items()},
                                 "mean_ocr_confidence": round(statistics.mean(v["ocr_conf"]), 1) if v["ocr_conf"] else None,
                                 "time": timing(v["ms"])}
    save(name, out)
    return out


# ---------------------------------------------------------------- full pipeline (needs the LLM)
FLAGS = ("low_confidence", "extraction_warning", "unclear_scan", "unchecked_total", "unlikely_price")
MUSHAK_FIELDS = ("supplier_bin", "supplier_address", "customer_bin", "customer_address", "sd_amount", "vat_rate")


def mushak_score(truth, r, existing, unsure=()):
    """(field -> correct, planted VAT result, result before any review, result once approved unchanged).
    The planted result assumes a person has looked, so it is compared with the approved one."""
    fields = {}
    for f in MUSHAK_FIELDS:
        got, want = getattr(r, f), truth.get(f)
        if f.endswith("_bin"):
            fields[f] = got == (normalize_bin(want) if want else None)
        elif f.endswith("_address"):
            fields[f] = plain(got or "") == plain(want or "")
        else:
            fields[f] = (got or Decimal("0")) == Decimal(want)
    issues = validate_invoice(r, existing, today=generate_mushak.AS_OF) + unclear_values(r, unsure)
    stored = dict(vars(r), review_status=review_status(issues), validation_errors=[vars(i) for i in issues], paid_by_bank=None)
    profile = {"bin": normalize_bin(generate_mushak.PROFILE["bin"])}
    before, approved = (assess(inv, profile, generate_mushak.AS_OF)["status"] for inv in (stored, stored | {"review_status": "ok"}))
    return fields, truth["expected_status"], before, approved


def mushak_summary(rows):
    """rows: what mushak_score returned for each processed sample of one variant."""
    n = len(rows)
    return {"mushak_field_accuracy_pct": {f: pct(sum(row[0][f] for row in rows), n) for f in MUSHAK_FIELDS},
            "vat_result_correct_pct": pct(sum(want == approved for _, want, _, approved in rows), n),
            "shown_safe_but_should_not_be": sum(want != "safe" and "safe" in (before, approved) for _, want, before, approved in rows),
            "should_be_safe": sum(want == "safe" for _, want, _, _ in rows),
            "safe_without_a_person": sum(want == "safe" and before == "safe" for _, want, before, _ in rows)}
def same(field, pred, truth):
    if pred is None:
        return False
    if field in AMOUNTS:
        return abs(Decimal(str(pred)) - Decimal(truth)) < Decimal("0.005")
    if field == "invoice_date":
        return pred.isoformat() == truth
    if field in ("invoice_number", "supplier_name", "customer_name"):
        return plain(pred) == plain(truth)
    return str(pred).upper() == truth.upper()


def line_item_counts(pred_items, truth_items):
    """Strict match: description and amount must both be right. Returns (tp, n_pred, n_truth)."""
    remaining, tp = list(truth_items), 0
    for p in pred_items:
        for t in remaining:
            if p.amount is not None and p.description and abs(p.amount - Decimal(t["amount"])) < Decimal("0.005") \
                    and plain(p.description) == plain(t["description"]):
                tp += 1
                remaining.remove(t)
                break
    return tp, len(pred_items), len(truth_items)


class AnswerKey:
    """Stands in for the model and answers from the labels. What is still lost then is lost by OCR, the grounding
    check or the rules, so this is the best the pipeline could do with a perfect model. Needs no API key."""
    model = "answer key (no model)"

    def use(self, truth):
        self.truth = truth
        return self

    def complete_json(self, system, prompt):
        t = self.truth
        out = {f: {"value": t[f], "confidence": 1, "evidence": t[f]} for f in FIELDS + list(MUSHAK_FIELDS) if t.get(f)}
        year, month, day = t["invoice_date"].split("-")
        out["invoice_date"]["evidence"] = f"{day}/{month}/{year}"          # as printed on the page
        out["line_items"] = [{k: li[k] for k in ("description", "quantity", "unit_price", "amount")} for li in t["line_items"]]
        return out


def run_full(data, limit=None, sleep=4.0, llm=None, name="full"):
    if llm is None:
        from app.extraction.llm import GeminiClient
        llm = GeminiClient()
    labels = load(data)
    agg = defaultdict(lambda: {"files": 0, "ok": 0, "failed": 0, "ms": [], "fields": defaultdict(int),
                               "tp": 0, "np": 0, "nt": 0, "flagged": 0, "flagged_wrong": 0, "wrong": 0, "mushak": [], "seen": []})
    errors, wrong_values = [], []
    for rel, truth in list(labels.items())[:limit]:
        a = agg[variant(rel)]
        a["files"] += 1
        t = time.perf_counter()
        try:
            doc = process_file(os.path.join(data, rel))
            results = extract_document([(p.page_number, p.text) for p in doc.pages],
                                       llm.use(truth) if isinstance(llm, AnswerKey) else llm)
            if not results:
                raise RuntimeError("no invoice extracted")
        except Exception as e:
            a["failed"] += 1
            errors.append({"file": rel, "error": f"{type(e).__name__}: {e}"})
            time.sleep(sleep)
            continue
        a["ms"].append((time.perf_counter() - t) * 1000)
        a["ok"] += 1
        r = results[0]
        correct = {f: same(f, getattr(r, f), truth[f]) for f in FIELDS}
        for f, ok in correct.items():
            a["fields"][f] += ok
        tp, npred, ntruth = line_item_counts(r.line_items, truth["line_items"])
        a["tp"] += tp; a["np"] += npred; a["nt"] += ntruth
        unsure = [w for p in doc.pages for w in p.unsure]
        missed = [f for f, ok in correct.items() if not ok]
        if truth.get("is_mushak63"):
            a["mushak"].append(mushak_score(truth, r, a["seen"], unsure))
            missed += [f for f, ok in a["mushak"][-1][0].items() if not ok]
            a["seen"].append({"id": len(a["seen"]) + 1, "invoice_number": r.invoice_number, "supplier_name": r.supplier_name,
                              "total": r.total, "invoice_date": r.invoice_date})
        issues = validate_invoice(r) + unclear_values(r, unsure)
        flagged = any(i.severity == "error" or i.rule in FLAGS for i in issues)
        wrong = not all(correct.values())
        a["flagged"] += flagged
        a["wrong"] += wrong
        a["flagged_wrong"] += flagged and wrong
        wrong_values += [{"file": rel, "field": f, "expected": truth.get(f),
                          "got": None if getattr(r, f) is None else str(getattr(r, f)),
                          "note": next((w for w in r.warnings if w.startswith(f"{f}:")), None)} for f in missed]
        time.sleep(sleep)
    out = {"mode": "full", "model": getattr(llm, "model", "custom"), "variants": {}, "errors": errors,
           "wrong_values": wrong_values}
    for variant_name, a in agg.items():
        n = a["ok"]
        prec, rec = (a["tp"] / a["np"] if a["np"] else 0), (a["tp"] / a["nt"] if a["nt"] else 0)
        out["variants"][variant_name] = {
            "files": a["files"], "success_rate_pct": pct(a["ok"], a["files"]), "failure_rate_pct": pct(a["failed"], a["files"]),
            "field_accuracy_pct": {f: pct(a["fields"][f], n) for f in FIELDS},
            "overall_field_accuracy_pct": pct(sum(a["fields"].values()), n * len(FIELDS)),
            "line_item_precision_pct": round(100 * prec, 1), "line_item_recall_pct": round(100 * rec, 1),
            "line_item_f1_pct": round(100 * 2 * prec * rec / (prec + rec), 1) if prec + rec else 0.0,
            "invoices_with_any_wrong_field": a["wrong"],
            "right_invoices_sent_to_review_pct": pct(a["flagged"] - a["flagged_wrong"], n - a["wrong"]),
            "wrong_invoices_sent_to_review_pct": pct(a["flagged_wrong"], a["wrong"]),
            "time": timing(a["ms"]),
        } | (mushak_summary(a["mushak"]) if a["mushak"] else {})
    save(name, out)
    return out


# ---------------------------------------------------------------- validation rules
def truth_to_result(t) -> InvoiceResult:
    r = InvoiceResult(1, 1)
    r.invoice_number, r.invoice_date = t["invoice_number"], date.fromisoformat(t["invoice_date"])
    r.supplier_name, r.customer_name, r.currency = t["supplier_name"], t["customer_name"], t["currency"]
    r.subtotal, r.tax, r.total = Decimal(t["subtotal"]), Decimal(t["tax"]), Decimal(t["total"])
    r.line_items = [LineItem(li["description"], Decimal(li["quantity"]), Decimal(li["unit_price"]), Decimal(li["amount"])) for li in t["line_items"]]
    return r


def run_validation(data, seed=7):
    rng = random.Random(seed)
    truths = list({json.dumps(t, sort_keys=True): t for t in load(data).values()}.values())
    today = date(2026, 12, 2)

    def plant_total(r): r.total += Decimal(rng.randint(1, 500)); return "total_mismatch"
    def plant_subtotal(r):
        d = Decimal(rng.randint(1, 500)); r.subtotal += d; r.total += d; return "subtotal_mismatch"
    def plant_line(r): r.line_items[0].amount += Decimal(rng.randint(1, 50)); return "line_item_mismatch"
    def plant_missing_number(r): r.invoice_number = None; return "missing_field"
    def plant_missing_total(r): r.total = None; return "missing_field"
    def plant_negative(r): r.tax = -abs(r.tax) - Decimal("1"); return "negative_amount"
    plants = {"wrong total": plant_total, "wrong subtotal vs line items": plant_subtotal, "wrong line amount": plant_line,
              "missing invoice number": plant_missing_number, "missing total": plant_missing_total, "negative tax": plant_negative}

    out = {"mode": "validation", "invoices": len(truths), "clean_false_positive_pct": None, "planted": {}}
    fp = sum(1 for t in truths if validate_invoice(truth_to_result(t), today=today))
    out["clean_false_positive_pct"] = pct(fp, len(truths))
    for name, fn in plants.items():
        hit = 0
        for t in truths:
            r = truth_to_result(t)
            expected = fn(r)
            hit += any(i.rule == expected for i in validate_invoice(r, today=today))
        out["planted"][name] = pct(hit, len(truths))
    dup_exact = dup_near = 0
    for i, t in enumerate(truths):
        existing = [{"id": 1, "invoice_number": t["invoice_number"].lower(), "supplier_name": t["supplier_name"].upper(),
                     "total": Decimal("0"), "invoice_date": None}]
        dup_exact += any(x.rule == "duplicate_invoice" for x in validate_invoice(truth_to_result(t), existing, today))
        existing = [{"id": 1, "invoice_number": "OTHER", "supplier_name": t["supplier_name"], "total": Decimal(t["total"]),
                     "invoice_date": date.fromisoformat(t["invoice_date"])}]
        dup_near += any(x.rule == "possible_duplicate" for x in validate_invoice(truth_to_result(t), existing, today))
    out["planted"]["duplicate (same supplier + number)"] = pct(dup_exact, len(truths))
    out["planted"]["possible duplicate (same supplier, date, total)"] = pct(dup_near, len(truths))
    save("validation", out)
    return out


# ---------------------------------------------------------------- report
def write_report(path):
    def read(name):
        p = os.path.join(RESULTS_DIR, f"{name}.json")
        return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None

    ocr, full, val = read("ocr"), read("full"), read("validation")
    L = ["# Evaluation report", "",
         "All numbers below were produced by `python -m eval.run_eval` on a labeled synthetic dataset "
         "(`python -m eval.generate_dataset`, seed 42). Raw results are in `backend/eval/results/*.json`.", "",
         "**Limits to keep in mind:** the dataset is synthetic and rendered from two layouts, so real-world invoices "
         "will be harder. Treat these as a measured baseline, not a guarantee.", ""]
    if ocr:
        L += ["## 1. Document processing (text extraction and OCR, no LLM)", "",
              "| Variant | Files | Success % | Failure % | Key-value recall % | Mean OCR conf. | Mean s/file | p95 s/file |", "|---|---|---|---|---|---|---|---|"]
        for n, v in ocr["variants"].items():
            t = v["time"]
            L.append(f"| {n} | {v['files']} | {v['success_rate_pct']} | {v['failure_rate_pct']} | {v['key_value_recall_pct']} | "
                     f"{v['mean_ocr_confidence'] or '-'} | {t.get('mean_s', '-')} | {t.get('p95_s', '-')} |")
        L += ["", "*Key-value recall* = share of ground-truth invoice number, supplier, customer, subtotal and total that appear in the "
              "extracted text. It measures OCR quality only, not AI extraction.", ""]
        if ocr["errors"]:
            L += [f"Failed files: {len(ocr['errors'])} (see results/ocr.json).", ""]
    if full:
        L += [f"## 2. End-to-end extraction (model: `{full['model']}`)", "",
              "| Variant | Files | Success % | Failure % | Field accuracy % | Line-item F1 % | Wrong invoices caught for review % | Mean s/file | p95 s/file |",
              "|---|---|---|---|---|---|---|---|---|"]
        for n, v in full["variants"].items():
            t = v["time"]
            L.append(f"| {n} | {v['files']} | {v['success_rate_pct']} | {v['failure_rate_pct']} | {v['overall_field_accuracy_pct']} | "
                     f"{v['line_item_f1_pct']} | {v['wrong_invoices_sent_to_review_pct']} | {t.get('mean_s', '-')} | {t.get('p95_s', '-')} |")
        L += ["", "### Accuracy per field (%)", "", "| Variant | " + " | ".join(FIELDS) + " |", "|---|" + "---|" * len(FIELDS)]
        for n, v in full["variants"].items():
            L.append(f"| {n} | " + " | ".join(str(v["field_accuracy_pct"][f]) for f in FIELDS) + " |")
        L += ["", "Accuracy is computed over files that were processed successfully. Line items count as correct only when both "
              "description and amount match. *Wrong invoices caught for review* is the share of invoices with at least one wrong field "
              "that the validator or the grounding check flagged for a person.", ""]
        if full["errors"]:
            L += ["### Failures", ""] + [f"- `{e['file']}`: {e['error']}" for e in full["errors"][:20]] + [""]
    if val:
        L += ["## 3. Validation rules", "", f"Run on {val['invoices']} ground-truth invoices. Each error type is planted into a copy of every invoice.", "",
              f"- False positives on clean invoices: **{val['clean_false_positive_pct']}%**", "", "| Planted problem | Caught % |", "|---|---|"]
        L += [f"| {k} | {v} |" for k, v in val["planted"].items()] + [
            "", "These errors are planted on purpose, so this table checks that each rule fires as designed. It does not predict "
            "how many real-world mistakes the rules will catch.", ""]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    print("wrote", path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["ocr", "validation", "full", "ceiling", "report"])
    ap.add_argument("--data", default="../data/generated")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--name", help="results file name for the ocr and full modes")
    ap.add_argument("--sleep", type=float, default=4.0, help="seconds between LLM calls (free-tier rate limits)")
    ap.add_argument("--out", default="../docs/EVALUATION.md")
    a = ap.parse_args()
    if a.mode == "ocr":
        print(json.dumps(run_ocr(a.data, a.limit, a.name or "ocr"), indent=1))
    elif a.mode == "ceiling":
        print(json.dumps(run_full(a.data, a.limit, sleep=0, llm=AnswerKey(), name=a.name or "ceiling"), indent=1))
    elif a.mode == "validation":
        print(json.dumps(run_validation(a.data), indent=1))
    elif a.mode == "full":
        print(json.dumps(run_full(a.data, a.limit, a.sleep, name=a.name or "full"), indent=1))
    else:
        write_report(a.out)


if __name__ == "__main__":
    main()
