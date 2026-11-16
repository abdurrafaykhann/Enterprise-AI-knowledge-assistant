"""Administration: members, sharing (ACLs), organization settings, retention."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.api.documents import require_admin
from app.core.config import get_settings
from app.db.models import (
    AuthSession,
    Collection,
    CollectionAcl,
    Document,
    DocumentAcl,
    DocumentVersion,
    Membership,
    OrgSettings,
    Permission,
    PrincipalType,
    Role,
    User,
)
from app.db.session import AppSessionLocal, get_db
from app.security import hash_password
from app.services import retention
from app.services.documents import Actor, audit

router = APIRouter(prefix="/api")


# ---- members ---------------------------------------------------------------------------------


class MemberIn(BaseModel):
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    name: str = Field(min_length=1, max_length=200)
    role: Literal["admin", "employee"] = "employee"
    password: str | None = Field(default=None, max_length=256)


class RoleIn(BaseModel):
    role: Literal["admin", "employee"]


def _admins(db: Session, org_id: uuid.UUID) -> int:
    return db.execute(
        select(func.count())
        .select_from(Membership)
        .where(Membership.org_id == org_id, Membership.role == Role.admin)
    ).scalar_one()


@router.get("/org/members")
def members(actor: Actor = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.execute(
        select(User, Membership)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.org_id == actor.org_id)
        .order_by(User.name)
    ).all()
    return [
        {
            "id": u.id,
            "name": u.name,
            "email": u.email,
            "role": m.role.value,
            "is_active": u.is_active,
        }
        for u, m in rows
    ]


@router.post("/org/members", status_code=201)
def add_member(
    body: MemberIn, actor: Actor = Depends(require_admin), db: Session = Depends(get_db)
):
    email = body.email.strip().lower()
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is None:
        if not body.password or len(body.password) < get_settings().min_password_length:
            raise HTTPException(
                422,
                f"Set an initial password of at least "
                f"{get_settings().min_password_length} characters.",
            )
        user = User(email=email, name=body.name.strip(), password_hash=hash_password(body.password))
        db.add(user)
        db.flush()
    elif db.execute(
        select(Membership).where(Membership.org_id == actor.org_id, Membership.user_id == user.id)
    ).first():
        raise HTTPException(409, "This person is already a member.")
    db.add(Membership(org_id=actor.org_id, user_id=user.id, role=Role(body.role)))
    audit(db, actor, "member.add", "user", user.id, role=body.role)
    db.commit()
    return {"id": user.id, "email": user.email, "name": user.name, "role": body.role}


def _membership(db: Session, actor: Actor, user_id: uuid.UUID) -> Membership:
    m = db.execute(
        select(Membership).where(Membership.org_id == actor.org_id, Membership.user_id == user_id)
    ).scalar_one_or_none()
    if m is None:
        raise HTTPException(404, "member not found")
    return m


@router.patch("/org/members/{user_id}")
def set_role(
    user_id: uuid.UUID,
    body: RoleIn,
    actor: Actor = Depends(require_admin),
    db: Session = Depends(get_db),
):
    m = _membership(db, actor, user_id)
    if m.role == Role.admin and body.role != "admin" and _admins(db, actor.org_id) <= 1:
        raise HTTPException(409, "An organization needs at least one administrator.")
    m.role = Role(body.role)
    audit(db, actor, "member.role", "user", user_id, role=body.role)
    db.commit()
    return {"id": user_id, "role": body.role}


@router.delete("/org/members/{user_id}", status_code=204)
def remove_member(
    user_id: uuid.UUID, actor: Actor = Depends(require_admin), db: Session = Depends(get_db)
):
    m = _membership(db, actor, user_id)
    if m.role == Role.admin and _admins(db, actor.org_id) <= 1:
        raise HTTPException(409, "An organization needs at least one administrator.")
    db.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == user_id,
            AuthSession.org_id == actor.org_id,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=func.now())
    )
    db.execute(
        delete(CollectionAcl).where(
            CollectionAcl.org_id == actor.org_id,
            CollectionAcl.principal_type == PrincipalType.user,
            CollectionAcl.principal_id == user_id,
        )
    )
    db.execute(
        delete(DocumentAcl).where(
            DocumentAcl.org_id == actor.org_id,
            DocumentAcl.principal_type == PrincipalType.user,
            DocumentAcl.principal_id == user_id,
        )
    )
    db.delete(m)
    audit(db, actor, "member.remove", "user", user_id)
    db.commit()


# ---- sharing ---------------------------------------------------------------------------------


class GrantIn(BaseModel):
    principal_type: Literal["user", "org"]
    principal_id: uuid.UUID | None = None
    permission: Literal["read", "manage"] = "read"


class AccessIn(BaseModel):
    grants: list[GrantIn] = Field(default_factory=list, max_length=200)
    restricted: bool | None = None  # documents only


def _grants(db: Session, model, key, target_id, org_id) -> list[dict]:
    rows = db.execute(select(model).where(key == target_id, model.org_id == org_id)).scalars().all()
    names = {
        u.id: u.name
        for u in db.execute(
            select(User)
            .join(Membership, Membership.user_id == User.id)
            .where(Membership.org_id == org_id)
        ).scalars()
    }
    return [
        {
            "principal_type": r.principal_type.value,
            "principal_id": r.principal_id,
            "name": "Everyone in the organization"
            if r.principal_type == PrincipalType.org
            else names.get(r.principal_id, "Former member"),
            "permission": r.permission.value,
        }
        for r in rows
    ]


def _replace(db: Session, actor: Actor, model, id_field: str, target_id, grants: list[GrantIn]):
    member_ids = set(
        db.execute(select(Membership.user_id).where(Membership.org_id == actor.org_id)).scalars()
    )
    clean: dict[tuple[PrincipalType, uuid.UUID], Permission] = {}
    for g in grants:
        if g.principal_type == "org":
            clean[(PrincipalType.org, actor.org_id)] = Permission(g.permission)
        else:
            if g.principal_id not in member_ids:
                raise HTTPException(
                    422, "Grants can only be given to members of this organization."
                )
            clean[(PrincipalType.user, g.principal_id)] = Permission(g.permission)
    db.execute(
        delete(model).where(getattr(model, id_field) == target_id, model.org_id == actor.org_id)
    )
    for (ptype, pid), perm in clean.items():
        db.add(
            model(
                org_id=actor.org_id,
                principal_type=ptype,
                principal_id=pid,
                permission=perm,
                **{id_field: target_id},
            )
        )


@router.get("/collections/{collection_id}/access")
def collection_access(
    collection_id: uuid.UUID, actor: Actor = Depends(require_admin), db: Session = Depends(get_db)
):
    c = db.get(Collection, collection_id)
    if c is None or c.org_id != actor.org_id:
        raise HTTPException(404, "collection not found")
    return {"grants": _grants(db, CollectionAcl, CollectionAcl.collection_id, c.id, actor.org_id)}


@router.put("/collections/{collection_id}/access")
def set_collection_access(
    collection_id: uuid.UUID,
    body: AccessIn,
    actor: Actor = Depends(require_admin),
    db: Session = Depends(get_db),
):
    c = db.get(Collection, collection_id)
    if c is None or c.org_id != actor.org_id:
        raise HTTPException(404, "collection not found")
    _replace(db, actor, CollectionAcl, "collection_id", c.id, body.grants)
    audit(db, actor, "collection.access", "collection", c.id, grants=len(body.grants))
    db.commit()
    return {"grants": _grants(db, CollectionAcl, CollectionAcl.collection_id, c.id, actor.org_id)}


def _doc(db: Session, actor: Actor, document_id: uuid.UUID) -> Document:
    d = db.get(Document, document_id)
    if d is None or d.org_id != actor.org_id or d.deleted_at is not None:
        raise HTTPException(404, "document not found")
    return d


@router.get("/documents/{document_id}/access")
def document_access(
    document_id: uuid.UUID, actor: Actor = Depends(require_admin), db: Session = Depends(get_db)
):
    d = _doc(db, actor, document_id)
    return {
        "restricted": d.restricted,
        "grants": _grants(db, DocumentAcl, DocumentAcl.document_id, d.id, actor.org_id),
    }


@router.put("/documents/{document_id}/access")
def set_document_access(
    document_id: uuid.UUID,
    body: AccessIn,
    actor: Actor = Depends(require_admin),
    db: Session = Depends(get_db),
):
    d = _doc(db, actor, document_id)
    if body.restricted is not None:
        d.restricted = body.restricted
    _replace(db, actor, DocumentAcl, "document_id", d.id, body.grants)
    audit(
        db,
        actor,
        "document.access",
        "document",
        d.id,
        restricted=d.restricted,
        grants=len(body.grants),
    )
    db.commit()
    return {
        "restricted": d.restricted,
        "grants": _grants(db, DocumentAcl, DocumentAcl.document_id, d.id, actor.org_id),
    }


# ---- organization settings and retention -----------------------------------------------------


class SettingsIn(BaseModel):
    retention_days: int | None = Field(default=None, ge=1, le=3650)
    daily_question_limit: int = Field(default=200, ge=1, le=100000)
    max_storage_mb: int = Field(default=500, ge=1, le=1_000_000)


def _settings(db: Session, org_id: uuid.UUID) -> OrgSettings:
    row = db.get(OrgSettings, org_id)
    if row is None:
        row = OrgSettings(org_id=org_id, enabled_tools=[], agent_enabled=False)
        db.add(row)
        db.flush()
    return row


def _settings_out(row: OrgSettings, used_mb: float) -> dict:
    return {
        "retention_days": row.retention_days,
        "daily_question_limit": row.daily_question_limit,
        "max_storage_mb": row.max_storage_mb,
        "storage_used_mb": round(used_mb, 2),
    }


def storage_used_mb(db: Session, org_id: uuid.UUID) -> float:
    total = db.execute(
        select(func.coalesce(func.sum(DocumentVersion.size_bytes), 0)).where(
            DocumentVersion.org_id == org_id
        )
    ).scalar_one()
    return float(total) / 1024 / 1024


@router.get("/admin/settings")
def get_org_settings(actor: Actor = Depends(require_admin), db: Session = Depends(get_db)):
    return _settings_out(_settings(db, actor.org_id), storage_used_mb(db, actor.org_id))


@router.put("/admin/settings")
def put_org_settings(
    body: SettingsIn, actor: Actor = Depends(require_admin), db: Session = Depends(get_db)
):
    row = _settings(db, actor.org_id)
    row.retention_days, row.daily_question_limit = body.retention_days, body.daily_question_limit
    row.max_storage_mb = body.max_storage_mb
    audit(db, actor, "settings.update", "org_settings", actor.org_id, **body.model_dump())
    db.commit()
    return _settings_out(row, storage_used_mb(db, actor.org_id))


@router.post("/admin/retention/run")
def run_retention(actor: Actor = Depends(require_admin), db: Session = Depends(get_db)):
    row = _settings(db, actor.org_id)
    if row.retention_days is None:
        raise HTTPException(409, "No retention period is configured.")
    n = retention.sweep_org(db, actor.org_id, row.retention_days)
    audit(db, actor, "retention.run", "org_settings", actor.org_id, conversations_deleted=n)
    db.commit()
    return {"conversations_deleted": n}


__all__ = ["router", "AppSessionLocal"]
