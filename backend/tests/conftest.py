import io
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.ai.embedder import HashEmbedder
from app.core.config import get_settings
from app.db.models import Membership, Organization, Role, User
from app.db.session import get_db
from app.ingest.pipeline import WorkerContext, ingest_handler
from app.jobs import run_until_empty
from app.storage import LocalStorage

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def engine():
    url = get_settings().test_database_url
    eng = create_engine(url)
    try:
        with eng.connect() as c:
            c.execute(text("select 1"))
    except Exception as exc:  # noqa: BLE001
        if os.environ.get("ALLOW_DB_SKIP") == "1":
            pytest.skip(f"test database unreachable: {exc.__class__.__name__}")
        pytest.fail(
            f"test database unreachable ({exc.__class__.__name__}). Start it with "
            "`docker compose up -d db` (set ALLOW_DB_SKIP=1 to skip DB tests deliberately)."
        )
    with eng.begin() as c:
        c.execute(text("drop schema public cascade; create schema public"))
        c.execute(
            text(
                "DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'atlas_app') THEN "
                "CREATE ROLE atlas_app LOGIN PASSWORD 'atlas_app' NOSUPERUSER; END IF; END $$"
            )
        )
        c.execute(text("GRANT CONNECT ON DATABASE atlas_test TO atlas_app"))
        for ext in ("vector", "pg_trgm", "pgcrypto"):
            c.execute(text(f"create extension if not exists {ext}"))
    env = {**os.environ, "ALEMBIC_DATABASE_URL": url}
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, env=env, check=True
    )
    return eng


@pytest.fixture(autouse=True)
def clean_db(request):
    """Empty every table before each DB-using test."""
    if "engine" not in request.fixturenames and "client" not in request.fixturenames:
        yield
        return
    eng = request.getfixturevalue("engine")
    with eng.begin() as c:
        tables = [
            r[0]
            for r in c.execute(
                text(
                    "select tablename from pg_tables "
                    "where schemaname='public' and tablename <> 'alembic_version'"
                )
            )
        ]
        c.execute(text("truncate " + ", ".join(tables) + " restart identity cascade"))
    yield


@pytest.fixture
def session_factory(engine):
    return sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
def db(session_factory):
    with session_factory() as s:
        yield s


@pytest.fixture
def storage(tmp_path):
    return LocalStorage(tmp_path / "files")


@pytest.fixture
def ctx(storage):
    return WorkerContext(storage=storage, embedder=HashEmbedder(get_settings().embedding_dim))


@pytest.fixture
def run_worker(session_factory, ctx):
    def _run() -> int:
        return run_until_empty(session_factory, {"ingest_version": ingest_handler(ctx)})

    return _run


@pytest.fixture
def llm():
    from app.ai.llm import FakeLLM

    return FakeLLM()


@pytest.fixture(autouse=True)
def dev_auth(monkeypatch):
    """Most API tests identify users with the dev header; security tests turn this off."""
    monkeypatch.setattr(get_settings(), "dev_auth_enabled", True)
    # tests must behave the same whether or not the developer has real AI keys in .env
    monkeypatch.setattr(get_settings(), "groq_api_key", "")
    monkeypatch.setattr(get_settings(), "google_api_key", "")
    # ...and whatever else a developer .env might change (a background worker would race the tests)
    monkeypatch.setattr(get_settings(), "embedded_worker", False)
    monkeypatch.setattr(get_settings(), "app_database_url", "")
    monkeypatch.setattr(get_settings(), "agent_webhook_url", "")
    from app import ratelimit

    ratelimit.reset()


@pytest.fixture(autouse=True)
def retrieval_settings(monkeypatch):
    # the offline hash embedder produces lexical, lower-scale similarities than the real model
    monkeypatch.setattr(get_settings(), "min_similarity", 0.15)


@pytest.fixture
def client(session_factory, storage, ctx, llm):
    from app.api.deps import get_embedder, get_llm, get_session_factory, get_storage
    from app.main import app

    def _db():
        with session_factory() as s:
            yield s

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_embedder] = lambda: ctx.embedder
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def make_org(db, name="Acme", role=Role.admin):
    org = Organization(name=name, slug=f"{name.lower()}-{uuid.uuid4().hex[:6]}")
    user = User(email=f"{uuid.uuid4().hex[:8]}@{name.lower()}.test", name="U", password_hash="x")
    db.add_all([org, user])
    db.flush()
    db.add(Membership(org_id=org.id, user_id=user.id, role=role))
    db.commit()
    return org, user


def make_login_org(db, name="Acme", password="correct-horse-battery", role=Role.admin):
    """Org + user with a real argon2 password for login tests."""
    from app.security import hash_password

    org = Organization(name=name, slug=f"{name.lower()}-{uuid.uuid4().hex[:6]}")
    user = User(
        email=f"{uuid.uuid4().hex[:8]}@{name.lower()}.test",
        name="U",
        password_hash=hash_password(password),
    )
    db.add_all([org, user])
    db.flush()
    db.add(Membership(org_id=org.id, user_id=user.id, role=role))
    db.commit()
    return org, user


def hdr(user) -> dict:
    return {"X-Dev-User": str(user.id)}


# ---- file fixtures ------------------------------------------------------------------------


def make_pdf(pages: list[str], encrypt: str | None = None, header: str | None = None) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    kwargs = {}
    if encrypt:
        from reportlab.lib.pdfencrypt import StandardEncryption

        kwargs["encrypt"] = StandardEncryption(encrypt, canPrint=1)
    c = canvas.Canvas(buf, pagesize=A4, **kwargs)
    for i, body in enumerate(pages, start=1):
        if header:
            c.drawString(72, 800, header)
        y = 760
        for line in body.split("\n"):
            c.drawString(72, y, line)
            y -= 16
        if header:
            c.drawString(72, 40, f"Page {i} of {len(pages)}")
        c.showPage()
    c.save()
    return buf.getvalue()


def make_scanned_pdf() -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.rect(100, 100, 300, 300, fill=1)  # graphics only, no text layer
    c.showPage()
    c.save()
    return buf.getvalue()


def make_docx(paragraphs: list[tuple[str, str]]) -> bytes:
    """paragraphs: (style, text) where style is 'h1', 'h2' or 'p'."""
    import docx

    d = docx.Document()
    for style, text_ in paragraphs:
        if style == "h1":
            d.add_heading(text_, level=1)
        elif style == "h2":
            d.add_heading(text_, level=2)
        else:
            d.add_paragraph(text_)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
