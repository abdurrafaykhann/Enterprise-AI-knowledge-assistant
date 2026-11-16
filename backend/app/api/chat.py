"""Search and conversation API (SSE streaming for answers)."""

import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_embedder, get_llm, get_session_factory
from app.core.config import get_settings
from app.db.session import get_db
from app.ratelimit import limiter
from app.retrieval.search import SearchFilters, hybrid_search
from app.services import chat as chat_svc
from app.services import usage
from app.services.documents import Actor, NotFound

router = APIRouter(prefix="/api")


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=chat_svc.MAX_QUESTION_CHARS)
    conversation_id: uuid.UUID | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)
    collection_ids: list[uuid.UUID] = []
    document_ids: list[uuid.UUID] = []
    tags: list[str] = []
    stream: bool = True


class FeedbackIn(BaseModel):
    rating: int
    reason: str | None = Field(default=None, max_length=1000)


def _sse(event: dict) -> str:
    return f"event: {event['event']}\ndata: {json.dumps(event, default=str)}\n\n"


@router.get("/search", dependencies=[Depends(limiter("search", 90, 60, per="user"))])
def search(
    q: str = Query(min_length=1, max_length=chat_svc.MAX_QUESTION_CHARS),
    top_k: int = Query(default=8, ge=1, le=30),
    collection_id: list[uuid.UUID] = Query(default=[]),
    tag: list[str] = Query(default=[]),
    actor: Actor = Depends(get_actor),
    db: Session = Depends(get_db),
    embedder=Depends(get_embedder),
):
    """Semantic + keyword search over documents the caller can read. No LLM involved."""
    usage.increment(db, actor.org_id, actor.user_id, "search")
    db.commit()
    hits = hybrid_search(
        db,
        actor,
        q,
        embedder.embed_query(q),
        top_k=top_k,
        candidates=get_settings().retrieval_candidates,
        filters=SearchFilters(collection_ids=collection_id, tags=tag),
    )
    return [
        {
            "chunk_id": h.chunk_id,
            "document_id": h.document_id,
            "document_name": h.document_name,
            "version": h.version,
            "page_start": h.page_start,
            "page_end": h.page_end,
            "section": h.section,
            "excerpt": h.text,
            "similarity": h.similarity,
            "keyword_rank": h.keyword_rank,
            "rrf_score": h.rrf_score,
        }
        for h in hits
    ]


@router.post("/chat", dependencies=[Depends(limiter("chat", 30, 60, per="user"))])
def chat(
    body: AskIn,
    actor: Actor = Depends(get_actor),
    llm=Depends(get_llm),
    embedder=Depends(get_embedder),
    session_factory=Depends(get_session_factory),
):
    events = chat_svc.ask(
        session_factory,
        actor,
        llm,
        embedder,
        body.question,
        conversation_id=body.conversation_id,
        top_k=body.top_k,
        filters=SearchFilters(
            collection_ids=body.collection_ids, document_ids=body.document_ids, tags=body.tags
        ),
    )
    if body.stream:
        return StreamingResponse(
            (_sse(e) for e in events),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    final = None
    for e in events:
        if e["event"] in ("done", "error"):
            final = e
    if final is None or final["event"] == "error":
        code = (final or {}).get("code", "error")
        status = {"daily_limit": 429, "conversation_not_found": 404, "invalid_question": 422}.get(
            code, 503
        )
        raise HTTPException(status, final or "no result")
    return final


@router.get("/conversations")
def list_conversations(
    q: str | None = Query(default=None, max_length=200),
    actor: Actor = Depends(get_actor),
    db: Session = Depends(get_db),
):
    return [
        {"id": c.id, "title": c.title, "updated_at": c.updated_at}
        for c in chat_svc.list_conversations(db, actor, q)
    ]


@router.get("/conversations/{conversation_id}")
def get_conversation(
    conversation_id: uuid.UUID, actor: Actor = Depends(get_actor), db: Session = Depends(get_db)
):
    try:
        return chat_svc.get_conversation(db, actor, conversation_id)
    except NotFound:
        raise HTTPException(404, "conversation not found") from None


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: uuid.UUID, actor: Actor = Depends(get_actor), db: Session = Depends(get_db)
):
    try:
        chat_svc.delete_conversation(db, actor, conversation_id)
    except NotFound:
        raise HTTPException(404, "conversation not found") from None
    return Response(status_code=204)


@router.post("/messages/{message_id}/feedback", status_code=204)
def feedback(
    message_id: uuid.UUID,
    body: FeedbackIn,
    actor: Actor = Depends(get_actor),
    db: Session = Depends(get_db),
):
    try:
        chat_svc.record_feedback(db, actor, message_id, body.rating, body.reason)
    except NotFound:
        raise HTTPException(404, "message not found") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return Response(status_code=204)


@router.get("/suggested-questions")
def suggested(actor: Actor = Depends(get_actor), db: Session = Depends(get_db)):
    return chat_svc.suggested_questions(db, actor)
