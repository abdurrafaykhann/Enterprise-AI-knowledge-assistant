"""Slow retrieval evaluation with the REAL embedding model on the synthetic corpus.

Run:  uv run pytest -m slow tests/test_retrieval_eval.py -s
Writes eval/results/retrieval.json. Numbers in the README must come from this file.
"""

import json
from pathlib import Path

import pytest

from app.ai.embedder import FastEmbedEmbedder
from app.core.config import get_settings
from app.ingest.pipeline import WorkerContext, ingest_handler
from app.jobs import run_until_empty
from app.retrieval.search import hybrid_search
from app.services.chat import passes_gate
from app.services.documents import Actor
from tests.conftest import hdr, make_org

pytestmark = pytest.mark.slow
ROOT = Path(__file__).resolve().parents[1] / "eval"


def test_retrieval_quality_and_gate_calibration(client, db, session_factory, storage):
    s = get_settings()
    embedder = FastEmbedEmbedder(s.embedding_model, s.embedding_dim)
    org, admin = make_org(db)
    col = client.post("/api/collections", json={"name": "Policies"}, headers=hdr(admin)).json()[
        "id"
    ]
    for path in sorted((ROOT / "corpus").glob("*.md")):
        r = client.post(
            "/api/documents",
            files={"file": (path.name, path.read_bytes())},
            data={"collection_id": col},
            headers=hdr(admin),
        )
        assert r.status_code == 201, r.text
    ctx = WorkerContext(storage=storage, embedder=embedder)
    run_until_empty(session_factory, {"ingest_version": ingest_handler(ctx)})

    golden = json.loads((ROOT / "golden.json").read_text())
    actor = Actor(user_id=admin.id, org_id=org.id, role="admin")

    def search(q):
        return hybrid_search(db, actor, q, embedder.embed_query(q), top_k=6, candidates=30)

    ranks, in_hits, failures = [], [], []
    for item in golden["in_corpus"]:
        hits = search(item["q"])
        in_hits.append(hits)
        rank = next(
            (
                i + 1
                for i, h in enumerate(hits)
                if h.document_name == item["doc"] and item["contains"].lower() in h.text.lower()
            ),
            None,
        )
        ranks.append(rank)
        if rank is None or rank > 3:
            failures.append(
                {
                    "q": item["q"],
                    "rank": rank,
                    "top": [(h.document_name, h.text[:60]) for h in hits[:3]],
                }
            )
    out_hits = [search(q) for q in golden["out_of_corpus"]]

    n = len(ranks)
    metrics = {
        "questions": n,
        "recall_at_1": sum(1 for r in ranks if r == 1) / n,
        "recall_at_3": sum(1 for r in ranks if r and r <= 3) / n,
        "recall_at_6": sum(1 for r in ranks if r) / n,
        "mrr": sum(1 / r for r in ranks if r) / n,
        "failures": failures,
        "in_corpus_best_similarity": sorted(
            round(max(h.similarity or 0 for h in hs), 3) for hs in in_hits
        ),
        "out_of_corpus_best_similarity": sorted(
            round(max((h.similarity or 0) for h in hs), 3) for hs in out_hits
        ),
    }
    sweep = {}
    for t in [x / 100 for x in range(40, 75, 5)]:
        answered = sum(passes_gate(h, t) for h in in_hits)
        abstained = sum(not passes_gate(h, t) for h in out_hits)
        sweep[str(t)] = {
            "in_corpus_passed": f"{answered}/{len(in_hits)}",
            "out_of_corpus_abstained": f"{abstained}/{len(out_hits)}",
        }
    metrics["gate_sweep"] = sweep
    default_t = type(s)().min_similarity  # the shipped default, not the offline-test override
    metrics["configured_min_similarity"] = default_t
    metrics["gate_at_configured"] = {
        "in_corpus_passed": sum(passes_gate(h, default_t) for h in in_hits),
        "out_of_corpus_abstained": sum(not passes_gate(h, default_t) for h in out_hits),
    }
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "retrieval.json").write_text(json.dumps(metrics, indent=2))
    print(json.dumps(metrics, indent=2))
    assert metrics["recall_at_6"] >= 0.85
