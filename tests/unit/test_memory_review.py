"""S-189: GET /memory-browse and GET /memory-review read through the filter of the classes and write nothing.

No database: every statement is recorded as PostgreSQL text (the harness of tests/unit/test_memory_scope.py).
"""
import importlib
import sys
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.unit.test_memory_scope import _Db, _as, scope  # noqa: F401

CLASSES = ["public", "internal", "personal", "home", "secret"]
KINDS = ["memory", "semantic_memory", "session", "archived_session"]


@pytest.fixture
def review(scope, monkeypatch):  # noqa: F811
    import deps
    from caller_scope import caller_scope

    monkeypatch.delitem(sys.modules, "routers.memory_review", raising=False)
    module = importlib.import_module("routers.memory_review")
    app = FastAPI()
    app.include_router(module.router)
    box = SimpleNamespace(http=TestClient(app), db=_Db(), scope=scope, module=module)

    def read_as(reader, answers=None):
        box.db = _Db(answers)
        app.dependency_overrides[deps.get_db] = lambda: box.db
        app.dependency_overrides[caller_scope] = lambda: _as(scope, reader)
        return box

    box.read_as = read_as
    return box


def _semantic(**columns):
    from db.models import SemanticMemory

    held = dict(id=uuid.uuid4(), content="tea is green", category="general", source="chat", sensitivity="internal",
                provenance="owner_chat", owner_id="owner", created_at=datetime(2026, 12, 18, tzinfo=timezone.utc),
                metadata_json={})
    return SemanticMemory(**{**held, **columns})


def test_browse_reads_through_the_filter_and_narrows_by_class_source_and_time(review):
    row = _semantic(content="x" * 300)
    answers = {"GROUP BY aria_data.semantic_memories.sensitivity": [("personal", 3)],
               "GROUP BY aria_data.semantic_memories.source": [("chat", 2), (None, 1)],
               "FROM aria_data.semantic_memories": [row]}
    asked = {"sensitivity": "internal", "source": "chat", "since": "2026-12-01T00:00:00", "until": "2026-12-19T23:59:59Z", "limit": 10}
    answer = review.read_as(review.scope.AGENT_WORK, answers=answers).http.get("/memory-browse", params=asked)

    assert answer.status_code == 200
    body = answer.json()
    assert body["items"] == [{
        "kind": "semantic_memory", "item_type": "semantic_memory", "id": str(row.id), "text": "x" * 240, "cut": True,
        "category": "general", "source": "chat", "sensitivity": "internal", "provenance": "owner_chat",
        "owner_id": "owner", "origin_session_id": None, "at": "2026-12-18T00:00:00+00:00", "superseded_by": None}]
    assert (body["total"], body["page"], body["limit"], body["reader"]) == (1, 1, 10, "agent_work")
    assert body["withheld"] == {"personal": 3} and body["sources"] == [{"source": "chat", "rows": 2}]
    assert body["classes"] == CLASSES and body["kinds"] == ["semantic_memory", "memory"]
    listing = next(sql for sql in review.db.sql if sql.startswith("SELECT aria_data.semantic_memories.id"))
    for condition in ("sensitivity IN", ".sensitivity = ", ".source = ", ".created_at >= ", ".created_at <= ",
                      "ORDER BY aria_data.semantic_memories.created_at DESC"):
        assert condition in listing, condition
    assert review.db.classes_read("SELECT aria_data.semantic_memories.id") == [["public", "internal"]]
    # A time without a zone is read as UTC: the column holds a zone.
    times = [value for values in review.db.values for value in values.values() if isinstance(value, datetime)]
    assert times and all(value.tzinfo is not None for value in times)
    assert all(sql.startswith("SELECT ") for sql in review.db.sql)


def test_browse_refuses_what_it_cannot_narrow_by_before_it_reads(review):
    get = review.read_as(review.scope.OPERATOR).http.get
    assert get("/memory-browse", params={"sensitivity": "private"}).status_code == 422
    assert get("/memory-browse", params={"kind": "session"}).status_code == 400
    assert get("/memory-browse", params={"kind": "memory", "source": "chat"}).status_code == 422
    assert review.db.sql == []
    assert get("/memory-browse", params={"kind": "memory"}).status_code == 200
    assert "ORDER BY aria_data.memories.updated_at DESC" in review.db.sql[0]


def test_the_review_queue_lists_the_owners_own_rows_the_marks_and_what_each_reader_is_not_given(review):
    from db.models import Memory

    contest = {"evidence": "the tin says green", "contested_by": "aria", "contested_at": "2026-12-18T10:00:00+00:00"}
    marked = _semantic(superseded_by=uuid.uuid4(), metadata_json={"validity": {
        "marked_at": "2026-12-17T10:00:00+00:00", "marked_by": "operator", "reason": "wrong", "contests": [contest]}})
    own = _semantic(sensitivity="personal")
    key_value = Memory(id=uuid.uuid4(), key="tea", value={"kind": "green"}, category="general", sensitivity="personal",
                       provenance="owner_chat", owner_id="owner", updated_at=datetime(2026, 12, 18, tzinfo=timezone.utc))
    answers = {"GROUP BY": [("personal", 4)], "NULLS LAST": [marked], "superseded_by IS NOT NULL": [marked],
               "FROM aria_data.semantic_memories": [own], "FROM aria_data.memories": [key_value]}
    body = review.read_as(review.scope.OPERATOR, answers=answers).http.get("/memory-review").json()

    assert body["reader"] == "operator" and body["owners_own"]["class"] == "personal"
    assert body["owners_own"]["total"] == {"semantic_memory": 1, "memory": 1}
    assert [(row["kind"], row["item_type"], row["text"]) for row in body["owners_own"]["rows"]] == [
        ("semantic_memory", "semantic_memory", "tea is green"), ("memory", "kv_memory", 'tea: {"kind": "green"}')]
    assert (body["marks"]["total"], body["marks"]["contested"]) == (1, 1)
    mark = body["marks"]["rows"][0]
    assert mark["superseded_by"] == str(marked.superseded_by) and mark["contests"] == [contest]
    assert mark["mark"] == {"marked_at": "2026-12-17T10:00:00+00:00", "marked_by": "operator", "reason": "wrong"}
    assert body["readers"]["agent_work"] == {
        "receives": ["public", "internal"], "withheld": {kind: {"personal": 4} for kind in KINDS}}
    assert body["readers"]["operator"]["withheld"] == {kind: {} for kind in KINDS}
    assert body["change_class"]["path"] == "/memory-scope/{kind}/{id}" and body["change_class"]["key"] == "operator"
    assert review.db.sql and all(sql.startswith("SELECT ") for sql in review.db.sql)


def test_a_turn_of_agent_work_is_given_no_row_of_a_class_it_does_not_receive_and_the_routes_only_read(review):
    review.read_as(review.scope.AGENT_WORK).http.get("/memory-review")
    listings = review.db.classes_read("SELECT aria_data.semantic_memories.id") + review.db.classes_read(
        "SELECT aria_data.memories.id")
    assert len(listings) == 3 and all(classes == ["public", "internal"] for classes in listings)
    assert {method for route in review.module.router.routes for method in route.methods} == {"GET"}
