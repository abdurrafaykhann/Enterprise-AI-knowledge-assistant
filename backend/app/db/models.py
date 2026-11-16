"""Core schema.

Every tenant-owned table carries org_id so isolation can be enforced in queries and,
in Phase 8, by Postgres row-level security.
"""

import enum
import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import (
    text as sa_text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.core.config import get_settings

EMBED_DIM = get_settings().embedding_dim


class Base(DeclarativeBase):
    pass


def pk():
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=sa_text("gen_random_uuid()")
    )


def fk(target: str, **kw):
    ondelete = kw.pop("ondelete", "CASCADE")
    return mapped_column(UUID(as_uuid=True), ForeignKey(target, ondelete=ondelete), **kw)


def now():
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Role(str, enum.Enum):
    admin = "admin"
    employee = "employee"


class Permission(str, enum.Enum):
    read = "read"
    manage = "manage"


class PrincipalType(str, enum.Enum):
    user = "user"
    org = "org"  # everyone in the organization


class VersionStatus(str, enum.Enum):
    queued = "queued"
    processing = "processing"
    ready = "ready"
    failed = "failed"


class JobStatus(str, enum.Enum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    created_at: Mapped[datetime] = now()


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = pk()
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=sa_text("true"))
    created_at: Mapped[datetime] = now()


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("org_id", "user_id"),)
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = fk("organizations.id", index=True)
    user_id: Mapped[uuid.UUID] = fk("users.id", index=True)
    role: Mapped[Role] = mapped_column(
        Enum(Role, name="role"), default=Role.employee, server_default="employee"
    )
    created_at: Mapped[datetime] = now()


class AuthSession(Base):
    __tablename__ = "sessions"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID] = fk("users.id", index=True)
    org_id: Mapped[uuid.UUID] = fk("organizations.id")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)  # sha256 of cookie value
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = now()
    last_seen_at: Mapped[datetime] = now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Collection(Base):
    __tablename__ = "collections"
    __table_args__ = (UniqueConstraint("org_id", "name"),)
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = fk("organizations.id", index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    parent_id: Mapped[uuid.UUID | None] = fk("collections.id", ondelete="SET NULL", nullable=True)
    chunk_strategy: Mapped[str] = mapped_column(
        String(40), default="recursive", server_default="recursive"
    )
    chunk_size: Mapped[int] = mapped_column(Integer, default=800, server_default=sa_text("800"))
    chunk_overlap: Mapped[int] = mapped_column(Integer, default=120, server_default=sa_text("120"))
    created_at: Mapped[datetime] = now()


class CollectionAcl(Base):
    __tablename__ = "collection_acl"
    __table_args__ = (
        UniqueConstraint("collection_id", "principal_type", "principal_id"),
        Index("ix_collection_acl_lookup", "org_id", "principal_type", "principal_id"),
    )
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = fk("organizations.id")
    collection_id: Mapped[uuid.UUID] = fk("collections.id", index=True)
    principal_type: Mapped[PrincipalType] = mapped_column(
        Enum(PrincipalType, name="principal_type")
    )
    principal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    permission: Mapped[Permission] = mapped_column(
        Enum(Permission, name="permission"), default=Permission.read, server_default="read"
    )


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = fk("organizations.id", index=True)
    collection_id: Mapped[uuid.UUID] = fk("collections.id", index=True)
    name: Mapped[str] = mapped_column(String(500))
    tags: Mapped[list] = mapped_column(JSONB, default=list, server_default=sa_text("'[]'::jsonb"))
    owner_id: Mapped[uuid.UUID | None] = fk("users.id", ondelete="SET NULL", nullable=True)
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    # restricted=True means collection access does not apply; only document_acl grants count.
    restricted: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=sa_text("false")
    )
    created_at: Mapped[datetime] = now()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    versions: Mapped[list["DocumentVersion"]] = relationship(
        back_populates="document", passive_deletes=True
    )


class DocumentAcl(Base):
    __tablename__ = "document_acl"
    __table_args__ = (
        UniqueConstraint("document_id", "principal_type", "principal_id"),
        Index("ix_document_acl_lookup", "org_id", "principal_type", "principal_id"),
    )
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = fk("organizations.id")
    document_id: Mapped[uuid.UUID] = fk("documents.id", index=True)
    principal_type: Mapped[PrincipalType] = mapped_column(
        Enum(PrincipalType, name="principal_type", create_type=False)
    )
    principal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    permission: Mapped[Permission] = mapped_column(
        Enum(Permission, name="permission", create_type=False),
        default=Permission.read,
        server_default="read",
    )


class DocumentVersion(Base):
    __tablename__ = "document_versions"
    __table_args__ = (
        UniqueConstraint("document_id", "version"),
        Index("ix_versions_org_hash", "org_id", "sha256"),
    )
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = fk("organizations.id", index=True)
    document_id: Mapped[uuid.UUID] = fk("documents.id", index=True)
    version: Mapped[int] = mapped_column(Integer)
    file_key: Mapped[str] = mapped_column(String(500))  # random key, never the user filename
    original_filename: Mapped[str] = mapped_column(String(500))
    mime_type: Mapped[str] = mapped_column(String(120))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    page_count: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[VersionStatus] = mapped_column(
        Enum(VersionStatus, name="version_status"),
        default=VersionStatus.queued,
        server_default="queued",
    )
    error_code: Mapped[str | None] = mapped_column(String(60))
    error_message: Mapped[str | None] = mapped_column(Text)
    chunking_config: Mapped[dict] = mapped_column(
        JSONB, default=dict, server_default=sa_text("'{}'::jsonb")
    )
    embedding_model: Mapped[str | None] = mapped_column(String(120))
    injection_flags: Mapped[int] = mapped_column(Integer, default=0, server_default=sa_text("0"))
    created_by: Mapped[uuid.UUID | None] = fk("users.id", ondelete="SET NULL", nullable=True)
    created_at: Mapped[datetime] = now()
    document: Mapped[Document] = relationship(back_populates="versions")


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (
        UniqueConstraint("version_id", "ordinal"),
        Index("ix_chunks_org_doc", "org_id", "document_id"),
        Index("ix_chunks_tsv", "tsv", postgresql_using="gin"),
        Index(
            "ix_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = fk("organizations.id")
    document_id: Mapped[uuid.UUID] = fk("documents.id")
    version_id: Mapped[uuid.UUID] = fk("document_versions.id", index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    page_start: Mapped[int | None] = mapped_column(Integer)
    page_end: Mapped[int | None] = mapped_column(Integer)
    section: Mapped[str | None] = mapped_column(String(500))
    char_start: Mapped[int | None] = mapped_column(Integer)
    char_end: Mapped[int | None] = mapped_column(Integer)
    flagged_injection: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=sa_text("false")
    )
    tsv: Mapped[str] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english', text)", persisted=True)
    )
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBED_DIM))


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_claim", "status", "run_after"),)
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = fk("organizations.id")
    kind: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict] = mapped_column(
        JSONB, default=dict, server_default=sa_text("'{}'::jsonb")
    )
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, name="job_status"), default=JobStatus.queued, server_default="queued"
    )
    progress: Mapped[float] = mapped_column(Float, default=0.0, server_default=sa_text("0"))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default=sa_text("0"))
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, server_default=sa_text("3"))
    run_after: Mapped[datetime] = now()
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = now()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = fk("organizations.id", index=True)
    user_id: Mapped[uuid.UUID] = fk("users.id", index=True)
    title: Mapped[str] = mapped_column(
        String(300), default="New conversation", server_default="New conversation"
    )
    created_at: Mapped[datetime] = now()
    updated_at: Mapped[datetime] = now()


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (CheckConstraint("role in ('user','assistant')", name="ck_message_role"),)
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = fk("organizations.id")
    conversation_id: Mapped[uuid.UUID] = fk("conversations.id", index=True)
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    support_level: Mapped[str | None] = mapped_column(String(30))  # supported|partial|not_found
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    model: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = now()


class MessageSource(Base):
    __tablename__ = "message_sources"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = fk("organizations.id")
    message_id: Mapped[uuid.UUID] = fk("messages.id", index=True)
    chunk_id: Mapped[uuid.UUID | None] = fk("chunks.id", ondelete="SET NULL", nullable=True)
    rank: Mapped[int] = mapped_column(Integer)
    score: Mapped[float] = mapped_column(Float)
    cited: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_text("false"))


class Feedback(Base):
    __tablename__ = "feedback"
    __table_args__ = (UniqueConstraint("message_id", "user_id"),)
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = fk("organizations.id")
    message_id: Mapped[uuid.UUID] = fk("messages.id")
    user_id: Mapped[uuid.UUID] = fk("users.id")
    rating: Mapped[int] = mapped_column(Integer)  # 1 or -1
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = now()


class ToolCall(Base):
    __tablename__ = "tool_calls"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = fk("organizations.id", index=True)
    user_id: Mapped[uuid.UUID] = fk("users.id")
    conversation_id: Mapped[uuid.UUID | None] = fk(
        "conversations.id", ondelete="SET NULL", nullable=True
    )
    tool: Mapped[str] = mapped_column(String(80))
    arguments: Mapped[dict] = mapped_column(JSONB, default=dict)
    result_summary: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30))  # ok|error|denied|pending_approval
    created_at: Mapped[datetime] = now()


class PendingAction(Base):
    __tablename__ = "pending_actions"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = fk("organizations.id", index=True)
    user_id: Mapped[uuid.UUID] = fk("users.id")
    tool_call_id: Mapped[uuid.UUID | None] = fk("tool_calls.id", ondelete="SET NULL", nullable=True)
    action: Mapped[str] = mapped_column(String(80))
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending")
    decided_by: Mapped[uuid.UUID | None] = fk("users.id", ondelete="SET NULL", nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = now()


class AuditLog(Base):
    """Deliberately has no foreign keys so entries survive deletion of what they describe."""

    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_org_time", "org_id", "created_at"),)
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    action: Mapped[str] = mapped_column(String(80))
    target_type: Mapped[str | None] = mapped_column(String(60))
    target_id: Mapped[str | None] = mapped_column(String(80))
    meta: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=sa_text("'{}'::jsonb"))
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = now()


class UsageCounter(Base):
    __tablename__ = "usage_counters"
    __table_args__ = (UniqueConstraint("org_id", "user_id", "metric", "day"),)
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = fk("organizations.id")
    user_id: Mapped[uuid.UUID | None] = fk("users.id", ondelete="SET NULL", nullable=True)
    metric: Mapped[str] = mapped_column(String(60))
    day: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    count: Mapped[int] = mapped_column(BigInteger, default=0, server_default=sa_text("0"))


class OrgSettings(Base):
    __tablename__ = "org_settings"
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        primary_key=True,
    )
    retention_days: Mapped[int | None] = mapped_column(Integer)
    daily_question_limit: Mapped[int] = mapped_column(
        Integer, default=200, server_default=sa_text("200")
    )
    max_storage_mb: Mapped[int] = mapped_column(Integer, default=500, server_default=sa_text("500"))
    enabled_tools: Mapped[list] = mapped_column(
        JSONB, default=list, server_default=sa_text("'[]'::jsonb")
    )
    agent_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=sa_text("false")
    )


class Report(Base):
    """Internal reports generated by the agent. Stored inside the app only; nothing is sent."""

    __tablename__ = "reports"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = fk("organizations.id", index=True)
    user_id: Mapped[uuid.UUID] = fk("users.id")
    title: Mapped[str] = mapped_column(String(300))
    body_md: Mapped[str] = mapped_column(Text)
    sources: Mapped[list] = mapped_column(
        JSONB, default=list, server_default=sa_text("'[]'::jsonb")
    )
    created_at: Mapped[datetime] = now()
