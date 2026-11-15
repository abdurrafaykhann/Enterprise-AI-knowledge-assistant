"""Slow: downloads and runs the real local embedding model (first run needs network).

Run with:  uv run pytest -m slow
"""

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import Chunk
from app.ingest.pipeline import WorkerContext, ingest_handler
from app.jobs import run_until_empty
from tests.conftest import hdr, make_org, make_pdf

pytestmark = pytest.mark.slow

PAGES = [
    "Annual leave policy\nEmployees receive 25 days of paid annual leave each year.",
    "Remote work policy\nStaff may work from home up to three days a week with manager approval.",
    "Expense policy\nTravel expenses above 500 dollars need director sign-off before booking.",
    "IT security policy\nPasswords must be rotated every ninety days and never shared.",
]


def test_real_embedder_semantic_search_end_to_end(client, db, session_factory, storage):
    from app.ai.embedder import FastEmbedEmbedder

    s = get_settings()
    embedder = FastEmbedEmbedder(s.embedding_model, s.embedding_dim)
    _, user = make_org(db)
    col = client.post(
        "/api/collections",
        json={"name": "Policies", "chunk_size": 100, "chunk_overlap": 0},
        headers=hdr(user),
    ).json()["id"]
    r = client.post(
        "/api/documents",
        files={"file": ("policies.pdf", make_pdf(PAGES))},
        data={"collection_id": col},
        headers=hdr(user),
    )
    assert r.status_code == 201
    ctx = WorkerContext(storage=storage, embedder=embedder)
    run_until_empty(session_factory, {"ingest_version": ingest_handler(ctx)})

    def top(question: str):
        qv = embedder.embed_query(question)
        row = db.execute(
            select(Chunk.text, Chunk.page_start)
            .order_by(Chunk.embedding.cosine_distance(qv))
            .limit(1)
        ).one()
        return row

    # none of these questions share key terms with the answer chunk
    assert top("How many vacation days do staff get?")[1] == 1
    assert top("Can I do my job from my house?")[1] == 2
    assert top("Who must approve expensive business trips?")[1] == 3
    assert top("How often do I need to change my login credentials?")[1] == 4
