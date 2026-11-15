"""AccessPolicy: the ONE place that decides which documents a user may read.

Every retrieval path (search, chat, agent tools, previews) must filter through `readable()`.
The filter is a SQL predicate, so unauthorized rows are never retrieved, ranked or sent to a model.

Rule:
  * Always: document is in the actor's organization and not deleted.
  * Admin: may read everything in the organization.
  * Employee:
      - restricted document  -> needs a grant on the document (user, or org-wide)
      - normal document      -> needs a grant on its collection (user, or org-wide)
                                 or a grant on the document itself
"""

import uuid

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.sql.elements import ColumnElement

from app.db.models import CollectionAcl, Document, DocumentAcl, PrincipalType
from app.services.documents import Actor


def _principal(acl, actor: Actor) -> ColumnElement[bool]:
    return or_(
        and_(acl.principal_type == PrincipalType.user, acl.principal_id == actor.user_id),
        and_(acl.principal_type == PrincipalType.org, acl.principal_id == actor.org_id),
    )


def readable(actor: Actor) -> ColumnElement[bool]:
    """Boolean SQL expression over the `documents` table."""
    in_org = and_(Document.org_id == actor.org_id, Document.deleted_at.is_(None))
    if actor.role == "admin":
        return in_org
    doc_grant = exists(
        select(DocumentAcl.id).where(
            DocumentAcl.document_id == Document.id,
            DocumentAcl.org_id == actor.org_id,
            _principal(DocumentAcl, actor),
        )
    )
    col_grant = exists(
        select(CollectionAcl.id).where(
            CollectionAcl.collection_id == Document.collection_id,
            CollectionAcl.org_id == actor.org_id,
            _principal(CollectionAcl, actor),
        )
    )
    return and_(in_org, or_(doc_grant, and_(Document.restricted.is_(False), col_grant)))


def can_read_document(db, actor: Actor, document_id: uuid.UUID) -> bool:
    return (
        db.execute(select(Document.id).where(Document.id == document_id, readable(actor))).first()
        is not None
    )
