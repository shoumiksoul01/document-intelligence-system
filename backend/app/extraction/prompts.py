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

# Added in front of the document text for a Mushak 6.3, the Bangladesh VAT invoice.
MUSHAK_EXTRA = """This is a Mushak 6.3, the Bangladesh VAT invoice. It may be in Bangla, English or both.
The supplier is the "registered person" (নিবন্ধিত ব্যক্তি) and the customer is the buyer (ক্রেতা).
- subtotal: the total value before supplementary duty and VAT (মূল্য)
- sd_amount: the total supplementary duty (সম্পূরক শুল্ক)
- tax: the total VAT amount (মূসক)
- total: the total price with all duties and taxes
- vat_rate: the VAT rate, only when one rate applies to every line
- line item amount: the value of that line before supplementary duty and VAT, after any discount
Also return these fields, each shaped like the others:
  "supplier_bin", "supplier_address", "customer_bin", "customer_address", "sd_amount", "vat_rate"

"""
