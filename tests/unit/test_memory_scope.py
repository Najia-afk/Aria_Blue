"""S-175: owner, class and provenance on memories and sessions; one filter for every reader.

The real catalog, the real routes on a minimal FastAPI app, their statements compiled for
PostgreSQL; a recording stand-in for the database. No database.
"""
from __future__ import annotations

import asyncio
import importlib
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

SID = uuid.UUID("11111111-0000-4000-8000-000000000175")
_HOLDS_MODELS = ("routers.memories", "routers.memory_scope", "aria_engine.session_manager")


class _Db:
    """Records every statement as PostgreSQL text with its values; answers a read by a marker in its text."""

    def __init__(self, answers=None):
        self.sql, self.values, self.added, self.answers = [], [], [], answers or {}
        self.commits = 0

    async def execute(self, statement, params=None):
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = " ".join(str(compiled).split())
        self.sql.append(sql)
        self.values.append(dict(compiled.params))
        rows = next((rows for marker, rows in self.answers.items() if marker in sql), [])
        return SimpleNamespace(
            all=lambda: rows, first=lambda: rows[0] if rows else None,
            scalar=lambda: None if sql.startswith(("SELECT max(", "SELECT min(")) and not rows else len(rows),
            scalars=lambda: SimpleNamespace(all=lambda: rows),
            scalar_one_or_none=lambda: rows[0] if rows else None, rowcount=len(rows),
        )

    def add(self, row):
        self.added.append(row)

    def begin(self):
        return self

    async def commit(self):
        self.commits += 1

    async def refresh(self, row):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def classes_read(self, start):
        """The classes each statement beginning with ``start`` asks for."""
        return [next(v for k, v in values.items() if k.startswith("sensitivity")) for sql, values
                in zip(self.sql, self.values) if sql.startswith(start) and "sensitivity IN" in sql]


@pytest.fixture
def scope(monkeypatch):
    for name in list(sys.modules):  # other unit tests leave a MagicMock in place of the `db` package
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    for name in _HOLDS_MODELS:  # they keep the models of their import
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import db.models  # noqa: F401
    from aria_engine import memory_scope

    return memory_scope


def _as(scope, reader, sensitivity=None):
    return scope.Scope(reader, "owner", sensitivity or scope.default_class(), SID)


@pytest.fixture
def api(scope, monkeypatch):
    import deps
    from caller_scope import caller_scope

    memories = importlib.import_module("routers.memories")
    operator = importlib.import_module("routers.memory_scope")

    async def embedding(text, *, purpose="document"):
        return [0.0] * 4

    async def vector_rows(db, stmt, wanted, filtered, what):
        await db.execute(stmt)
        return []

    monkeypatch.setattr(memories, "generate_embedding", embedding)
    monkeypatch.setattr(memories, "_vector_rows", vector_rows)
    app = FastAPI()
    app.include_router(memories.router)
    app.include_router(operator.router)
    app.include_router(importlib.import_module("routers.sentiment").router)
    app.get("/who")(lambda who=Depends(caller_scope): {"reader": who.reader, "class": who.sensitivity})
    box = SimpleNamespace(http=TestClient(app), db=_Db(), scope=scope)

    def read_as(reader, sensitivity=None, answers=None):
        box.db = _Db(answers)
        app.dependency_overrides[deps.get_db] = lambda: box.db
        app.dependency_overrides[caller_scope] = lambda: _as(scope, reader, sensitivity)
        return box

    box.read_as = read_as
    return box


def test_the_catalog_names_four_classes_and_every_reader_receives_only_those(scope):
    from aria_models import workspace

    assert scope.classes() == ("public", "internal", "personal", "secret")
    assert scope.classes_for(scope.OWNER_CHAT) == ("public", "internal", "personal")
    assert scope.classes_for(scope.AGENT_WORK) == ("public", "internal")
    assert scope.classes_for(scope.PUBLIC_POST) == scope.classes_for("a reader nobody named") == ("public",)
    broken = {**workspace.load_workspace(), "memory_scope": {
        **workspace.value("memory_scope"), "readers": {"public_post": ["public", "everything"]}}}
    with pytest.raises(ValueError, match="everything"):
        workspace.check_workspace(broken)


def test_a_write_takes_the_class_of_its_session_and_a_turn_can_only_raise_it(scope):
    own, work = _as(scope, scope.OWNER_CHAT, "personal"), _as(scope, scope.AGENT_WORK)

    assert scope.class_of_write(own) == "personal" and scope.class_of_write(work) == "internal"
    assert scope.class_of_write(own, "public") == "personal"  # never lowered by a tool argument
    assert scope.class_of_write(work, "personal") == "personal"
    assert scope.class_of_write(work, held="personal") == "personal"  # a rewrite keeps the class of the row
    assert scope.class_of_write(scope.operator_scope(), "public") == "public"
    for caller in (own, work, scope.operator_scope()):
        with pytest.raises(ValueError, match="not stored"):
            scope.class_of_write(caller, "secret")
    with pytest.raises(ValueError, match="Unknown class"):
        scope.class_of_write(work, "top")


def test_archive_semantic_search_uses_local_embeddings_and_parent_session_scope(api, monkeypatch):
    from datetime import datetime, timezone
    from unittest.mock import AsyncMock
    from aria_engine import local_embedding
    from routers import memories

    msg = SimpleNamespace(
        id=uuid.uuid4(), session_id=uuid.uuid4(), role="user", content="An archived decision",
        created_at=datetime.now(timezone.utc),
    )
    embedding = AsyncMock(return_value=[0.1] * 768)
    monkeypatch.setattr(local_embedding, "embed_locally", embedding)

    async def vector_rows(db, stmt, wanted, filtered, what):
        await db.execute(stmt)
        return [(msg, 0.1, "session", "interactive", "aria"),
                (msg, float("nan"), "session", "interactive", "aria")]

    monkeypatch.setattr(memories, "_vector_rows", vector_rows)
    box = api.read_as(api.scope.AGENT_WORK)
    response = box.http.get("/archive-semantic-search", params={"query": "archived decision"})

    assert response.status_code == 200 and response.json()["total"] == 1
    assert response.json()["results"][0]["similarity"] == 0.9
    embedding.assert_awaited_once_with("archived decision", purpose="query")
    sql = next(sql for sql in box.db.sql if "chat_messages_archive" in sql and "ORDER BY" in sql)
    assert "chat_sessions_archive.sensitivity IN" in sql
    assert "chat_messages_archive.embedding IS NOT NULL" in sql
    values = next(values for sql, values in zip(box.db.sql, box.db.values) if "ORDER BY" in sql)
    assert ["public", "internal"] in values.values()
    assert "embedding_space" in values.values()


def test_archive_semantic_search_refuses_to_send_query_when_local_embedding_fails(api, monkeypatch):
    from unittest.mock import AsyncMock
    from aria_engine import local_embedding

    monkeypatch.setattr(local_embedding, "embed_locally", AsyncMock(side_effect=ValueError("not local")))
    box = api.read_as(api.scope.AGENT_WORK)
    response = box.http.get("/archive-semantic-search", params={"query": "private example"})
    assert response.status_code == 503
    assert response.json()["detail"] == "Local archive embedding is unavailable."
    assert box.db.sql == []


def test_semantic_memory_creation_cannot_forge_weight_history(api):
    box = api.read_as(api.scope.AGENT_WORK)
    response = box.http.post("/memories/semantic", json={
        "content": "example", "metadata": {"weighting": {"current": 1.0, "history": []}},
    })
    assert response.status_code == 422
    assert box.db.sql == []


def test_the_owners_own_chat_is_personal_and_everything_else_is_agent_work(scope):
    session = lambda held: SimpleNamespace(id=SID, owner_id="owner", sensitivity=held)

    assert scope.scope_of_session(session("personal")).reader == scope.OWNER_CHAT
    assert scope.scope_of_session(session("internal")).reader == scope.AGENT_WORK
    assert scope.scope_of_session(session("personal"), isolated=True).reader == scope.PUBLIC_POST
    assert scope.scope_of_session(None).reader == scope.AGENT_WORK
    opened = lambda caller, kind: scope.scope_of_new_session(caller, kind).sensitivity
    assert opened(scope.operator_scope(), "interactive") == "personal"
    assert opened(scope.operator_scope(), "cron") == "internal"
    assert opened(_as(scope, scope.AGENT_WORK), "interactive") == "internal"  # a delegated session


def test_the_reader_is_part_of_every_key_of_the_memory_cache(scope):
    from aria_engine.memory_cache import MemoryCacheManager

    cache, vector = MemoryCacheManager(), [0.1, 0.2]
    cache.put_semantic_results(vector, [{"content": "the owner's"}], scope=scope.OWNER_CHAT)
    cache.put_graph(10, "all", {"nodes": 1}, scope=scope.OPERATOR)

    assert cache.get_semantic_results(vector, scope=scope.OWNER_CHAT) == [{"content": "the owner's"}]
    assert cache.get_semantic_results(vector, scope=scope.AGENT_WORK) is None
    assert cache.get_semantic_results(vector) is None  # a caller that names no reader shares with none
    assert cache.get_graph(10, "all", scope=scope.OPERATOR) == {"nodes": 1}
    assert cache.get_graph(10, "all", scope=scope.AGENT_WORK) is None


def test_a_recall_reads_as_the_session_of_its_turn(scope, monkeypatch):
    from aria_engine import memory_cache, recall_policy, tool_registry
    from db.models import SemanticMemory

    async def not_isolated(db, agent_id):
        return False

    async def by_policy(db, session, user_message, recall):
        return await recall(db, user_message)

    monkeypatch.setattr(tool_registry, "is_agent_isolated", not_isolated)
    monkeypatch.setattr(recall_policy, "recall_by_policy", by_policy)

    @memory_cache.no_memory_for_isolated_agents
    async def recall(db, user_message, sent=None):
        clause = memory_cache._readable_now(SemanticMemory).compile(dialect=postgresql.dialect())
        return scope.current_reader(), list(clause.params.values())[0]

    session = lambda held: SimpleNamespace(id=SID, owner_id="owner", sensitivity=held)
    run = lambda **who: asyncio.run(recall(None, "what did we say", agent_id="aria", **who))
    assert run(session=session("personal")) == (scope.OWNER_CHAT, ["public", "internal", "personal"])
    assert run(session=session("internal")) == (scope.AGENT_WORK, ["public", "internal"])
    assert run() == (scope.AGENT_WORK, ["public", "internal"])
    assert scope.current_reader() == scope.AGENT_WORK


def test_a_search_on_agent_work_gets_no_personal_row_and_is_told_how_many(api):
    counted = {"GROUP BY aria_data.semantic_memories.sensitivity": [("personal", 3)]}
    answer = api.read_as(api.scope.AGENT_WORK, answers=counted).http.get("/memories/search", params={"query": "tea"})

    assert answer.status_code == 200 and answer.json()["withheld"] == {"personal": 3}
    assert api.db.classes_read("SELECT aria_data.semantic_memories.id") == [["public", "internal"]]

    own = api.read_as(api.scope.OWNER_CHAT, "personal").http.get("/memories/search", params={"query": "tea"})
    assert own.json()["withheld"] == {}  # B-64: a personal memory is usable in the owner's session at once
    # A reader that receives every class a row can hold: nothing is added to the index read (S-145).
    assert len(api.db.sql) == 1 and "sensitivity IN" not in api.db.sql[0]


def test_embedding_projection_filters_before_sampling_for_each_reader(api, monkeypatch):
    monkeypatch.setitem(sys.modules, "numpy", MagicMock())
    for reader, expected in (
        (api.scope.PUBLIC_POST, ["public"]),
        (api.scope.AGENT_WORK, ["public", "internal"]),
        (api.scope.OWNER_CHAT, ["public", "internal", "personal"]),
    ):
        response = api.read_as(reader).http.get("/memories/embedding-projection")
        assert response.status_code == 200
        sql, values = api.db.sql[0], api.db.values[0]
        assert sql.count("sensitivity IN") == 2
        assert expected in values.values()


def test_sentiment_history_shows_agent_work_no_message_of_the_owners_chats(api):
    """The copy of a message holds no class: that of its session decides, live or archived."""
    work = api.read_as(api.scope.AGENT_WORK).http.get("/analysis/sentiment/history")
    assert work.status_code == 200
    sql, values = api.db.sql[0], api.db.values[0]
    assert sql.count("sensitivity IN") == 2 and "external_session_id IN" in sql
    assert ["public", "internal"] in values.values()
    api.read_as(api.scope.OPERATOR, "personal").http.get("/analysis/sentiment/history")
    assert "sensitivity IN" not in api.db.sql[0]


def test_memory_graph_filters_semantic_and_key_value_nodes(api, monkeypatch):
    from aria_engine import memory_cache

    monkeypatch.setattr(memory_cache, "get_memory_cache", memory_cache.MemoryCacheManager)
    response = api.read_as(api.scope.AGENT_WORK).http.get(
        "/memory-graph", params={"include_types": "semantic,kv"}
    )
    assert response.status_code == 200
    reads = [(sql, values) for sql, values in zip(api.db.sql, api.db.values)]
    assert len(reads) == 2
    assert all("sensitivity IN" in sql and ["public", "internal"] in values.values()
               for sql, values in reads)


def test_memory_graph_reports_per_store_truncation_and_excludes_expired_working_rows(api, monkeypatch):
    from aria_engine import memory_cache

    monkeypatch.setattr(memory_cache, "get_memory_cache", memory_cache.MemoryCacheManager)
    semantic = lambda ident, summary, content: SimpleNamespace(
        id=ident, summary=summary, content=content, category="user", importance=0.5,
        source=None, access_count=0, created_at=None,
    )
    working = SimpleNamespace(
        id="rpg", category="rpg", key="campaign", importance=0.5,
        source=None, ttl_hours=3, created_at=None,
    )
    answers = {
        "FROM aria_data.semantic_memories": [semantic("user", "User preference", "detail"),
                                               semantic("empty", "", "")],
        "FROM aria_data.working_memory": [working],
    }
    response = api.read_as(api.scope.AGENT_WORK, answers=answers).http.get(
        "/memory-graph", params={"include_types": "semantic,working", "limit": 1}
    )
    assert response.status_code == 200
    data = response.json()
    assert [(n["id"], n["label"]) for n in data["nodes"]] == [
        ("sem_user", "User preference"), ("wm_rpg", "rpg/campaign"),
    ]
    assert data["stats"]["store_samples"] == {
        "semantic": {"limit": 1, "shown": 1, "truncated": True},
        "working": {"limit": 1, "shown": 1, "truncated": False},
    }
    sql = next(s for s in api.db.sql if "FROM aria_data.working_memory" in s)
    assert "ttl_hours IS NULL" in sql and "coalesce(" in sql and "make_interval(" in sql and "> now()" in sql
    assert api.db.commits == 0


@pytest.mark.parametrize("path", [
    "/memories/semantic/stats", "/memory-timeline", "/memory-consolidation", "/memory-cache/analytics",
    "/analysis/sentiment/history?category=conversation",
])
def test_memory_dashboard_semantic_queries_respect_reader_visibility(api, path, monkeypatch, tmp_path):
    monkeypatch.setenv("ARIA_MEMORIES_PATH", str(tmp_path))
    response = api.read_as(api.scope.AGENT_WORK).http.get(path)
    assert response.status_code == 200
    reads = [(sql, values) for sql, values in zip(api.db.sql, api.db.values)
             if "aria_data.semantic_memories" in sql]
    assert reads
    assert all("sensitivity IN" in sql and ["public", "internal"] in values.values()
               for sql, values in reads)


@pytest.mark.parametrize("path", ["/memory-cache/analytics", "/analysis/sentiment/history?category=conversation"])
def test_the_dashboard_reads_owner_memories_and_a_named_turn_without_a_signature_does_not(api, path):
    from aria_skills.turn_identity import AGENT_HEADER
    from caller_scope import caller_scope

    def classes(headers):
        api.read_as(api.scope.OPERATOR)
        del api.http.app.dependency_overrides[caller_scope]   # the real rule, from the request itself
        assert api.http.get(path, headers=headers).status_code == 200
        return [next(v for v in values.values() if isinstance(v, list) and "public" in v)
                for sql, values in zip(api.db.sql, api.db.values) if "FROM aria_data.semantic_memories" in sql]

    # The dashboard sends the standard key and names no turn: it is the owner's own view.
    owner, agent = classes({}), classes({AGENT_HEADER: "aria"})
    assert owner and all("personal" in found for found in owner)
    assert agent and all(found == ["public", "internal"] for found in agent)


def test_every_listing_and_text_search_of_her_tools_goes_through_the_filter(api):
    for path, params in (("/memories", {}), ("/memories/semantic", {}), ("/archive-search", {"query": "tea"}),
                         ("/memory-search", {"query": "tea", "types": "kv,archive"})):
        answer = api.read_as(api.scope.AGENT_WORK).http.get(path, params=params)
        assert answer.status_code == 200 and answer.json()["withheld"] == {}, path
        reads = [values for sql, values in zip(api.db.sql, api.db.values)
                 if "sensitivity IN" in sql and "GROUP BY" not in sql]
        assert reads, path
        assert all(["public", "internal"] in values.values() for values in reads), path


def test_a_row_of_a_class_the_caller_does_not_receive_is_withheld_by_name(api):
    from db.models import Memory

    row = Memory(key="k", value="v", category="general", sensitivity="personal")
    answers = {"FROM aria_data.memories": [row]}

    held = api.read_as(api.scope.AGENT_WORK, answers=answers).http.get("/memories/k")
    from aria_skills.api_client import AriaAPIClient

    assert held.status_code == 404 and held.json()["detail"] == {
        "withheld": {"personal": 1}, "message": "Withheld from this session: class personal."}
    assert AriaAPIClient._withheld(held) == held.json()["detail"]  # her tool tells her; any other 404 is "no such memory"
    assert AriaAPIClient._withheld(api.http.get("/memories/semantic/none/none")) is None
    shown = api.read_as(api.scope.OWNER_CHAT, "personal", answers=answers).http.get("/memories/k")
    assert shown.status_code == 200 and shown.json()["sensitivity"] == "personal"


@pytest.mark.parametrize("method", ["patch", "delete"])
def test_kv_mutations_obey_reader_scope(api, monkeypatch, method):
    from db.models import Memory
    from routers import memories

    recorded = MagicMock()
    monkeypatch.setattr(memories.guard_events, "record", recorded)
    row = Memory(id=uuid.uuid4(), key="k", value="original", category="general", sensitivity="personal")
    answers = {"FROM aria_data.memories": [row], "DELETE FROM aria_data.memories": [1]}
    box = api.read_as(api.scope.AGENT_WORK, answers=answers)
    request = lambda: (box.http.patch("/memories/k", json={"value": "updated"})
                       if method == "patch" else box.http.delete("/memories/k"))

    withheld = request()
    assert withheld.status_code == 404
    assert withheld.json()["detail"] == api.scope.withheld_row(row)
    assert row.value == "original" and box.db.commits == 0
    assert len(box.db.sql) == 1 and box.db.sql[0].endswith("FOR UPDATE")
    recorded.assert_called_once()
    assert recorded.call_args.args[:2] == ("memory_scope", "write_withheld")

    box = api.read_as(api.scope.OWNER_CHAT, "personal", answers=answers)
    allowed = request()
    assert allowed.status_code == 200 and box.db.commits == 1
    if method == "patch":
        assert allowed.json() == row.to_dict()
        assert row.value == "updated"
    else:
        assert allowed.json() == {"deleted": True, "key": "k"}
        assert box.db.sql[1].startswith("DELETE FROM aria_data.memories")
        assert row.id in box.db.values[1].values()

    box = api.read_as(api.scope.AGENT_WORK)
    missing = request()
    assert missing.status_code == 404 and box.db.commits == 0
    assert missing.json()["detail"] == ("Memory not found" if method == "patch" else "No memory has this key")


@pytest.mark.parametrize("reader,expected_status", [("agent_work", 404), ("owner_chat", 200)])
def test_archived_item_inherits_parent_session_scope(api, reader, expected_status):
    from datetime import datetime, timezone
    from db.models import EngineChatMessageArchive

    message = EngineChatMessageArchive(
        id=uuid.uuid4(), session_id=uuid.uuid4(), role="user", content="archived text",
        agent_id="aria", model="model", created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    box = api.read_as(reader, answers={"FROM aria_engine.chat_messages_archive": [message]})
    execute = box.db.execute

    async def execute_with_parent_scope(statement, params=None):
        result = await execute(statement, params)
        sql, values = box.db.sql[-1], box.db.values[-1]
        if ("chat_sessions_archive.sensitivity IN" in sql
                and "personal" not in next(v for k, v in values.items() if k.startswith("sensitivity"))):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: []))
        return result

    box.db.execute = execute_with_parent_scope
    response = box.http.get("/memory-search/item", params={"type": "archived_conversation", "id": str(message.id)})
    assert response.status_code == expected_status
    assert len(box.db.sql) == 1
    assert "JOIN aria_engine.chat_sessions_archive ON aria_engine.chat_messages_archive.session_id = aria_engine.chat_sessions_archive.id" in box.db.sql[0]
    assert "aria_engine.chat_sessions_archive.sensitivity IN" in box.db.sql[0]
    assert list(api.scope.classes_for(reader)) in box.db.values[0].values()
    if expected_status == 404:
        assert response.json() == {"detail": "Item not found"}
    else:
        assert response.json() == {
            "type": "archived_conversation", "id": str(message.id),
            "title": "[user] message of an archived session", "text": "archived text", "source": "aria",
            "category": None, "importance": None, "created_at": "2026-01-01T00:00:00+00:00",
            "updated_at": None, "accessed_at": None, "access_count": None,
            "metadata": {"session_id": str(message.session_id), "role": "user", "model": "model"},
        }


def test_a_write_records_class_and_provenance_from_the_caller_never_from_the_body(api):
    body = {"key": "k", "value": "likes tea", "sensitivity": "public",
            "owner_id": "someone", "provenance": "operator", "origin_session_id": str(uuid.uuid4())}
    answer = api.read_as(api.scope.OWNER_CHAT, "personal").http.post("/memories", json=body)

    assert answer.status_code == 200 and answer.json()["sensitivity"] == "personal"
    row = api.db.added[0]
    assert (row.owner_id, row.sensitivity, row.provenance, row.origin_session_id) == (
        "owner", "personal", api.scope.OWNER_CHAT, SID)

    work = api.read_as(api.scope.AGENT_WORK).http.post("/memories", json={"key": "k2", "value": "v"})
    assert work.json()["sensitivity"] == "internal" and api.db.added[0].provenance == api.scope.AGENT_WORK


def test_the_publisher_can_read_back_the_x_counter_it_wrote_and_nothing_else(api):
    counter = api.read_as(api.scope.PUBLIC_POST).http.post("/memories", json={"key": "x_budget_2026-12", "value": "{}"})
    assert counter.json()["sensitivity"] == "public"
    assert not api.scope.is_withheld(api.db.added[0], api.scope.PUBLIC_POST)

    other = api.read_as(api.scope.PUBLIC_POST).http.post("/memories", json={"key": "x_budget_2026-12_notes", "value": "v"})
    assert other.json()["sensitivity"] == "internal"


def test_a_secret_is_refused_and_a_credential_is_redacted_before_it_is_stored(api):
    refused = api.read_as(api.scope.OWNER_CHAT, "personal").http.post(
        "/memories", json={"key": "k", "value": "v", "sensitivity": "secret"})
    assert refused.status_code == 422 and "not stored" in refused.json()["detail"] and api.db.added == []

    key = "sk-" + "a1B2" * 6
    stored = api.read_as(api.scope.AGENT_WORK).http.post("/memories", json={"key": "k", "value": f"the key is {key}"})
    assert stored.json()["redacted"] == "credential"
    assert key not in api.db.added[0].value and "[redacted]" in api.db.added[0].value


def test_no_turn_is_the_operator_and_a_turn_that_is_not_proven_reads_as_agent_work(api):
    from aria_skills.turn_identity import AGENT_HEADER

    api.read_as(api.scope.OPERATOR)
    api.http.app.dependency_overrides.clear()
    assert api.http.get("/who").json() == {"reader": "operator", "class": "internal"}
    assert api.http.get("/who", headers={AGENT_HEADER: "aria"}).json()["reader"] == "agent_work"


def test_only_the_operator_changes_the_class_of_a_row_and_classing_by_origin_is_a_dry_run_first(api, monkeypatch):
    import auth

    row = f"/memory-scope/semantic_memory/{SID}"
    monkeypatch.setattr(auth, "is_operator_request", lambda request: False)
    assert api.read_as(api.scope.OPERATOR).http.patch(row, json={"sensitivity": "personal"}).status_code == 403
    assert api.http.post("/memory-scope/class-by-origin").status_code == 403 and api.db.sql == []

    monkeypatch.setattr(auth, "is_operator_request", lambda request: True)
    changed = api.read_as(api.scope.OPERATOR, answers={"RETURNING": [(SID,)]}).http.patch(row, json={"sensitivity": "personal"})
    assert changed.json() == {"kind": "semantic_memory", "id": str(SID), "sensitivity": "personal"}
    assert api.db.sql[0].startswith("UPDATE aria_data.semantic_memories SET sensitivity=")
    assert api.http.patch(row, json={"sensitivity": "secret"}).status_code == 422

    dry = api.read_as(api.scope.OPERATOR).http.post("/memory-scope/class-by-origin").json()
    assert dry["dry_run"] is True and set(dry["rows"]) == {"session", "archived_session", "semantic_memory"}
    assert len(api.db.sql) == 3 and all(sql.startswith("SELECT count(") for sql in api.db.sql)
    api.read_as(api.scope.OPERATOR).http.post("/memory-scope/class-by-origin", params={"dry_run": "false"})
    assert len(api.db.sql) == 3 and all(sql.startswith("UPDATE ") and ".provenance = " in sql for sql in api.db.sql)
    assert all("unknown" in values.values() and "internal" in values.values() for values in api.db.values)


def test_an_archived_session_keeps_owner_class_and_provenance(scope, monkeypatch):
    from unittest.mock import AsyncMock
    from aria_engine.session_manager import NativeSessionManager

    db = _Db({"SELECT aria_engine.chat_sessions.id FROM": [(SID,)]})
    db.scalar = AsyncMock(return_value="read committed")
    manager = NativeSessionManager.__new__(NativeSessionManager)
    manager._async_session = lambda: db

    async def tables_are_there():
        return None

    monkeypatch.setattr(manager, "_ensure_archive_tables", tables_are_there)
    assert asyncio.run(manager.archive_session(str(SID))) is True
    copy = next(sql for sql in db.sql if sql.startswith("INSERT INTO aria_engine.chat_sessions_archive"))
    assert "ended_at, owner_id, sensitivity, provenance, archived_at)" in copy
    assert "chat_sessions.owner_id, aria_engine.chat_sessions.sensitivity, aria_engine.chat_sessions.provenance, now()" in copy


def test_a_new_session_holds_its_class_and_an_export_goes_through_the_filter(scope, monkeypatch):
    import deps
    from aria_skills.turn_identity import AGENT_HEADER
    from routers import engine_chat

    async def with_class(metadata, session_type, request=None):
        from aria_engine.allowance import CLASS_KEY
        return {**(metadata or {}), CLASS_KEY: "operator"}

    async def not_looked_at(request, **_names):
        return None

    db = _Db({"GROUP BY aria_engine.chat_sessions.sensitivity": [("personal", 1)]})
    opened = []

    class Engine:
        _db_factory = staticmethod(lambda: db)

        async def create_session(self, **fields):
            opened.append(fields)
            return {"id": str(SID), "agent_id": "aria", "model": None, "status": "active",
                    "session_type": fields["session_type"], "sensitivity": fields["scope"].sensitivity}

    monkeypatch.setattr(deps, "metadata_with_request_class", with_class)
    monkeypatch.setattr(deps, "refuse_isolated_session_on_a_turn", not_looked_at)
    app = FastAPI()
    app.include_router(engine_chat.router)
    app.dependency_overrides[engine_chat._get_engine] = lambda: Engine()
    app.dependency_overrides[engine_chat._get_config] = lambda: None
    app.dependency_overrides[engine_chat._get_prompt_assembler] = lambda: None
    http = TestClient(app)

    assert http.post("/engine/chat/sessions", json={"agent_id": "aria"}).json()["sensitivity"] == "personal"
    assert http.post("/engine/chat/sessions", json={"agent_id": "aria", "session_type": "cron"}).json()["sensitivity"] == "internal"
    delegated = http.post("/engine/chat/sessions", json={"agent_id": "aria", "sensitivity": "personal"}, headers={AGENT_HEADER: "aria"})
    assert delegated.json()["sensitivity"] == "internal"  # a body names no class of a session
    assert [fields["scope"].reader for fields in opened] == ["operator", "operator", "agent_work"]

    export = http.get(f"/engine/chat/sessions/{SID}/export", headers={AGENT_HEADER: "aria"})
    assert (export.status_code, export.json()["detail"]) == (403, "Withheld from this session: class personal.")
    archived = SimpleNamespace(owner_id="owner", sensitivity="personal")
    assert scope.inherited(archived, SID) == {
        "owner_id": "owner", "sensitivity": "personal", "provenance": "server", "origin_session_id": SID}
