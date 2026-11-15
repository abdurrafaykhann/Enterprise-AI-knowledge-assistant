"""Collections and documents API.

Phase 4 scope: every query is scoped to the caller's organization. Per-collection and
per-document permissions (and admin-only management) are enforced in Phase 8.
"""

import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_storage
from app.core.config import get_settings
from app.db.models import Chunk, Collection, Document, DocumentVersion, Job
from app.db.session import get_db
from app.ingest.chunk import ChunkConfig
from app.ingest.errors import EmptyFile, FileTooLarge, UnsupportedFileType
from app.services import documents as svc
from app.services.documents import Actor, NotFound
from app.storage import Storage

router = APIRouter(prefix="/api")


class CollectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    chunk_strategy: str = "recursive"
    chunk_size: int = 800
    chunk_overlap: int = 120


class ReindexIn(BaseModel):
    chunk_strategy: str | None = None
    chunk_size: int | None = None
    chunk_overlap: int | None = None


def _col(c: Collection) -> dict:
    return {
        "id": c.id,
        "name": c.name,
        "description": c.description,
        "chunk_strategy": c.chunk_strategy,
        "chunk_size": c.chunk_size,
        "chunk_overlap": c.chunk_overlap,
    }


def _version(db: Session, v: DocumentVersion) -> dict:
    job = db.execute(
        select(Job)
        .where(Job.payload["version_id"].astext == str(v.id))
        .order_by(Job.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    chunk_count = db.execute(
        select(func.count()).select_from(Chunk).where(Chunk.version_id == v.id)
    ).scalar_one()
    return {
        "id": v.id,
        "version": v.version,
        "status": v.status.value,
        "progress": job.progress if job else None,
        "error_code": v.error_code,
        "error_message": v.error_message,
        "mime_type": v.mime_type,
        "size_bytes": v.size_bytes,
        "page_count": v.page_count,
        "chunk_count": chunk_count,
        "injection_flags": v.injection_flags,
        "embedding_model": v.embedding_model,
        "chunking_config": v.chunking_config,
        "created_at": v.created_at,
    }


def _doc(db: Session, d: Document, with_versions: bool = False) -> dict:
    versions = (
        db.execute(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == d.id)
            .order_by(DocumentVersion.version.desc())
        )
        .scalars()
        .all()
    )
    out = {
        "id": d.id,
        "name": d.name,
        "collection_id": d.collection_id,
        "tags": d.tags,
        "created_at": d.created_at,
        "latest": _version(db, versions[0]) if versions else None,
    }
    if with_versions:
        out["versions"] = [_version(db, v) for v in versions]
    return out


@router.post("/collections", status_code=201)
def create_collection(
    body: CollectionIn, actor: Actor = Depends(get_actor), db: Session = Depends(get_db)
):
    try:
        ChunkConfig(body.chunk_strategy, body.chunk_size, body.chunk_overlap).validate()
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    exists = db.execute(
        select(Collection.id).where(Collection.org_id == actor.org_id, Collection.name == body.name)
    ).first()
    if exists:
        raise HTTPException(409, "A collection with this name already exists")
    col = Collection(org_id=actor.org_id, **body.model_dump())
    db.add(col)
    svc.audit(db, actor, "collection.create", "collection", "new", name=body.name)
    db.commit()
    return _col(col)


@router.get("/collections")
def list_collections(actor: Actor = Depends(get_actor), db: Session = Depends(get_db)):
    rows = db.execute(
        select(Collection).where(Collection.org_id == actor.org_id).order_by(Collection.name)
    ).scalars()
    return [_col(c) for c in rows]


@router.post("/documents")
async def upload_document(
    response: Response,
    file: UploadFile = File(...),
    collection_id: uuid.UUID = Form(...),
    tags: str = Form(default=""),
    actor: Actor = Depends(get_actor),
    db: Session = Depends(get_db),
    storage: Storage = Depends(get_storage),
):
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)  # never buffer more than limit + 1 byte
    try:
        result = svc.upload(
            db,
            storage,
            actor,
            collection_id,
            file.filename or "upload",
            data,
            [t.strip() for t in tags.split(",") if t.strip()],
        )
    except FileTooLarge as exc:
        raise HTTPException(413, {"code": exc.code, "message": exc.message}) from None
    except (UnsupportedFileType, EmptyFile) as exc:
        raise HTTPException(400, {"code": exc.code, "message": exc.message}) from None
    except NotFound as exc:
        raise HTTPException(404, str(exc)) from None
    response.status_code = 200 if result.outcome == "duplicate" else 201
    return {"outcome": result.outcome, "document": _doc(db, result.document)}


@router.get("/documents")
def list_documents(
    collection_id: uuid.UUID | None = None,
    actor: Actor = Depends(get_actor),
    db: Session = Depends(get_db),
):
    stmt = select(Document).where(Document.org_id == actor.org_id, Document.deleted_at.is_(None))
    if collection_id:
        stmt = stmt.where(Document.collection_id == collection_id)
    docs = db.execute(stmt.order_by(Document.created_at.desc())).scalars().all()
    return [_doc(db, d) for d in docs]


@router.get("/documents/{document_id}")
def get_document(
    document_id: uuid.UUID, actor: Actor = Depends(get_actor), db: Session = Depends(get_db)
):
    try:
        return _doc(db, svc.get_document(db, actor, document_id), with_versions=True)
    except NotFound:
        raise HTTPException(404, "document not found") from None


@router.post("/documents/{document_id}/reindex", status_code=202)
def reindex_document(
    document_id: uuid.UUID,
    body: ReindexIn | None = None,
    actor: Actor = Depends(get_actor),
    db: Session = Depends(get_db),
):
    try:
        doc = svc.get_document(db, actor, document_id)
        config = None
        if body and any(v is not None for v in body.model_dump().values()):
            current = svc.latest_version(db, doc).chunking_config or {}
            config = ChunkConfig(
                body.chunk_strategy or current.get("strategy", "recursive"),
                body.chunk_size or current.get("size", 800),
                body.chunk_overlap
                if body.chunk_overlap is not None
                else current.get("overlap", 120),
            )
        svc.reindex(db, actor, document_id, config)
    except NotFound:
        raise HTTPException(404, "document not found") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return _doc(db, doc, with_versions=True)


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(
    document_id: uuid.UUID,
    actor: Actor = Depends(get_actor),
    db: Session = Depends(get_db),
    storage: Storage = Depends(get_storage),
):
    try:
        svc.delete_document(db, storage, actor, document_id)
    except NotFound:
        raise HTTPException(404, "document not found") from None
    return Response(status_code=204)
