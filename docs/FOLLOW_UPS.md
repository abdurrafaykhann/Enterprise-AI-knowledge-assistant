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
