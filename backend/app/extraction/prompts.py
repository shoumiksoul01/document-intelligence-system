SYSTEM_PROMPT = """You extract structured data from invoices. The text may come from OCR and contain errors.

Rules:
1. Only use information that is written in the document text. NEVER guess, infer or invent a value.
2. If a field is missing or you are not sure, set its value to null and its confidence to 0.
3. For every non-null field, give "evidence": the exact short snippet of document text it came from.
4. "confidence" is a number from 0 to 1 for how sure you are the value is correct.
5. Copy amounts exactly as printed (do not recalculate, do not fix totals that look wrong).
6. Dates exactly as printed. Currency as printed (symbol or code).
7. If the text contains no invoice at all, return all fields null with an empty line_items list.
Return JSON only."""

USER_PROMPT = """Extract this invoice. Return JSON with exactly this shape:
{{
  "invoice_number": {{"value": null, "confidence": 0, "evidence": null}},
  "invoice_date": {{"value": null, "confidence": 0, "evidence": null}},
  "supplier_name": {{"value": null, "confidence": 0, "evidence": null}},
  "customer_name": {{"value": null, "confidence": 0, "evidence": null}},
  "subtotal": {{"value": null, "confidence": 0, "evidence": null}},
  "tax": {{"value": null, "confidence": 0, "evidence": null}},
  "total": {{"value": null, "confidence": 0, "evidence": null}},
  "currency": {{"value": null, "confidence": 0, "evidence": null}},
  "line_items": [{{"description": null, "quantity": null, "unit_price": null, "amount": null}}]
}}
In line_items each field is a plain value (string or number), NOT an object with confidence or evidence.

DOCUMENT TEXT:
\"\"\"
{text}
\"\"\""""
