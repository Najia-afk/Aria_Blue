"""Semantic writes deduplicate within one owner and class; skip_existing remains accepted."""
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

NOTE = ("skip_existing=false was accepted and has no effect: de-duplication is always on. "
        "Items already stored and not stored again: {}.")


def _sql(statement):
    compiled = statement.compile(dialect=postgresql.dialect())
    return " ".join(str(compiled).split()), compiled.params


class _Store:
    """The session of both routes: it keeps the rows they add and answers the statements they send."""

    def __init__(self, **tables):
        self.rows, self.lookups, self.tables = [], [], tables

    def add(self, row):
        row.id = uuid.uuid4()
        self.rows.append(row)

    async def execute(self, statement):
        sql, bound = _sql(statement)
        table = statement.get_final_froms()[0].name
        if table != "semantic_memories":
            found = self.tables.get(table, [])
        elif "md5(" in sql:   # the lookup of S-153: the row of this source that holds this text and this metadata
            self.lookups.append(sql)
            asked = next((value for value in bound.values() if isinstance(value, dict)), {})
            found = [
                r.id for r in self.rows
                if (r.source, r.content) == (bound["source_1"], bound["md5_1"])
                and ("sensitivity_1" not in bound or r.sensitivity == bound["sensitivity_1"])
                and ("owner_id_1" not in bound or r.owner_id == bound["owner_id_1"])
                and all((r.metadata_json or {}).get(key) == value for key, value in asked.items())
            ][:1]
        else:   # the seed route's older question: is this archived session stored?
            found = [sum(r.metadata_json.get("original_session_id") == bound["param_1"] for r in self.rows)]
        result = MagicMock()
        result.scalars.return_value.all.return_value = found
        result.scalar.return_value = result.scalar_one_or_none.return_value = found[0] if found else None
        return result

    async def get(self, model, row_id):   # S-175: a repeat reads the class of the row it is answered with, by key
        return next((r for r in self.rows if r.id == row_id), None)

    async def commit(self):
        pass

    async def refresh(self, row):
        pass


@pytest.fixture
def routes(monkeypatch):
    # Other unit tests leave a MagicMock in place of the `db` package; the lookup needs the real models.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import db.models as models
    from routers import analysis, memories

    for name in ("SemanticMemory", "Thought", "ActivityLog", "EngineChatSessionArchive", "EngineChatMessageArchive"):
        monkeypatch.setattr(analysis, name, getattr(models, name))
    monkeypatch.setattr(memories, "SemanticMemory", models.SemanticMemory)
    embed = AsyncMock(return_value=[0.1] * 768)
    monkeypatch.setattr(memories, "generate_embedding", embed)
    monkeypatch.setattr(analysis, "_generate_embedding", embed)
    return SimpleNamespace(analysis=analysis, memories=memories, embed=embed)


def _asked_as_the_index_is_built(store):
    """Every lookup sent compares the two expressions of idx_semantic_source_content_md5: (source, md5(content))."""
    return bool(store.lookups) and all(
        " WHERE aria_data.semantic_memories.source = " in sql
        and " AND md5(aria_data.semantic_memories.content) = md5(" in sql and " LIMIT " in sql
        for sql in store.lookups
    )


def test_a_repeated_write_returns_the_existing_row_and_another_text_or_source_is_stored(routes):
    from deps import get_db

    store = _Store()

    async def _session():
        yield store

    app = FastAPI()
    app.include_router(routes.memories.router)
    app.dependency_overrides[get_db] = _session
    http = TestClient(app)

    def write(content, source="pattern_recognition"):
        return http.post("/memories/semantic", json={"content": content, "source": source}).json()

    first = write("Pattern detected: topic_recurrence")
    # a first store answers as before S-153, and with the class the row got from its caller (S-175)
    assert first == {"id": str(store.rows[0].id), "stored": True, "sensitivity": "internal"}
    assert write("Pattern detected: topic_recurrence") == {**first, "duplicate": True}
    assert len(store.rows) == 1 and routes.embed.await_count == 1   # nothing inserted, nothing embedded again
    other_text = write("Pattern detected: sentiment_drift")
    other_source = write("Pattern detected: topic_recurrence", source="memory_consolidation")
    assert len({first["id"], other_text["id"], other_source["id"]}) == 3 and len(store.rows) == 3
    assert "duplicate" not in other_text and "duplicate" not in other_source
    assert _asked_as_the_index_is_built(store)


def test_deduplication_does_not_reuse_a_different_visibility_class(routes):
    from caller_scope import caller_scope
    from deps import get_db
    from aria_engine import memory_scope

    store = _Store()
    app = FastAPI()
    app.include_router(routes.memories.router)
    app.dependency_overrides[get_db] = lambda: store
    app.dependency_overrides[caller_scope] = memory_scope.operator_scope
    http = TestClient(app)
    body = {"content": "a corrected memory", "source": "operator"}

    internal = http.post("/memories/semantic", json={**body, "sensitivity": "internal"}).json()
    personal = http.post("/memories/semantic", json={**body, "sensitivity": "personal"}).json()

    assert internal["id"] != personal["id"]
    assert personal["sensitivity"] == "personal"
    assert http.post("/memories/semantic", json={**body, "sensitivity": "personal"}).json()["duplicate"]


def test_a_repeat_is_a_repeat_only_when_the_row_holds_the_same_metadata(routes):
    """The sentiment skill's text is its scores and the message is in the metadata: two messages
    with equal scores are two rows, and the same call twice is one."""
    from deps import get_db

    store = _Store()

    async def _session():
        yield store

    app = FastAPI()
    app.include_router(routes.memories.router)
    app.dependency_overrides[get_db] = _session
    http = TestClient(app)

    def write(snippet):
        return http.post("/memories/semantic", json={
            "content": "Sentiment: neutral (v=0.00, a=0.50, d=0.50)", "source": "sentiment_analysis",
            "category": "sentiment", "metadata": {"valence": 0.0, "text_snippet": snippet},
        }).json()

    first, other = write("the build is green"), write("lunch at noon")
    assert "duplicate" not in other and other["id"] != first["id"] and len(store.rows) == 2
    assert store.rows[1].metadata_json["text_snippet"] == "lunch at noon"
    assert write("the build is green") == {**first, "duplicate": True} and len(store.rows) == 2
    assert _asked_as_the_index_is_built(store) and all(" @> " in sql for sql in store.lookups)


def _seedable():
    def thought(number, text):
        return SimpleNamespace(id=number, content=text, category="general", created_at=None)

    def session():   # two archived sessions that produce the same text under two ids
        return SimpleNamespace(id=uuid.uuid4(), title="Planning the week", agent_id="aria", session_type="chat",
                               message_count=2, model=None, metadata_json={}, created_at=None, updated_at=None,
                               archived_at=None)

    activity = SimpleNamespace(id=7, action="goal_work", skill="goals", success=True, created_at=None,
                               details={"result_preview": "moved to doing"})
    return {
        "thoughts": [thought(1, "A thought worth keeping"), thought(2, "Another thought"), thought(3, "A thought worth keeping")],
        "activity_log": [activity],
        "chat_sessions_archive": [session(), session()],
    }


@pytest.mark.asyncio
async def test_seeding_stores_each_text_once_whatever_skip_existing_says(routes, monkeypatch):
    monkeypatch.setattr("aria_engine.memory_v2.active", AsyncMock(return_value=False))
    store = _Store(**_seedable())
    read = {"errors": 0, "sources": {"thoughts": 3, "activities": 1, "archived_sessions": 2}}

    def seed(**given):
        return routes.analysis.seed_semantic_memories(limit=10, db=store, **given)

    assert await seed() == {"seeded": 4, "skipped": 2, **read}   # a first seed: the four keys it has always had
    assert sorted(row.source for row in store.rows) == ["seed_activities", "seed_archived_sessions", "seed_thoughts", "seed_thoughts"]
    assert await seed(skip_existing=False) == {"seeded": 0, "skipped": 6, **read, "note": NOTE.format(6)}
    assert await seed(skip_existing=True) == {"seeded": 0, "skipped": 6, **read}
    assert len(store.rows) == 4 and routes.embed.await_count == 4   # nothing inserted, nothing embedded again
    assert _asked_as_the_index_is_built(store)


@pytest.mark.asyncio
async def test_once_memory_v2_is_in_use_seeding_copies_no_raw_log(routes, monkeypatch):
    store = _Store(**_seedable())
    refresh = AsyncMock(return_value={"stored": 2, "snippets": 5, "removed": 0, "reclassified": 1, "near_copies": 0, "old_cycle_notes": 0})
    monkeypatch.setattr("aria_engine.memory_v2.active", AsyncMock(return_value=True))
    monkeypatch.setattr("aria_engine.memory_v2.refresh", refresh)
    monkeypatch.setattr("aria_engine.knowledge_sources.refresh", AsyncMock(return_value={"nodes": 3}))

    answer = await routes.analysis.seed_semantic_memories(limit=10, db=store)

    assert (answer["seeded"], answer["skipped"], answer["memory_version"]) == (2, 3, "v2")
    assert answer["reclassified"] == 1 and answer["knowledge_graph"] == {"nodes": 3}
    assert store.rows == []
