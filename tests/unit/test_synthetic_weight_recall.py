"""Offline synthetic join of the existing semantic weight route and chat recall cache."""
import asyncio
import importlib
import sys
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from tests.unit.test_memory_scope import _as, scope  # noqa: F401


def test_weight_control_invalidates_scoped_chat_recall_cache(scope, monkeypatch):  # noqa: F811
    import deps
    from caller_scope import caller_scope
    from db.models import SemanticMemory

    import aria_engine.memory_cache as recall
    from aria_engine.memory_weight import recall_score
    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig

    memories = importlib.import_module("routers.memories")
    monkeypatch.delitem(sys.modules, "routers.memory_validity", raising=False)
    validity = importlib.import_module("routers.memory_validity")
    assert recall_score(0.9, 0.1) == pytest.approx(0.82)
    assert recall_score(0.88, 0.5) == pytest.approx(0.842)
    assert recall_score(0.9, 0.8) == pytest.approx(0.89)
    cache = recall.MemoryCacheManager()
    monkeypatch.setattr(recall, "_shared_cache", cache)
    monkeypatch.setattr(validity, "registered_caller", AsyncMock(return_value="synthetic-agent"))
    monkeypatch.setattr(validity, "refuse_test_write", lambda *_args, **_kwargs: None)
    embedding = AsyncMock(return_value=[0.1] * 4)
    monkeypatch.setattr(memories, "generate_embedding", embedding)

    now = datetime.now(UTC)
    first = SemanticMemory(
        id=uuid4(), content="Synthetic closer memory", category="general", importance=0.1,
        metadata_json={}, sensitivity="internal", created_at=now,
    )
    second = SemanticMemory(
        id=uuid4(), content="Synthetic initially important memory", category="general", importance=0.5,
        metadata_json={}, sensitivity="internal", created_at=now,
    )
    withheld = SemanticMemory(
        id=uuid4(), content="Synthetic withheld personal memory", category="general", importance=1.0,
        metadata_json={}, sensitivity="personal", created_at=now,
    )
    distances = {first.id: 0.1, second.id: 0.12, withheld.id: 0.01}
    rows = [first, second, withheld]

    class Database:
        def __init__(self):
            self.recall_queries = 0
            self.commits = 0

        async def execute(self, statement):
            values = statement.compile(dialect=postgresql.dialect()).params
            wanted = next(value for key, value in values.items() if key.startswith("id_"))
            allowed = next(value for key, value in values.items() if key.startswith("sensitivity"))
            row = next((item for item in rows if item.id == wanted and item.sensitivity in allowed), None)
            return SimpleNamespace(scalars=lambda: SimpleNamespace(first=lambda: row))

        async def commit(self):
            self.commits += 1

    db = Database()

    async def recall_rows(database, statement):
        database.recall_queries += 1
        values = statement.compile(dialect=postgresql.dialect()).params
        allowed = next(value for key, value in values.items() if key.startswith("sensitivity"))
        return [
            (row.content, row.category, row.importance, distances[row.id], row.id, None, None,
             row.metadata_json.get("weighting"), row.created_at, None)
            for row in rows if row.sensitivity in allowed
        ]

    monkeypatch.setattr(recall, "_recall_rows", recall_rows)
    app = FastAPI()
    app.include_router(validity.router)
    app.dependency_overrides[deps.get_db] = lambda: db
    app.dependency_overrides[caller_scope] = lambda: _as(scope, scope.AGENT_WORK)

    async def run(http):
        client = AriaAPIClient(SkillConfig(name="api_client"))

        async def request(method, path, **kwargs):
            return http.request(method, path, **kwargs)

        monkeypatch.setattr(client, "_request_with_retry", request)

        async def ranked():
            sent = []
            with scope.reading_as(scope.AGENT_WORK):
                block = await recall.retrieve_semantic_memories.__wrapped__(
                    db, "A synthetic question about these memories", sent,
                )
            assert "withheld" not in block and str(withheld.id) not in str(sent)
            return [entry["id"] for entry in sent]

        assert (await client.manage_memory_weight(str(first.id), "inspect")).success
        assert await ranked() == [str(second.id), str(first.id)]
        assert await ranked() == [str(second.id), str(first.id)]
        assert db.recall_queries == 1

        changed = await client.manage_memory_weight(str(first.id), "set", weight=0.8, reason="synthetic test")
        assert changed.success and changed.data["base_importance"] == 0.1
        assert changed.data["history"][-1]["reason"] == "synthetic test"
        assert await ranked() == [str(first.id), str(second.id)]
        assert db.recall_queries == 2

        reset = await client.manage_memory_weight(str(first.id), "reset", reason="restore")
        assert reset.success and reset.data["override"] is None and first.importance == 0.1
        assert await ranked() == [str(second.id), str(first.id)]
        assert db.recall_queries == 3 and db.commits == 2
        assert embedding.await_count == 4

    with TestClient(app) as http:
        asyncio.run(run(http))
