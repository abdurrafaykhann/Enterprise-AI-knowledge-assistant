"""Per-organization daily usage counters (questions, failures, ...)."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import UsageCounter


def today() -> datetime:
    return datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def increment(
    db: Session, org_id: uuid.UUID, user_id: uuid.UUID | None, metric: str, n: int = 1
) -> None:
    stmt = insert(UsageCounter).values(
        org_id=org_id, user_id=user_id, metric=metric, day=today(), count=n
    )
    db.execute(
        stmt.on_conflict_do_update(
            index_elements=["org_id", "user_id", "metric", "day"],
            set_={"count": UsageCounter.count + n},
        )
    )


def org_total_today(db: Session, org_id: uuid.UUID, metric: str) -> int:
    return (
        db.execute(
            select(func.coalesce(func.sum(UsageCounter.count), 0)).where(
                UsageCounter.org_id == org_id,
                UsageCounter.metric == metric,
                UsageCounter.day == today(),
            )
        ).scalar_one()
        or 0
    )
