# Atlas: an enterprise knowledge assistant

Built by **Abdul Rafay Khan**, AI Engineer: [portfolio](https://abdul-rafay-khan-portfolio.khann-rafay04.workers.dev) · [case study](https://abdul-rafay-khan-portfolio.khann-rafay04.workers.dev/work/atlas-knowledge-assistant)

Ask questions about your company's documents and get answers **with the source for every claim**. If the documents don't say, Atlas tells you so instead of guessing. What you can find depends on what you are allowed to read, and that is enforced inside the database query, not just in the UI.

All demo data is **synthetic** (a fictional company, *Northwind Freight*). No real documents or customer data are included.

![Answer with sources and a highlighted PDF preview](docs/screenshots/03-answer-sources-preview.png)

| Command center | Administration |
|---|---|
| ![Command center](docs/screenshots/06-command-center.png) | ![Admin analytics](docs/screenshots/07-admin-analytics.png) |

More: [library](docs/screenshots/05-library.png) · [not found](docs/screenshots/04-not-found.png) · [agent](docs/screenshots/09-agent.png) · [system health](docs/screenshots/08-system-health.png) · [dark mode](docs/screenshots/10-dark-answer.png) · [mobile](docs/screenshots/11-mobile.png)

## What it does

- **Knowledge base:** upload PDF, DOCX, TXT, Markdown and CSV into collections; tags, versions, duplicate detection, re-index, delete, visible processing progress and typed failures.
- **Ingestion pipeline:** type detection from content, text extraction with real PDF page numbers, cleaning, configurable chunking, local embeddings, one-transaction indexing.
- **Retrieval:** hybrid vector + keyword search fused with RRF, metadata filters, relevance gate that abstains without calling a model.
- **Grounded answers:** numbered sources, inline citations validated in code, support label (*supported / partly supported / not found / not verified*), streaming.
- **Source Explorer:** excerpt, relevance details, and a PDF page preview with the cited text highlighted.
- **Conversations:** history, search, follow-up questions, suggested questions, feedback.
- **Agent (off by default):** search, summarize, compare, extract with verification, internal reports, and a notification that **only an administrator can approve**. Every call is logged.
- **Access control:** sessions with CSRF protection, admin/employee roles, collection- and document-level sharing, organization isolation with Postgres row-level security.
- **Administration:** analytics with accurate numbers, processing errors, audit log, members, limits, retention, system health.

## Status: what is real, what is not

| Area | Status |
|---|---|
| Everything above | **Implemented and tested** (196 backend tests, 9 browser end-to-end tests) |
| Runs with **no credentials** | Yes. Without an AI key it uses an *offline extractive* mode that quotes passages (see limits) |
| Answers written by a language model (Groq / Gemini) | **Verified live** with both providers, including streaming and automatic fallback. Needs your API key (`.env`). Automated tests use a scripted model, not the live API |
| Agent planning (the model choosing tools) | **Verified live** (search, extract, report, compare, and an approval-gated notification). Needs your API key |
| Delivering approved notifications | **Needs `AGENT_WEBHOOK_URL`.** Without it approvals are recorded as "not delivered" |
| Hosted deployment | **Live** (free, read-only demo): https://atlas-knowledge-assistant.vercel.app on Vercel + Supabase; see [DEPLOYMENT](docs/DEPLOYMENT.md) for what differs (hosted embeddings, bundled demo files, no uploads) |
| Local Docker stack | **Verified** |
| Object storage (S3-compatible) | **Not implemented**; local disk only |
| OCR for scanned PDFs, `.pptx` / `.xlsx`, SSO, SharePoint/Drive connectors | Out of scope; scanned PDFs are rejected with a clear error |
| Password reset by email | Not implemented (administrators set initial passwords) |

### Honest limits

- With a live model, 17 of 17 questions that the documents answer were answered correctly (my own reading) and 8 of 8 unrelated questions were declined; small synthetic set, results vary run to run ([answers](backend/eval/results/answers.json)). The model sometimes adds small embellishments beyond the source, so check the citation before acting.
- A malicious or simply wrong *document* is still treated as a source. Instructions hidden in documents were not obeyed in testing, but the app cannot know a document is false; only administrators can upload.
- The keyless offline mode only **quotes** and can miss answers (an example is in [EXAMPLE_CONVERSATIONS](docs/EXAMPLE_CONVERSATIONS.md)). It is a fallback, not the intended experience.
- Retrieval on a small synthetic benchmark (17 questions): the local model scores recall@1 = 0.76, and Google's hosted embeddings used by the live demo score 0.94 (recall@3 = 1.00 for both). The relevance gate declines about 6 of 8 unrelated questions up front and relies on the model's own "not found" for the rest. Small sample. See `backend/eval/results/`.
- "Private" is not claimed: when a hosted AI model is configured, questions and retrieved passages are sent to that provider. Encryption at rest depends on your host, not on this app.
- Rate limits are per process. See [DEPLOYMENT](docs/DEPLOYMENT.md) for the open risks and [FOLLOW_UPS](docs/FOLLOW_UPS.md) for review notes from every phase.

## Try it

**Live demo:** https://atlas-knowledge-assistant.vercel.app (read-only). Sign in as `ben@northwind.example`, `chloe@northwind.example` or `amira@northwind.example`, password `demo-password`. It uses free AI quotas, so it may occasionally be slow or unavailable.

## Run it locally

Needs Docker Desktop. Everything below is verified.

```bash
docker compose up -d db                      # PostgreSQL + pgvector on port 5433
docker compose --profile app up --build      # whole product at http://localhost:8080
```

Demo accounts (synthetic workspace, password `demo-password`): `amira@northwind.example` (admin), `ben@northwind.example` (employee), `chloe@northwind.example` (employee, can read the Contracts collection).

Try: sign in as **Ben**, ask "How many days a week can I work from home?", open the source. Then ask "What is the liability cap with Harbor Parts?": Ben gets "not found" because he cannot read the contracts. Sign in as **Amira**, share *Contracts* with Ben in the Library, and ask again.

AI answers: put `GROQ_API_KEY` and/or `GOOGLE_API_KEY` in a `.env` file at the repository root (it is git-ignored; the app and docker compose both read it). Without a key the app runs in offline mode.

### Develop

```bash
cd backend && uv sync && uv run alembic upgrade head && uv run python -m app.seed
EMBEDDED_WORKER=true uv run uvicorn app.main:app --port 8010
cd frontend && npm install && npm run dev      # http://localhost:5180
```

### Test

```bash
cd backend && uv run pytest                    # needs the db container
cd backend && uv run pytest -m slow            # real embedding model
cd frontend && npm run e2e                     # real stack in Chrome (resets the scratch DB atlas_test)
```

### Landing page

`/` is a cinematic 3D landing page (React Three Fiber, GSAP, Lenis): the camera flies down a tunnel of floating documents while a GPU ink simulation follows your cursor. Four chapters (citations, per-person permissions, semantic search, agent approval) drive the 3D scene: hover a citation and its documents ignite, switch person and the restricted documents lock, approve the agent and the gate opens. The earlier, lighter design is kept at `/draft`. Sign-in lives at `/signin`. Reduced-motion and no-WebGL visitors get a plain, fully readable page; weak GPUs get fewer cards and no post-processing (`?q=low|mid|high`, `?scene=0`).

## Stack

FastAPI · PostgreSQL + pgvector (HNSW, tsvector, row-level security) · SQLAlchemy/Alembic · local ONNX embeddings (bge-small via fastembed) · Groq/Gemini over plain HTTPS · React + TypeScript + Vite · Playwright · Docker. No LangChain, Redis or separate vector database, on purpose; see [ARCHITECTURE](docs/ARCHITECTURE.md) for why.

## Docs

[Architecture](docs/ARCHITECTURE.md) · [Case study](docs/CASE_STUDY.md) · [Testing](docs/TESTING.md) · [Deployment](docs/DEPLOYMENT.md) · [Example conversations](docs/EXAMPLE_CONVERSATIONS.md) · [Review notes](docs/FOLLOW_UPS.md) · [Original proposal](docs/PROPOSAL.md)
