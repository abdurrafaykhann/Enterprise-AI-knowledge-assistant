import math

import pytest

from app.ai.embedder import HashEmbedder
from app.ai.llm import ChatMessage, FakeLLM


def cos(a, b):
    return sum(x * y for x, y in zip(a, b))


def test_hash_embedder_is_deterministic_and_normalised():
    e = HashEmbedder(384)
    v1, v2 = e.embed_query("annual leave policy"), e.embed_query("annual leave policy")
    assert v1 == v2 and len(v1) == 384
    assert math.isclose(math.sqrt(sum(x * x for x in v1)), 1.0, rel_tol=1e-6)


def test_hash_embedder_ranks_shared_words_higher():
    e = HashEmbedder(384)
    q = e.embed_query("how many vacation days")
    near = e.embed_documents(["employees get 25 vacation days per year"])[0]
    far = e.embed_documents(["the server rack requires two power feeds"])[0]
    assert cos(q, near) > cos(q, far)


def test_fake_llm_scripted_and_records_calls():
    llm = FakeLLM(replies=["one", "two"])
    msgs = [ChatMessage("user", "hi")]
    assert llm.complete(msgs).text == "one"
    assert "".join(llm.stream(msgs)).strip() == "two"
    assert len(llm.calls) == 2


def test_model_metadata_has_org_id_on_tenant_tables():
    from app.db.models import Base

    tenant_free = {"organizations", "users", "alembic_version"}
    for name, table in Base.metadata.tables.items():
        if name in tenant_free:
            continue
        if name == "org_settings":
            assert "org_id" in table.c
            continue
        assert "org_id" in table.c or name in {"audit_log"}, f"{name} lacks org_id"


@pytest.mark.parametrize("table", ["chunks", "document_versions", "jobs", "audit_log"])
def test_expected_tables_exist(table):
    from app.db.models import Base

    assert table in Base.metadata.tables
