"""Ingestion: Extract -> Clean -> Chunk -> Embed -> Store -> Searchable.

Chunks are written in one transaction at the very end, so a document is never half-searchable.
"""

import uuid
from datetime import UTC, datetime
from dataclasses import dataclass

import structlog
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.ai.embedder import Embedder
from app.db.models import Chunk, Document, DocumentVersion, Job, VersionStatus
from app.ingest.chunk import ChunkConfig, chunk_pages
from app.ingest.clean import clean_pages, looks_like_injection
from app.ingest.errors import IngestError, NoExtractableText
from app.ingest.extract import extract
from app.storage import Storage

log = structlog.get_logger()
EMBED_BATCH = 32


@dataclass
class WorkerContext:
    storage: Storage
    embedder: Embedder


def _progress(db: Session, job: Job | None, value: float) -> None:
    if job is not None:
        job.progress = round(min(value, 0.99), 3)
        job.locked_at = datetime.now(UTC)  # heartbeat: keeps long jobs from being reclaimed
        db.commit()


def process_version(
    db: Session, version_id: uuid.UUID, ctx: WorkerContext, job: Job | None = None
) -> None:
    version = db.get(DocumentVersion, version_id)
    if version is None:  # document deleted while the job waited in the queue
        log.info("ingest_skipped_deleted", version=str(version_id))
        return
    version.status, version.error_code, version.error_message = (
        VersionStatus.processing,
        None,
        None,
    )
    db.commit()
    try:
        _run(db, version, ctx, job)
    except IngestError as exc:
        db.rollback()
        version = db.get(DocumentVersion, version_id)
        version.status = VersionStatus.failed
        version.error_code, version.error_message = exc.code, exc.message
        db.commit()
        log.warning("ingest_failed", version=str(version_id), code=exc.code)
        raise  # the job runner records the job as failed (or retries, if retryable)
    except Exception:
        # Unexpected failure: the job runner will retry; mark failed so the UI is truthful.
        db.rollback()
        version = db.get(DocumentVersion, version_id)
        if version is not None and (job is None or job.attempts >= job.max_attempts):
            version.status = VersionStatus.failed
            version.error_code, version.error_message = (
                "internal_error",
                "Processing failed unexpectedly. It can be retried with Re-index.",
            )
            db.commit()
        raise


def _run(db: Session, version: DocumentVersion, ctx: WorkerContext, job: Job | None) -> None:
    data = ctx.storage.get(version.file_key)
    pages = clean_pages(extract(version.mime_type, data))
    _progress(db, job, 0.15)

    cfg = version.chunking_config or {}
    config = ChunkConfig(
        strategy=cfg.get("strategy", "recursive"),
        size=cfg.get("size", 800),
        overlap=cfg.get("overlap", 120),
    )
    drafts = chunk_pages(pages, config)
    if not drafts:
        raise NoExtractableText("No text remained after cleaning.")
    _progress(db, job, 0.25)

    vectors: list[list[float]] = []
    for i in range(0, len(drafts), EMBED_BATCH):
        batch = drafts[i : i + EMBED_BATCH]
        vectors.extend(ctx.embedder.embed_documents([d.text for d in batch]))
        _progress(db, job, 0.25 + 0.7 * len(vectors) / len(drafts))

    # Single transaction: replace this version's chunks, drop older versions' chunks, go live.
    document = db.get(Document, version.document_id)
    if document is None:  # deleted while processing
        return
    db.execute(delete(Chunk).where(Chunk.document_id == document.id))
    flagged = 0
    for ordinal, (d, vec) in enumerate(zip(drafts, vectors, strict=True)):
        inj = looks_like_injection(d.text)
        flagged += inj
        db.add(
            Chunk(
                org_id=version.org_id,
                document_id=document.id,
                version_id=version.id,
                ordinal=ordinal,
                text=d.text,
                page_start=d.page_start,
                page_end=d.page_end,
                section=d.section,
                char_start=d.char_start,
                char_end=d.char_end,
                flagged_injection=inj,
                embedding=vec,
            )
        )
    version.page_count = max((p.number or 0) for p in pages) or None
    version.embedding_model = ctx.embedder.model_name
    version.injection_flags = flagged
    version.status = VersionStatus.ready
    document.current_version_id = version.id
    db.commit()
    log.info("ingest_done", version=str(version.id), chunks=len(drafts), flagged=flagged)


def ingest_handler(ctx: WorkerContext):
    def handle(db: Session, job: Job) -> None:
        process_version(db, uuid.UUID(job.payload["version_id"]), ctx, job)

    return handle
