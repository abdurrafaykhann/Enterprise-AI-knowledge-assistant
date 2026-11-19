# Deployment

**Status: not deployed.** Hosting needs accounts that only the project owner can create. What is verified is the local containerized stack (see below). Everything under "Free hosting" is configuration and instructions that have **not** been run; check the "Unverified" notes before relying on it.

## Verified: run everything locally with Docker

```bash
docker compose up -d db                       # PostgreSQL + pgvector (port 5433)
docker compose --profile app up --build       # API + web: http://localhost:8080
```

Built and smoke-tested earlier (health, login through nginx, restricted-role database access, live model answering with keys from `.env`). The first start downloads the embedding model (about a minute). Demo accounts (synthetic data, password `demo-password`): `amira@northwind.example` (admin), `ben@northwind.example`, `chloe@northwind.example`.

Keep Docker Desktop running while you work: on this Windows machine it has repeatedly failed to restart after being closed (leftover socket files in `%LOCALAPPDATA%\Docker\run` that Windows would not delete). Quitting Docker Desktop fully and rebooting usually clears it.

## Free hosting (no card, no paid plan)

Three free pieces, none of which needs a paid instance. Free-tier terms change: confirm limits at signup.

| Part | Host | Why |
|---|---|---|
| Database | Supabase (free project) | Postgres with pgvector |
| App (API + worker + UI in one container) | Hugging Face Space, Docker SDK | Free CPU Space with enough RAM for the embedding model; no card |
| (Optional) separate frontend | Vercel hobby | Not needed: the container already serves the UI |

The root `Dockerfile` builds **one image**: the API serves the built frontend, so there is no CORS or cross-site cookie problem. Set `DEMO_READONLY=true` for a public demo (it blocks uploads, sharing, members, settings and password changes, and shows a "Public demo · read-only" pill) because the demo password is public.

### 1. Database (Supabase): DONE and verified

Already set up on the free project for `ar6417402@gmail.com`: extensions, the two roles, migrations at revision 0003, and the synthetic demo organization seeded. `deploy/supabase/setup.sql` is the exact script, in case you need to repeat it on another project. The connection strings are in the git-ignored `.env` as `SUPABASE_OWNER_URL` and `SUPABASE_APP_URL` (session pooler, port 5432).

Verified against it (running the real backend and frontend build against Supabase): migrations apply; 15 row-level-security policies; the restricted role sees no rows without an organization context and cannot write without one; vector search works; Supabase's `anon`/`authenticated` Data API roles have no access to the tables; sign-in, live answers, permissions (employee cannot read the contracts), the read-only guard and the agent all work; System health shows row-level security **enforced**.

### 2. App (Hugging Face Space)

1. Create a new Space, SDK **Docker**, visibility as you like.
2. In the Space's Settings → Variables and secrets, add as **secrets**:
   - `DATABASE_URL` = the value of `SUPABASE_OWNER_URL` in your `.env` (owner role `atlas_owner`; migrations, worker, seed)
   - `APP_DATABASE_URL` = the value of `SUPABASE_APP_URL` in your `.env` (role `atlas_app`; the API, row-level security applies)
   - `GROQ_API_KEY` and/or `GOOGLE_API_KEY`
   and as **variables**: `DEMO_READONLY=true`, `SEED_DEMO=true`, `SEED_RESET=true`, `SEED_ENABLE_AGENT=true`, `CORS_ORIGINS=https://<your-space>.hf.space`, `APP_ENV=production`.
3. Push the code. A Space is its own git repo whose root `README.md` carries the Space settings, so use a throwaway clone:
   ```bash
   git clone <your repo url> atlas-space && cd atlas-space
   cp deploy/huggingface/SPACE_README.md README.md
   git add -A && git commit -m "Space config"
   git remote add space https://huggingface.co/spaces/<you>/<space-name>
   git push space HEAD:main
   ```
4. Watch the build log. First start downloads the embedding model and seeds the synthetic workspace (a minute or two). Then open the Space URL and check `/api/health` shows `"llm_mode":"live"` and `"demo_readonly":true`.

### Unverified (read before you rely on it)

- **Verified locally:** the root `Dockerfile` builds, and the image was run exactly as a Space would run it (production mode, restricted database role, `DEMO_READONLY`, `SEED_RESET`, keys from `.env`; no `.env` inside the image). Checked: the app and client-side routes are served, the page CSP lets the app, PDF preview and fonts work in real Chrome with no violations, the API keeps the strict CSP, uploads/settings/password changes return 403, live answers and agent tools work, and path traversal returns no files. **Not verified:** the Hugging Face side (the Space build on their infrastructure and its proxy behavior). The Supabase side is verified (see step 1).
- **Files do not persist.** A Space's disk is wiped on restart or sleep. That is why the Space variables include `SEED_RESET=true`: on every start the synthetic demo organization is deleted and rebuilt (documents re-ingested, files recreated), so rows and files always match. The cost is that conversations, feedback and analytics from earlier visits disappear on each restart, and a rebuild adds roughly a minute of start-up. Only use `SEED_RESET` on a database that holds nothing but the demo. A real deployment needs durable object storage, which is **not implemented**.
- Free Spaces sleep when idle and cold-start slowly; free Supabase projects pause after inactivity. Check current limits.
- Streaming answers use server-sent events; check they are not buffered by the Space's proxy.
- Rate limits are per process, and the client address is not taken from `X-Forwarded-For`.

### Paid alternative

`render.yaml` is a blueprint for a paid Render web service with a persistent disk. It has not been run either.

## Database roles (important for isolation)

Row-level security only applies to non-superuser roles that do not own the tables. Run migrations as the owner and let the API connect as `atlas_app`. If `APP_DATABASE_URL` is empty the API uses the owner connection and **RLS is bypassed** (System health shows a warning; application checks still apply). `scripts/create_app_role.sql` is the demo version; do not ship its password.

## Privacy

When a hosted AI model is configured, questions and retrieved passages are sent to that provider. Free-tier terms may allow provider-side use of that data; use synthetic documents only. Encryption at rest depends on your host and is not provided by this application.

## Environment variables

See `.env.example`. Key ones: `DATABASE_URL`, `APP_DATABASE_URL`, `EMBEDDED_WORKER`, `STORAGE_PATH`, `CORS_ORIGINS`, `GROQ_API_KEY`, `GOOGLE_API_KEY`, `AGENT_WEBHOOK_URL`, `APP_ENV` (`production` turns on secure cookies and HSTS and disables the dev auth shortcut), `SEED_DEMO`, `SEED_RESET`, `SEED_ENABLE_AGENT`, `DEMO_READONLY`, `SERVE_FRONTEND`, `FRONTEND_DIR`, `PORT`.
