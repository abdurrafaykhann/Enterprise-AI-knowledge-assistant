# Follow-ups found in review (tracked per phase)

## For Phase 8 (access control)
- Duplicate detection is org-wide. Once collection/document ACLs exist, a duplicate hit must only
  reveal a document the uploader can read; otherwise return a generic "already exists" answer.
- `get_actor` picks the user's first membership. Real auth must carry the active org in the session.
- Concurrent identical uploads can both pass the duplicate check (no unique constraint yet).
- Replace the X-Dev-User shim in `app/api/deps.py`.

## Known limits
- Text files must be UTF-8 to pass type detection (extraction tolerates latin-1).
- Scanned PDFs are rejected with `no_text`; OCR is out of scope for v1.

## Phase 5 review notes
- Real Groq/Gemini providers are tested only against mocked HTTP; no live API call has been made (no keys in this environment).
- Gate threshold (0.55) is calibrated on 17 in-corpus + 8 out-of-corpus questions with bge-small; it lets some unrelated questions through (6/8 abstained) and relies on the model's NOT_FOUND as second defence. Re-calibrate if the embedding model changes.
- If the client disconnects mid-stream the user message is saved but no assistant message.
- Flagged-injection chunks are excluded from model context by default; unflagged injections are handled only by prompt rules.
- Retrieval authorization (`app/retrieval/access.py`) is implemented and tested; the document/collection management API still scopes by organization only (Phase 8).

## Phase 6 review notes
- Frontend identity is the dev persona picker (X-Dev-User in localStorage). Replaced by session login in Phase 8.
- No automated frontend tests yet; Playwright end-to-end tests are planned for Phase 10. Verified manually in the browser pane: login, ask, citations, Source Explorer, PDF highlight, mobile layout.
- PDF highlight boxes can sit slightly off the text for some fonts; text is matched by words, not exact geometry.
- Offline extractive mode quotes sentences and can pick a weaker passage than a real model would; use an API key for real answers.
- DB tests now FAIL (not skip) when Postgres is down; set ALLOW_DB_SKIP=1 to skip on purpose.

## Phase 7 review notes
- Agent planning (the model choosing tools) is verified only with a scripted FakeLLM. No live model has driven it; expect prompt tuning once a key is available.
- Offline mode: summarize/compare/report degrade to extractive or side-by-side output and extract_structured is unavailable. The UI and API say so.
- `extract_structured` verification is a literal text match, so a correctly extracted value written in a different format (for example a reformatted date) is shown as "not found in text".
- The only external effect is a notification POST to ONE configured https webhook (AGENT_WEBHOOK_URL); approved actions are recorded as not delivered when none is configured. Never exercised against a live endpoint.
- Library, Agent and Ask UIs were checked by hand in the browser pane (upload, failure display, tool run); no automated frontend tests yet.
- Managing knowledge is admin-only; per-collection/document sharing UI is Phase 8.
