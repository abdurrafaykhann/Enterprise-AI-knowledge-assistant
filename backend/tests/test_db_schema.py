"""Needs the pgvector Postgres from docker-compose. Skips (loudly, with the reason) if unreachable."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def engine():
    url = get_settings().test_database_url
    eng = create_engine(url)
    try:
        with eng.connect() as c:
            c.execute(text("select 1"))
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"test database unreachable: {exc.__class__.__name__}")
    with eng.begin() as c:
        c.execute(text("drop schema public cascade; create schema public"))
        for ext in ("vector", "pg_trgm", "pgcrypto"):
            c.execute(text(f"create extension if not exists {ext}"))
    env = {**os.environ, "ALEMBIC_DATABASE_URL": url}
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, env=env, check=True
    )
    return eng


def test_migrations_create_core_tables(engine):
    with engine.connect() as c:
        names = {
            r[0]
            for r in c.execute(text("select tablename from pg_tables where schemaname='public'"))
        }
    for t in (
        "organizations",
        "users",
        "memberships",
        "collections",
        "documents",
        "document_versions",
        "chunks",
        "jobs",
        "conversations",
        "messages",
        "audit_log",
    ):
        assert t in names


def test_chunk_roundtrip_vector_and_fulltext(engine):
    dim = get_settings().embedding_dim
    vec = "[" + ",".join(["0.1"] * dim) + "]"
    with engine.begin() as c:
        org = c.execute(
            text("insert into organizations(name,slug) values('A','a') returning id")
        ).scalar()
        col = c.execute(
            text("insert into collections(org_id,name) values(:o,'HR') returning id"), {"o": org}
        ).scalar()
        doc = c.execute(
            text(
                "insert into documents(org_id,collection_id,name) values(:o,:c,'p.pdf') returning id"
            ),
            {"o": org, "c": col},
        ).scalar()
        ver = c.execute(
            text(
                "insert into document_versions(org_id,document_id,version,file_key,original_filename,mime_type,size_bytes,sha256,status) values(:o,:d,1,'k','p.pdf','application/pdf',1,'h','ready') returning id"
            ),
            {"o": org, "d": doc},
        ).scalar()
        c.execute(
            text(
                "insert into chunks(org_id,document_id,version_id,ordinal,text,embedding) values(:o,:d,:v,0,'annual leave is 25 days',:e)"
            ),
            {"o": org, "d": doc, "v": ver, "e": vec},
        )
        hit = c.execute(
            text("select count(*) from chunks where tsv @@ plainto_tsquery('english','leave days')")
        ).scalar()
        near = c.execute(
            text("select count(*) from (select 1 from chunks order by embedding <=> :e limit 1) x"),
            {"e": vec},
        ).scalar()
    assert hit == 1 and near == 1


def test_cross_org_collection_names_may_repeat_but_not_within_org(engine):
    with engine.begin() as c:
        a = c.execute(
            text("insert into organizations(name,slug) values('B','b') returning id")
        ).scalar()
        c.execute(text("insert into collections(org_id,name) values(:o,'Legal')"), {"o": a})
    with pytest.raises(IntegrityError):
        with engine.begin() as c:
            c.execute(
                text(
                    "insert into collections(org_id,name) values((select id from organizations where slug='b'),'Legal')"
                )
            )
