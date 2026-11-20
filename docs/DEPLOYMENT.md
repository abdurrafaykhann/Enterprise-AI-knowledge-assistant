# Deployment

**Status: not deployed.** Hosting needs accounts that only the project owner can create. What is verified is the local containerized stack (see below). Everything under "Free hosting" is configuration and instructions that have **not** been run; check the "Unverified" notes before relying on it.

## Verified: run everything locally with Docker

```bash
docker compose up -d db                       # PostgreSQL + pgvector (port 5433)
docker compose --profile app up --build       # API + web: http://localhost:8080
```

Built and smoke-tested earlier (health, login through nginx, restricted-role database access, live model answering with keys from `.env`). The first start downloads the embedding model (about a minute). Demo accounts (synthetic data, password `demo-password`): `amira@northwind.example` (admin), `ben@northwind.example`, `chloe@northwind.example`.

Keep Docker Desktop running while you work: on this Windows machine it has repeatedly failed to restart after being closed (leftover socket files in `%LOCALAPPDATA%\Docker\run` that Windows would not delete). Quitting Docker Desktop fully and rebooting usually clears it.

## LIVE: free hosting on Vercel + Supabase

**Live demo: https://atlas-knowledge-assistant.vercel.app** (public, read-only, synthetic data). Demo accounts are listed on the login page; the password is `demo-password`.

Hugging Face Docker Spaces turned out to require a paid plan, so the free path is **Vercel** (static frontend + one Python function) with **Supabase** (free Postgres + pgvector). No card and no GitHub were used. Free-tier terms change; check current limits.

### What is different in the hosted demo (and why)

A serverless function cannot run a background worker, a local embedding model, or keep files on disk. So the hosted demo:

- is **read-only** (`DEMO_READONLY`): uploads, sharing, members, settings and password changes return 403;
- embeds text with **Google's hosted embeddings** (`gemini-embedding-001`, 384 dimensions) instead of the local ONNX model. On the synthetic benchmark this retrieved better (recall@1 0.94 vs 0.76), see `backend/eval/results/retrieval_gemini.json`;
- ships the seeded demo documents **inside the deployment** (`demo_storage/`, about 65 KB) so previews work;
- opens a database connection per request (`DB_NULL_POOL`) through Supabase's session pooler;
- gets only the **restricted** database role (`APP_DATABASE_URL`) and the AI keys. The database owner credentials never go to Vercel.

### Verified on the live site
Sign-in, a cited live answer in about 3 seconds, progressive streaming through Vercel, the PDF preview with highlights from bundled storage, per-user visibility (Chloe 6 documents, Ben 4, Amira 7), Ben getting "not found" for contracts, the agent, analytics, admin health with row-level security **enforced**, and the read-only guard. No console errors in Chrome.

### Redeploy after a change
```bash
python scripts/build_vercel_bundle.py      # builds the frontend and assembles .vercel-stage/
cd .vercel-stage && vercel deploy --prod
```
`.vercel-stage/` is git-ignored. To rebuild the demo data: seed with `EMBEDDER=gemini` and `STORAGE_PATH=.vercel-stage/demo_storage` against the Supabase **owner** URL (see `deploy/supabase/setup.sql` for the database setup), then rebuild and redeploy so the bundled files match the database.

### Supabase setup (done)
`deploy/supabase/setup.sql` is the exact script: `vector`/`pg_trgm` in the `public` schema, roles `atlas_owner` (migrations) and `atlas_app` (the API), then `alembic upgrade head` as the owner. Connection strings use the **session pooler**.

### Limits to know
- **It spends your free AI quotas.** Anyone can use the public demo, which calls Groq and Gemini with your keys. Per-user rate limits and a 200-questions-per-day organization cap are on, but a free key can still run out. Rotate the keys or take the project down if needed.
- Visitors cannot upload (read-only), so durable file storage is still **not implemented**; a real deployment needs it.
- Rate limits are per function instance.
- Free Supabase projects pause after inactivity; Vercel and Supabase free-tier terms may change.
- The shared demo accounts are public by design. Nothing sensitive may ever be put in this deployment.

## Other hosting options (not used, untested here)

- **Single container:** the root `Dockerfile` builds one image (API + UI) and was run locally. Hugging Face Docker Spaces now need a paid plan, so it is only useful where you already have Docker hosting.
- **Paid Render blueprint** (`render.yaml`) was never run.

### Paid alternative

`render.yaml` is a blueprint for a paid Render web service with a persistent disk. It has not been run either.

## Database roles (important for isolation)

Row-level security only applies to non-superuser roles that do not own the tables. Run migrations as the owner and let the API connect as `atlas_app`. If `APP_DATABASE_URL` is empty the API uses the owner connection and **RLS is bypassed** (System health shows a warning; application checks still apply). `scripts/create_app_role.sql` is the demo version; do not ship its password.

## Privacy

When a hosted AI model is configured, questions and retrieved passages are sent to that provider. Free-tier terms may allow provider-side use of that data; use synthetic documents only. Encryption at rest depends on your host and is not provided by this application.

## Environment variables

See `.env.example`. Key ones: `DATABASE_URL`, `APP_DATABASE_URL`, `EMBEDDED_WORKER`, `STORAGE_PATH`, `CORS_ORIGINS`, `GROQ_API_KEY`, `GOOGLE_API_KEY`, `AGENT_WEBHOOK_URL`, `APP_ENV` (`production` turns on secure cookies and HSTS and disables the dev auth shortcut), `SEED_DEMO`, `SEED_RESET`, `SEED_ENABLE_AGENT`, `DEMO_READONLY`, `SERVE_FRONTEND`, `FRONTEND_DIR`, `PORT`.
