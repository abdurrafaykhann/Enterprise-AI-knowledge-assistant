"""Request dependencies: authentication, CSRF, shared singletons.

Authentication is a server-side session in an HttpOnly cookie. State-changing requests must also
send the session's CSRF token in `X-CSRF-Token`. A development-only `X-Dev-User` shortcut exists
for local tooling; it requires BOTH APP_ENV=dev and DEV_AUTH_ENABLED=true and is rejected otherwise.
"""

import hmac
import uuid

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import auth
from app.ai.embedder import Embedder, build_embedder
from app.core.config import get_settings
from app.db.models import Membership
from app.db.session import AppSessionLocal, bind_org, get_db
from app.services.documents import Actor
from app.storage import Storage, build_storage

_storage: Storage | None = None
_embedder: Embedder | None = None
_llm = None
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def get_storage() -> Storage:
    global _storage
    if _storage is None:
        _storage = build_storage()
    return _storage


def get_embedder() -> Embedder:
    global _embedder
    if _embedder is None:
        _embedder = build_embedder()
    return _embedder


def get_llm():
    global _llm
    if _llm is None:
        from app.ai.llm import build_llm

        _llm = build_llm()
    return _llm


def get_session_factory():
    return AppSessionLocal


def _dev_actor(db: Session, header: str | None) -> Actor | None:
    s = get_settings()
    if not (s.app_env == "dev" and s.dev_auth_enabled and header):
        return None
    try:
        user_id = uuid.UUID(header)
    except ValueError:
        return None
    m = db.execute(select(Membership).where(Membership.user_id == user_id)).scalars().first()
    return Actor(user_id=user_id, org_id=m.org_id, role=m.role.value) if m else None


def get_actor(
    request: Request,
    x_dev_user: str | None = Header(default=None),
    x_csrf_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> Actor:
    found = auth.authenticate(db, request.cookies.get(auth.COOKIE))
    if found is not None:
        if request.method not in SAFE_METHODS and not (
            x_csrf_token and hmac.compare_digest(x_csrf_token, found.session.csrf_token)
        ):
            raise HTTPException(403, "Missing or invalid CSRF token")
        actor = Actor(
            user_id=found.user.id,
            org_id=found.membership.org_id,
            role=found.membership.role.value,
            session_id=found.session.id,
        )
    else:
        actor = _dev_actor(db, x_dev_user)
        if actor is None:
            raise HTTPException(401, "Authentication required")
    bind_org(db, actor.org_id)  # Postgres row-level security context for this request
    return actor
