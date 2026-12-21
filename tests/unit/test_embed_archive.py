import json
import hashlib
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from scripts import embed_archive
from scripts.embed_archive import main
from aria_engine.local_embedding import check_local_route as _check_local_route


def _route(base="http://host.docker.internal:8080/v1", model="openai/local-model"):
    return {"model_name": "embedding", "litellm_params": {"api_base": base, "model": model}}


def test_archive_job_accepts_the_expected_local_route():
    assert _check_local_route({"data": [_route()]}, "embedding", "openai/local-model") == (
        "http://host.docker.internal:8080/v1", "local-model",
    )


@pytest.mark.parametrize("routes", [
    [],
    [_route(), _route()],
    [_route("https://example.com/v1")],
    [_route("http://user:pass@localhost:8080/v1")],
    [_route("http://localhost:8080/v1?redirect=remote")],
    [_route(model="openai/another-model")],
])
def test_archive_job_refuses_missing_ambiguous_or_nonlocal_routes(routes):
    with pytest.raises(ValueError):
        _check_local_route({"data": routes}, "embedding", "openai/local-model")


@pytest.mark.parametrize("args", [
    ["--apply"],
    ["--limit", "0"],
    ["--limit", "1001"],
    ["--delay", "-1"],
    ["--delay", "nan"],
    ["--rollback"],
    ["--offset", "1"],
])
def test_archive_job_rejects_unsafe_arguments(args):
    with pytest.raises(SystemExit):
        main(args)


def test_archive_apply_is_held_before_database_or_audit_access(tmp_path, monkeypatch, capsys):
    apply = AsyncMock()
    monkeypatch.setattr(embed_archive, "_embed", apply)
    audit = tmp_path / "audit.jsonl"
    with pytest.raises(SystemExit) as error:
        main(["--apply", "--audit", str(audit)])
    assert error.value.code == 2
    assert "approved LiteLLM accounting" in capsys.readouterr().err
    apply.assert_not_called()
    assert not audit.exists()


@pytest.mark.asyncio
async def test_archive_job_rejects_incompatible_vector_column():
    from aria_models.loader import get_embedding_dimensions

    db = SimpleNamespace(scalar=AsyncMock(return_value=get_embedding_dimensions() + 1))
    with pytest.raises(ValueError, match="archive embedding column has dimension"):
        await embed_archive._verify_archive_dimensions(db)


@pytest.mark.asyncio
@pytest.mark.parametrize("changed", [True, False])
async def test_archive_batch_audits_before_updating_and_preserves_metadata(tmp_path, monkeypatch, changed):
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    from aria_engine import embeddings
    from db import session as database

    row = SimpleNamespace(id=uuid.uuid4(), content="private example", metadata_json={"kept": True})
    result = MagicMock()
    result.scalars.return_value.all.return_value = [row]
    db = MagicMock()
    db.scalar = AsyncMock(return_value=1)
    db.execute = AsyncMock(side_effect=[result, SimpleNamespace(rowcount=int(changed))])
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=db)
    context.__aexit__ = AsyncMock(return_value=None)
    monkeypatch.setattr(database, "AsyncSessionLocal", lambda: context)
    monkeypatch.setattr(database, "async_engine", SimpleNamespace(dispose=AsyncMock()))
    monkeypatch.setattr(database, "litellm_engine", SimpleNamespace(dispose=AsyncMock()))
    monkeypatch.setattr(embed_archive, "_verify_archive_dimensions", AsyncMock())
    monkeypatch.setattr(embed_archive, "_verify_gateway", AsyncMock(return_value=("http://localhost:8080/v1", "local")))
    monkeypatch.setattr(embeddings, "_request", AsyncMock(return_value=[1.0]))
    monkeypatch.setattr(embeddings, "embedding_metadata", lambda: {"embedding_space": "local"})

    audit = tmp_path / "audit.jsonl"
    stats = await embed_archive._embed(apply=True, audit_path=audit, limit=1, delay=0)

    assert stats["updated"] == int(changed)
    assert stats["skipped"] == int(not changed)
    record = json.loads(audit.read_text())
    assert record["id"] == str(row.id)
    assert record["metadata"] == {"kept": True}
    assert record["written_metadata"]["archive_embedding_operation"]
    assert row.content not in audit.read_text()
    assert audit.stat().st_mode & 0o777 == 0o600
    if changed:
        db.commit.assert_awaited_once()
        db.rollback.assert_not_awaited()
    else:
        db.rollback.assert_awaited_once()
        db.commit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("changed", ["none", "content", "metadata", "vector"])
async def test_archive_rollback_only_restores_an_unchanged_write(tmp_path, monkeypatch, changed):
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    from db import session as database

    before = {"kept": True}
    after = {"kept": True, "archive_embedding_operation": str(uuid.uuid4())}
    content = "private example"
    vector = [0.25, 0.5]
    record = {
        "id": str(uuid.uuid4()), "metadata": before, "written_metadata": after,
        "source_sha256": hashlib.sha256(content.encode()).hexdigest(),
        "written_vector_sha256": embed_archive._vector_digest(vector),
    }
    row = SimpleNamespace(
        content="changed" if changed == "content" else content,
        metadata_json={"edited": True} if changed == "metadata" else after,
        embedding=[1.0, 0.5] if changed == "vector" else vector,
    )
    db = MagicMock()
    db.scalar = AsyncMock(return_value=row)
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=db)
    context.__aexit__ = AsyncMock(return_value=None)
    monkeypatch.setattr(database, "AsyncSessionLocal", lambda: context)
    monkeypatch.setattr(database, "async_engine", SimpleNamespace(dispose=AsyncMock()))
    monkeypatch.setattr(database, "litellm_engine", SimpleNamespace(dispose=AsyncMock()))
    audit = tmp_path / "audit.jsonl"
    audit.write_text(json.dumps(record) + "\n")

    result = await embed_archive._rollback(audit_path=audit, limit=1, offset=0)

    assert result["restored"] == int(changed == "none")
    assert result["skipped"] == int(changed != "none")
    if changed == "none":
        assert row.embedding is None
        assert row.metadata_json == before
        db.commit.assert_awaited_once()
    else:
        db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_semantic_archive_skill_forwards_the_local_search_result():
    from aria_skills.base import SkillResult
    from aria_skills.unified_search import UnifiedSearchSkill

    skill = UnifiedSearchSkill()
    search = AsyncMock(return_value=SkillResult.ok({"results": [{"id": "message"}], "total": 1}))
    skill._api = SimpleNamespace(search_archived_conversations_semantic=search)

    answer = await skill.semantic_archive_search("the decision", limit=3, role="user")

    assert answer.success and answer.data["total"] == 1
    search.assert_awaited_once_with(query="the decision", limit=3, role="user")
    assert not (await skill.semantic_archive_search("   ")).success
