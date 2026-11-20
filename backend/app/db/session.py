"""Database sessions.

Two engines:
  * owner engine (DATABASE_URL): migrations, worker, seed. Bypasses row-level security.
  * app engine (APP_DATABASE_URL, falls back to the owner URL): the API. When it is the
    non-superuser `atlas_app` role, Postgres row-level security enforces organization isolation
    using the `app.org_id` setting that `bind_org` sets after the caller is authenticated.
"""

import uuid

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

_engines: dict[str, object] = {}
_factories: dict[str, sessionmaker] = {}


def _make(url: str):
    if url not in _engines:
        if get_settings().db_null_pool:
            _engines[url] = create_engine(url, poolclass=NullPool)
        else:
            _engines[url] = create_engine(url, pool_pre_ping=True)
        _factories[url] = sessionmaker(_engines[url], expire_on_commit=False)
    return _factories[url]


@event.listens_for(Session, "after_begin")
def _apply_org(session, _transaction, connection):
    """Re-apply the organization context at the start of EVERY transaction.

    The setting is transaction-local (set_config(..., true)), so it can never outlive the
    request on a pooled connection, and it survives the several commits a request may make.
    """
    org = session.info.get("org_id")
    if org:
        connection.execute(text("select set_config('app.org_id', :org, true)"), {"org": org})


def get_engine():
    _make(get_settings().database_url)
    return _engines[get_settings().database_url]


def SessionLocal() -> Session:
    """Owner session (worker, seed, scripts)."""
    return _make(get_settings().database_url)()


def _app_url() -> str:
    s = get_settings()
    return s.app_database_url or s.database_url


def AppSessionLocal() -> Session:
    """Session the API uses; subject to row-level security when connected as atlas_app."""
    return _make(_app_url())()


def bind_org(db: Session, org_id: uuid.UUID) -> None:
    db.info["org_id"] = str(org_id)
    db.execute(text("select set_config('app.org_id', :org, true)"), {"org": str(org_id)})


def get_db():
    with AppSessionLocal() as session:
        try:
            yield session
        finally:
            session.rollback()
