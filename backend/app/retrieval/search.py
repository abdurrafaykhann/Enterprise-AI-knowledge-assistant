"""Hybrid retrieval: pgvector cosine + Postgres full-text, fused with Reciprocal Rank Fusion.

Authorization, organization isolation, current-version and filter conditions are all inside the
SQL WHERE clause of both searches (filter first, rank second).
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.db.models import Chunk, Document, DocumentVersion, VersionStatus
from app.retrieval.access import readable
from app.services.documents import Actor

RRF_K = 60


@dataclass
class SearchFilters:
    collection_ids: list[uuid.UUID] = field(default_factory=list)
    document_ids: list[uuid.UUID] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)  # document must have ALL of these tags
    mime_types: list[str] = field(default_factory=list)
    created_after: datetime | None = None
    created_before: datetime | None = None


@dataclass
class SearchHit:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_name: str
    version: int
    collection_id: uuid.UUID
    text: str
    page_start: int | None
    page_end: int | None
    section: str | None
    ordinal: int
    flagged_injection: bool
    similarity: float | None = None  # cosine similarity (1 - distance); None if not in vector top-N
    keyword_rank: float | None = None  # ts_rank_cd; None if no keyword match
    rrf_score: float = 0.0
    vector_position: int | None = None
    keyword_position: int | None = None


def _base(actor: Actor, filters: SearchFilters):
    stmt = (
        select(
            Chunk.id,
            Chunk.document_id,
            Document.name,
            DocumentVersion.version,
            Document.collection_id,
            Chunk.text,
            Chunk.page_start,
            Chunk.page_end,
            Chunk.section,
            Chunk.ordinal,
            Chunk.flagged_injection,
        )
        .join(Document, Document.id == Chunk.document_id)
        .join(DocumentVersion, DocumentVersion.id == Chunk.version_id)
        .where(
            Chunk.org_id == actor.org_id,  # redundant with readable(): defence in depth
            Document.current_version_id == Chunk.version_id,
            DocumentVersion.status == VersionStatus.ready,
            readable(actor),
        )
    )
    if filters.collection_ids:
        stmt = stmt.where(Document.collection_id.in_(filters.collection_ids))
    if filters.document_ids:
        stmt = stmt.where(Document.id.in_(filters.document_ids))
    for tag in filters.tags:
        stmt = stmt.where(Document.tags.contains([tag]))
    if filters.mime_types:
        stmt = stmt.where(DocumentVersion.mime_type.in_(filters.mime_types))
    if filters.created_after:
        stmt = stmt.where(Document.created_at >= filters.created_after)
    if filters.created_before:
        stmt = stmt.where(Document.created_at <= filters.created_before)
    return stmt


def _hit(row) -> SearchHit:
    return SearchHit(*row[:11])


def vector_search(
    db: Session, actor: Actor, embedding: list[float], limit: int, filters: SearchFilters
) -> list[tuple[SearchHit, float]]:
    distance = Chunk.embedding.cosine_distance(embedding)
    stmt = _base(actor, filters).add_columns(distance.label("dist")).order_by(distance).limit(limit)
    # Filtered HNSW scans can return too few rows; iterative scan keeps scanning until it has
    # enough results that satisfy the filters. Results are always authorized either way.
    try:
        with db.begin_nested():
            db.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
            db.execute(text("SET LOCAL hnsw.ef_search = 100"))
            rows = db.execute(stmt).all()
    except Exception:  # noqa: BLE001 - older pgvector without the setting
        rows = db.execute(stmt).all()
    return [(_hit(r), 1.0 - float(r[11])) for r in rows]


def keyword_search(
    db: Session, actor: Actor, query: str, limit: int, filters: SearchFilters
) -> list[tuple[SearchHit, float]]:
    tsq = func.websearch_to_tsquery("english", query)
    rank = func.ts_rank_cd(Chunk.tsv, tsq)
    stmt = (
        _base(actor, filters)
        .add_columns(rank.label("rank"))
        .where(Chunk.tsv.op("@@")(tsq))
        .order_by(rank.desc())
        .limit(limit)
    )
    return [(_hit(r), float(r[11])) for r in db.execute(stmt).all()]


def hybrid_search(
    db: Session,
    actor: Actor,
    query: str,
    embedding: list[float],
    top_k: int = 6,
    candidates: int = 30,
    filters: SearchFilters | None = None,
) -> list[SearchHit]:
    filters = filters or SearchFilters()
    merged: dict[uuid.UUID, SearchHit] = {}
    for pos, (hit, sim) in enumerate(vector_search(db, actor, embedding, candidates, filters)):
        hit.similarity, hit.vector_position = sim, pos + 1
        hit.rrf_score += 1.0 / (RRF_K + pos + 1)
        merged[hit.chunk_id] = hit
    for pos, (hit, rank) in enumerate(keyword_search(db, actor, query, candidates, filters)):
        existing = merged.setdefault(hit.chunk_id, hit)
        existing.keyword_rank, existing.keyword_position = rank, pos + 1
        existing.rrf_score += 1.0 / (RRF_K + pos + 1)
    ranked = sorted(merged.values(), key=lambda h: h.rrf_score, reverse=True)[:top_k]
    # a chunk that only matched by keyword still needs a similarity for the relevance display
    missing = [h for h in ranked if h.similarity is None]
    if missing:
        rows = db.execute(
            select(Chunk.id, Chunk.embedding.cosine_distance(embedding)).where(
                Chunk.id.in_([h.chunk_id for h in missing])
            )
        ).all()
        by_id = {cid: 1.0 - float(d) for cid, d in rows}
        for h in missing:
            h.similarity = by_id.get(h.chunk_id)
    return ranked
