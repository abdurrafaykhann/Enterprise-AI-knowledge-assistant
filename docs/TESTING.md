# Testing

Three layers, all run against the real database (PostgreSQL + pgvector in Docker):

| Layer | Command | What it covers |
|---|---|---|
| Backend (pytest) | `cd backend && uv run pytest` | API, retrieval, permissions, security, analytics accuracy |
| Slow, real model | `uv run pytest -m slow` | Real embedding model: paraphrase search and retrieval evaluation |
| End to end (Playwright + Chrome) | `cd frontend && npm run e2e` | The real stack in a real browser: login, ask, citations, PDF preview, uploads, sharing, agent, admin |

DB tests **fail** (not skip) when Postgres is down; set `ALLOW_DB_SKIP=1` to skip them on purpose.

## The twelve required scenarios

| # | Scenario | Where it is verified |
|---|---|---|
| 1 | Successful document upload | `test_ingest_api::test_upload_pdf_is_queued_then_indexed_and_searchable`; e2e "administrator uploads…" |
| 2 | PDF text extraction | `test_ingest_units::test_pdf_text_extracted_with_correct_page_numbers` |
| 3 | Document indexing | `test_ingest_api` (job lifecycle, chunks, vectors, full-text); two-worker claim test |
| 4 | Semantic search | `test_real_embeddings` (paraphrases with no shared keywords find the right page); `test_chat_api` search tests |
| 5 | Accurate question answering | `test_chat_api::test_answer_is_grounded…` (scripted model); `eval/results/retrieval.json` (real retrieval). **Answer quality with a live language model has not been measured** (no key). |
| 6 | Correct source citations | `test_chat_api` (cited chunk contains the fact, right page); invented citations stripped and labeled; e2e opens the cited page with highlight |
| 7 | Questions with no supporting information | Gate abstains without calling the model; model `NOT_FOUND` handled; never streamed to the user; e2e "capital of Australia" |
| 8 | Multiple-document comparison | `test_chat_api::test_answer_can_cite_several_documents`; `test_agent_api` compare tool (including that it cannot reach unreadable documents) |
| 9 | Unauthorized document access | `test_chat_api` ACL tests; every id-taking endpoint probed cross-org; e2e employee cannot retrieve contracts or the restricted document |
| 10 | Organization data isolation | `test_security` row-level-security tests with raw SQL as the restricted role; cross-org writes blocked; whole API run as the restricted role |
| 11 | Processing failures | Corrupt, encrypted, scanned, unsupported, empty, oversized files give typed errors and leave nothing half-searchable; failed docs can be re-indexed |
| 12 | Conversation history | Persistence, search, follow-up rewriting, ownership, permission re-check on reopen, deletion; e2e reload restores a conversation |

## What the tests do and do not prove

- **Scripted model:** answer-path tests use a scripted fake model, so they verify *our* pipeline (retrieval, gating, context, citation checking, permissions, persistence), not a language model's behavior.
- **Live providers:** the Groq and Gemini clients are tested against mocked HTTP in their documented formats. **No live API call has been made.**
- **Retrieval quality** is measured on a small synthetic set (17 in-corpus and 8 out-of-corpus questions) with the real embedding model; see `backend/eval/results/retrieval.json`. It is a smoke-level benchmark, not a research result.
- **Analytics** are asserted with exact numbers from a known history.
- **Frontend** is covered by the end-to-end suite and a typecheck; there are no component-level unit tests.
- **Not tested:** the hosted deployment (Supabase/Render/Vercel), webhook delivery against a real endpoint, load/concurrency beyond the queue-claim test, and accessibility with a screen reader (keyboard focus and table views exist but were not audited with assistive technology).
