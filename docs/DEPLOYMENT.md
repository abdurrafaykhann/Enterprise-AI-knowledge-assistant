# Deployment

**Status: not deployed.** Hosting needs accounts and credentials that only the project owner can create. What exists and has been verified is the **local containerized stack**; the hosted setup below is configuration and instructions that have **not** been run.

## Verified: run everything locally with Docker

```bash
docker compose up -d db                       # PostgreSQL + pgvector (port 5433)
docker compose --profile app up --build       # API + web: http://localhost:8080
```

This was built and smoke-tested (health, login through nginx, document list as a restricted user, RLS role in use). The first start downloads the embedding model (about a minute). Demo accounts (synthetic data, password `demo-password`): `amira@northwind.example` (admin), `ben@northwind.example`, `chloe@northwind.example`.

Optional AI keys: put `GROQ_API_KEY` and/or `GOOGLE_API_KEY` in your shell or a `.env` file next to `docker-compose.yml`. Without a key the app runs in offline extractive mode.

## Database roles (important for isolation)

Row-level security only applies to non-superuser roles that do not own the tables. Run migrations as the owner and let the API connect as `atlas_app`:

```sql
CREATE ROLE atlas_app LOGIN PASSWORD '<strong password>' NOSUPERUSER NOCREATEDB NOCREATEROLE;
GRANT CONNECT ON DATABASE <db> TO atlas_app;
-- then run `alembic upgrade head` as the owner: migration 0003 grants table privileges and enables RLS
```

`DATABASE_URL` = owner (migrations, worker, seed). `APP_DATABASE_URL` = `atlas_app` (API). If `APP_DATABASE_URL` is empty the API uses the owner connection and **RLS is bypassed** (the System health page shows this as a warning). `scripts/create_app_role.sql` has the demo version; do not ship its password.

## Hosted setup (instructions only, untested)

| Part | Suggested host | Notes |
|---|---|---|
| Database | Supabase Postgres | pgvector is available. Create the `atlas_app` role as above. Use the direct connection string for migrations. |
| API + worker | Render web service (Docker) | `render.yaml` is provided. Set `DATABASE_URL`, `APP_DATABASE_URL`, `CORS_ORIGINS`, optional AI keys. |
| Frontend | Vercel (static) | `frontend/vercel.json` rewrites `/api/*` to the API so the session cookie stays first-party. Replace the placeholder host first. |

### Open risks to check before relying on it

- **Memory:** the embedding runtime plus the API may not fit a 512 MB instance; the blueprint asks for a larger plan. Measure it.
- **File storage:** only local disk is implemented. On Render that needs a persistent disk (paid) or uploaded files vanish on redeploy while the database still references them. **S3-compatible object storage is not implemented.**
- **Streaming through a proxy:** answers stream over server-sent events. The nginx config disables buffering; verify the same through Vercel's rewrite.
- **Rate limits are per process** and the client IP is not taken from `X-Forwarded-For`; configure your proxy accordingly.
- **Free tiers** change and may sleep, limit storage or expire. Check current limits at deploy time; none are promised here.
- **Privacy:** when a hosted AI model is configured, questions and retrieved passages are sent to that provider. Free-tier terms may allow provider-side use of that data; confirm before using anything but synthetic documents. Encryption at rest depends on your host and is not provided by this application.

## Environment variables

See `.env.example`. Key ones: `DATABASE_URL`, `APP_DATABASE_URL`, `EMBEDDED_WORKER`, `STORAGE_PATH`, `CORS_ORIGINS`, `GROQ_API_KEY`, `GOOGLE_API_KEY`, `AGENT_WEBHOOK_URL`, `APP_ENV` (`production` turns on secure cookies and HSTS and disables the dev auth shortcut), `SEED_DEMO`.
