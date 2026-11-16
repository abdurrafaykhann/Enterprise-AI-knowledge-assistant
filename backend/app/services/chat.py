"""Grounded question answering with conversation memory, streaming and persistence.

`ask()` is a generator of event dicts so the same logic serves the SSE endpoint and tests:
  conversation -> sources -> token* -> done        (or `error`)
"""

import time
import uuid
from collections.abc import Callable, Iterator

import structlog
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.ai.embedder import Embedder
from app.ai.llm import LLMClient, LLMError
from app.core.config import get_settings
from app.db.models import (
    Conversation,
    Document,
    Feedback,
    Message,
    MessageSource,
    OrgSettings,
)
from app.db.session import bind_org
from app.retrieval import prompts
from app.retrieval.access import readable
from app.retrieval.context import ContextBundle, build_context
from app.retrieval.search import SearchFilters, SearchHit, hybrid_search
from app.services import usage
from app.services.documents import Actor, NotFound, audit

log = structlog.get_logger()

ABSTAIN_MESSAGE = (
    "I couldn't find this in the documents you have access to, so I can't answer it reliably. "
    "Try rephrasing the question, or check whether the relevant document has been uploaded."
)
MAX_QUESTION_CHARS = 2000
MIN_KEYWORD_RANK = 0.05


def passes_gate(hits: list[SearchHit], min_similarity: float) -> bool:
    """Abstain without calling the LLM unless something looks genuinely relevant."""
    return any(
        (h.similarity is not None and h.similarity >= min_similarity)
        or (h.keyword_rank is not None and h.keyword_rank >= MIN_KEYWORD_RANK)
        for h in hits
    )


def source_payload(source, cited: bool | None = None) -> dict:
    h = source.hit
    return {
        "id": source.id,
        "chunk_id": str(h.chunk_id),
        "document_id": str(h.document_id),
        "document_name": h.document_name,
        "version": h.version,
        "page_start": h.page_start,
        "page_end": h.page_end,
        "section": h.section,
        "excerpt": h.text,
        "similarity": None if h.similarity is None else round(h.similarity, 4),
        "keyword_rank": None if h.keyword_rank is None else round(h.keyword_rank, 4),
        "rrf_score": round(h.rrf_score, 5),
        "cited": cited,
    }


def _load_conversation(db: Session, actor: Actor, conversation_id: uuid.UUID) -> Conversation:
    conv = db.get(Conversation, conversation_id)
    if conv is None or conv.org_id != actor.org_id or conv.user_id != actor.user_id:
        raise NotFound("conversation not found")
    return conv


def _daily_limit(db: Session, org_id: uuid.UUID) -> int:
    row = db.get(OrgSettings, org_id)
    return row.daily_question_limit if row else get_settings().default_daily_question_limit


def ask(
    session_factory: Callable[[], Session],
    actor: Actor,
    llm: LLMClient,
    embedder: Embedder,
    question: str,
    conversation_id: uuid.UUID | None = None,
    top_k: int | None = None,
    filters: SearchFilters | None = None,
) -> Iterator[dict]:
    settings = get_settings()
    question = (question or "").strip()
    if not question or len(question) > MAX_QUESTION_CHARS:
        yield {
            "event": "error",
            "code": "invalid_question",
            "message": f"Questions must be 1 to {MAX_QUESTION_CHARS} characters.",
        }
        return
    started = time.monotonic()

    with session_factory() as db:
        bind_org(db, actor.org_id)  # row-level security context for this session
        try:
            if conversation_id is None:
                conv = Conversation(org_id=actor.org_id, user_id=actor.user_id, title=question[:80])
                db.add(conv)
                db.flush()
            else:
                conv = _load_conversation(db, actor, conversation_id)
        except NotFound:
            yield {
                "event": "error",
                "code": "conversation_not_found",
                "message": "Conversation not found.",
            }
            return

        if usage.org_total_today(db, actor.org_id, "question") >= _daily_limit(db, actor.org_id):
            db.rollback()
            yield {
                "event": "error",
                "code": "daily_limit",
                "message": "Your organization has reached its daily question limit.",
            }
            return

        history = [
            (m.role, m.content)
            for m in db.execute(
                select(Message)
                .where(Message.conversation_id == conv.id)
                .order_by(Message.created_at, Message.id)
            ).scalars()
        ]
        db.add(Message(org_id=actor.org_id, conversation_id=conv.id, role="user", content=question))
        usage.increment(db, actor.org_id, actor.user_id, "question")
        db.commit()
        yield {"event": "conversation", "id": str(conv.id)}

        # 1. standalone retrieval query (follow-ups); permissions are re-applied on every turn
        search_query = question
        if history:
            try:
                rewritten = llm.complete(prompts.build_rewrite_messages(history, question)).text
                search_query = rewritten.strip().strip('"')[:MAX_QUESTION_CHARS] or question
            except LLMError:
                search_query = question

        # 2. retrieve (authorization happens inside the SQL) and gate
        try:
            hits = hybrid_search(
                db,
                actor,
                search_query,
                embedder.embed_query(search_query),
                top_k=top_k or settings.retrieval_top_k,
                candidates=settings.retrieval_candidates,
                filters=filters,
            )
        except Exception as exc:  # noqa: BLE001 - report instead of dropping the connection
            db.rollback()
            log.error("retrieval_failed", error=type(exc).__name__)
            usage.increment(db, actor.org_id, actor.user_id, "question_failed")
            db.commit()
            yield {
                "event": "error",
                "code": "retrieval_failed",
                "message": "Search failed. Please try again.",
            }
            return
        relevant = passes_gate(hits, settings.min_similarity)
        bundle: ContextBundle = (
            build_context(hits, settings.context_char_budget, settings.exclude_flagged_chunks)
            if relevant
            else ContextBundle()
        )
        yield {
            "event": "sources",
            "search_query": search_query,
            "sources": [source_payload(s) for s in bundle.sources],
            "excluded_flagged": bundle.excluded_flagged,
        }

        # 3. abstain without calling the model
        if not bundle.sources:
            yield from _finish(
                db, actor, conv, started, "", ABSTAIN_MESSAGE, "not_found", hits, bundle, [], ""
            )
            return

        # 4. grounded generation (streamed)
        messages = prompts.build_answer_messages(question, bundle.sources, history)
        buf, decided, raw = "", False, []
        try:
            for piece in llm.stream(messages):
                raw.append(piece)
                if decided:
                    yield {"event": "token", "text": piece}
                    continue
                buf += piece
                head = buf.lstrip().upper()
                if head.startswith(prompts.NOT_FOUND_TOKEN):
                    decided = True  # abstention token: swallow silently
                    buf = "\x00"
                elif len(head) >= len(
                    prompts.NOT_FOUND_TOKEN
                ) or not prompts.NOT_FOUND_TOKEN.startswith(head):
                    decided = True
                    yield {"event": "token", "text": buf}
        except LLMError as exc:
            db.rollback()
            usage.increment(db, actor.org_id, actor.user_id, "question_failed")
            audit(db, actor, "chat.failed", "conversation", conv.id, reason=str(exc)[:200])
            db.commit()
            yield {
                "event": "error",
                "code": "llm_unavailable",
                "message": "The AI service is unavailable right now. Please try again shortly.",
            }
            return
        if not decided and buf:
            yield {"event": "token", "text": buf}
        if not "".join(raw).strip():
            db.rollback()
            usage.increment(db, actor.org_id, actor.user_id, "question_failed")
            audit(db, actor, "chat.failed", "conversation", conv.id, reason="empty model reply")
            db.commit()
            yield {
                "event": "error",
                "code": "llm_unavailable",
                "message": "The AI service returned an empty reply. Please try again.",
            }
            return

        parsed = prompts.parse_answer("".join(raw), len(bundle.sources))
        level = prompts.support_level(parsed)
        answer = ABSTAIN_MESSAGE if parsed.not_found else parsed.text
        yield from _finish(
            db,
            actor,
            conv,
            started,
            llm.model_name,
            answer,
            level,
            hits,
            bundle,
            parsed.cited,
            parsed.unverified_note or "",
            parsed.invalid,
        )


def _finish(
    db: Session,
    actor: Actor,
    conv: Conversation,
    started: float,
    model: str,
    answer: str,
    level: str,
    hits: list[SearchHit],
    bundle: ContextBundle,
    cited: list[int],
    note: str,
    invalid: list[int] | None = None,
) -> Iterator[dict]:
    latency = int((time.monotonic() - started) * 1000)
    msg = Message(
        org_id=actor.org_id,
        conversation_id=conv.id,
        role="assistant",
        content=answer,
        support_level=level,
        latency_ms=latency,
        model=model or None,
    )
    db.add(msg)
    db.flush()
    used = {s.hit.chunk_id: s for s in bundle.sources}
    for rank, h in enumerate(hits, start=1):
        src = used.get(h.chunk_id)
        db.add(
            MessageSource(
                org_id=actor.org_id,
                message_id=msg.id,
                chunk_id=h.chunk_id,
                # rank doubles as the [n] citation id for sources shown to the model (1..n);
                # chunks that were retrieved but not shown get 100 + retrieval position
                rank=src.id if src else 100 + rank,
                score=h.rrf_score,
                cited=bool(src and src.id in cited),
            )
        )
    conv.updated_at = func.now()
    usage.increment(db, actor.org_id, actor.user_id, "question_" + level)
    audit(
        db, actor, "chat.ask", "conversation", conv.id, support=level, sources=len(bundle.sources)
    )
    db.commit()
    yield {
        "event": "done",
        "message_id": str(msg.id),
        "answer": answer,
        "support_level": level,
        "cited": cited,
        "invalid_citations": invalid or [],
        "unverified_note": note or None,
        "sources": [source_payload(s, cited=s.id in cited) for s in bundle.sources],
        "latency_ms": latency,
    }


# ---- conversation management ---------------------------------------------------------------


def list_conversations(db: Session, actor: Actor, q: str | None = None, limit: int = 50) -> list:
    stmt = select(Conversation).where(
        Conversation.org_id == actor.org_id, Conversation.user_id == actor.user_id
    )
    if q:
        like = f"%{q.replace('%', '').replace('_', '')}%"
        in_messages = (
            select(Message.conversation_id)
            .where(Message.org_id == actor.org_id, Message.content.ilike(like))
            .scalar_subquery()
        )
        stmt = stmt.where(or_(Conversation.title.ilike(like), Conversation.id.in_(in_messages)))
    return list(
        db.execute(stmt.order_by(Conversation.updated_at.desc()).limit(limit)).scalars().all()
    )


def get_conversation(db: Session, actor: Actor, conversation_id: uuid.UUID) -> dict:
    """Messages with their sources, re-checking permission on every source document."""
    conv = _load_conversation(db, actor, conversation_id)
    messages = (
        db.execute(
            select(Message)
            .where(Message.conversation_id == conv.id)
            .order_by(Message.created_at, Message.id)
        )
        .scalars()
        .all()
    )
    from app.db.models import Chunk

    rows = db.execute(
        select(MessageSource, Chunk, Document)
        .join(Chunk, Chunk.id == MessageSource.chunk_id)
        .join(Document, Document.id == Chunk.document_id)
        .where(MessageSource.message_id.in_([m.id for m in messages]))
        .order_by(MessageSource.rank)
    ).all()
    allowed = {
        d
        for (d,) in db.execute(
            select(Document.id).where(Document.id.in_({r[2].id for r in rows}), readable(actor))
        )
    }
    by_msg: dict[uuid.UUID, list[dict]] = {}
    for ms, chunk, doc in rows:
        if doc.id not in allowed:
            entry = {"available": False, "rank": ms.rank}
        else:
            entry = {
                "available": True,
                "id": ms.rank if ms.rank < 100 else None,
                "rank": ms.rank,
                "cited": ms.cited,
                "score": ms.score,
                "chunk_id": str(chunk.id),
                "document_id": str(doc.id),
                "document_name": doc.name,
                "page_start": chunk.page_start,
                "page_end": chunk.page_end,
                "section": chunk.section,
                "excerpt": chunk.text,
            }
        by_msg.setdefault(ms.message_id, []).append(entry)
    return {
        "id": str(conv.id),
        "title": conv.title,
        "messages": [
            {
                "id": str(m.id),
                "role": m.role,
                "content": m.content,
                "support_level": m.support_level,
                "created_at": m.created_at.isoformat(),
                "sources": by_msg.get(m.id, []),
            }
            for m in messages
        ],
    }


def delete_conversation(db: Session, actor: Actor, conversation_id: uuid.UUID) -> None:
    conv = _load_conversation(db, actor, conversation_id)
    db.delete(conv)
    audit(db, actor, "conversation.delete", "conversation", conversation_id)
    db.commit()


def record_feedback(
    db: Session, actor: Actor, message_id: uuid.UUID, rating: int, reason: str | None
) -> None:
    if rating not in (1, -1):
        raise ValueError("rating must be 1 or -1")
    msg = db.get(Message, message_id)
    if msg is None or msg.role != "assistant" or msg.org_id != actor.org_id:
        raise NotFound("message not found")
    _load_conversation(db, actor, msg.conversation_id)  # must be the caller's own conversation
    existing = db.execute(
        select(Feedback).where(Feedback.message_id == message_id, Feedback.user_id == actor.user_id)
    ).scalar_one_or_none()
    if existing:
        existing.rating, existing.reason = rating, (reason or "")[:1000] or None
    else:
        db.add(
            Feedback(
                org_id=actor.org_id,
                message_id=message_id,
                user_id=actor.user_id,
                rating=rating,
                reason=(reason or "")[:1000] or None,
            )
        )
    db.commit()


def suggested_questions(db: Session, actor: Actor, limit: int = 6) -> list[str]:
    """Template questions from documents the caller can read (no LLM call)."""
    from app.db.models import Chunk

    docs = db.execute(
        select(Document.id, Document.name)
        .where(readable(actor), Document.current_version_id.is_not(None))
        .order_by(Document.created_at.desc())
        .limit(limit)
    ).all()
    out = []
    for doc_id, name in docs:
        section = db.execute(
            select(Chunk.section)
            .where(Chunk.document_id == doc_id, Chunk.section.is_not(None))
            .order_by(Chunk.ordinal)
            .limit(1)
        ).scalar()
        title = name.rsplit(".", 1)[0].replace("_", " ").replace("-", " ")
        out.append(f"What does the {section} section say?" if section else f"Summarize {title}.")
    return out
