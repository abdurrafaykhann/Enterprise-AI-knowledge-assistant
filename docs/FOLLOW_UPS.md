# Follow-ups found in review (tracked per phase)

## Phase 8 status
- DONE: session auth replaces the dev shim (the shim now needs APP_ENV=dev AND DEV_AUTH_ENABLED=true); the active org is carried by the session.
- N/A: duplicate detection only runs for administrators (who can read everything), so it cannot reveal restricted documents.
- OPEN: concurrent identical uploads can both pass the duplicate check (no unique constraint yet).

## Known limits
- Text files must be UTF-8 to pass type detection (extraction tolerates latin-1).
- Scanned PDFs are rejected with `no_text`; OCR is out of scope for v1.

## Phase 5 review notes
- UPDATE: both providers were later exercised live (answers, streaming, fallback, agent planning). Defects found there are fixed and covered by tests; see the case study.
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

## Phase 8 review notes
- Rate limits are in-process (per API worker). With several workers the effective limit multiplies; use a shared store if you scale out.
- X-Forwarded-For is deliberately not trusted for the client IP; configure the proxy so the direct peer address is correct.
- Row-level security needs the API to connect as the non-superuser `atlas_app` role (APP_DATABASE_URL). If APP_DATABASE_URL is empty the API uses the owner connection and RLS is bypassed; application-level checks still apply. The demo password for `atlas_app` must be changed for any real deployment.
- Login lockout is per email address over a time window; an attacker can lock a known account out for that window.
- A bug found by running the real server (not by the tests): session-level org context was cleared when a connection returned to the pool mid-request. Fixed by re-applying a transaction-local setting at every transaction start, with a regression test.
- No email flow: members are created by an administrator with an initial password; there is no password reset by email.
- Sessions use SameSite=Lax cookies plus a CSRF header; the app assumes it is served from one origin (the Vite proxy in dev).

## Phase 9 review notes
- Analytics numbers are asserted exactly in backend tests (known history in, exact counts, rates and percentiles out). The "success rate" definition is shown in the API response and counts "unverified" answers and failures against success.
- Charts follow the dataviz rules (thin marks, 2px gaps, legend with glyph + label, hover tooltip, keyboard focus, table view). Categorical slots 1-2 were validated against the app surfaces in both themes. Outcome colors use the fixed STATUS palette (the validator is categorical-only), so meaning rests on glyph + label + table view, not hue alone.
- Charts were verified in the browser pane through DOM inspection and real data; screenshots were unreliable in this environment, so dark mode and the narrow-width layout of the admin charts were not visually inspected.
- Token usage is not tracked (streaming providers do not report it here); the AI-usage panel says so.
- Analytics queries run live over the usage tables; fine for demo scale, would need rollups at large scale.
- Admins see aggregates and negative-feedback reasons, never other users' conversation text.
