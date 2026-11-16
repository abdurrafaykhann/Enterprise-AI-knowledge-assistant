"""Single-container mode (API serves the SPA) and the public-demo read-only guard."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.web import PAGE_CSP, csp_for, demo_blocked, install_frontend
from tests.conftest import hdr
from tests.test_chat_api import corpus, employee, grant


@pytest.fixture
def spa_client(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>Atlas</title><div id=root></div>")
    (tmp_path / "assets" / "app.js").write_text("console.log('hi')")
    (tmp_path / "secret.txt").write_text("not in the web root")
    web = tmp_path / "web"
    web.mkdir()
    for f in ("index.html", "assets"):
        (tmp_path / f).rename(web / f)
    app = FastAPI()

    @app.get("/api/ping")
    def ping():
        return {"ok": True}

    assert install_frontend(app, web)
    return TestClient(app)


def test_spa_serves_index_assets_and_client_routes(spa_client):
    assert "Atlas" in spa_client.get("/").text
    assert "Atlas" in spa_client.get("/admin").text  # client-side route falls back to index.html
    r = spa_client.get("/assets/app.js")
    assert r.status_code == 200 and "immutable" in r.headers["cache-control"]
    assert spa_client.get("/api/ping").json() == {"ok": True}


def test_spa_never_leaks_files_outside_the_web_root_or_masks_api_errors(spa_client):
    for path in (
        "/../secret.txt",
        "/..%2fsecret.txt",
        "/%2e%2e/secret.txt",
        "/assets/../../secret.txt",
    ):
        body = spa_client.get(path).text
        assert "not in the web root" not in body, path
    r = spa_client.get("/api/does-not-exist")
    assert r.status_code == 404 and "Atlas" not in r.text  # API 404s stay JSON, not the HTML shell


def test_install_frontend_refuses_a_missing_build(tmp_path):
    assert install_frontend(FastAPI(), tmp_path / "nope") is False


def test_csp_differs_for_pages_and_api(client):
    assert csp_for("/api/health").startswith("default-src 'none'")
    assert (
        csp_for("/") == PAGE_CSP
        and "script-src 'self'" in PAGE_CSP
        and "unsafe-inline" not in PAGE_CSP
    )
    assert (
        client.get("/api/health")
        .headers["content-security-policy"]
        .startswith("default-src 'none'")
    )


@pytest.mark.parametrize(
    "method,path,blocked",
    [
        ("POST", "/api/documents", True),
        ("DELETE", "/api/documents/123", True),
        ("PUT", "/api/documents/123/access", True),
        ("POST", "/api/collections", True),
        ("PUT", "/api/collections/1/access", True),
        ("POST", "/api/org/members", True),
        ("PUT", "/api/admin/settings", True),
        ("PUT", "/api/admin/agent", True),
        ("POST", "/api/auth/password", True),
        ("GET", "/api/documents", False),
        ("GET", "/api/admin/analytics", False),
        ("POST", "/api/chat", False),
        ("POST", "/api/auth/login", False),
        ("POST", "/api/auth/logout", False),
        ("POST", "/api/messages/1/feedback", False),
        ("DELETE", "/api/conversations/1", False),
        ("POST", "/api/agent/run", False),
        ("POST", "/api/agent/actions/1/approve", False),
    ],
)
def test_demo_guard_rules(method, path, blocked):
    assert demo_blocked(method, path) is blocked


def test_read_only_demo_blocks_changes_but_not_use(client, db, run_worker, llm, monkeypatch):
    org, admin, col = corpus(client, db, run_worker)
    emp = employee(db, org)
    grant(db, org, "collection", col, user=emp)
    llm.replies = ["NOT_FOUND"]
    monkeypatch.setattr(get_settings(), "demo_readonly", True)

    up = client.post(
        "/api/documents",
        files={"file": ("x.txt", b"hello world text")},
        data={"collection_id": col},
        headers=hdr(admin),
    )
    assert up.status_code == 403 and "read-only" in up.json()["detail"]
    assert (
        client.post("/api/collections", json={"name": "New"}, headers=hdr(admin)).status_code == 403
    )
    assert (
        client.put(
            "/api/admin/settings",
            headers=hdr(admin),
            json={"daily_question_limit": 1, "max_storage_mb": 1},
        ).status_code
        == 403
    )
    doc = client.get("/api/documents", headers=hdr(admin)).json()[0]["id"]  # reads still work
    assert client.delete(f"/api/documents/{doc}", headers=hdr(admin)).status_code == 403
    assert client.get(f"/api/documents/{doc}", headers=hdr(admin)).status_code == 200
    ok = client.post(
        "/api/chat", json={"question": "annual leave days", "stream": False}, headers=hdr(emp)
    )
    assert ok.status_code == 200  # visitors can still ask questions


def test_demo_flag_is_reported_by_health(client, monkeypatch):
    assert client.get("/api/health").json()["demo_readonly"] is False
    monkeypatch.setattr(get_settings(), "demo_readonly", True)
    assert client.get("/api/health").json()["demo_readonly"] is True
