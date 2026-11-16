"""Analytics must be ACCURATE: build a known history and assert exact numbers."""

from app.ai.llm import LLMError
from tests.conftest import hdr, make_org
from tests.test_chat_api import ask, cite_source_containing, collection, corpus, employee, grant

QUESTION = "How many days of annual leave do employees get?"


def build_history(client, db, run_worker, llm):
    org, admin, col = corpus(client, db, run_worker)
    emp = employee(db, org)
    grant(db, org, "collection", col, user=emp)
    llm.replies = [cite_source_containing("25 days of paid annual leave")]
    q1 = ask(client, admin, QUESTION).json()
    llm.replies = ["Employees get 40 days of leave [9]."]
    q2 = ask(client, admin, QUESTION).json()
    q3 = ask(client, admin, "quantum entanglement spacecraft propulsion physics").json()
    llm.replies = [LLMError("provider down")]
    assert ask(client, admin, QUESTION).status_code == 503
    llm.replies = ["NOT_FOUND"]
    q5 = ask(client, emp, QUESTION).json()
    assert [q1["support_level"], q2["support_level"], q3["support_level"], q5["support_level"]] == [
        "supported",
        "unverified",
        "not_found",
        "not_found",
    ]
    client.post(
        f"/api/messages/{q1['message_id']}/feedback", json={"rating": 1}, headers=hdr(admin)
    )
    client.post(
        f"/api/messages/{q2['message_id']}/feedback",
        json={"rating": -1, "reason": "No source for 40 days"},
        headers=hdr(admin),
    )
    client.get("/api/search", params={"q": "annual leave"}, headers=hdr(admin))
    client.get("/api/search", params={"q": "remote work"}, headers=hdr(emp))
    client.post(
        "/api/documents",
        files={"file": ("bad.pdf", b"%PDF-1.4 broken")},
        data={"collection_id": col},
        headers=hdr(admin),
    )
    run_worker()
    return org, admin, emp


def test_analytics_numbers_match_the_known_history(client, db, run_worker, llm):
    _, admin, _ = build_history(client, db, run_worker, llm)
    a = client.get("/api/admin/analytics", params={"days": 7}, headers=hdr(admin)).json()
    t = a["totals"]
    assert (
        t["question"],
        t["question_supported"],
        t["question_unverified"],
        t["question_not_found"],
        t["question_failed"],
        t["search"],
    ) == (5, 1, 1, 2, 1, 2)
    assert (
        len(a["daily"]) == 7 and a["daily"][-1]["question"] == 5 and a["daily"][0]["question"] == 0
    )
    r = a["rates"]
    assert (r["answered"], r["failed"]) == (4, 1)
    assert (r["success_rate"], r["abstain_rate"], r["failure_rate"]) == (0.6, 0.5, 0.2)
    assert a["latency_ms"]["count"] == 4 and a["latency_ms"]["p95"] >= a["latency_ms"]["p50"] >= 0
    assert a["models"] == {"fake-llm": 3, "none (no model call)": 1}
    fb = a["feedback"]
    assert (fb["up"], fb["down"], fb["helpful_rate"]) == (1, 1, 0.5)
    assert {x["support_level"]: (x["up"], x["down"]) for x in fb["by_support_level"]} == {
        "supported": (1, 0),
        "unverified": (0, 1),
    }
    assert fb["recent_negative"][0]["reason"] == "No source for 40 days"
    assert a["top_cited_documents"] == [{"document": "policies.pdf", "citations": 1}]
    assert a["indexing"]["failures_by_code"] == {"corrupt_file": 1}
    assert a["indexing"]["jobs_succeeded"] == 1


def test_overview_for_admin_counts_documents_and_status(client, db, run_worker, llm):
    _, admin, _ = build_history(client, db, run_worker, llm)
    o = client.get("/api/overview", headers=hdr(admin)).json()
    assert (
        o["documents_total"] == 2
        and o["processing"]["ready"] == 1
        and o["processing"]["failed"] == 1
    )
    assert o["chunks"] >= 1 and o["members"] == 2 and o["questions_today"] == 5
    assert o["searches_today"] == 2 and o["question_limit"] == 200
    assert o["storage_used_bytes"] > 0 and o["collections"] == 1
    assert len(o["recent_conversations"]) >= 1


def test_employee_overview_has_no_organization_wide_data(client, db, run_worker, llm):
    _, _, emp = build_history(client, db, run_worker, llm)
    o = client.get("/api/overview", headers=hdr(emp)).json()
    assert o["role"] == "employee" and o["documents_available"] == 1
    for key in ("processing", "members", "chunks", "storage_used_mb", "conversations"):
        assert key not in o
    assert [c["title"] for c in o["recent_conversations"]] == [QUESTION]  # only their own


def test_admin_endpoints_are_admin_only(client, db, run_worker, llm):
    _, _, emp = build_history(client, db, run_worker, llm)
    for path in (
        "/api/admin/analytics",
        "/api/admin/processing",
        "/api/admin/health",
        "/api/admin/audit",
    ):
        assert client.get(path, headers=hdr(emp)).status_code == 403, path


def test_analytics_never_include_other_organizations(client, db, run_worker, llm):
    build_history(client, db, run_worker, llm)
    _, other_admin = make_org(db, "Globex")
    a = client.get("/api/admin/analytics", headers=hdr(other_admin)).json()
    assert (
        a["totals"]["question"] == 0 and a["top_cited_documents"] == [] and a["feedback"]["up"] == 0
    )
    o = client.get("/api/overview", headers=hdr(other_admin)).json()
    assert o["documents_total"] == 0 and o["members"] == 1 and o["questions_today"] == 0
    assert (
        client.get("/api/admin/processing", headers=hdr(other_admin)).json()["failed_documents"]
        == []
    )
    assert client.get("/api/admin/audit", headers=hdr(other_admin)).json() == []


def test_processing_errors_listed_with_details(client, db, run_worker, llm):
    _, admin, _ = build_history(client, db, run_worker, llm)
    p = client.get("/api/admin/processing", headers=hdr(admin)).json()
    assert [(d["name"], d["error_code"]) for d in p["failed_documents"]] == [
        ("bad.pdf", "corrupt_file")
    ]
    assert p["failed_documents"][0]["error_message"]
    assert p["queue"]["failed"] == 1 and p["queue"]["succeeded"] == 1


def test_health_reports_components_honestly(client, db, run_worker):
    _, admin, _ = corpus(client, db, run_worker)
    h = client.get("/api/admin/health", headers=hdr(admin)).json()
    checks = {c["name"]: c for c in h["checks"]}
    assert checks["Database"]["status"] == "ok" and checks["Vector search"]["status"] == "ok"
    assert "pgvector" in checks["Vector search"]["detail"] and checks["Schema"][
        "detail"
    ].startswith("migration")
    assert checks["Row-level security"]["status"] == "warn"  # tests connect as a superuser
    assert checks["AI model"]["status"] == "warn" and checks["Embeddings"]["status"] == "ok"
    assert checks["Ingestion worker"]["status"] == "ok" and h["overall"] == "warn"


def test_audit_log_is_filterable_and_names_the_actor(client, db, run_worker, llm):
    _, admin, _ = build_history(client, db, run_worker, llm)
    everything = client.get("/api/admin/audit", params={"limit": 200}, headers=hdr(admin)).json()
    actions = {e["action"] for e in everything}
    assert {"document.upload", "chat.ask", "chat.failed"} <= actions
    chat = client.get("/api/admin/audit", params={"action": "chat"}, headers=hdr(admin)).json()
    assert chat and all(e["action"].startswith("chat") for e in chat)
    assert chat[0]["actor_email"] and chat[0]["created_at"] >= chat[-1]["created_at"]
    page = client.get("/api/admin/audit", params={"limit": 2}, headers=hdr(admin)).json()
    older = client.get(
        "/api/admin/audit",
        params={"limit": 2, "before": page[-1]["created_at"]},
        headers=hdr(admin),
    ).json()
    assert len(page) == 2 and {e["id"] for e in older}.isdisjoint({e["id"] for e in page})
    assert collection  # imported helper kept for symmetry with sibling test modules
