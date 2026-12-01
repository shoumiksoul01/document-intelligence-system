# CONTEXT.md: handoff for another Claude

Give this file to a new Claude session to continue the project. Read it fully before doing anything. Last updated 2 Dec 2026 (about 3:45 AM Asia/Dhaka). Check `git log` for anything newer than this file.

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
`Copy-Item`, not `cp`). Repo cloned at `D:\dis`. **Docker Desktop was NOT installed** as of 3:30 AM on 2 Dec. They were given step-by-step install instructions (check Windows 22H2 build 19045, virtualization on,
`wsl --install`, install Docker Desktop with WSL2, verify with `docker run hello-world`). They also asked about running without Docker: the native
route (Python 3.12, Node, Tesseract, Poppler on Windows; PostgreSQL + pgvector + Redis inside WSL Ubuntu; Celery with `--pool=solo`) was explained but is
untested and more work than Docker, so Docker is still recommended. They want to *see* the interface first: use the demo mode (section 5). The user is a
beginner with Docker and git, so explain each command and say what output to expect. Typos in commands happen; give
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

Work was done in a cloud sandbox with **no Docker, Postgres, Redis, FastAPI or npm install, and no internet beyond git**. So:

| Part | State |
|---|---|
| File detection, PDF/OCR/image/TIFF/XLSX/CSV processing | **Tested** (46 tests pass in the sandbox, including noisy skewed JPG OCR, mixed text/scanned PDF, corrupted files) |
| Normalization, extraction (with a fake LLM), validation, orchestration (`services.py`, in-memory store) | **Tested** |
| Dataset generator, OCR and validation eval modes | **Ran** on small datasets (12 invoices) |
| `app/main.py` API, `app/db/repo.py`, Celery worker | **Written, only syntax-checked. Never run.** Expect a few first-run bugs |
| `tests/test_api.py` | Written, skipped in the sandbox (needs fastapi); **never run**. CI should run it |
| `tests/test_live_api.py` | Written, never run (needs the live stack and a Gemini key) |
| Frontend | Parses and bundles with esbuild; **never opened in a browser**, `npm install` never run |
| GeminiClient and the `full` eval | **Never run** (no key or network in the sandbox) |
| CI workflow | Written, never run. Check the GitHub Actions tab |
| Docker images | **Never built** |

Test status in the sandbox: `46 passed, 2 skipped` (the skipped files need fastapi/httpx).

**First GitHub Actions run (user pasted the log):** `58 passed, 5 skipped, 3 errors`. So `test_api.py` (12 tests, fake repository) **ran and passed in CI**; the 5 skipped
are the live tests; the 3 errors were a test-fixture bug (newer pandas needs `sheet_name=` as a keyword in `to_excel`), fixed in commit "Fix test fixture for newer pandas". The next CI run should be
green; confirm in the Actions tab. `repo.py` (real SQL), the worker and Gemini are still untested against real services.

Likely first-run failure points to check first:
1. pgvector with psycopg: `repo.save_chunks` and `semantic_search` pass Python lists to a `vector` column (`register_vector` is used). If it errors, wrap with `pgvector.Vector` or numpy arrays.
2. `docker compose up --build` sizes and timing (CPU-only torch is installed first in `backend/Dockerfile`).
3. The `google-genai` call shape in `llm.py` and the model name in `.env` (`GEMINI_MODEL`); the key format may differ.
4. `repo.search_invoices` SQL (DISTINCT + joins) and `GET /invoices` parameters.
5. CORS: frontend origin `http://localhost:5173`, set via `CORS_ORIGINS`.
6. Sync DB calls inside `async def upload_documents` (main.py) block the event loop; fine for the assessment, note it.
7. `docker-compose.yml` mounts `schema.sql` into the Postgres init directory; it only runs on an empty volume (`docker compose down -v` to re-run it).

## 7. Known weaknesses (be honest about them in the report)

- **OCR reads the ৳ sign as a digit** (`৳8,177.85` becomes `98,177.85`) and sometimes drops invoice numbers like `SI001490`. The grounding check then removes the values and the invoice goes to review (fails safe). Idea: try `OCR_LANGS=eng+ben` (the Bengali pack is installed in the image) and compare both runs in the report.
- Evaluation data is synthetic, two layouts only. Validation "100% caught" is by construction.
- Single shared API key, no rate limiting, no HTTPS, files on a Docker volume.
- No PDF-to-PDF / PDF-to-Excel cross-verification (the scenario text mentions it; the 7 tasks do not require it). Optional bonus: match invoices to an Excel ledger by invoice number and flag differing totals or dates.
- Spreadsheets are sent through the same LLM extraction as invoices; ledger-style sheets with many rows are not handled specially.
- Multi-invoice splitting uses an "Invoice No" regex heuristic.

## 8. What is left (in priority order)

User-side (needs their PC; the sandbox cannot do these):
1. `git pull` in `D:\dis`; install **Docker Desktop**; `Copy-Item .env.example .env` is already done (API_KEY without spaces, GEMINI_API_KEY set); `docker compose up --build`; open http://localhost:5173 and http://localhost:8000/docs.
2. Paste any build or runtime errors to Claude; fix, push, `git pull`.
3. Run `docker compose run --rm api python -m pytest tests -q`, then the live test (see README).
4. Run the evaluation (README "Evaluation"), commit `docs/EVALUATION.md` and `backend/eval/results/*.json`. Optionally also a run with `OCR_LANGS=eng+ben`.
5. Test a large PDF (about 1000 pages; generate by repeating a PDF) and record the end-to-end time for the report.
6. Record the walkthrough video (`docs/WALKTHROUGH.md`), upload unlisted, put the link in `README.md`.
7. Update the CV (education with result, work experience with dates; Remote Junior IT Officer at Red Network Ltd.). Email the **two references** early (academic supervisor, former HR) from official addresses.
8. Edit the disclosure paragraph in `PROMPTS.md` to say exactly what they did. Reply All to the assessment email with everything.

Claude-side:
0. **Highest value, needs no Docker on the user's PC:** add a CI job with GitHub service containers (`pgvector/pgvector:pg16`, `redis:7`) and a `tests/test_db_integration.py`
   (skipped unless `DATABASE_URL` and `ALLOW_DB_RESET=1` are set) that applies `schema.sql`, runs `services.process_document` with the real `repo`, a fake LLM and a deterministic fake
   embedder (bag-of-words hashed to 384 dims), and exercises keyword search, `semantic_search`, corrections, duplicates, reprocess, cascade delete, plus an API test through `TestClient` with `enqueue`
   patched to run synchronously. This would validate `repo.py` and `schema.sql` before the user ever runs Docker. (The earlier sandbox has Postgres 16 server binaries and `pg_ctlcluster` but no pgvector extension and no psycopg, and no
   network for pip, so it cannot run this itself.)
1. Fix first-run bugs. 2. Write the failure analysis section after seeing real eval output (`docs/EVALUATION.md` is generated; add a short hand-written analysis below the generated tables, or extend `write_report`). 3. Check the CI run and fix. 4. Optional: the Excel cross-verification bonus; improve OCR for ৳; load-test with many files; add rate limiting.

## 9. Useful commands

```bash
# in backend/ (sandbox or a venv)
python -m pytest tests -q
python -m eval.generate_dataset --n 60 --out ../data/generated
python -m eval.run_eval ocr|validation|full|report --data ../data/generated
# docker (user's PC)
docker compose up --build                 # everything
docker compose up --build postgres redis api worker
docker compose logs -f worker
docker compose down -v                    # wipe database
docker compose up --scale worker=4
```

## 10. Interview and explanation notes (the user may be asked about this project)

Be ready to explain, in plain words: why FastAPI/Python instead of NestJS; why Celery workers and page-by-page processing for 1000-page PDFs; why pgvector in the same Postgres; the grounding check
(values must appear in the document text, otherwise removed and flagged, so the system never keeps invented values); why `Decimal` and a 2-cent tolerance; how the review queue works; the measured
results and the honest failures (the ৳ OCR problem); and what was AI-assisted (see `PROMPTS.md`). The user must be able to describe and defend every part of the code they submit.
