# Deploying on free tiers

Free tiers change often. Check each provider's current limits before you rely on them. This setup has been run end to
end on Neon (database), Render (API) and Vercel (frontend): a PDF invoice was uploaded, read, validated and approved,
and a search by meaning found it. See "Reference deployment" at the end for the exact settings.

The default ("lite") setup needs three things:

| Part | What | Free option |
|---|---|---|
| Database | PostgreSQL with the `vector` extension | Neon or Supabase |
| API | One Docker container (jobs run inside it, embeddings come from Gemini) | A host with at least 512 MB that runs Docker images, for example Render or Koyeb |
| Frontend | Static files | Vercel, Netlify or Cloudflare Pages |

No Redis, Celery worker or PyTorch is needed.

## 1. Database

1. Create a project on Neon (or Supabase) and copy the connection string.
2. Change the start to `postgresql+psycopg://` and keep `?sslmode=require`:
   `postgresql+psycopg://USER:PASSWORD@HOST/DBNAME?sslmode=require`
   Use the **direct** host (the one without `-pooler` in its name) and remove `channel_binding=require` if Neon added
   it. The pooled connection can break prepared statements.
3. Nothing else: on start the API creates the tables and the `vector` extension by itself (`app/db/init.py`).

## 2. API container

Create a web service from this repository using the Dockerfile in `backend/` (root directory `backend`). Set:

| Variable | Value |
|---|---|
| `DATABASE_URL` | The string from step 1 |
| `SECRET_KEY` | Optional. Leave unset: the app creates its own signing secret and keeps it in the database |
| `GEMINI_API_KEY` | Your key (use a new one, not one that was ever pasted in a chat) |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` |
| `STORAGE_DIR` | `/tmp/storage` (or a mounted disk if the host offers one) |
| `STORAGE_S3_BUCKET`, `STORAGE_S3_ENDPOINT`, `STORAGE_S3_REGION`, `STORAGE_S3_ACCESS_KEY_ID`, `STORAGE_S3_SECRET_ACCESS_KEY` | Optional, but needed to keep uploaded files across restarts. A private bucket on any S3-compatible service, for example Neon Object Storage |
| `MAX_UPLOAD_MB` | `10` to `20` on a 512 MB host |
| `CORS_ORIGINS` | The URL of your frontend, for example `https://yourproject.vercel.app` |
| `JOBS_MODE` / `EMBEDDINGS_PROVIDER` | Leave unset (the defaults are `inline` and `gemini`) |

The container listens on the `PORT` the host provides. The health check path is `/health`.

## 3. Frontend

On Vercel, Netlify or Cloudflare Pages: root directory `frontend`, build command `npm run build`, output `dist`, and set
`VITE_API_URL` to the API's public URL (set it before the build, because it is baked in at build time).
Do **not** set `VITE_MOCK`. People create an account on the sign-in screen; the session token is kept only in the browser tab (`sessionStorage`), not in the site's files.

For a link with sample data and no backend, build with `npx vite build --mode demo` instead.

## What to expect on a free host

- **Sleeping:** many free services stop after some idle time and take a while to wake up. A document being processed
  when that happens is put back in the queue on the next start.
- **Temporary disk:** without the `STORAGE_S3_*` settings, uploaded files are lost on restart. A document that was waiting then fails with a "file missing"
  error and has to be uploaded again. Results already saved in the database are kept.
- **Memory:** one document is processed at a time. Very large scanned PDFs may still run out of memory on 512 MB;
  keep `MAX_UPLOAD_MB` low or use a host with more RAM.
- **Embeddings use the Gemini API,** so each uploaded document also uses some of your Gemini quota.
- **Changing the embedding size** (for example from the old 384 to 768) clears the stored search chunks at startup.
  Re-process the documents to rebuild semantic search.
- **Open sign-up:** anyone with the link can create an account and upload, and every upload uses Gemini quota. The caps are `MAX_DOCS_PER_USER` (30), `MAX_UPLOADS_PER_DAY` (300 across all accounts) and `MAX_FILES_PER_REQUEST` (10), plus rate limits on sign-up, login and semantic search. Lower them if you share the link widely.
- **Accounts are created in the database:** the first start after upgrading adds the `users` table and `documents.owner_id` automatically. Documents uploaded before accounts existed have no owner and are no longer shown.

## Reference deployment

This is what was actually used and checked:

| Part | Service | Settings |
|---|---|---|
| Database | Neon (free, Singapore) | One project, default branch, direct connection string |
| API | Render free web service (Docker, Singapore, 512 MB) | Root directory `backend/`, health check `/health` |
| Frontend | Vercel (Hobby) | Root directory `frontend`, preset Vite, `VITE_API_URL` set to the Render URL |

Order that works: database first, then the API (the schema is created on its first start), then the frontend with
`VITE_API_URL`, and last set `CORS_ORIGINS` on the API to the frontend's URL and redeploy it.

Checked after deploying: `/health` returns `{"status":"ok"}`; sign-up, login, a wrong password (401) and a duplicate
email (409) behave as expected; requests without a token, or with the retired `X-API-Key`, get 401; a digital PDF invoice
is read with every field matching and is approved; a search by meaning ("protective equipment") finds it. With two
accounts, the second sees an empty list, empty stats and empty search results, and gets 404 on the first account's
document, pages, invoices and reprocess routes.

Things that came up:
- On Render, a wrong root directory fails the build with "no such file: Dockerfile". Set it to `backend/`.
- Vercel only lists repositories its GitHub app can see. Add this repository under the app's permissions on GitHub.
- The first request after the API has been idle takes around 50 seconds (the free instance is waking up).
- Google's API sometimes answers 503 when overloaded. Calls now retry up to five times with a growing, jittered wait,
  and do not retry errors that cannot recover (for example a rejected key).

## More capacity

Run the Celery overlay on a bigger machine or VM:

```bash
docker compose -f docker-compose.yml -f docker-compose.celery.yml up --build --scale worker=4
```
