# AI prompts and AI-assistance disclosure

## AI-assisted development

This project was built with AI assistance. The code, tests, documentation and this repository's commits were written by
Claude (Anthropic), working from my instructions in a chat session, and committed to this repository under my name.
I directed the design and scope, supplied the assessment and the API key, and ran the system on my own machine.

This project was built with AI assistance. Claude (Anthropic) wrote the code, tests and documentation,
including the later redesign of the web interface, working from my instructions in chat sessions. The work
is committed under my name. My part was setting the scope, providing the assessment and the API key,
running the whole system on my own machine with Docker, running the tests and the evaluation, sending
errors and logs back to get problems fixed, and checking the results in the browser.

Tools used during development: Claude (chat and coding assistant). The extraction step at runtime calls the Gemini API.

## Prompts used inside the application

These are the exact prompts the system sends to the LLM (`backend/app/extraction/prompts.py`).

### System prompt

```text
You extract structured data from invoices. The text may come from OCR and contain errors.

Rules:
1. Only use information that is written in the document text. NEVER guess, infer or invent a value.
2. If a field is missing or you are not sure, set its value to null and its confidence to 0.
3. For every non-null field, give "evidence": the exact short snippet of document text it came from.
4. "confidence" is a number from 0 to 1 for how sure you are the value is correct.
5. Copy amounts exactly as printed (do not recalculate, do not fix totals that look wrong).
6. Dates exactly as printed. Currency as printed (symbol or code).
7. If the text contains no invoice at all, return all fields null with an empty line_items list.
Return JSON only.
```

### User prompt

The invoice text replaces the placeholder at the end.

```text
Extract this invoice. Return JSON with exactly this shape:
{
  "invoice_number": {"value": null, "confidence": 0, "evidence": null},
  "invoice_date": {"value": null, "confidence": 0, "evidence": null},
  "supplier_name": {"value": null, "confidence": 0, "evidence": null},
  "customer_name": {"value": null, "confidence": 0, "evidence": null},
  "subtotal": {"value": null, "confidence": 0, "evidence": null},
  "tax": {"value": null, "confidence": 0, "evidence": null},
  "total": {"value": null, "confidence": 0, "evidence": null},
  "currency": {"value": null, "confidence": 0, "evidence": null},
  "line_items": [{"description": null, "quantity": null, "unit_price": null, "amount": null}]
}

DOCUMENT TEXT:
"""
<text of one invoice goes here>
"""
```

Notes on the design of these prompts:

- It asks for `null` instead of a guess, and for a confidence and a supporting text snippet for each field.
- The model is told not to recalculate or correct totals, so mistakes in the document stay visible to the validator.
- The code does not trust the answer: values not found in the document text are removed (`extractor.py`).
- Temperature is 0 and the response type is JSON.

## Prompts I gave the AI assistant while building this

In summary, in order:

1. Shared the job post and the assessment PDF and asked how to plan the task.
2. Asked for the work to be done in my GitHub repository, with commits authored by me so they count on my contribution graph.
3. Asked it to continue day by day: file processing, extraction, validation, API, frontend, evaluation, documentation.
4. Asked for a context file so another assistant can continue the work.
5. Asked Claude to redesign the web interface so that anyone can use it easily and it looks good, and to push the changes.
6. Asked Claude to fix documents staying "Check needed" after review, and to remove the private handoff notes from the repository.
