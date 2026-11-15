"""Request dependencies.

!! TEMPORARY DEV AUTH !!  Real session auth, CSRF and RBAC arrive in Phase 8. Until then the
actor is read from the X-Dev-User header (a user id), and ONLY when APP_ENV=dev. In any other
environment every request is rejected, so this shim cannot be deployed by accident.
"""

import uuid

from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embedder import Embedder, build_embedder
from app.core.config import get_settings
from app.db.models import Membership
from app.db.session import get_db
from app.services.documents import Actor
from app.storage import Storage, build_storage

_storage: Storage | None = None
_embedder: Embedder | None = None
_llm = None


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


def get_actor(
    x_dev_user: str | None = Header(default=None), db: Session = Depends(get_db)
) -> Actor:
    if get_settings().app_env != "dev":
        raise HTTPException(401, "Authentication is not available in this environment yet")
    try:
        user_id = uuid.UUID(x_dev_user or "")
    except ValueError:
        raise HTTPException(401, "Missing or invalid X-Dev-User header") from None
    membership = (
        db.execute(select(Membership).where(Membership.user_id == user_id)).scalars().first()
    )
    if membership is None:
        raise HTTPException(401, "Unknown user")
    return Actor(user_id=user_id, org_id=membership.org_id, role=membership.role.value)


def get_llm():
    global _llm
    if _llm is None:
        from app.ai.llm import build_llm

        _llm = build_llm()
    return _llm


def get_session_factory():
    from app.db.session import SessionLocal

    return SessionLocal
