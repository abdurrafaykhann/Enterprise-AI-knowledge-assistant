# Enterprise AI Knowledge Assistant: Architecture Proposal (Phases 1 and 2)

Status: **this was the Phase 1-2 proposal and has since been implemented (Phases 3-10). The README holds the current, tested status; where they differ, the README wins. Two decisions changed along the way: the frontend uses plain CSS design tokens instead of Tailwind, and object storage (S3-compatible) was not built.** Working name: *Atlas* (rename freely).
Date: 2026-11-15.

## 0. How to read the status labels

| Label | Meaning |
|---|---|
| **Implemented** | Exists in the repo and was run. Right now this is **nothing** for this project. |
| **Planned** | Will be built and works with no paid or external account. |
| **Needs credentials** | Needs an API key or hosted account. Has an offline fallback or is clearly marked as unavailable without it. |

---

## Phase 1: Environment audit

### 1.1 Machine

| Item | Finding | Impact |
|---|---|---|
| OS / RAM / disk | Windows 11, **8 GB RAM**, ~44 GB free | Rules out running torch in both API and worker. Pick a light embedding runtime. |
| Node | v22.23.1, npm 10.9.8 (no pnpm) | Fine for React/TypeScript. Use npm. |
| Python | 3.13.5 (PATH) plus a 3.12 pip; `uv` available | Use `uv` with a pinned Python version. Check wheel support for 3.13 early; fall back to 3.12 if an ML wheel is missing. |
| Git | 2.49 | `portfolio-projects` is **not** a git repo. The new project gets its own repo. |
| PostgreSQL | v17 service **running locally**, but **`pgvector` is not installed** (no `vector.control`) | Cannot use the local Postgres for vector search as is. |
| Docker | CLI 29.7 installed, **daemon not running** | Start Docker Desktop, then use the `pgvector/pgvector` image (the way DocSense did). This is the lowest-effort path. |
| Redis | Not installed | Avoid needing it (see 2.3). |
| Connected tooling | Supabase, Vercel and Render MCP servers are available. GitHub MCP currently fails auth. | Supabase offers hosted Postgres with pgvector for the public demo. |

### 1.2 Existing portfolio projects

| Folder | What it is | Relevance |
|---|---|---|
| `docsense` | Invoice/receipt intelligence. Django + DRF, Celery, Redis, pgvector, React/Vite/Tailwind, LangGraph agent, Groq + Gemini, MiniLM, RRF + cross-encoder, workspaces. | **Closest overlap.** It already shows cited RAG, abstention and a whitelisted agent. Project 02 must not look like a re-skin. |
| `docsense-old-copy` | Older copy of the above | Ignore. Candidate for deletion by you. |
| `whatsapp-agent` | Bakery WhatsApp agent. FastAPI, SQLAlchemy/Alembic, LangGraph, Postgres, Redis, React dashboard. | Shows FastAPI and agent tooling. |
| `mgm-homes`, `mgm-homes-v2`, `starteq-*` | Static marketing sites | Not relevant. |
| `roman-urdu-classifier`, `kaggle_results` | ML work | Not relevant. |

I did **not** open any `.env` file. I only read `.env.example` files and READMEs.

### 1.3 Consequences for this project

1. **No existing codebase to extend.** Greenfield, in a new sibling folder `knowledge-assistant/` with its own git repo.
2. **Differentiate from DocSense.** DocSense is *document extraction plus Q&A for one workspace*. This project is *a multi-tenant enterprise knowledge platform*: org isolation, per-document and per-collection ACLs enforced inside retrieval, versioning, an approval-gated agent, admin analytics. The security and permission model is the centerpiece.
3. **Reuse ideas, not code.** RRF fusion, abstain-before-calling-the-LLM and the Fake LLM test seam worked in DocSense and carry over as patterns.
4. **Local infra decision needed:** Docker Desktop for Postgres+pgvector (recommended), or building pgvector for Windows Postgres 17 (fragile).

---

## Phase 2: Product specification and technical architecture

### 2.1 Recommended stack (with reasons)

| Concern | Choice | Why this, and what I rejected |
|---|---|---|
| Backend | **FastAPI** (Python 3.12/3.13), Pydantic v2, SQLAlchemy 2 + Alembic | Async SSE streaming is natural. Python owns the document/AI ecosystem. Typed schemas generate the frontend API types. *Django* was used in DocSense and brings an admin I would not use here. |
| Database | **PostgreSQL 16+ with pgvector** | One datastore for relational data, ACLs, vectors and full-text. Permission filters become plain SQL `WHERE` clauses next to the vector search. A separate vector DB (Qdrant, Pinecone) would force syncing ACLs across two systems, which is exactly where leaks happen. Scale target (tens of thousands of chunks) is far inside pgvector's comfort zone. |
| Keyword search | Postgres `tsvector` + GIN (`pg_trgm` optional) | Hybrid retrieval with no extra service. |
| Fusion / rerank | Reciprocal Rank Fusion in SQL/Python. Optional small cross-encoder rerank behind a flag. | RRF is simple and robust. Rerank only if the eval set shows a gain, because it costs RAM. |
| Embeddings | **Local ONNX embeddings via `fastembed`** (e.g. `bge-small-en-v1.5`, 384-d) behind an `Embedder` interface. Optional hosted embedder (Gemini or OpenAI). | Needs no key, runs on 8 GB RAM without torch, deterministic for tests. The interface lets a hosted model be swapped in. Dimensions are stored per index so a model change is a re-index, not a silent mismatch. |
| LLM | Thin `LLMClient` interface over **direct provider SDKs**: Groq primary, Gemini fallback, `FakeLLM` for tests | The RAG path is a fixed pipeline, so a framework adds indirection without value. Streaming, retries and fallback are about 150 lines I control and can test. |
| Agent | **Hand-written tool loop** with a tool registry, per-tool permission policy and an approval gate. **Alternative: LangGraph** for checkpointed human-in-the-loop interrupts. | I used LangGraph in two projects already. The loop here is small, and an explicit state machine is easier to audit for security. I will use LangGraph only if you prefer it for portfolio breadth. *Your call, see open decisions.* |
| Background jobs | **Postgres-backed job table** (`SELECT ... FOR UPDATE SKIP LOCKED`) with a worker process | No Redis or Celery, so one fewer thing to deploy, secure and explain. Gives retries, progress, failure records and visibility in the admin UI. Revisit only if throughput demands it. |
| File storage | `Storage` interface. **Local volume in dev, S3-compatible (Supabase Storage / R2) in the demo.** | Files are **never** public URLs. They stream through an authorized API endpoint, or use short-lived signed URLs after an ACL check. |
| Document parsing | PDF: `pypdfium2` (page-level text, permissive licence). DOCX: `python-docx`. TXT/MD/CSV: stdlib. | Avoid PyMuPDF (AGPL) for a project that may ship commercially. Format detection uses magic bytes, not the file extension. |
| Auth | **Server-side sessions**: opaque random session id in an `HttpOnly; Secure; SameSite=Lax` cookie, hashed in the DB, `argon2id` password hashes, CSRF token on mutating requests | Revocable and simple to reason about, unlike JWTs (which DocSense used). Email-based invites for org membership. |
| Frontend | **React + TypeScript + Vite**, TanStack Query, React Router, Tailwind with design tokens, a small set of Radix primitives | The product is an authenticated SPA with no SEO need, so Next.js server rendering adds little. The public case-study page is static. *If you want Next.js for portfolio breadth, I can do it behind a proxy, at the cost of more moving parts for SSE.* |
| Charts | Hand-built SVG/`visx` with a warm palette | Consistent with the design direction. |
| PDF preview | `pdfjs-dist` with highlight overlay for cited text | Required for the Source Explorer. |
| Tests | `pytest` (backend, against real Postgres), Playwright (E2E), an offline RAG evaluation script | Matches your "verify actual end-to-end" requirement. |
| Deployment (demo) | Frontend on **Vercel**. API + worker on **Render** (single service, worker as a background task or second service). Postgres and storage on **Supabase**. | Vercel cannot host the long-running worker or large uploads. Supabase provides pgvector and storage. Free-tier limits and sleep behavior must be **checked at deploy time**, and I will not promise uptime. |

**Deliberately not used:** LangChain (no need), Redis (no need), Kubernetes, a separate vector DB, a microservice split, a GraphQL layer.

### 2.2 System architecture

```mermaid
flowchart LR
  subgraph Browser
    SPA[React SPA<br/>Command Center, Library, Chat,<br/>Source Explorer, Admin]
  end

  subgraph API[FastAPI service]
    AUTH[Session auth + CSRF<br/>org context + RBAC]
    REST[REST + SSE chat stream]
    RAG[RAG service<br/>retrieve - fuse - gate - build context - generate - verify]
    AGENT[Agent runtime<br/>tool registry + approval gate]
    ACL[AccessPolicy<br/>single place that builds SQL ACL filters]
  end

  subgraph Worker[Worker process]
    ING[Ingestion jobs<br/>extract - clean - chunk - embed - index]
  end

  subgraph PG[(PostgreSQL + pgvector)]
    REL[orgs, users, memberships,<br/>collections, documents, versions,<br/>acl, conversations, audit, jobs]
    VEC[chunks: text, page, tsvector,<br/>embedding vector]
  end

  OBJ[(Object storage<br/>private bucket / volume)]
  EMB[Embedder<br/>local ONNX or hosted]
  LLM[LLM provider<br/>Groq / Gemini]

  SPA -->|cookie + CSRF| AUTH --> REST
  REST --> RAG --> ACL --> VEC
  REST --> AGENT --> RAG
  REST -->|upload| OBJ
  REST -->|enqueue| REL
  Worker -->|claim job| REL
  ING --> OBJ
  ING --> EMB --> VEC
  RAG --> EMB
  RAG --> LLM
  AGENT --> LLM
```

### 2.3 Ingestion pipeline

`Upload -> Validate -> Dedupe -> Extract -> Clean -> Chunk -> Embed -> Store -> Searchable`

| Step | Behavior | Failure handling |
|---|---|---|
| Validate | Size limit, magic-byte type sniffing against an allow-list (PDF, DOCX, TXT, MD, CSV). Filename sanitised, stored under a random key. | Rejected with a clear reason. Nothing is stored. |
| Dedupe | SHA-256 of the bytes, per org. Same hash in same org returns the existing document. A new file under the same logical document name creates a **new version**. | Surfaced to the user as "already exists" or "new version". |
| Extract | Page-by-page text for PDF (page numbers preserved). DOCX has no true pages, so citations use **heading/section paths** instead of page numbers. Scanned (image-only) PDFs are detected and flagged as *no extractable text*. | Job status `failed` with a typed error code and message, visible in the UI. Retry and re-index buttons. |
| Clean | Normalise whitespace and hyphenation, drop repeated headers/footers when detected, **flag suspected prompt-injection phrases** (metadata only, never silently removed). | |
| Chunk | Configurable strategy per collection: recursive by headings and paragraphs (default, ~800 chars with ~120 overlap) or fixed window. Every chunk stores doc id, version id, page start/end, section path, char offsets. | Oversize documents are processed in streamed page batches with progress. |
| Embed | Batched through `Embedder`. Model name and dimension recorded per chunk. | Partial failure marks the job failed and keeps nothing half-searchable (indexing is transactional per version). |
| Store | Chunks + vectors + tsvector written in one transaction, then the version is marked `ready` and becomes the active version. | |

**Not in v1:** OCR for scanned PDFs (flagged as unsupported, optional later), legacy `.doc`, `.pptx`, `.xlsx`, external connectors (SharePoint, Drive).

### 2.4 Retrieval and answer generation

1. **Authorize first.** `AccessPolicy` produces the set of collections/documents the user may read. Org id and ACL are **part of the SQL query**, so unauthorized rows are never retrieved, scored or sent to the model. Filtering is done before ranking, not after.
2. **Hybrid retrieval:** vector top-N (cosine) and full-text top-N, both filtered by org, ACL, active version and optional user filters (collection, tag, date, file type). Merge with RRF. Configurable `top_k`.
3. **Relevance gate:** if the best fused/vector score is below a tuned threshold, **abstain without calling the LLM** ("I could not find this in the documents you can access").
4. **Context construction:** deduplicate near-identical chunks, order by document then position, and add each chunk with a numbered source tag. Respect a token budget.
5. **Grounded generation:** the model is instructed to answer **only** from numbered sources, cite as `[n]`, and say what it cannot verify. Document text sits in a clearly delimited data block and is declared untrusted.
6. **Verification pass (code, not LLM):** every cited `[n]` must map to a retrieved chunk. Uncited or invalid citations are removed or flagged. The UI labels each answer **Supported by documents / Partly supported / Not found in documents**.
7. **Conversation memory:** a short rewritten standalone query (follow-up resolution) for retrieval. Retrieval is re-authorized on **every turn**, so permission changes take effect immediately.
8. **Feedback:** thumbs up/down with reason, linked to the retrieved chunk set and the answer, feeding analytics.

### 2.5 Agent layer (optional, off by default)

| Tool | Class | Notes |
|---|---|---|
| `search_knowledge` | read | Same authorized retrieval path as chat. |
| `summarize_documents` | read | Only documents the user can read. |
| `compare_documents` | read | 2 to 5 documents, structured differences with citations. |
| `extract_structured` | read | Schema-constrained extraction, validated by Pydantic. |
| `generate_report` | write (internal) | Saves a report inside the app only. |
| `send_external` (e.g. email/webhook) | **consequential** | Never executes directly. Creates a pending action that **a human must approve** in the UI. Disabled unless configured. |

Guardrails: tools run with the **calling user's permissions**, never a service account. Tools are allow-listed per org by an admin. Hard step and token limits per run. Every call, argument set, result summary and approval decision is written to a `tool_calls` + `audit_log` trail. Retrieved document text can never add or change tools, and approval comes only from an authenticated UI action, never from model output.

### 2.6 Data model (core tables)

`organizations`, `users`, `memberships(org, user, role: admin|employee)`, `sessions`, `collections(org, name, visibility)`, `collection_acl(collection, principal, permission)`, `documents(org, collection, name, tags, owner, current_version)`, `document_versions(document, version, file_key, sha256, status, error_code, chunking_config, embedding_model)`, `document_acl(document, principal, permission)` (override within collection rules), `chunks(version, org, ordinal, text, page_start, page_end, section, tsv, embedding, flagged_injection)`, `jobs`, `conversations`, `messages`, `message_sources(message, chunk, rank, score)`, `feedback`, `tool_calls`, `pending_actions`, `audit_log`, `usage_counters`, `org_settings(retention, quotas, enabled_tools)`.

Effective permission rule: **admin sees everything in their org; an employee can read a document only if they hold a grant on the document or on its collection, and the document is in their org.** Rules live in one module with unit tests, and every retrieval path calls it. Postgres **row-level security** on `org_id` is added as a second, independent isolation layer (planned in Phase 8, tested with a leak-attempt suite).

### 2.7 Security, privacy and the claims I will and won't make

| Area | Plan |
|---|---|
| Passwords / sessions | argon2id, hashed session tokens, idle and absolute expiry, logout revokes server-side |
| CSRF / CORS | Cookie auth with CSRF token on mutations, strict CORS allow-list |
| Isolation | `org_id` on every table, ACL in SQL, RLS as defense in depth, automated cross-org and cross-user leak tests |
| Files | Type sniffing, size caps, random storage keys, no public URLs, no server-side execution or rendering of uploaded content, `Content-Disposition` and `nosniff` on downloads |
| API keys | Environment variables / secret store only, never sent to the browser, never logged. Pre-commit secret scan. |
| Validation / limits | Pydantic on every input, per-user and per-org rate limits (in-process token bucket stored in Postgres counters), quotas |
| Prompt injection | Untrusted-data delimiters, no tool access in the answering call, ingest-time flagging, citation verification, agent tools driven by user intent only, approvals outside the model's control |
| Audit | Login, upload, delete, permission change, search/chat, tool call, approval, export: who, what, when, from where |
| Retention / deletion | Hard delete removes file, chunks, vectors and conversation source links. Audit entries remain (metadata only). Per-org retention setting. |

**Claims I will not make.** The docs will not say "private", "encrypted" or "compliant" beyond what is verified. Concretely: database/storage encryption at rest depends on the hosting provider and will be described as such, not as a feature of this app. **When a hosted LLM is used, retrieved passages and questions leave the system and go to that provider.** Free-tier provider terms may allow data use for model improvement, so the public demo uses **synthetic documents only**, and the UI will show an "AI provider: sends text to X" notice.

### 2.8 UI and design direction

Warm neutral palette (stone/parchment backgrounds, ink text, a single muted terracotta accent, semantic colors reserved for status), a refined serif for display headings paired with a clean sans for UI, generous whitespace, minimal left navigation (Command Center, Ask, Library, Sources, Agents, Admin). Citation cards show document name, page or section, excerpt and a relevance bar. Clicking a citation opens the **Source Explorer** on the matching page with the excerpt highlighted. Streaming answers render citations progressively. Responsive down to phone width, with reduced-motion support and keyboard navigation. Charts: indexing status, queries over time, answer-support rate, feedback, top documents, errors.

### 2.9 Testing and evaluation strategy

Mapped to your 12 scenarios. All run on real Postgres+pgvector. The LLM-dependent ones also run with `FakeLLM` in CI and with a real provider in a documented manual/eval run.

| # | Scenario | Method |
|---|---|---|
| 1 | Successful upload | API test + Playwright |
| 2 | PDF extraction | Fixture PDFs with known per-page text, assert page mapping |
| 3 | Indexing | Job lifecycle test, chunk/vector counts, status transitions |
| 4 | Semantic search | Paraphrased queries with no keyword overlap find the target chunk |
| 5 | Accurate answers | Golden Q&A set over synthetic corpus (needs a real LLM key) |
| 6 | Correct citations | Cited chunk must contain the supporting fact. Checked automatically. |
| 7 | No supporting information | Out-of-corpus questions must abstain (measured abstention rate) |
| 8 | Multi-document comparison | Agent `compare_documents` on paired policy versions |
| 9 | Unauthorized access | Employee queries/downloads/previews a restricted doc: 0 chunks, 403/404 |
| 10 | Org isolation | Two orgs with overlapping content: zero cross-org retrieval, including crafted ids |
| 11 | Processing failures | Corrupt, encrypted, empty, scanned and oversized files give typed errors, not crashes |
| 12 | Conversation history | Persistence, search, follow-up resolution, permission re-check on revisit |

Reported metrics will come from scripts in the repo (recall@k, citation precision, abstention accuracy, leak count), not hand-written numbers.

### 2.10 Feature status matrix

| Module | Status | Credentials needed? |
|---|---|---|
| Auth, orgs, roles, ACLs, audit log | Planned | No |
| Upload, validation, dedupe, versioning | Planned | No |
| Extraction (PDF/DOCX/TXT), chunking, embeddings (local), indexing, job UI | Planned | No |
| Semantic, keyword and hybrid search, filters, source explorer, previews | Planned | No |
| Command Center, analytics, admin, health, quotas | Planned | No |
| Grounded chat, streaming, follow-ups, suggested questions, abstention | Planned | **Yes:** Groq and/or Gemini API key. Without one, search works and chat reports "generation unavailable". Tests use `FakeLLM`. |
| Agent tools (search, summarize, compare, extract, report) | Planned | **Yes:** same LLM key |
| Consequential external action (email/webhook) | Planned as approval-gated, **disabled by default** | **Yes:** SMTP or webhook target, only if you want it |
| Hosted embeddings (optional alternative) | Planned, optional | Yes (Gemini/OpenAI) |
| Public demo deployment | Planned | **Yes:** Supabase, Render, Vercel accounts |
| Scanned-PDF OCR, `.pptx/.xlsx`, SSO/SAML, SharePoint/Drive connectors | **Out of scope for v1** (listed in the case study as future work) | n/a |

### 2.11 Implementation roadmap

Sizes are relative effort (S about half a day, M about a day, L 2 to 3 days). Each phase ends with a demo and verification gate, and I stop for your review before the next.

| Phase | Deliverable | Verified by | Size |
|---|---|---|---|
| 3. Foundation | Repo, `uv` project, FastAPI skeleton, Docker Compose (Postgres+pgvector), Alembic schema for all core tables, config, structured logging, Fake/real LLM and Embedder interfaces | Migrations apply to a clean DB. Health endpoint. Schema tests. | M |
| 4. Ingestion | Storage layer, upload API, validation, dedupe, versions, job worker, extractors, cleaner, chunkers, embeddings, progress, failures UI hooks | Scenarios 1, 2, 3, 11 | L |
| 5. Retrieval and answers | Authorized hybrid retrieval, RRF, gate, context builder, grounded generation, citation verification, SSE streaming, offline eval harness | Scenarios 4 to 7 plus eval numbers | L |
| 6. Conversational UI | Design system, app shell, Ask page, citation cards, Source Explorer with PDF highlight, history and search, feedback, suggested questions | Playwright flows, visual check, scenario 12 | L |
| 7. Library and agent | Library/collections/tags/version UI, agent runtime, tools, approval gate, tool-call log | Scenario 8, approval tests | L |
| 8. Access control and hardening | Full RBAC and ACL UI, RLS, rate limits, CSRF, injection test suite, retention and deletion | Scenarios 9 and 10 with adversarial tests | L |
| 9. Analytics and admin | Command Center, charts, usage, feedback analytics, errors, health, quotas | Data-accuracy tests, UI check | M |
| 10. Ship | Synthetic org + documents, seed script, deployment, screenshots, architecture diagram, case study, README with honest limits | Fresh-clone run, live URL, full test run | L |

---

## Open decisions for you

1. **Local infrastructure:** OK to start Docker Desktop and use the `pgvector/pgvector` image? (Recommended.) Alternative is compiling pgvector into the existing Postgres 17.
2. **Backend:** FastAPI as proposed (recommended), or Django to reuse DocSense experience?
3. **Agent:** hand-written approval-gated loop (recommended), or LangGraph?
4. **Frontend:** Vite + React SPA (recommended), or Next.js?
5. **LLM:** are you happy with Groq primary and Gemini fallback on free tiers, using your existing keys? I will read keys only from environment variables, and I will not open your existing `.env` files unless you tell me to.
6. **Scope:** confirm scanned-PDF OCR and external connectors are out for v1.
7. **Name and location:** keep `knowledge-assistant/` and the name *Atlas*, or choose another?
