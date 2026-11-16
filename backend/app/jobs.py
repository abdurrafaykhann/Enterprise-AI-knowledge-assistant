"""Postgres-backed job queue (SELECT ... FOR UPDATE SKIP LOCKED). No Redis or Celery needed.

Jobs survive restarts, multiple workers never claim the same job, crashed workers' jobs are
reclaimed after STALE_AFTER, and failures are recorded with their error text.
"""

import time
import uuid
from collections.abc import Callable
from datetime import timedelta

import structlog
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db.models import Job, JobStatus
from app.ingest.errors import IngestError

log = structlog.get_logger()
STALE_AFTER = timedelta(minutes=10)
Handler = Callable[[Session, Job], None]


def enqueue(db: Session, org_id: uuid.UUID, kind: str, payload: dict) -> Job:
    job = Job(org_id=org_id, kind=kind, payload=payload, status=JobStatus.queued)
    db.add(job)
    db.flush()
    return job


def claim_next(db: Session) -> Job | None:
    # All comparisons use the DATABASE clock (run_after/locked_at are written by it), so a
    # skewed host or container clock cannot strand jobs.
    now = func.now()
    stmt = (
        select(Job)
        .where(
            or_(
                (Job.status == JobStatus.queued) & (Job.run_after <= now),
                (Job.status == JobStatus.running)
                & (Job.locked_at < now - STALE_AFTER)
                & (Job.attempts < Job.max_attempts),
            )
        )
        .order_by(Job.run_after)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    job = db.execute(stmt).scalar_one_or_none()
    if job is None:
        db.rollback()
        return None
    job.status = JobStatus.running
    job.locked_at = func.now()
    job.attempts += 1
    db.commit()
    return job


def _finish(db: Session, job: Job, error: Exception | None) -> None:
    if error is None:
        job.status, job.progress, job.last_error = JobStatus.succeeded, 1.0, None
        job.finished_at = func.now()
    else:
        job.last_error = f"{type(error).__name__}: {error}"[:2000]
        retryable = not isinstance(error, IngestError) or error.retryable
        if retryable and job.attempts < job.max_attempts:
            job.status = JobStatus.queued
            job.run_after = func.now() + timedelta(seconds=5 * 2**job.attempts)
        else:
            job.status, job.finished_at = JobStatus.failed, func.now()
    db.commit()


def run_one(session_factory: Callable[[], Session], handlers: dict[str, Handler]) -> bool:
    """Claim and run a single job. Returns False when the queue is empty."""
    with session_factory() as db:
        job = claim_next(db)
        if job is None:
            return False
        handler = handlers.get(job.kind)
        try:
            if handler is None:
                raise IngestError(f"no handler for job kind '{job.kind}'")
            handler(db, job)
            error = None
        except Exception as exc:  # noqa: BLE001 - recorded on the job, never swallowed silently
            db.rollback()
            log.warning("job_failed", job=str(job.id), kind=job.kind, error=str(exc))
            error = exc
        job = db.get(Job, job.id)
        _finish(db, job, error)
        return True


def run_until_empty(session_factory: Callable[[], Session], handlers: dict[str, Handler]) -> int:
    n = 0
    while run_one(session_factory, handlers):
        n += 1
    return n


def worker_loop(
    session_factory: Callable[[], Session], handlers: dict[str, Handler], poll: float = 1.0
) -> None:
    log.info("worker_started")
    while True:
        try:
            if run_one(session_factory, handlers):
                continue
        except Exception as exc:  # noqa: BLE001 - e.g. the database restarted; keep the worker alive
            log.error("worker_error", error=type(exc).__name__)
            time.sleep(5)
            continue
        time.sleep(poll)
