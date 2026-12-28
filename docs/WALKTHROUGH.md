# Walkthrough video script (about 7 minutes)

Record the screen with the microphone on (Windows: Win+G, or OBS). Upload it as **Unlisted** on YouTube, or share a Drive
link with "anyone with the link", and put the link in the README. Speak in your own words; these are only prompts.

## Before recording

- `docker compose up -d` and wait until http://localhost:5173 opens.
- Generate the sample files: `docker compose run --rm api python -m eval.generate_dataset --n 6 --out /tmp/demo`, then copy
  them out with `docker compose cp api:/tmp/demo ./demo` (add `demo/` to your own notes, do not commit it).
- Prepare: one digital PDF, one scanned image, one noisy JPG, one XLSX, one corrupted file (rename a text file to `bad.pdf`),
  and one invoice whose total you will change by hand.
- Have `docs/ARCHITECTURE.md` and `docs/EVALUATION.md` open in tabs.

## Timeline

| Time | Show | Say |
|---|---|---|
| 0:00 | Title and README | What the system does: reads invoices in any format, extracts fields, checks the numbers, flags doubtful ones, searchable. |
| 0:30 | Architecture diagram in `ARCHITECTURE.md` | Browser, FastAPI, a background job thread (Redis and Celery workers optional), PostgreSQL with pgvector. Heavy work runs in the background. |
| 1:15 | Upload 5 files at once on the Documents screen | Mixed formats in one upload. Show statuses and the progress bars moving. The corrupted file is rejected or fails cleanly. |
| 2:15 | Open the digital PDF | Fields, how sure the system is per field, line items. Click a field to highlight it in the text that was read. Digital PDF used the text layer, no OCR. Show the processing history and timings. |
| 3:00 | Open the scanned image and the noisy JPG | OCR was used. Show the extracted text. Point out any field with lower confidence. |
| 3:45 | Open the XLSX | Every sheet is parsed. |
| 4:15 | Open an invoice with errors | Show the What to check list: for example the total does not match subtotal + tax. Explain the rules from the table in the docs. |
| 5:00 | Correct a value, press Save changes | Show the change history and that the problems disappear. |
| 5:30 | Failed document: Try again | Show the failed corrupted file, its error message and the Try again button. |
| 6:00 | Search screen | Keyword and filters, then a semantic search described in plain words. |
| 6:15 | My business, then a Mushak 6.3 invoice | Save the BIN. Show Safe to claim, Needs checking and At risk with their reasons, then download a month as Excel. Say it is a screening aid, not tax advice. |
| 6:30 | `EVALUATION.md` | Read the measured numbers honestly, including what failed and why (for example the ৳ symbol OCR problem). |
| 7:00 | Close | Limitations: VAT rules not yet confirmed by a professional, synthetic evaluation data, no document-to-document comparison yet. What you would do next. |

## Tips

- Keep the terminal visible once, showing `docker compose up` logs while a file is processing, to prove the background job runs.
- If something fails on camera, say what happened and show the error message; it is better than cutting it.
- Mention the AI-assisted development openly, as described in `PROMPTS.md`.
