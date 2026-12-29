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

## 4. Analysis: what went wrong and what I would do next

**A bug the evaluation caught.** My first full run showed line-item F1 of only 53.9% on digital PDFs even though every header field was 100% correct. A per-invoice diagnostic showed the model sometimes returned line-item fields wrapped in value/confidence objects (the shape I ask for on header fields), and my parser turned them into garbage, including wrong quantities. I fixed the parser, told the prompt that line-item fields are plain values, and added a regression test. After the fix, line-item F1 is 100% on digital PDFs and XLSX, 83.9% on clean scans and 86.0% on noisy scans.

**Scans are the weak point.** Field accuracy on scans is about 92 to 94%, and the errors are mostly in invoice number, subtotal, tax and total. The grounding check removes any value that is not in the OCR text, so a misread usually becomes an empty field and a review flag instead of a wrong saved value. But only 75.0% (clean) and 63.6% (noisy) of scanned invoices with a wrong field were flagged for review, so roughly a quarter to a third of wrong scanned invoices would reach a person unflagged. I did not inspect every failure. In an earlier small check, OCR read the taka sign as a digit and dropped some invoice numbers.

**Two failed files.** `scan_noisy/inv_000.jpg` and `scan_clean/inv_007.png` failed because the Gemini API returned 503 "high demand" three times in a row. That is a provider overload, not a processing bug, and it is why scan success is 96.7% instead of 100%. In production the worker should retry the whole task with a longer backoff.

**Limits of these numbers.** The dataset is synthetic, 30 invoices with two layouts, and I ran the full evaluation twice with the same seed (the first run is where the line-item bug showed up). Results also vary a little from run to run because the LLM is not perfectly deterministic. Real invoices will be harder. The validation table checks that each rule fires as designed because the errors are planted, so it says nothing about real-world catch rates.

**What I would do next.** Retry 503 errors with longer backoff, flag scanned invoices more aggressively (for example when OCR confidence is low or the numbers do not add up), compare `OCR_LANGS=eng+ben` against `eng` for the taka sign, and test on real invoices.

## 5. Large files

I built a 1000-page PDF by repeating the generated digital invoices (22.2 MB) and a 100-page scanned PDF from the clean-scan images, then ran only the page-processing stage (no LLM). Measured on my laptop in Docker:

| File | Pages | Processing time | Per page | Invoice segments found |
|---|---|---|---|---|
| Digital PDF | 1000 | 5.1 s | 0.005 s | 1000 |
| Scanned PDF (OCR on every page) | 100 | 466.2 s | 4.66 s | 100 |

Peak memory was 798 MB and 1043 MB. These are upper bounds, because the same process also built the test PDFs.

**What this means:**
- Pages with a text layer are cheap. OCR is the bottleneck: 4.66 s per page means a 1000-page fully scanned PDF would take over an hour in one process (extrapolated from this measurement, not measured end to end). I did not investigate why PDF pages are about 7x slower than the same images processed directly in section 1 (0.69 s per image); rendering each page at OCR resolution is my first suspect.
- The number of Gemini calls grows with the number of invoices found, not the number of pages. A 1000-page file made of single-page invoices means 1000 calls. At the mean of about 3.3 s per call measured in section 2, that is roughly 55 minutes for the LLM stage (an estimate, not an end-to-end run). I did not run the LLM stage on this file, to avoid spending the API quota and hitting 503 errors.
- One uploaded document is one background task, so a single huge PDF is processed by one worker, page by page and invoice by invoice. Extra workers help with many files, not with one giant file.

**What I would change next:** run OCR on pages in parallel inside the task, or split a large PDF into page ranges processed by separate tasks, and send LLM calls in small parallel batches with backoff.

## 6. VAT credit check (Mushak 6.3)

Sections 4 to 6 are written by hand. `run_eval report` regenerates only sections 1 to 3 and would overwrite the rest, so do not run it over this file.

The samples are made up: 48 invoices (16 each in English, Bangla and mixed), each as a digital PDF, a clean scan and a noisy scan, 144 files in all. 15 of the 48 have nothing wrong and the other 33 have one planted VAT problem each. They share one layout and no real Mushak invoice has been tested.

### 6.1 Text reading (measured, no LLM)

Share of the labelled values found in the extracted text, before and after the OCR changes in this version (`ocr_mushak_baseline.json`, `ocr_mushak.json`):

| Variant | Before % | After % |
|---|---|---|
| English digital | 100.0 | 100.0 |
| English clean scan | 67.1 | 100.0 |
| English noisy scan | 66.5 | 100.0 |
| Bangla digital | 63.8 | 98.8 |
| Bangla clean scan | 0.0 | 98.8 |
| Bangla noisy scan | 0.0 | 90.0 |
| Mixed digital | 100.0 | 97.5 |
| Mixed clean scan | 67.5 | 97.5 |
| Mixed noisy scan | 66.9 | 99.4 |

The changes: table border lines are removed before OCR, images stay grayscale, low-confidence pages are read again with the Bangla pack, a serial number's Latin prefix on such a page is read once more in English, and a PDF whose Bangla text layer is in the wrong order is read by OCR.

- **What got worse.** Mixed digital PDFs fell from 100% to 97.5%. Their Bangla text layer is out of order, so the whole page now goes through OCR, which misreads a few values that the text layer had exactly (a supplier name, an address, a subtotal).
- **Serial prefixes.** On Bangla pages `CH-` in front of Bangla digits used to come out as `07-` or `01-`, and the invoice number was found only 62.5 to 68.8% of the time. With the second English reading it is 93.8 to 100%. The samples only use `CH-`; on 28 serials drawn with seven different prefixes, 26 were read right (none before).
- **Weakest values.** Amounts on noisy Bangla scans. Reading a doubtful amount a second time was tried and dropped: it fixed 2 or 3 words and spoiled 11 to 29 that had been right.
- On the earlier 30-invoice set, clean scans stayed at 93.3% and noisy scans went from 92.7% to 93.3%.

### 6.2 Upper limit for the whole check (not an AI accuracy figure)

`run_eval ceiling` replaces Gemini with the answer key, so only OCR, the grounding check and the VAT rules can lose anything (`vat_ceiling.json`). A real model can only do the same or worse. "Result as planted" assumes a person approved the invoice unchanged. "Safe without a person" is out of the 5 invoices per variant that should be safe.

| Variant | Result as planted % | Shown safe but should not be | Safe without a person |
|---|---|---|---|
| English digital | 100.0 | 0 | 5 of 5 |
| English clean scan | 87.5 | 0 | 4 of 5 |
| English noisy scan | 100.0 | 0 | 5 of 5 |
| Bangla digital | 93.8 | 0 | 2 of 5 |
| Bangla clean scan | 93.8 | 0 | 2 of 5 |
| Bangla noisy scan | 93.8 | 0 | 1 of 5 |
| Mixed digital | 87.5 | 0 | 4 of 5 |
| Mixed clean scan | 87.5 | 0 | 4 of 5 |
| Mixed noisy scan | 100.0 | 0 | 5 of 5 |

A misread value is removed and the invoice goes to review. On these samples that never produced a false "safe", but most Bangla invoices that are fine still need a person to look at them.

### 6.3 Does a person get told?

A warning is raised for an invoice number, BIN or date read with low confidence (under 80 of 100), for a total that no sum can check, and for a quantity x price far above the line amount. Amounts get no confidence warning: 27% of correctly read amounts also score under 80.

To measure this without Gemini, a stand-in copied whatever the OCR printed, mistakes included, on 96 scans per set. The second set uses a seed the changes were not tuned on.

| | Tuning set | Unseen set |
|---|---|---|
| Invoices with a wrong value that were flagged | 10 of 10 | 10 of 10 |
| Right invoices newly flagged by these warnings | 9 of 86 | 5 of 86 |

The cost is those newly flagged invoices, mostly Bangla ones whose prefix had to be read twice. Ten wrong invoices per set is a small number, so this does not show that no wrong value can slip through.

### 6.4 Not measured

- **Gemini on these samples.** No field accuracy or VAT result accuracy has been measured with the model.
- **The VAT rules themselves.** The tests check that the code applies the rules as written. The rules come from adviser summaries and need confirmation by a VAT professional.
- Real invoices, handwriting, photos taken on a phone, and Bijoy-font PDFs.

To measure the model on GitHub, add the repository secret `GEMINI_API_KEY`, then run **Actions > Accuracy > Run workflow**. The report is on the run's summary page.

To measure it locally (needs `GEMINI_API_KEY` in `.env`; at least 10 minutes because of the free-tier pause between calls):

```bash
docker compose run --rm -v ./backend/eval/results:/srv/eval/results api sh -c "apt-get update && apt-get install -y chromium fonts-noto-core && python -m eval.generate_mushak --out /tmp/mushak && python -m eval.run_eval full --data /tmp/mushak --name full_mushak"
```

The results are written to `backend/eval/results/full_mushak.json`.

## 7. Phone photos

Invented photos (`eval.generate_photos`): the clean scans at an angle on a darker table, unevenly lit, slightly soft. Flat paper, no fingers and no glare, so real photos will be harder. Key-value recall of the text read, without Gemini (`base_p*.json`, `after_p*.json`); 16 photos per seed:

| Seed | Variant | Before % | With page cut out % | Level and grain fixes, Tesseract 5.3.0 % |
|---|---|---|---|---|
| 42 | English | 83.9 | 87.1 | 100.0 |
| 42 | Bangla | 76.5 | 90.2 | 96.1 |
| 42 | Mixed | 90.4 | 88.5 | 100.0 |
| 7 | English | 80.3 | 78.7 | 100.0 |
| 7 | Bangla | 84.9 | 98.1 | 98.1 |
| 7 | Mixed | 90.2 | 94.1 | 100.0 |

Bangla gains clearly. English and mixed move a few values either way, which is one or two fields in so small a set. The page was found in all 32 photos, and none of the 64 scans of the same seeds was changed. A page on a light table is not found and is read as before.

```bash
python -m eval.generate_mushak --n 16 --seed 42 --out ../data/mushak
python -m eval.generate_photos --data ../data/mushak --out ../data/photos --seed 42
python -m eval.run_eval ocr --data ../data/photos --name after_p42
```

### Tilt, grain and the Tesseract version

The accuracy run on GitHub showed the Bangla buyer's name mostly blank, although it was read on the development machine. There were two causes:

1. The tilt was measured from the outline of all the ink, so straight pages were turned by 0.4 degrees. On 32 samples with a known tilt the old measure was wrong by more than 0.3 degrees on 16; measuring it from the lines of text is wrong on none.
2. Tesseract 5.5 drops whole Bangla lines that 5.3 reads. Levelling and smoothing grainy scans fix this for scans, but not for the photos: on the Bangla photos above 5.5.0 finds the buyer's name on none of 10, and 5.3.0 on all 10. So the container stays on Debian bookworm, which has 5.3.0.

