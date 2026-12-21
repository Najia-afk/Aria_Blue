"""S-155: a semantic memory can be marked as superseded. It stays readable, a search result shows the
mark, recall sends what replaced it, and a mark can be contested.

Offline, like test_memory_runtime_contracts.py: database and embedding are mocked, the ORM is the real one."""
from __future__ import annotations

import inspect
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from aria_engine import memory_cache
from routers import memory_validity
from routers.memory_validity import ContestMemoryMark, SupersedeMemory

REQUEST = SimpleNamespace(headers={})


def _memory(**fields):
    row = dict(id=uuid.uuid4(), content="the old statement", importance=0.5, superseded_by=None,
               metadata_json={"origin": "user"}, sensitivity="internal")
    return SimpleNamespace(**{**row, **fields})


def _lookup(row):
    result = MagicMock()
    result.scalars.return_value.first.return_value = row
    return result


def _db(*rows):
    """A session whose lookups answer these rows, in order."""
    return SimpleNamespace(execute=AsyncMock(side_effect=[_lookup(row) for row in rows]), commit=AsyncMock(), delete=AsyncMock())


def _entering(value):
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=value)
    context.__aexit__ = AsyncMock(return_value=False)
    return context


@pytest.fixture(autouse=True)
def store(monkeypatch):
    """The request is made on a turn of aria; the store of semantic memories answers a new id."""
    monkeypatch.setattr(memory_validity, "registered_caller", AsyncMock(return_value="aria"))
    stored = AsyncMock(return_value={"id": str(uuid.uuid4()), "stored": True})
    monkeypatch.setattr(memory_validity, "store_semantic_memory", stored)
    return stored


@pytest.mark.asyncio
async def test_a_correction_is_stored_as_a_memory_and_the_old_row_keeps_its_text_and_gets_the_mark(store):
    old = _memory()
    db = _db(old)

    answer = await memory_validity.supersede_memory(
        old.id, SupersedeMemory(correction="the corrected statement", reason="the initiative was rejected"), REQUEST, db)

    correction = store.await_args.args[0]
    new_id = uuid.UUID(store.return_value["id"])
    assert (correction.content, correction.category, correction.source) == ("the corrected statement", "correction", "aria")
    assert correction.importance == memory_validity.CORRECTION_MIN_IMPORTANCE
    assert correction.metadata == {"corrects": str(old.id), "reason": "the initiative was rejected"}
    assert old.superseded_by == new_id and old.content == "the old statement"
    validity = old.metadata_json["validity"]
    assert old.metadata_json["origin"] == "user" and validity["marked_by"] == "aria"
    assert validity["reason"] == "the initiative was rejected" and validity["marked_at"]
    assert answer == {"id": str(old.id), "superseded_by": str(new_id), "marked": True, "correction_stored": True}
    db.commit.assert_awaited_once()
    db.delete.assert_not_called()


@pytest.mark.asyncio
async def test_correction_storage_receives_the_database_and_retains_the_original_class(store):
    from aria_engine import memory_scope

    original = _memory(sensitivity="personal")
    db = _db()
    scope = memory_scope.operator_scope()
    await memory_validity.store_correction(db, REQUEST, "corrected", "operator", None,
                                           corrects=original, scope=scope)

    body = store.await_args.args[0]
    assert body.sensitivity == "personal"
    assert store.await_args.kwargs == {"scope": scope, "db": db}


@pytest.mark.asyncio
async def test_correction_is_stored_through_the_real_semantic_route(monkeypatch):
    from aria_engine import memory_scope
    from routers import memories
    from tests.unit.test_semantic_write_dedup import _Store

    db = _Store()
    monkeypatch.setattr(memories, "generate_embedding", AsyncMock(return_value=[0.1] * 768))
    monkeypatch.setattr(memory_validity, "store_semantic_memory", memories.store_semantic_memory)
    original = _memory(sensitivity="personal")

    correction_id = await memory_validity.store_correction(
        db, REQUEST, "corrected statement", "operator", "new evidence",
        corrects=original, scope=memory_scope.operator_scope(),
    )

    assert correction_id == db.rows[0].id
    assert db.rows[0].content == "corrected statement"
    assert db.rows[0].sensitivity == "personal"
    assert db.rows[0].metadata_json["corrects"] == str(original.id)


@pytest.mark.asyncio
async def test_correction_and_contest_lookups_use_the_callers_visibility():
    from aria_engine import memory_scope
    from sqlalchemy.dialects import postgresql

    caller = memory_scope.Scope(memory_scope.AGENT_WORK, "owner", "internal")
    row = _memory(superseded_by=uuid.uuid4())
    db = _db(row)
    await memory_validity.contest_memory_mark(
        row.id, ContestMemoryMark(evidence="evidence"), REQUEST, db, scope=caller,
    )
    compiled = db.execute.await_args.args[0].compile(dialect=postgresql.dialect())
    assert "sensitivity IN" in str(compiled)
    assert ["public", "internal"] in compiled.params.values()


@pytest.mark.asyncio
@pytest.mark.parametrize("body, marked, status", [
    (SupersedeMemory(), False, 422),
    (SupersedeMemory(correction="a correction", superseded_by=uuid.uuid4()), False, 422),
    (SupersedeMemory(correction="a correction"), True, 409),
], ids=["no replacement", "two replacements", "already marked"])
async def test_a_mark_needs_one_replacement_and_a_marked_row_is_not_marked_again(store, body, marked, status):
    pointer = uuid.uuid4() if marked else None
    row = _memory(superseded_by=pointer)
    db = _db(row)

    with pytest.raises(HTTPException) as refused:
        await memory_validity.supersede_memory(row.id, body, REQUEST, db)

    assert refused.value.status_code == status and refused.value.detail.startswith("Nothing was marked")
    assert row.superseded_by == pointer and row.metadata_json == {"origin": "user"}
    store.assert_not_awaited()
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_mark_never_leads_back_to_its_own_row():
    old = _memory()
    corrected_by_old = _memory(superseded_by=old.id)
    db = _db(old, corrected_by_old, old)   # the row, the replacement named, the row behind the replacement's mark

    with pytest.raises(HTTPException) as refused:
        await memory_validity.supersede_memory(old.id, SupersedeMemory(superseded_by=corrected_by_old.id), REQUEST, db)

    assert refused.value.status_code == 422 and old.superseded_by is None
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_contest_keeps_the_mark_and_every_evidence_and_needs_a_mark():
    pointer = uuid.uuid4()
    marked = _memory(superseded_by=pointer, metadata_json={"validity": {"marked_by": "operator"}})
    db = _db(marked, marked)

    await memory_validity.contest_memory_mark(marked.id, ContestMemoryMark(evidence="the commit is on main"), REQUEST, db)
    answer = await memory_validity.contest_memory_mark(marked.id, ContestMemoryMark(evidence="and it is deployed"), REQUEST, db)

    validity = marked.metadata_json["validity"]
    assert marked.superseded_by == pointer and validity["marked_by"] == "operator"
    assert [(contest["evidence"], contest["contested_by"]) for contest in validity["contests"]] == [
        ("the commit is on main", "aria"), ("and it is deployed", "aria")]
    assert answer["contested"] is True and answer["contests"] == 2 and answer["superseded_by"] == str(pointer)
    assert memory_cache.mark_is_contested(validity) and not memory_cache.mark_is_contested({"marked_by": "operator"})
    with pytest.raises(HTTPException) as refused:
        await memory_validity.contest_memory_mark(uuid.uuid4(), ContestMemoryMark(evidence="evidence"), REQUEST, _db(_memory()))
    assert refused.value.status_code == 409


@pytest.mark.asyncio
async def test_recall_sends_the_memory_in_force_for_a_superseded_one_and_a_contested_one_labelled(monkeypatch):
    import sqlalchemy

    query = MagicMock()
    query.where.return_value = query.order_by.return_value = query.limit.return_value = query
    monkeypatch.setattr(sqlalchemy, "select", MagicMock(return_value=query))
    monkeypatch.setattr("routers.memories.generate_embedding", AsyncMock(return_value=[0.1] * 768))
    monkeypatch.setattr(memory_cache, "get_memory_cache", memory_cache.MemoryCacheManager)
    old, first, second = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    # (content, category, importance, distance, id, superseded_by, metadata.validity)
    monkeypatch.setattr(memory_cache, "_recall_rows", AsyncMock(return_value=[
        ("the old statement", "decision", 0.9, 0.1, old, first, {"marked_by": "operator"}),
        ("a disputed statement", "decision", 0.9, 0.2, uuid.uuid4(), uuid.uuid4(), {"contests": [{"evidence": "a commit"}]}),
        ("the correction in force", "correction", 0.7, 0.25, second, None, None),
        ("an unmarked statement", "fact", 0.5, 0.3, uuid.uuid4(), None, None),
    ]))
    # The mark points to a correction that was corrected in its turn: two lookups.
    hops = [[("a first correction", "correction", 0.7, first, second, None)],
            [("the correction in force", "correction", 0.7, second, None, None)]]
    lookups = AsyncMock(side_effect=[SimpleNamespace(all=lambda rows=rows: rows) for rows in hops])
    monkeypatch.setattr(memory_cache, "in_savepoint", lookups)

    block = await memory_cache.retrieve_semantic_memories.__wrapped__(MagicMock(), "a controlled memory question")

    assert block.splitlines()[1:] == [
        "- [correction] the correction in force",
        "- [decision] (marked superseded, the mark is contested) a disputed statement",
        "- [fact] an unmarked statement",
    ]
    assert lookups.await_count == 2


def test_a_search_result_shows_the_mark_and_the_column_is_additive():
    from aria_skills.unified_search import SemanticBackend
    from db import session
    from db.models import SemanticMemory

    pointer = uuid.uuid4()
    assert SemanticMemory(content="a statement", superseded_by=pointer).to_dict()["superseded_by"] == str(pointer)
    found = {"content": "a statement", "similarity": 0.9, "metadata": {"origin": "user"}}
    assert SemanticBackend(None)._result(found).to_dict()["metadata"] == {"origin": "user"}
    shown = SemanticBackend(None)._result({**found, "superseded_by": str(pointer)}).to_dict()
    assert shown["metadata"] == {"origin": "user", "superseded_by": str(pointer)}
    column = SemanticMemory.__table__.c.superseded_by
    assert column.nullable and not column.foreign_keys and not column.index
    assert '("aria_data.semantic_memories", "superseded_by", "UUID", None)' in inspect.getsource(session.ensure_schema)


@pytest.mark.asyncio
async def test_the_operator_command_counts_in_a_dry_run_and_marks_only_when_told(store, capsys):
    import mark_superseded

    def counted(*numbers):
        return [SimpleNamespace(scalar=lambda number=number: number) for number in numbers]

    db = SimpleNamespace(execute=AsyncMock(side_effect=counted(7, 2)), commit=AsyncMock())
    counts = await mark_superseded.run(mark_superseded.arguments(["--contains", "a rejected initiative"]), lambda: _entering(db))
    assert counts == {"selected": 7, "already_marked": 2, "to_mark": 5, "marked": 0}
    assert "Dry run, nothing was written: 7 memories selected, 2 of them already marked, 5 would be marked" in capsys.readouterr().out
    assert db.execute.await_count == 2
    db.commit.assert_not_awaited()
    store.assert_not_awaited()
    for refused in ([], ["--apply", "--contains", "a rejected initiative"]):   # nothing selected; no correction
        with pytest.raises(SystemExit):
            mark_superseded.arguments(refused)

    rows = [_memory(), _memory()]
    selected = MagicMock()
    selected.scalars.return_value.all.return_value = rows
    db = SimpleNamespace(execute=AsyncMock(side_effect=[*counted(3, 1), selected]), commit=AsyncMock())
    asked = mark_superseded.arguments(["--contains", "a rejected initiative", "--apply", "--correction", "It was rejected."])
    counts = await mark_superseded.run(asked, lambda: _entering(db))
    new_id = uuid.UUID(store.return_value["id"])
    assert counts["marked"] == 2 and [row.superseded_by for row in rows] == [new_id, new_id]
    assert all(row.content == "the old statement" and row.metadata_json["validity"]["marked_by"] == "operator" for row in rows)
    store.assert_awaited_once()
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_the_tools_ask_the_routes_and_refuse_an_argument_they_do_not_take():
    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig

    client = AriaAPIClient(SkillConfig(name="api_client"))
    client._request_with_retry = AsyncMock(return_value=SimpleNamespace(json=lambda: {"marked": True}))
    assert (await client.supersede_memory(memory_id="m-1", correction="a correction")).success
    assert (await client.contest_memory_mark(memory_id="m-1", evidence="a commit")).success
    assert [(call.args, call.kwargs) for call in client._request_with_retry.await_args_list] == [
        (("POST", "/memories/semantic/m-1/supersede"), {"json": {"correction": "a correction"}}),
        (("POST", "/memories/semantic/m-1/contest"), {"json": {"evidence": "a commit"}}),
    ]
    refused = await client.supersede_memory(memory_id="m-1", correction="a correction", importance=1.0)
    assert not refused.success and "'importance'" in refused.error
    assert client._request_with_retry.await_count == 2
