"""Authentication, CSRF, sessions, rate limits, sharing, RLS and security regressions."""

import subprocess
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app import ratelimit
from app.core.config import get_settings
from app.db.models import (
    AuditLog,
    AuthSession,
    CollectionAcl,
    Conversation,
    Document,
    Membership,
    Role,
    User,
)
from tests.conftest import hdr, make_login_org, make_org
from tests.test_chat_api import LEAVE, collection, corpus, employee, grant, ingest

PW = "correct-horse-battery"


@pytest.fixture
def strict(monkeypatch):
    """Turn the dev header shortcut OFF so only real sessions authenticate."""
    monkeypatch.setattr(get_settings(), "dev_auth_enabled", False)


def login(client, user, password=PW, org=None):
    body = {"email": user.email, "password": password}
    if org:
        body["org"] = org
    return client.post("/api/auth/login", json=body)


def signed_in(client, user):
    r = login(client, user)
    assert r.status_code == 200, r.text
    return {"X-CSRF-Token": r.json()["csrf_token"]}


# ---- login, cookies, sessions ----------------------------------------------------------------


def test_login_sets_httponly_samesite_cookie_and_returns_csrf(client, db, strict):
    org, user = make_login_org(db)
    r = login(client, user)
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "path=/" in cookie
    body = r.json()
    assert body["org"]["id"] == str(org.id) and body["role"] == "admin" and body["csrf_token"]
    assert "password" not in r.text.lower()
    me = client.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["user"]["email"] == user.email


def test_session_probe_is_quiet_for_visitors_and_full_for_signed_in_users(client, db, strict):
    _, user = make_login_org(db)
    r = client.get("/api/auth/session")
    assert r.status_code == 200 and r.json() == {"signed_in": False}
    login(client, user)
    r = client.get("/api/auth/session")
    assert r.status_code == 200 and r.json()["user"]["email"] == user.email and r.json()["csrf_token"]


def test_session_token_is_stored_only_as_a_hash(client, db, strict):
    _, user = make_login_org(db)
    login(client, user)
    token = client.cookies.get("atlas_session")
    row = db.query(AuthSession).one()
    assert row.token_hash != token and len(row.token_hash) == 64 and token not in row.token_hash


def test_secure_flag_is_set_outside_dev(client, db, strict, monkeypatch):
    monkeypatch.setattr(get_settings(), "app_env", "production")
    _, user = make_login_org(db)
    r = login(client, user)
    assert "secure" in r.headers["set-cookie"].lower()
    assert "strict-transport-security" in r.headers


def test_failures_are_indistinguishable_and_lock_out(client, db, strict):
    _, user = make_login_org(db)
    wrong = login(client, user, "wrong-password-1")
    ghost = client.post("/api/auth/login", json={"email": "nobody@nowhere.test", "password": "x"})
    assert wrong.status_code == ghost.status_code == 401
    assert wrong.json() == ghost.json()  # no account enumeration
    for _ in range(4):
        assert login(client, user, "wrong-password-1").status_code == 401
    locked = login(client, user, "wrong-password-1")
    assert locked.status_code == 429 and int(locked.headers["retry-after"]) > 0
    assert login(client, user).status_code == 429  # even the right password during lockout
    assert db.query(AuditLog).filter_by(action="auth.login_failed").count() >= 5


def test_login_endpoint_is_rate_limited(client, db, strict):
    ratelimit.reset()
    codes = [
        client.post("/api/auth/login", json={"email": f"u{i}@x.test", "password": "x"}).status_code
        for i in range(12)
    ]
    assert codes[:10] == [401] * 10 and codes[10:] == [429, 429]


def test_inactive_user_cannot_login(client, db, strict):
    _, user = make_login_org(db)
    user.is_active = False
    db.commit()
    assert login(client, user).status_code == 401


def test_logout_revokes_the_session(client, db, strict):
    _, user = make_login_org(db)
    csrf = signed_in(client, user)
    assert client.post("/api/auth/logout", headers=csrf).status_code == 204
    assert client.get("/api/auth/me").status_code == 401
    assert db.query(AuthSession).one().revoked_at is not None


def test_idle_and_absolute_expiry_and_revocation(client, db, strict):
    _, user = make_login_org(db)
    signed_in(client, user)
    sess = db.query(AuthSession).one()
    sess.last_seen_at = datetime.now(UTC) - timedelta(hours=9)
    db.commit()
    assert client.get("/api/auth/me").status_code == 401  # idle too long
    sess.last_seen_at = datetime.now(UTC)
    sess.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    assert client.get("/api/auth/me").status_code == 401  # absolute lifetime over
    sess.expires_at = datetime.now(UTC) + timedelta(days=1)
    db.commit()
    assert client.get("/api/auth/me").status_code == 200
    sess.revoked_at = datetime.now(UTC)
    db.commit()
    assert client.get("/api/auth/me").status_code == 401


def test_removed_or_deactivated_users_lose_access_immediately(client, db, strict):
    org, user = make_login_org(db)
    signed_in(client, user)
    db.query(Membership).filter_by(user_id=user.id).delete()
    db.commit()
    assert client.get("/api/auth/me").status_code == 401


def test_dev_header_is_ignored_unless_explicitly_enabled(client, db, strict, monkeypatch):
    _, user = make_org(db)
    assert client.get("/api/documents", headers=hdr(user)).status_code == 401
    monkeypatch.setattr(get_settings(), "dev_auth_enabled", True)
    assert client.get("/api/documents", headers=hdr(user)).status_code == 200
    monkeypatch.setattr(get_settings(), "app_env", "production")
    assert client.get("/api/documents", headers=hdr(user)).status_code == 401


# ---- CSRF ------------------------------------------------------------------------------------


def test_state_changing_requests_need_the_csrf_token(client, db, strict):
    org, user = make_login_org(db)
    csrf = signed_in(client, user)
    body = {"name": "Legal", "chunk_size": 800, "chunk_overlap": 120}
    assert (
        client.post("/api/collections", json=body).status_code == 403
    )  # cookie alone is not enough
    assert (
        client.post("/api/collections", json=body, headers={"X-CSRF-Token": "wrong"}).status_code
        == 403
    )
    assert client.post("/api/collections", json=body, headers=csrf).status_code == 201
    assert client.get("/api/collections").status_code == 200  # reads need no token
    other = make_login_org(db, "Globex")[1]
    other_csrf_client_token = signed_in(client, other)["X-CSRF-Token"]
    # a token from another session never works for this one
    assert (
        client.post(
            "/api/collections",
            json={**body, "name": "X"},
            headers={"X-CSRF-Token": csrf["X-CSRF-Token"]},
        ).status_code
        == 403
    )
    assert other_csrf_client_token != csrf["X-CSRF-Token"]


# ---- password change -------------------------------------------------------------------------


def test_password_change_rules_and_session_revocation(client, db, strict):
    _, user = make_login_org(db)
    csrf = signed_in(client, user)
    other_device = type(client)(client.app)
    login(other_device, user)
    assert other_device.get("/api/auth/me").status_code == 200
    bad = client.post(
        "/api/auth/password",
        headers=csrf,
        json={"current_password": "nope", "new_password": "a-long-new-password"},
    )
    assert bad.status_code == 403
    short = client.post(
        "/api/auth/password", headers=csrf, json={"current_password": PW, "new_password": "short"}
    )
    assert short.status_code == 422
    ok = client.post(
        "/api/auth/password",
        headers=csrf,
        json={"current_password": PW, "new_password": "a-long-new-password"},
    )
    assert ok.status_code == 204
    assert client.get("/api/auth/me").status_code == 200  # this session survives
    assert other_device.get("/api/auth/me").status_code == 401  # other devices are signed out
    assert login(client, user, PW).status_code == 401
    assert login(client, user, "a-long-new-password").status_code == 200


# ---- headers and CORS ------------------------------------------------------------------------


def test_security_headers_and_cors_allow_list(client, db, strict):
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY" and r.headers["referrer-policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    allowed = client.options(
        "/api/documents",
        headers={"Origin": "http://localhost:5180", "Access-Control-Request-Method": "POST"},
    )
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5180"
    assert allowed.headers.get("access-control-allow-credentials") == "true"
    evil = client.options(
        "/api/documents",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in evil.headers


# ---- sharing (ACL management) ----------------------------------------------------------------


def test_admin_shares_a_collection_and_employee_access_follows(client, db, run_worker):
    org, admin, col = corpus(client, db, run_worker)
    emp = employee(db, org)
    assert client.get("/api/search", params={"q": "annual leave"}, headers=hdr(emp)).json() == []
    r = client.put(
        f"/api/collections/{col}/access",
        headers=hdr(admin),
        json={"grants": [{"principal_type": "user", "principal_id": str(emp.id)}]},
    )
    assert r.status_code == 200 and r.json()["grants"][0]["name"] == "emp"
    assert client.get("/api/search", params={"q": "annual leave"}, headers=hdr(emp)).json()
    client.put(f"/api/collections/{col}/access", headers=hdr(admin), json={"grants": []})
    assert client.get("/api/search", params={"q": "annual leave"}, headers=hdr(emp)).json() == []
    client.put(
        f"/api/collections/{col}/access",
        headers=hdr(admin),
        json={"grants": [{"principal_type": "org"}]},
    )
    assert client.get("/api/search", params={"q": "annual leave"}, headers=hdr(emp)).json()


def test_sharing_endpoints_are_admin_only_and_org_scoped(client, db, run_worker):
    org, admin, col = corpus(client, db, run_worker)
    emp = employee(db, org)
    outsider = make_org(db, "Globex")[1]
    doc = client.get("/api/documents", headers=hdr(admin)).json()[0]["id"]
    for path in (f"/api/collections/{col}/access", f"/api/documents/{doc}/access"):
        assert client.get(path, headers=hdr(emp)).status_code == 403
        assert client.put(path, headers=hdr(emp), json={"grants": []}).status_code == 403
        assert client.get(path, headers=hdr(outsider)).status_code == 404
        assert client.put(path, headers=hdr(outsider), json={"grants": []}).status_code == 404
    # grants may only go to members of THIS organization
    r = client.put(
        f"/api/collections/{col}/access",
        headers=hdr(admin),
        json={"grants": [{"principal_type": "user", "principal_id": str(outsider.id)}]},
    )
    assert r.status_code == 422 and db.query(CollectionAcl).count() == 0
    r = client.put(
        f"/api/collections/{col}/access",
        headers=hdr(admin),
        json={"grants": [{"principal_type": "user", "principal_id": str(uuid.uuid4())}]},
    )
    assert r.status_code == 422


def test_restricting_a_document_overrides_collection_access(client, db, run_worker):
    org, admin = make_org(db)
    col = collection(client, admin)
    doc = ingest(client, admin, col, "hr.pdf", [LEAVE], run_worker)
    emp = employee(db, org)
    grant(db, org, "collection", col, user=emp)
    assert client.get("/api/search", params={"q": "annual leave"}, headers=hdr(emp)).json()
    r = client.put(
        f"/api/documents/{doc}/access", headers=hdr(admin), json={"grants": [], "restricted": True}
    )
    assert r.json()["restricted"] is True
    assert client.get("/api/search", params={"q": "annual leave"}, headers=hdr(emp)).json() == []
    assert client.get(f"/api/documents/{doc}/file", headers=hdr(emp)).status_code == 404
    client.put(
        f"/api/documents/{doc}/access",
        headers=hdr(admin),
        json={
            "grants": [{"principal_type": "user", "principal_id": str(emp.id)}],
            "restricted": True,
        },
    )
    assert client.get("/api/search", params={"q": "annual leave"}, headers=hdr(emp)).json()
    assert db.query(AuditLog).filter_by(action="document.access").count() == 2


# ---- members ---------------------------------------------------------------------------------


def test_member_management_and_last_admin_protection(client, db):
    org, admin = make_org(db)
    emp = employee(db, org)
    listing = client.get("/api/org/members", headers=hdr(admin)).json()
    assert {m["role"] for m in listing} == {"admin", "employee"}
    assert client.get("/api/org/members", headers=hdr(emp)).status_code == 403
    r = client.post(
        "/api/org/members",
        headers=hdr(admin),
        json={
            "email": "New.Hire@acme.test",
            "name": "New Hire",
            "role": "employee",
            "password": "long-enough-pw!",
        },
    )
    assert r.status_code == 201 and r.json()["email"] == "new.hire@acme.test"
    assert (
        client.post(
            "/api/org/members",
            headers=hdr(admin),
            json={"email": "new.hire@acme.test", "name": "x", "password": "long-enough-pw!"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/org/members",
            headers=hdr(admin),
            json={"email": "weak@acme.test", "name": "x", "password": "short"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/org/members",
            headers=hdr(admin),
            json={"email": "not-an-email", "name": "x", "password": "long-enough-pw!"},
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/org/members/{admin.id}", headers=hdr(admin), json={"role": "employee"}
        ).status_code
        == 409
    )
    assert client.delete(f"/api/org/members/{admin.id}", headers=hdr(admin)).status_code == 409
    assert (
        client.patch(
            f"/api/org/members/{emp.id}", headers=hdr(admin), json={"role": "admin"}
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/org/members/{admin.id}", headers=hdr(admin), json={"role": "employee"}
        ).status_code
        == 200
    )


def test_removing_a_member_kills_sessions_and_grants(client, db, run_worker, strict):
    from app.security import hash_password

    org, admin = make_login_org(db)
    emp = User(email="emp@acme.test", name="Emp", password_hash=hash_password(PW))
    db.add(emp)
    db.flush()
    db.add(Membership(org_id=org.id, user_id=emp.id, role=Role.employee))
    db.commit()
    csrf_admin = signed_in(client, admin)
    emp_client = type(client)(client.app)
    login(emp_client, emp)
    assert emp_client.get("/api/auth/me").status_code == 200
    col = client.post("/api/collections", json={"name": "A"}, headers=csrf_admin).json()["id"]
    client.put(
        f"/api/collections/{col}/access",
        headers=csrf_admin,
        json={"grants": [{"principal_type": "user", "principal_id": str(emp.id)}]},
    )
    assert client.delete(f"/api/org/members/{emp.id}", headers=csrf_admin).status_code == 204
    assert emp_client.get("/api/auth/me").status_code == 401
    assert (
        db.query(CollectionAcl).count() == 0
        and db.query(Membership).filter_by(user_id=emp.id).count() == 0
    )


# ---- settings, quota, retention --------------------------------------------------------------


def test_settings_quota_and_retention(client, db, run_worker):
    org, admin = make_org(db)
    emp = employee(db, org)
    assert client.get("/api/admin/settings", headers=hdr(emp)).status_code == 403
    r = client.put(
        "/api/admin/settings",
        headers=hdr(admin),
        json={"retention_days": 30, "daily_question_limit": 50, "max_storage_mb": 1},
    )
    assert r.status_code == 200 and r.json()["retention_days"] == 30
    assert (
        client.put(
            "/api/admin/settings",
            headers=hdr(admin),
            json={"retention_days": 0, "daily_question_limit": 1, "max_storage_mb": 1},
        ).status_code
        == 422
    )
    col = collection(client, admin)
    big = client.post(
        "/api/documents",
        files={"file": ("big.txt", b"x " * (250 * 1024))},
        data={"collection_id": col},
        headers=hdr(admin),
    )
    assert big.status_code == 201
    second = client.post(
        "/api/documents",
        files={"file": ("big2.txt", b"y " * (350 * 1024))},
        data={"collection_id": col},
        headers=hdr(admin),
    )
    assert second.status_code == 413 and "storage limit" in second.json()["detail"]["message"]

    old = Conversation(org_id=org.id, user_id=admin.id, title="old")
    fresh = Conversation(org_id=org.id, user_id=admin.id, title="fresh")
    db.add_all([old, fresh])
    db.commit()
    old.updated_at = datetime.now(UTC) - timedelta(days=45)
    db.commit()
    out = client.post("/api/admin/retention/run", headers=hdr(admin))
    assert out.json() == {"conversations_deleted": 1}
    assert [c.title for c in db.query(Conversation).all()] == ["fresh"]
    assert db.query(AuditLog).filter_by(action="retention.run").count() == 1


# ---- row-level security ----------------------------------------------------------------------


@pytest.fixture
def app_engine(engine):
    url = get_settings().test_database_url.replace("atlas:atlas@", "atlas_app:atlas_app@")
    eng = create_engine(url)
    yield eng
    eng.dispose()


def two_orgs_with_data(client, db, run_worker):
    org_a, admin_a = make_org(db, "Acme")
    org_b, admin_b = make_org(db, "Globex")
    for admin, name in ((admin_a, "a.pdf"), (admin_b, "b.pdf")):
        col = collection(client, admin)
        ingest(client, admin, col, name, [LEAVE], run_worker)
    return org_a, org_b


def test_rls_hides_other_organizations_even_for_raw_sql(client, db, run_worker, app_engine):
    org_a, org_b = two_orgs_with_data(client, db, run_worker)
    tables = ["documents", "chunks", "collections", "document_versions"]
    with app_engine.connect() as c:
        for t in tables:  # no organization context: nothing is visible
            assert c.execute(text(f"select count(*) from {t}")).scalar() == 0
        c.execute(text("select set_config('app.org_id', :o, false)"), {"o": str(org_a.id)})
        for t in tables:
            n = c.execute(text(f"select count(*) from {t}")).scalar()
            others = c.execute(
                text(f"select count(*) from {t} where org_id <> :o"), {"o": str(org_a.id)}
            ).scalar()
            assert n > 0 and others == 0, t
        # a forged org filter in the query cannot widen visibility
        assert (
            c.execute(
                text("select count(*) from documents where org_id = :o"), {"o": str(org_b.id)}
            ).scalar()
            == 0
        )


def test_rls_blocks_cross_org_writes(client, db, run_worker, app_engine):
    org_a, org_b = two_orgs_with_data(client, db, run_worker)
    b_doc = db.query(Document).filter_by(org_id=org_b.id).one().id
    with app_engine.connect() as c:
        c.execute(text("select set_config('app.org_id', :o, false)"), {"o": str(org_a.id)})
        assert (
            c.execute(text("update documents set name='pwned' where id=:i"), {"i": b_doc}).rowcount
            == 0
        )
        assert c.execute(text("delete from documents where id=:i"), {"i": b_doc}).rowcount == 0
        with pytest.raises(Exception, match="row-level security"):
            c.execute(
                text("insert into collections(org_id, name) values (:o, 'smuggled')"),
                {"o": str(org_b.id)},
            )
        c.rollback()
    assert db.get(Document, b_doc).name == "b.pdf"


def test_org_context_does_not_leak_between_pooled_connections(app_engine, db):
    org, _ = make_org(db)
    with app_engine.connect() as c:
        c.execute(text("select set_config('app.org_id', :o, false)"), {"o": str(org.id)})
    with app_engine.connect() as c:  # very likely the same pooled connection
        assert (
            c.execute(text("select coalesce(current_setting('app.org_id', true), '')")).scalar()
            == ""
        )


def test_whole_api_works_under_the_restricted_role(
    client, db, run_worker, app_engine, llm, session_factory
):
    """Run the real request path as the non-superuser role: RLS must not break normal use."""
    from app.api.deps import get_session_factory
    from app.db.session import get_db
    from app.main import app

    factory = sessionmaker(app_engine, expire_on_commit=False)

    def _db():
        with factory() as s:
            yield s

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_session_factory] = lambda: factory
    org, admin, col = corpus(client, db, run_worker)
    emp = employee(db, org)
    grant(db, org, "collection", col, user=emp)
    llm.replies = ["NOT_FOUND"]
    assert client.get("/api/documents", headers=hdr(emp)).json()
    assert client.get("/api/search", params={"q": "annual leave"}, headers=hdr(emp)).json()
    r = client.post(
        "/api/chat", json={"question": "annual leave days", "stream": False}, headers=hdr(emp)
    )
    assert r.status_code == 200
    assert client.get("/api/conversations", headers=hdr(emp)).json()
    assert (
        client.post("/api/collections", json={"name": "New"}, headers=hdr(admin)).status_code == 201
    )
    other = make_org(db, "Globex")[1]
    assert client.get("/api/documents", headers=hdr(other)).json() == []


# ---- security regressions --------------------------------------------------------------------


def test_every_id_endpoint_hides_other_organizations(client, db, run_worker, llm):
    org, admin, col = corpus(client, db, run_worker)
    doc = client.get("/api/documents", headers=hdr(admin)).json()[0]["id"]
    llm.replies = ["NOT_FOUND"]
    chat = client.post(
        "/api/chat", json={"question": "annual leave days", "stream": False}, headers=hdr(admin)
    ).json()
    conv = client.get("/api/conversations", headers=hdr(admin)).json()[0]["id"]
    client.put(
        "/api/admin/agent",
        json={"enabled": True, "enabled_tools": ["generate_report", "send_external"]},
        headers=hdr(admin),
    )
    client.post(
        "/api/agent/tools/generate_report",
        json={"title": "R", "question": "annual leave"},
        headers=hdr(admin),
    )
    report = client.get("/api/reports", headers=hdr(admin)).json()[0]["id"]
    client.post(
        "/api/agent/tools/send_external", json={"subject": "s", "body": "b"}, headers=hdr(admin)
    )
    action = client.get("/api/agent/actions", headers=hdr(admin)).json()[0]["id"]
    spy = make_org(db, "Globex")[1]
    probes = [
        ("get", f"/api/documents/{doc}"),
        ("get", f"/api/documents/{doc}/file"),
        ("get", f"/api/documents/{doc}/chunks"),
        ("delete", f"/api/documents/{doc}"),
        ("post", f"/api/documents/{doc}/reindex"),
        ("get", f"/api/documents/{doc}/access"),
        ("get", f"/api/collections/{col}/access"),
        ("get", f"/api/conversations/{conv}"),
        ("delete", f"/api/conversations/{conv}"),
        ("get", f"/api/reports/{report}"),
        ("post", f"/api/messages/{chat['message_id']}/feedback"),
        ("post", f"/api/agent/actions/{action}/approve"),
        ("post", f"/api/agent/actions/{action}/reject"),
    ]
    for method, path in probes:
        kw = {"json": {"rating": 1}} if path.endswith("feedback") else {}
        r = getattr(client, method)(path, headers=hdr(spy), **kw)
        assert r.status_code in (403, 404), (method, path, r.status_code)
    assert db.query(Document).count() == 1  # nothing was deleted by the intruder


def test_malformed_input_returns_client_errors_not_server_errors(client, db, run_worker):
    _, admin, _ = corpus(client, db, run_worker)
    assert client.get("/api/documents/not-a-uuid", headers=hdr(admin)).status_code == 422
    assert client.get("/api/conversations/123", headers=hdr(admin)).status_code == 422
    assert (
        client.post(
            "/api/chat", json={"question": "x" * 2001, "stream": False}, headers=hdr(admin)
        ).status_code
        == 422
    )
    assert client.post("/api/chat", json={"nope": 1}, headers=hdr(admin)).status_code == 422
    assert client.get("/api/search", params={"q": ""}, headers=hdr(admin)).status_code == 422
    assert (
        client.get("/api/search", params={"q": "x", "top_k": 9999}, headers=hdr(admin)).status_code
        == 422
    )


def test_sql_injection_strings_are_just_text(client, db, run_worker):
    _, admin, _ = corpus(client, db, run_worker)
    for q in [
        "'; DROP TABLE documents; --",
        '" OR 1=1 --',
        "%' UNION SELECT password_hash FROM users --",
    ]:
        assert client.get("/api/search", params={"q": q}, headers=hdr(admin)).status_code == 200
        assert (
            client.get("/api/conversations", params={"q": q}, headers=hdr(admin)).status_code == 200
        )
    assert db.query(Document).count() == 1 and db.query(User).count() >= 1


def test_active_content_uploads_are_rejected_or_neutralised(client, db, run_worker):
    _, admin = make_org(db)
    col = collection(client, admin)
    up = lambda name, data: client.post(
        "/api/documents",
        files={"file": (name, data)},  # noqa: E731
        data={"collection_id": col},
        headers=hdr(admin),
    )
    assert up("report.pdf", b"<html><script>alert(1)</script></html>").status_code == 400
    assert up("shell.sh", b"#!/bin/sh\nrm -rf /").status_code == 400
    r = up("<img src=x onerror=alert(1)>.txt", b"harmless text about leave policy")
    assert r.status_code == 201 and "<" not in r.json()["document"]["name"]
    run_worker()
    got = client.get(f"/api/documents/{r.json()['document']['id']}/file", headers=hdr(admin))
    assert got.headers["content-type"] == "application/octet-stream"
    assert got.headers["content-security-policy"] == "sandbox"


def test_secrets_never_appear_in_responses(client, db, run_worker, monkeypatch, llm):
    from app.ai.llm import LLMError

    monkeypatch.setattr(get_settings(), "groq_api_key", "gsk_test_SECRET_VALUE_1234567890")
    org, admin, _ = corpus(client, db, run_worker)
    llm.replies = [LLMError("groq request failed (HTTP 401)")]
    bodies = [
        client.get("/api/health").text,
        client.post(
            "/api/chat", json={"question": "annual leave days", "stream": False}, headers=hdr(admin)
        ).text,
        client.get("/api/agent/status", headers=hdr(admin)).text,
        client.get("/api/admin/settings", headers=hdr(admin)).text,
    ]
    assert all("gsk_test_SECRET" not in b for b in bodies)


def test_no_secrets_committed_to_the_repository():
    root = Path(__file__).resolve().parents[2]
    files = subprocess.run(
        ["git", "ls-files"], cwd=root, capture_output=True, text=True
    ).stdout.split()
    if not files:
        pytest.skip("not a git checkout")
    import re

    patterns = [
        r"gsk_[A-Za-z0-9]{20,}",
        r"AIza[0-9A-Za-z_\-]{30,}",
        r"sk-[A-Za-z0-9]{32,}",
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
        r"xox[baprs]-[A-Za-z0-9-]{10,}",
    ]
    hits = []
    for f in files:
        if f.endswith((".lock", ".json", ".png", ".jpg", ".pdf")) and "package" not in f:
            continue
        try:
            text_ = (root / f).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        hits += [f for p in patterns if re.search(p, text_)]
    assert hits == []
    assert not any(f.split("/")[-1] == ".env" for f in files)


def test_user_rate_limit_keys_on_the_verified_user_not_on_cookies(
    client, db, run_worker, llm, monkeypatch
):
    org, admin, _ = corpus(client, db, run_worker)
    llm.replies = ["NOT_FOUND"]
    ratelimit.reset()
    statuses = []
    for i in range(32):  # rotating fake cookies must not buy extra requests
        client.cookies.set("atlas_session", f"fake-{i}")
        statuses.append(
            client.post(
                "/api/chat",
                json={"question": "annual leave days", "stream": False},
                headers=hdr(admin),
            ).status_code
        )
    assert statuses.count(429) >= 2 and statuses[:30] == [200] * 30
    other = employee(db, org)  # another user has their own budget
    assert (
        client.post(
            "/api/chat", json={"question": "annual leave days", "stream": False}, headers=hdr(other)
        ).status_code
        == 200
    )


def test_org_context_survives_commits_within_one_session(client, db, run_worker, app_engine):
    """Regression: a request commits several times; RLS context must be re-applied each time."""
    from app.db.session import bind_org

    org_a, org_b = two_orgs_with_data(client, db, run_worker)
    factory = sessionmaker(app_engine, expire_on_commit=False)
    with factory() as s:
        bind_org(s, org_a.id)
        assert s.execute(text("select count(*) from documents")).scalar() == 1
        s.commit()
        assert s.execute(text("select count(*) from documents")).scalar() == 1
        s.execute(
            text("insert into collections(org_id, name) values (:o, 'second')"), {"o": org_a.id}
        )
        s.commit()  # a write after a commit still passes the policy
        assert s.execute(text("select count(*) from collections")).scalar() == 2
        s.commit()
    with factory() as unbound:  # a fresh session with no context sees nothing
        assert unbound.execute(text("select count(*) from documents")).scalar() == 0
