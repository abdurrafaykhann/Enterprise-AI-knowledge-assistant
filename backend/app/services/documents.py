"""Document lifecycle: upload (validate, dedupe, version), re-index, delete."""

import hashlib
import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    AuditLog,
    Collection,
    Document,
    DocumentVersion,
    OrgSettings,
    VersionStatus,
)
from app.ingest.chunk import ChunkConfig
from app.ingest.detect import detect_mime, sanitize_filename
from app.ingest.errors import FileTooLarge
from app.jobs import enqueue
from app.storage import Storage


class NotFound(Exception):
    pass


@dataclass
class Actor:
    user_id: uuid.UUID
    org_id: uuid.UUID
    role: str  # admin | employee
    session_id: uuid.UUID | None = None


@dataclass
class UploadResult:
    document: Document
    version: DocumentVersion
    outcome: Literal["created", "new_version", "duplicate"]


def audit(db: Session, actor: Actor, action: str, target_type: str, target_id, **meta) -> None:
    db.add(
        AuditLog(
            org_id=actor.org_id,
            actor_id=actor.user_id,
            action=action,
            target_type=target_type,
            target_id=str(target_id),
            meta=meta,
        )
    )


def get_collection(db: Session, actor: Actor, collection_id: uuid.UUID) -> Collection:
    col = db.get(Collection, collection_id)
    if col is None or col.org_id != actor.org_id:
        raise NotFound("collection not found")
    return col


def get_document(db: Session, actor: Actor, document_id: uuid.UUID) -> Document:
    doc = db.get(Document, document_id)
    if doc is None or doc.org_id != actor.org_id or doc.deleted_at is not None:
        raise NotFound("document not found")
    return doc


def _chunking_config(col: Collection) -> dict:
    return {"strategy": col.chunk_strategy, "size": col.chunk_size, "overlap": col.chunk_overlap}


def upload(
    db: Session,
    storage: Storage,
    actor: Actor,
    collection_id: uuid.UUID,
    filename: str,
    data: bytes,
    tags: list[str] | None = None,
) -> UploadResult:
    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    if len(data) > max_bytes:
        raise FileTooLarge(f"The file exceeds the {get_settings().max_upload_mb} MB limit.")
    filename = sanitize_filename(filename)
    quota_mb = (
        db.execute(
            select(OrgSettings.max_storage_mb).where(OrgSettings.org_id == actor.org_id)
        ).scalar()
        or 500
    )
    used = db.execute(
        select(func.coalesce(func.sum(DocumentVersion.size_bytes), 0)).where(
            DocumentVersion.org_id == actor.org_id
        )
    ).scalar_one()
    if used + len(data) > quota_mb * 1024 * 1024:
        raise FileTooLarge(
            f"This upload would exceed the organization's {quota_mb} MB storage limit."
        )
    mime = detect_mime(filename, data)  # raises UnsupportedFileType / EmptyFile: nothing stored
    col = get_collection(db, actor, collection_id)
    sha = hashlib.sha256(data).hexdigest()

    dup = db.execute(
        select(DocumentVersion)
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(
            DocumentVersion.org_id == actor.org_id,
            DocumentVersion.sha256 == sha,
            DocumentVersion.status != VersionStatus.failed,
            Document.deleted_at.is_(None),
        )
        .limit(1)
    ).scalar_one_or_none()
    if dup is not None:
        return UploadResult(db.get(Document, dup.document_id), dup, "duplicate")

    doc = db.execute(
        select(Document).where(
            Document.org_id == actor.org_id,
            Document.collection_id == col.id,
            Document.name == filename,
            Document.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    outcome: Literal["created", "new_version"] = "new_version"
    if doc is None:
        outcome = "created"
        doc = Document(
            org_id=actor.org_id,
            collection_id=col.id,
            name=filename,
            tags=sorted({t[:50] for t in (tags or [])})[:30],
            owner_id=actor.user_id,
        )
        db.add(doc)
        db.flush()
        number = 1
    else:
        number = (
            db.execute(
                select(func.max(DocumentVersion.version)).where(
                    DocumentVersion.document_id == doc.id
                )
            ).scalar()
            or 0
        ) + 1

    key = storage.put(str(actor.org_id), data)
    version = DocumentVersion(
        org_id=actor.org_id,
        document_id=doc.id,
        version=number,
        file_key=key,
        original_filename=filename,
        mime_type=mime,
        size_bytes=len(data),
        sha256=sha,
        status=VersionStatus.queued,
        chunking_config=_chunking_config(col),
        created_by=actor.user_id,
    )
    try:
        db.add(version)
        db.flush()
        enqueue(db, actor.org_id, "ingest_version", {"version_id": str(version.id)})
        audit(db, actor, "document.upload", "document", doc.id, version=number, sha256=sha[:12])
        db.commit()
    except Exception:
        db.rollback()
        storage.delete(key)  # do not leave an orphaned file behind
        raise
    return UploadResult(doc, version, outcome)


def latest_version(db: Session, doc: Document) -> DocumentVersion:
    return db.execute(
        select(DocumentVersion)
        .where(DocumentVersion.document_id == doc.id)
        .order_by(DocumentVersion.version.desc())
        .limit(1)
    ).scalar_one()


def reindex(
    db: Session, actor: Actor, document_id: uuid.UUID, config: ChunkConfig | None = None
) -> DocumentVersion:
    doc = get_document(db, actor, document_id)
    version = latest_version(db, doc)
    if config is not None:
        config.validate()
        version.chunking_config = {
            "strategy": config.strategy,
            "size": config.size,
            "overlap": config.overlap,
        }
    version.status, version.error_code, version.error_message = VersionStatus.queued, None, None
    enqueue(db, actor.org_id, "ingest_version", {"version_id": str(version.id)})
    audit(db, actor, "document.reindex", "document", doc.id, version=version.version)
    db.commit()
    return version


def delete_document(db: Session, storage: Storage, actor: Actor, document_id: uuid.UUID) -> None:
    """Hard delete: stored files, versions, chunks and vectors all go. Audit entry stays."""
    doc = get_document(db, actor, document_id)
    keys = [
        k
        for (k,) in db.execute(
            select(DocumentVersion.file_key).where(DocumentVersion.document_id == doc.id)
        )
    ]
    name = doc.name
    db.delete(doc)  # versions and chunks cascade via ON DELETE CASCADE
    audit(db, actor, "document.delete", "document", document_id, name=name, versions=len(keys))
    db.commit()
    for key in keys:  # after commit: a failed commit never leaves rows without files
        storage.delete(key)
