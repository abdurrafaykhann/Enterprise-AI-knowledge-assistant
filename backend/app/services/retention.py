"""Retention: delete conversations older than the organization's retention period.

Documents are never auto-deleted (administrators delete them explicitly). Audit entries are kept
(they hold metadata only) so that deletions themselves stay accountable.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import AuthSession, Conversation, OrgSettings
from app.db.session import bind_org

log = structlog.get_logger()


def sweep_org(db: Session, org_id: uuid.UUID, days: int) -> int:
    cutoff = datetime.now(UTC) - timedelta(days=days)
    bind_org(db, org_id)
    result = db.execute(
        delete(Conversation).where(Conversation.org_id == org_id, Conversation.updated_at < cutoff)
    )  # messages, sources and feedback go with them (ON DELETE CASCADE)
    db.commit()
    return result.rowcount or 0


def sweep_all(session_factory: Callable[[], Session]) -> dict:
    deleted = {}
    with session_factory() as db:
        rows = db.execute(
            select(OrgSettings.org_id, OrgSettings.retention_days).where(
                OrgSettings.retention_days.is_not(None)
            )
        ).all()
    for org_id, days in rows:
        with session_factory() as db:
            deleted[str(org_id)] = sweep_org(db, org_id, days)
    with session_factory() as db:  # also purge long-dead sessions
        db.execute(
            delete(AuthSession).where(
                AuthSession.expires_at < datetime.now(UTC) - timedelta(days=30)
            )
        )
        db.commit()
    log.info("retention_sweep", deleted=deleted)
    return deleted
