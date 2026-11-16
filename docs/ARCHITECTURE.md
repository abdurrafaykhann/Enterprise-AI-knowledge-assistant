# Architecture

## System

```mermaid
flowchart LR
  subgraph Browser
    SPA["React SPA<br/>Home, Ask, Library, Agent, Admin"]
  end

  subgraph API["FastAPI (one process)"]
    MW["Security middleware<br/>CORS allow-list, headers, rate limits"]
    AUTH["Session auth<br/>HttpOnly cookie + CSRF token"]
    ACL["AccessPolicy<br/>the single place that decides who reads what"]
    RAG["RAG service<br/>retrieve, gate, build context, generate, verify"]
    AGENT["Agent runtime<br/>allow-list, validation, approval gate"]
    ING["Ingestion worker<br/>(embedded in dev/demo, or `python -m app.worker`)"]
  end

  subgraph PG["PostgreSQL + pgvector"]
    REL["orgs, users, ACLs, documents,<br/>versions, conversations, audit"]
    VEC["chunks: text, page, tsvector,<br/>384-d embedding, HNSW"]
    JOBS["jobs (SKIP LOCKED queue)"]
    RLS["Row-level security<br/>(second isolation layer)"]
  end

  FILES[("Private file storage")]
  EMB["Embedder<br/>local ONNX (bge-small)"]
  LLM["LLM: Groq / Gemini<br/>or offline extractive"]

  SPA -->|"cookie + X-CSRF-Token"| MW --> AUTH --> ACL
  ACL --> RAG --> VEC
  RAG --> EMB
  RAG --> LLM
  AUTH --> AGENT --> RAG
  AGENT --> LLM
  MW -->|upload| FILES
  MW -->|enqueue| JOBS
  ING -->|claim| JOBS
  ING --> FILES
  ING --> EMB --> VEC
  RLS -.protects.- REL
  RLS -.protects.- VEC
```

## Request path for a question

```mermaid
sequenceDiagram
  participant U as User
  participant A as API
  participant DB as Postgres
  participant M as Model
  U->>A: POST /api/chat (cookie + CSRF)
  A->>A: authenticate, check limits, bind org (RLS)
  A->>DB: vector + keyword search, filtered by AccessPolicy IN THE QUERY
  A->>A: RRF fuse, relevance gate
  alt nothing relevant
    A-->>U: "not found" (no model call)
  else relevant
    A->>M: question + numbered sources (untrusted-data delimiters)
    M-->>A: answer with [n] citations
    A->>A: validate citations, label support level
    A-->>U: streamed answer + sources + support label
  end
```

## Ingestion

`Upload → sniff type → dedupe (SHA-256) → version → job → extract → clean → chunk → embed → store → searchable`

- File type is decided from the bytes, never the extension. Unsupported, empty and oversize files are rejected before anything is stored.
- Chunks are written in one transaction at the end, so a document is never half-searchable. A new version replaces the old version's chunks atomically.
- PDF chunks keep real page numbers; DOCX and Markdown keep section names (Word has no pages).
- Failures are typed (`corrupt_file`, `encrypted_file`, `no_text`, ...), visible in the UI, and can be retried with Re-index.

## Decisions and why

| Decision | Reason | Cost |
|---|---|---|
| One database (Postgres + pgvector) instead of a vector service | Permission filters are SQL `WHERE` clauses next to the vector search, so ACLs and vectors can never drift apart. | Fine at demo scale; very large corpora would want a dedicated engine. |
| Postgres job queue (`SKIP LOCKED`) instead of Redis/Celery | One less service to run and secure; retries, progress and failures are ordinary rows. | Lower throughput than a dedicated broker. |
| Direct provider calls instead of LangChain | The RAG path is a fixed pipeline; a framework added indirection, not value. | Provider code is ours to maintain (small). |
| Hand-written agent loop | Small and easy to audit; the approval gate is explicit code the model cannot influence. | No built-in checkpointing/resume. |
| Server-side sessions, not JWTs | Revocable immediately; deactivating a user or removing them from an org ends their access at once. | A database lookup per request. |
| Local ONNX embeddings | No key needed, runs on 8 GB RAM without PyTorch, deterministic. | A small model; recall@1 is 0.76 on the evaluation set (see CASE_STUDY). |
| Offline extractive answerer when no key | The whole product runs end to end with no credentials. | It only quotes; it can miss answers and cannot synthesize. |

## Security layers (defence in depth)

1. **Authentication:** argon2id passwords, hashed random session tokens, idle + absolute expiry, per-session CSRF token, login lockout.
2. **Authorization:** `AccessPolicy` builds the permission predicate once; every retrieval path (search, chat, agent tools, previews) uses it, in SQL, before ranking.
3. **Isolation:** `org_id` on every tenant table plus Postgres **row-level security**. The API connects as a non-superuser role so the policies actually apply.
4. **Untrusted content:** document text is delimited and declared untrusted; suspected injection passages are flagged and withheld from the model; citations are validated in code; tool results are escaped; agent approvals cannot be produced by model output.
5. **Files:** content sniffing, random storage keys, no public URLs, non-PDF files served as downloads with a sandbox CSP.
6. **Operations:** rate limits, audit log (metadata only), retention sweep, hard delete of files and vectors.
