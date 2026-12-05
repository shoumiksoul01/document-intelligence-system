# Evaluation report

All numbers below were produced by `python -m eval.run_eval` on a labeled synthetic dataset (`python -m eval.generate_dataset`, seed 42). Raw results are in `backend/eval/results/*.json`.

**Limits to keep in mind:** the dataset is synthetic and rendered from two layouts, so real-world invoices will be harder. Treat these as a measured baseline, not a guarantee.

## 1. Document processing (text extraction and OCR, no LLM)

| Variant | Files | Success % | Failure % | Key-value recall % | Mean OCR conf. | Mean s/file | p95 s/file |
|---|---|---|---|---|---|---|---|
| digital | 30 | 100.0 | 0.0 | 100.0 | - | 0.02 | 0.02 |
| scan_clean | 30 | 100.0 | 0.0 | 93.3 | 91.5 | 0.69 | 0.86 |
| scan_noisy | 30 | 100.0 | 0.0 | 92.7 | 91.4 | 0.43 | 0.55 |
| xlsx | 10 | 100.0 | 0.0 | 100.0 | - | 0.04 | 0.11 |

*Key-value recall* = share of ground-truth invoice number, supplier, customer, subtotal and total that appear in the extracted text. It measures OCR quality only, not AI extraction.

## 2. End-to-end extraction (model: `gemini-3.5-flash-lite`)

| Variant | Files | Success % | Failure % | Field accuracy % | Line-item F1 % | Wrong invoices caught for review % | Mean s/file | p95 s/file |
|---|---|---|---|---|---|---|---|---|
| digital | 30 | 100.0 | 0.0 | 100.0 | 100.0 | 0.0 | 3.31 | 5.87 |
| scan_clean | 30 | 96.7 | 3.3 | 94.0 | 83.9 | 75.0 | 4.53 | 8.42 |
| scan_noisy | 30 | 96.7 | 3.3 | 92.2 | 86.0 | 63.6 | 3.48 | 6.96 |
| xlsx | 10 | 100.0 | 0.0 | 100.0 | 100.0 | 0.0 | 2.91 | 5.7 |

### Accuracy per field (%)

| Variant | invoice_number | invoice_date | supplier_name | customer_name | subtotal | tax | total | currency |
|---|---|---|---|---|---|---|---|---|
| digital | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| scan_clean | 89.7 | 100.0 | 100.0 | 100.0 | 82.8 | 86.2 | 93.1 | 100.0 |
| scan_noisy | 79.3 | 100.0 | 100.0 | 100.0 | 93.1 | 82.8 | 86.2 | 96.6 |
| xlsx | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |

Accuracy is computed over files that were processed successfully. Line items count as correct only when both description and amount match. *Wrong invoices caught for review* is the share of invoices with at least one wrong field that the validator or the grounding check flagged for a person.

### Failures

- `scan_noisy/inv_000.jpg`: LLMError: LLM call failed after 3 attempts: 503 UNAVAILABLE. {'error': {'code': 503, 'message': 'This model is currently experiencing high demand. Spikes in demand are usually temporary. Please try again later.', 'status': 'UNAVAILABLE'}}
- `scan_clean/inv_007.png`: LLMError: LLM call failed after 3 attempts: 503 UNAVAILABLE. {'error': {'code': 503, 'message': 'This model is currently experiencing high demand. Spikes in demand are usually temporary. Please try again later.', 'status': 'UNAVAILABLE'}}

## 3. Validation rules

Run on 30 ground-truth invoices. Each error type is planted into a copy of every invoice.

- False positives on clean invoices: **0.0%**

| Planted problem | Caught % |
|---|---|
| wrong total | 100.0 |
| wrong subtotal vs line items | 100.0 |
| wrong line amount | 100.0 |
| missing invoice number | 100.0 |
| missing total | 100.0 |
| negative tax | 100.0 |
| duplicate (same supplier + number) | 100.0 |
| possible duplicate (same supplier, date, total) | 100.0 |

These errors are planted on purpose, so this table checks that each rule fires as designed. It does not predict how many real-world mistakes the rules will catch.
