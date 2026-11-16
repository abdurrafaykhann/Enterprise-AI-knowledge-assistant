"""Analytics, health and audit endpoints.

Privacy: administrators see aggregates, document names, error details and audit metadata. They do
NOT see other users' conversation text here. Every query is scoped to the caller's organization.
"""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, select, text
from sqlalchemy.orm import Session

from app.ai.llm import llm_mode
from app.api.deps import get_actor, get_embedder
from app.api.documents import require_admin
from app.core.config import get_settings
from app.db.models import (
    AuditLog,
    Chunk,
    Collection,
    Conversation,
    Document,
    DocumentVersion,
    Feedback,
    Job,
    JobStatus,
    Membership,
    Message,
    MessageSource,
    OrgSettings,
    PendingAction,
    ToolCall,
    UsageCounter,
    User,
    VersionStatus,
)
from app.db.session import get_db
from app.retrieval.access import readable
from app.services import usage
from app.services.documents import Actor

router = APIRouter(prefix="/api")

OUTCOMES = ["supported", "partial", "not_found", "unverified"]


def _days(n: int) -> list[datetime]:
    start = usage.today() - timedelta(days=n - 1)
    return [start + timedelta(days=i) for i in range(n)]


def _series(rows: dict[tuple[datetime, str], int], days: list[datetime], metrics: list[str]):
    return [
        {"day": d.date().isoformat(), **{m: int(rows.get((d, m), 0)) for m in metrics}}
        for d in days
    ]


@router.get("/overview")
def overview(actor: Actor = Depends(get_actor), db: Session = Depends(get_db)):
    """Command Center data. Everyone sees their own recent conversations and the knowledge they
    can read; administrators additionally see organization-wide activity."""
    own = (
        db.execute(
            select(Conversation)
            .where(Conversation.org_id == actor.org_id, Conversation.user_id == actor.user_id)
            .order_by(Conversation.updated_at.desc())
            .limit(6)
        )
        .scalars()
        .all()
    )
    readable_docs = db.execute(
        select(func.count())
        .select_from(Document)
        .where(readable(actor), Document.current_version_id.is_not(None))
    ).scalar_one()
    collections = (
        db.execute(
            select(func.count()).select_from(Collection).where(Collection.org_id == actor.org_id)
        ).scalar_one()
        if actor.role == "admin"
        else None
    )
    out = {
        "role": actor.role,
        "documents_available": readable_docs,
        "collections": collections,
        "recent_conversations": [
            {"id": c.id, "title": c.title, "updated_at": c.updated_at} for c in own
        ],
        "questions_today": usage.org_total_today(db, actor.org_id, "question"),
        "suggested_available": readable_docs > 0,
    }
    if actor.role != "admin":
        return out

    status_counts = dict(
        db.execute(
            select(DocumentVersion.status, func.count())
            .join(Document, Document.current_version_id == DocumentVersion.id)
            .where(Document.org_id == actor.org_id, Document.deleted_at.is_(None))
            .group_by(DocumentVersion.status)
        ).all()
    )
    # documents whose latest version is not yet "current" (queued/processing/failed)
    latest_status = db.execute(
        text("""
        select v.status, count(*) from document_versions v
        join (select document_id, max(version) m from document_versions where org_id = :o group by document_id) l
          on l.document_id = v.document_id and l.m = v.version
        where v.org_id = :o group by v.status"""),
        {"o": actor.org_id},
    ).all()
    processing = {s.value: 0 for s in VersionStatus}
    for s, n in latest_status:
        processing[str(s)] = n
    settings = db.get(OrgSettings, actor.org_id)
    limit = (
        settings.daily_question_limit if settings else get_settings().default_daily_question_limit
    )
    quota = settings.max_storage_mb if settings else 500
    from app.api.admin import storage_used_mb

    out.update(
        {
            "documents_total": sum(processing.values()),
            "processing": processing,
            "chunks": db.execute(
                select(func.count()).select_from(Chunk).where(Chunk.org_id == actor.org_id)
            ).scalar_one(),
            "members": db.execute(
                select(func.count())
                .select_from(Membership)
                .where(Membership.org_id == actor.org_id)
            ).scalar_one(),
            "conversations": db.execute(
                select(func.count())
                .select_from(Conversation)
                .where(Conversation.org_id == actor.org_id)
            ).scalar_one(),
            "searches_today": usage.org_total_today(db, actor.org_id, "search"),
            "question_limit": limit,
            "storage_used_mb": round(storage_used_mb(db, actor.org_id), 3),
            "storage_used_bytes": int(storage_used_mb(db, actor.org_id) * 1024 * 1024),
            "storage_limit_mb": quota,
            "pending_approvals": db.execute(
                select(func.count())
                .select_from(PendingAction)
                .where(PendingAction.org_id == actor.org_id, PendingAction.status == "pending")
            ).scalar_one(),
            "current_status_counts": {str(k): v for k, v in status_counts.items()},
        }
    )
    return out


@router.get("/admin/analytics")
def analytics(
    days: int = Query(default=14, ge=1, le=90),
    actor: Actor = Depends(require_admin),
    db: Session = Depends(get_db),
):
    window = _days(days)
    since = window[0]
    org = actor.org_id

    counters = {
        (r[0], r[1]): int(r[2])
        for r in db.execute(
            select(UsageCounter.day, UsageCounter.metric, func.sum(UsageCounter.count))
            .where(UsageCounter.org_id == org, UsageCounter.day >= since)
            .group_by(UsageCounter.day, UsageCounter.metric)
        ).all()
    }
    q_metrics = [
        "question",
        "question_supported",
        "question_partial",
        "question_not_found",
        "question_unverified",
        "question_failed",
        "search",
        "agent_run",
    ]
    daily = _series(counters, window, q_metrics)
    totals = {m: sum(d[m] for d in daily) for m in q_metrics}
    answered = sum(totals[f"question_{o}"] for o in OUTCOMES)
    failed = totals["question_failed"]

    lat = db.execute(
        select(
            func.count(Message.latency_ms),
            func.avg(Message.latency_ms),
            func.percentile_cont(0.5).within_group(Message.latency_ms),
            func.percentile_cont(0.95).within_group(Message.latency_ms),
        ).where(
            Message.org_id == org,
            Message.role == "assistant",
            Message.created_at >= since,
            Message.latency_ms.is_not(None),
        )
    ).one()
    models = dict(
        db.execute(
            select(func.coalesce(Message.model, "none (no model call)"), func.count())
            .where(Message.org_id == org, Message.role == "assistant", Message.created_at >= since)
            .group_by(Message.model)
        ).all()
    )

    fb_when = func.date_trunc("day", Feedback.created_at)
    fb_kind = case((Feedback.rating > 0, "up"), else_="down")
    fb_day = {
        (r[0].replace(hour=0, minute=0, second=0, microsecond=0), r[1]): int(r[2])
        for r in db.execute(
            select(fb_when, fb_kind, func.count())
            .where(Feedback.org_id == org, Feedback.created_at >= since)
            .group_by(fb_when, fb_kind)
        ).all()
    }
    fb_level = [
        {"support_level": r[0] or "unknown", "up": int(r[1] or 0), "down": int(r[2] or 0)}
        for r in db.execute(
            select(
                Message.support_level,
                func.sum(case((Feedback.rating > 0, 1), else_=0)),
                func.sum(case((Feedback.rating < 0, 1), else_=0)),
            )
            .join(Message, Message.id == Feedback.message_id)
            .where(Feedback.org_id == org, Feedback.created_at >= since)
            .group_by(Message.support_level)
        ).all()
    ]
    fb_total_up = sum(v for (_, k), v in fb_day.items() if k == "up")
    fb_total_down = sum(v for (_, k), v in fb_day.items() if k == "down")
    negatives = [
        {"message_id": r[0], "reason": r[1], "support_level": r[2], "created_at": r[3]}
        for r in db.execute(
            select(Feedback.message_id, Feedback.reason, Message.support_level, Feedback.created_at)
            .join(Message, Message.id == Feedback.message_id)
            .where(Feedback.org_id == org, Feedback.rating < 0, Feedback.created_at >= since)
            .order_by(Feedback.created_at.desc())
            .limit(8)
        ).all()
    ]

    top_docs = [
        {"document": r[0], "citations": int(r[1])}
        for r in db.execute(
            select(Document.name, func.count())
            .join(Chunk, Chunk.document_id == Document.id)
            .join(MessageSource, MessageSource.chunk_id == Chunk.id)
            .join(Message, Message.id == MessageSource.message_id)
            .where(
                MessageSource.org_id == org,
                MessageSource.cited.is_(True),
                Message.created_at >= since,
            )
            .group_by(Document.name)
            .order_by(func.count().desc())
            .limit(8)
        ).all()
    ]

    ingest = db.execute(
        select(
            func.count(), func.avg(func.extract("epoch", Job.finished_at - Job.created_at))
        ).where(
            Job.org_id == org,
            Job.kind == "ingest_version",
            Job.status == JobStatus.succeeded,
            Job.created_at >= since,
        )
    ).one()
    errors_by_code = dict(
        db.execute(
            select(func.coalesce(DocumentVersion.error_code, "unknown"), func.count())
            .where(DocumentVersion.org_id == org, DocumentVersion.status == VersionStatus.failed)
            .group_by(DocumentVersion.error_code)
        ).all()
    )
    tool_usage = dict(
        db.execute(
            select(ToolCall.tool, func.count())
            .where(ToolCall.org_id == org, ToolCall.created_at >= since)
            .group_by(ToolCall.tool)
        ).all()
    )
    tool_status = dict(
        db.execute(
            select(ToolCall.status, func.count())
            .where(ToolCall.org_id == org, ToolCall.created_at >= since)
            .group_by(ToolCall.status)
        ).all()
    )

    return {
        "days": days,
        "daily": daily,
        "totals": totals,
        "rates": {
            "answered": answered,
            "failed": failed,
            "success_rate": round(
                (answered - totals["question_unverified"]) / (answered + failed), 3
            )
            if answered + failed
            else None,
            "abstain_rate": round(totals["question_not_found"] / answered, 3) if answered else None,
            "failure_rate": round(failed / (answered + failed), 3) if answered + failed else None,
            "definition": "success = answered with a valid citation or an honest 'not found'; "
            "unverified (no valid citation) and failed count against it.",
        },
        "latency_ms": {
            "count": int(lat[0]),
            "avg": round(float(lat[1]), 0) if lat[1] is not None else None,
            "p50": round(float(lat[2]), 0) if lat[2] is not None else None,
            "p95": round(float(lat[3]), 0) if lat[3] is not None else None,
        },
        "models": models,
        "feedback": {
            "daily": [
                {
                    "day": d.date().isoformat(),
                    "up": fb_day.get((d, "up"), 0),
                    "down": fb_day.get((d, "down"), 0),
                }
                for d in window
            ],
            "up": fb_total_up,
            "down": fb_total_down,
            "helpful_rate": round(fb_total_up / (fb_total_up + fb_total_down), 3)
            if fb_total_up + fb_total_down
            else None,
            "by_support_level": fb_level,
            "recent_negative": negatives,
        },
        "top_cited_documents": top_docs,
        "indexing": {
            "jobs_succeeded": int(ingest[0]),
            "avg_seconds": round(float(ingest[1]), 2) if ingest[1] is not None else None,
            "failures_by_code": errors_by_code,
        },
        "agent": {"tool_usage": tool_usage, "tool_status": tool_status},
    }


@router.get("/admin/processing")
def processing(actor: Actor = Depends(require_admin), db: Session = Depends(get_db)):
    """Failed documents and failed jobs, newest first."""
    failed = db.execute(
        select(DocumentVersion, Document.name)
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(
            DocumentVersion.org_id == actor.org_id, DocumentVersion.status == VersionStatus.failed
        )
        .order_by(DocumentVersion.created_at.desc())
        .limit(50)
    ).all()
    queue = dict(
        db.execute(
            select(Job.status, func.count()).where(Job.org_id == actor.org_id).group_by(Job.status)
        ).all()
    )
    return {
        "failed_documents": [
            {
                "document_id": v.document_id,
                "name": n,
                "version": v.version,
                "error_code": v.error_code,
                "error_message": v.error_message,
                "created_at": v.created_at,
            }
            for v, n in failed
        ],
        "queue": {str(k.value if hasattr(k, "value") else k): v for k, v in queue.items()},
    }


@router.get("/admin/health")
def health(
    actor: Actor = Depends(require_admin),
    db: Session = Depends(get_db),
    embedder=Depends(get_embedder),
):
    s = get_settings()
    checks = []

    def add(name, ok, detail):
        checks.append(
            {
                "name": name,
                "status": "ok" if ok is True else ("warn" if ok is None else "down"),
                "detail": detail,
            }
        )

    db.execute(text("select 1"))
    ext = db.execute(text("select extversion from pg_extension where extname='vector'")).scalar()
    add("Database", True, "PostgreSQL reachable")
    add("Vector search", bool(ext), f"pgvector {ext}" if ext else "pgvector extension missing")
    rev = db.execute(text("select version_num from alembic_version")).scalar()
    add("Schema", True, f"migration {rev}")
    role_is_super = db.execute(
        text("select rolsuper from pg_roles where rolname = current_user")
    ).scalar()
    add(
        "Row-level security",
        None if role_is_super else True,
        "API connects as a superuser or owner: RLS is bypassed (application checks still apply)"
        if role_is_super
        else "API connects as a restricted role; RLS is enforced",
    )
    oldest = db.execute(
        select(func.min(Job.created_at)).where(
            Job.org_id == actor.org_id, Job.status == JobStatus.queued
        )
    ).scalar()
    lag = (datetime.now(UTC) - oldest).total_seconds() if oldest else 0
    queued = db.execute(
        select(func.count())
        .select_from(Job)
        .where(Job.org_id == actor.org_id, Job.status == JobStatus.queued)
    ).scalar_one()
    add(
        "Ingestion worker",
        True if lag < 120 else None,
        f"{queued} queued, oldest waiting {int(lag)}s"
        + (" - the worker may not be running" if lag >= 120 else ""),
    )
    mode = llm_mode()
    add(
        "AI model",
        True if mode == "live" else None,
        {
            "live": "Connected to a hosted language model",
            "extractive": "No API key: offline extractive answers only",
            "fake": "Test model",
        }[mode],
    )
    add("Embeddings", True, f"{embedder.model_name} ({embedder.dim} dimensions)")
    add(
        "Agent webhook",
        True if s.agent_webhook_url else None,
        "Configured"
        if s.agent_webhook_url
        else "Not configured: approved notifications are recorded, not delivered",
    )
    add("File storage", True, f"{s.storage_backend} backend")
    return {
        "checks": checks,
        "overall": "down"
        if any(c["status"] == "down" for c in checks)
        else "warn"
        if any(c["status"] == "warn" for c in checks)
        else "ok",
        "version": "0.1.0",
    }


@router.get("/admin/audit")
def audit_log(
    limit: int = Query(default=50, ge=1, le=200),
    action: str | None = Query(default=None, max_length=80),
    before: datetime | None = None,
    actor: Actor = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = (
        select(AuditLog, User.name, User.email)
        .outerjoin(User, User.id == AuditLog.actor_id)
        .where(AuditLog.org_id == actor.org_id)
    )
    if action:
        stmt = stmt.where(AuditLog.action.startswith(action))
    if before:
        stmt = stmt.where(AuditLog.created_at < before)
    rows = db.execute(stmt.order_by(AuditLog.created_at.desc()).limit(limit)).all()
    return [
        {
            "id": a.id,
            "action": a.action,
            "target_type": a.target_type,
            "target_id": a.target_id,
            "meta": a.meta,
            "ip": a.ip,
            "created_at": a.created_at,
            "actor_name": n,
            "actor_email": e,
        }
        for a, n, e in rows
    ]
