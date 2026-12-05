# CONTEXT.md: handoff for another Claude

Give this file to a new Claude session to continue the project. Read it fully before doing anything. Last updated Sat 5 Dec 2026 (afternoon, Asia/Dhaka). Check `git log` for anything newer than this file.

## 1. What this is

A 5-day take-home **AI Engineer assessment** for **Care Guide** (Mohakhali, Dhaka; night shift 7 PM to 4 AM, on-site; the
company appears to be a US home-care agency). The candidate is **Sk. Shoumik Haque** (goes by Shoumik), a final-year B.Sc.
Software Engineering student (Data Science major) at Daffodil International University, expecting to graduate around April 2027.

The task ("AI-Powered Document Intelligence System") has 7 parts: (1) process PDF/JPG/PNG/TIFF/XLSX/XLS/CSV with OCR and
multi-page and corrupted-file handling, (2) LLM invoice extraction to JSON without inventing values, (3) validation rules and
review flags, (4) REST API with background jobs, (5) database with keyword and semantic search, (6) React/Next.js frontend,
(7) automated tests and an evaluation with real measured metrics. The brief mentions PDFs of about 1000 pages and wants speed,
scalability, reliability and security.

**Deliverables:** git repo, README + setup, architecture diagram + DB schema, working backend and frontend, the four
processing pipelines, automated tests and results, evaluation report with measured numbers, recorded walkthrough video,
AI prompts and AI-use disclosure.

**Deadline:** the assessment email arrived **Tue 1 Dec 2026, 3:16 AM (Asia/Dhaka)** (timestamp from the user's mail client) and asks
for submission within 5 days, so about **Sun 6 Dec, 3:16 AM**. It is NOT Saturday. The email does not say whether the 5 days are
calendar days or count from receipt, and Care Guide's weekend is Sat/Sun, so **aim to submit by Fri 4 Dec evening**, with Sat 5 Dec
as the absolute latest. The user can ask HR (Ishmum Bhuiya, reply on the same thread, keep apply@careguidebd.com) to confirm the exact
cutoff. Late or incomplete submissions may be disqualified.

**How to submit:** click **Reply All** on the exact assessment email (do not start a new thread) and keep
`apply@careguidebd.com` in the recipients. Attach or link: portfolio, completed assessment, updated CV (education with
institution/subject/year/result; work experience with company/position/responsibilities/dates). Two **professional references
with official institutional or organizational email addresses**: a university department head or academic supervisor, and a
former HR manager or representative. Personal references are not accepted.

## 2. Repository and rules for working in it

- Repo: **https://github.com/shoumiksoul01/document-intelligence-system** (public, branch `main`, push straight to main).
- **Git author must be:** name `Sk Shoumik Haque`, email `sheikhshoumik64@gmail.com`. Set it with
  `git config user.name` / `git config user.email` in the clone. The user wants every commit authored by them so the
  contributions show green. That only works if the email is **verified on their GitHub account** (Settings → Emails); ask
  them to check, or switch to their `ID+shoumiksoul01@users.noreply.github.com` address.
- Recent commits on the user's PC show author name `shoumiksoul01` instead of `Sk Shoumik Haque` (email is correct). Cosmetic; fix with `git config user.name "Sk Shoumik Haque"` and do not rewrite history.
- **Do not add `Co-Authored-By` or other attribution lines to commits.** The user asked for commits to be theirs alone.
  AI assistance is disclosed instead in `PROMPTS.md`, as the assessment requires.
- Make small, meaningful commits and push after each group. Never force-push or rewrite history unless asked.
- **Never commit secrets.** `.env` is gitignored. The user's Gemini key was pasted into a chat once; do not repeat or store it,
  and suggest rotating it after submission.
- The user's own README text must stay in a natural human voice; the assessment readers will read it. Keep disclosure honest
  (the `PROMPTS.md` paragraph about the user's role has an HTML comment asking them to edit it).
- **Never invent metrics.** Every number in `docs/EVALUATION.md` must come from `python -m eval.run_eval`. Report failures honestly.

## 3. How the user likes to work

Bengali speaker, fluent in English; short direct messages. Wants hands-on, end-to-end help with exact steps and exact
commands, one step at a time; waits for "done". Windows 10, VS Code with PowerShell terminal (use PowerShell syntax, e.g.
`Copy-Item`, not `cp`). Repo cloned at `D:\dis`. **Docker Desktop is now installed and working** (installed on 5 Dec; `docker run hello-world` OK, AMD64, WSL2). The whole stack runs with
`docker compose up --build`; the UI is at http://localhost:5173 and the API docs at http://localhost:8000/docs. Gotchas learned: pressing Ctrl+C in the attached
compose window stops ALL containers (use `docker compose up -d` to bring them back); containers only pick up `.env` changes when recreated
(`docker compose up -d --force-recreate worker api`); `docker compose run --rm` containers are thrown away, so mount folders to keep eval output (section 9).
They can also use the demo mode (section 5). The user is a
beginner with Docker and git (but pasted full logs and screenshots reliably, which made debugging fast), so explain each command and say what output to expect. Typos in commands happen; give
copy-paste blocks.

## 4. Stack and design decisions

| Area | Choice |
|---|---|
| API | FastAPI (Python 3.12), `X-API-Key` header auth |
| Jobs | Celery + Redis, one task per document, `acks_late`, prefetch 1 |
| DB | PostgreSQL 16 + pgvector (full-text, trigram, vector in one DB); plain SQL via psycopg 3 (`app/db/repo.py`), schema in `app/db/schema.sql`, loaded by the compose init script |
| PDF | pypdf for text layer, poppler `pdftoppm` to render pages for OCR; page by page; OCR only if page text < 25 chars |
| OCR | Tesseract via pytesseract with OpenCV preprocessing (upscale, denoise, deskew, adaptive threshold) |
| Spreadsheets | pandas + openpyxl (xlsx) / xlrd (xls), charset-normalizer + csv sniffing for CSV |
| LLM | Gemini (`google-genai`, JSON mode, temperature 0) behind the `LLMClient` protocol; default model `gemini-2.0-flash` (env `GEMINI_MODEL`) |
| Embeddings | `sentence-transformers/all-MiniLM-L6-v2`, 384 dims, must match `vector(384)` |
| Frontend | React 18 + Vite (plain JS, plain CSS), nginx image, port 5173 |
| Money | `Decimal`; tolerance 0.02 |

Key idea: **the grounding check**. The LLM must give value + confidence + evidence per field; `extractor.py` then removes any
value that does not appear in the document text (amounts must appear among numbers in the text) and records a warning. This
is the answer to "do not invent values".

## 5. Code map

```
backend/app/
  core/config.py          settings from env (frozen dataclass)
  processing/             detect.py (type from content), pdf.py, image_ocr.py, spreadsheet.py, pipeline.py (process_file), types.py
  extraction/             normalize.py (amount/date/currency), prompts.py, llm.py (GeminiClient), extractor.py (split_invoices, extract_document), embeddings.py
  validation/rules.py     validate_invoice(), review_status()
  services.py             process_document(doc_id, store, llm, embedder): the whole flow; store is the repo module or a fake
  worker.py               Celery app + process_document task
  db/repo.py, schema.sql  persistence and search
  main.py                 FastAPI endpoints
backend/tests/            conftest.py (fixtures that generate PDFs/images/xlsx/csv), test_processing/extraction/validation/services/api/live_api
backend/eval/             generate_dataset.py (seeded labeled data), run_eval.py (ocr | validation | full | report)
frontend/src/             App, Documents (upload + polling), DocumentDetail, InvoiceEditor, ReviewQueue, Search,
                          api.js (picks realApi.js or mockApi.js), realApi.js (fetch client), mockApi.js (sample data for demo mode)
docs/                     ARCHITECTURE.md (Mermaid diagrams, schema, rules), WALKTHROUGH.md (video script)
.github/workflows/ci.yml  backend tests + frontend build
README.md, PROMPTS.md, .env.example, docker-compose.yml
```

`backend/app/api/` is an empty package left over from the scaffold and can be deleted.

**Demo mode (no backend needed):** `cd frontend && npm install && npm run demo` opens the whole UI with in-memory sample data (any text works as the API key; a yellow
banner shows it is demo mode). It loads `frontend/.env.demo` (`VITE_MOCK=1`). Use it to preview the interface, check layout and practise the video. The real API is used with `npm run dev`
or the Docker image. Keep `mockApi.js` in sync if `realApi.js` changes.

## 6. Status: what has actually been run

As of 5 Dec the full stack has been run on the user's PC with Docker and real services.

| Part | State |
|---|---|
| Docker images (api, worker, frontend), compose stack with Postgres+pgvector, Redis, Celery worker | **Built and running.** `schema.sql` loads on first start; CREATE EXTENSION (vector, trigram) OK |
| Upload, background job, OCR, Gemini extraction, validation, embedding, review queue, UI | **Works end to end in the browser** (uploaded `inv_000` as pdf/png/jpg/xlsx; extraction, validation flags and processing history shown) |
| `repo.py` real SQL, worker, `GeminiClient` | **Run for real** (live test below) |
| Backend tests | `62 passed, 5 skipped` in Docker (`docker compose run --rm api python -m pytest tests -q`); the 5 skipped are the live tests |
| Live test `tests/test_live_api.py` | **5 passed in 70 s** against the running stack with a real Gemini key |
| Evaluation (30 invoices, 100 files, seed 42) | OCR, validation and full runs done once; see numbers below. **The full run must be repeated after the line-item fix** |
| CI (GitHub Actions) | Earlier run `58 passed, 5 skipped, 3 errors`; the fixture bug was fixed. **Check the Actions tab is green for the latest commits** |
| Frontend `npm install` / browser | Works through the Docker build and in the browser |
| Excel/DB integration test in CI (section 8, item 0 for Claude) | Not written. Lower value now that the real stack has run |

### Bugs found and fixed on 5 Dec
1. **Worker would not start:** `redis-py 5.3.1` vs a newer `kombu` needing redis-py 6.1+. Fixed by pinning `celery[redis]==5.5.*` and `redis==5.2.1` (commit "Pin celery 5.5 and redis 5.2.1...").
2. **Gemini 404:** `gemini-2.0-flash` is retired. Default is now `gemini-3.5-flash-lite` (checked with the user's key: the model exists and accepts `temperature=0` and JSON mode). `.env` must have `GEMINI_MODEL=gemini-3.5-flash-lite` (the user's `.env` was updated; `.env.example` and `llm.py` defaults changed). Other models the key lists include gemini-3.5-flash, 3.6-flash, 3.7-flash and 3.8-flash.
3. **Line items were corrupted:** the model sometimes returns line-item fields wrapped like header fields (`{"value":..., "confidence":..., "evidence":...}`). The old parser turned the description into dict text and parsed garbage quantities (for example `51.50` instead of `5`) and left unit price and amount empty. Fixed with `_plain()` in `extractor.py`, a prompt line saying line-item fields are plain values, and the regression test `test_wrapped_line_item_fields_are_unwrapped`. Commit "Unwrap line-item fields the model returns as value/confidence objects; add regression test". This is a good interview story (found by comparing evaluation results with a per-invoice diagnostic).

### Measured results so far (first full run, model `gemini-3.5-flash-lite`, 30 invoices, BEFORE the line-item fix)
Raw JSON was printed in the terminal; `docs/EVALUATION.md` and `backend/eval/results/*.json` are not committed yet. Do not copy numbers from this file into the report: regenerate with `run_eval`.
- OCR only (no key): success 100% in all variants; key-value recall digital 100%, clean scan 93.3%, noisy scan 92.7%, xlsx 100%; mean OCR confidence about 91%.
- Validation: 100% catch rate on all 8 planted error types, 0% false positives on clean data (planted errors, so this is by construction).
- Full pipeline: 0 failed files out of 100. Overall field accuracy digital 100%, xlsx 100%, clean scan 93.8%, noisy scan 92.5%. Weak fields on scans: invoice number, subtotal, tax, total. About 1 in 3 wrong scanned invoices was NOT sent to review (66.7% and 63.6% flagged), an honest weakness to report. Mean time per file about 2.3 to 3.7 s including the Gemini call.
- Line-item F1 in that run was 53.9% (digital), 48.7%, 42.6%, 90.7% (xlsx). Most of that was the wrapping bug above, so it must be remeasured.

## 7. Known weaknesses (be honest about them in the report)

- **About a third of wrong scanned invoices are not flagged for review** (see section 6). Report it and, if time allows, consider flagging any invoice whose grounded numbers fail a total check or whose OCR confidence is low.
- **OCR reads the ৳ sign as a digit** (`৳8,177.85` becomes `98,177.85`) and sometimes drops invoice numbers like `SI001490`. The grounding check then removes the values and the invoice goes to review (fails safe). Idea: try `OCR_LANGS=eng+ben` (the Bengali pack is installed in the image) and compare both runs in the report.
- Evaluation data is synthetic, two layouts only. Validation "100% caught" is by construction.
- Single shared API key, no rate limiting, no HTTPS, files on a Docker volume.
- No PDF-to-PDF / PDF-to-Excel cross-verification (the scenario text mentions it; the 7 tasks do not require it). Optional bonus: match invoices to an Excel ledger by invoice number and flag differing totals or dates.
- Spreadsheets are sent through the same LLM extraction as invoices; ledger-style sheets with many rows are not handled specially.
- Multi-invoice splitting uses an "Invoice No" regex heuristic.

## 8. What is left (in priority order)

Deadline reminder: the email arrived Tue 1 Dec 3:16 AM; submission is due about Sun 6 Dec 3:16 AM (Dhaka). Today is Sat 5 Dec, which this file earlier called the absolute latest day. Do not start optional work. If unsure, the user can ask HR (Ishmum Bhuiya, same thread) to confirm the cutoff.

User-side (needs their PC):
1. Re-run the full evaluation after the line-item fix (about 6 minutes), then validation, then write the report, then commit the results (commands in section 9). Look at the numbers and add a short hand-written failure analysis (OCR digit errors on scans, unflagged wrong scans).
2. Test a large PDF (about 1000 pages): repeat a PDF into one file, upload it, record end-to-end time and memory for the report.
3. `git add frontend/package-lock.json` (untracked) and commit it. Check the GitHub Actions tab is green.
4. Record the walkthrough video (`docs/WALKTHROUGH.md`), upload it unlisted, put the link in `README.md`.
5. Update the CV (education with result, work experience with dates; Remote Junior IT Officer at Red Network Ltd.). Email the **two references** from official addresses (academic supervisor, former HR).
6. Edit the disclosure paragraph in `PROMPTS.md` to say exactly what they did. Reply All to the assessment email with everything (repo link, portfolio, CV, video link, references).
7. After submission: rotate the Gemini key.

Claude-side (only if time allows):
1. Write the failure-analysis text for `docs/EVALUATION.md` from the real results.
2. Optional: flag low-agreement scanned invoices more aggressively; `OCR_LANGS=eng+ben` comparison for the ৳ problem; Excel cross-verification; rate limiting.
3. Optional: CI job with Postgres/pgvector service containers and a DB integration test (no longer urgent).

## 9. Useful commands

```bash
# in backend/ (sandbox or a venv)
python -m pytest tests -q
python -m eval.generate_dataset --n 60 --out ../data/generated
python -m eval.run_eval ocr|validation|full|report --data ../data/generated
# docker (user's PC)
docker compose up --build                 # everything (Ctrl+C stops ALL containers)
docker compose up -d                      # start everything in the background
docker compose ps                         # check status
docker compose up -d --force-recreate worker api   # pick up .env changes
# evaluation on the user's PC (mount folders so results survive; PowerShell)
$m = @("-v","D:\dis\data:/data","-v","D:\dis\backend\eval\results:/srv/eval/results","-v","D:\dis\docs:/out")
docker compose run --rm @m api python -m eval.run_eval ocr --data /data/eval30
docker compose run --rm @m api python -m eval.run_eval validation --data /data/eval30
docker compose run --rm @m api python -m eval.run_eval full --data /data/eval30   # about 6 min, uses Gemini
docker compose run --rm @m api python -m eval.run_eval report --out /out/EVALUATION.md
# dataset: docker compose run --rm @m api python -m eval.generate_dataset --n 30 --out /data/eval30 (`data/` is gitignored; keep it that way)
docker compose up --build postgres redis api worker
docker compose logs -f worker
docker compose down -v                    # wipe database
docker compose up --scale worker=4
```

## 10. Interview and explanation notes (the user may be asked about this project)

Be ready to explain, in plain words: why FastAPI/Python instead of NestJS; why Celery workers and page-by-page processing for 1000-page PDFs; why pgvector in the same Postgres; the grounding check
(values must appear in the document text, otherwise removed and flagged, so the system never keeps invented values); why `Decimal` and a 2-cent tolerance; how the review queue works; the measured
results and the honest failures (the ৳ OCR problem); and what was AI-assisted (see `PROMPTS.md`). The user must be able to describe and defend every part of the code they submit.
