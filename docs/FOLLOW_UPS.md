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
