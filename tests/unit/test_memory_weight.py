import importlib
import sys
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from aria_engine.memory_weight import effective_weight
from tests.unit.test_memory_scope import _as, scope  # noqa: F401


def test_automatic_weight_is_bounded_and_preserves_a_zero_override():
    now = datetime.now(timezone.utc)
    old = now - timedelta(days=10000)
    assert effective_weight(0.8, None, old, None, now=now) == pytest.approx(0.4)
    assert effective_weight(0.8, {"current": 0.0}, now, None, now=now) == 0
    assert effective_weight(0.8, {"current": None}, now, None, now=now) == 0.8
    assert effective_weight(0.8, None, old, now, now=now) == 0.8


@pytest.fixture
def weights(scope, monkeypatch):  # noqa: F811
    from caller_scope import caller_scope
    from db.models import SemanticMemory
    import deps

    monkeypatch.delitem(sys.modules, "routers.memory_validity", raising=False)
    module = importlib.import_module("routers.memory_validity")
    monkeypatch.setattr(module, "registered_caller", AsyncMock(return_value="aria"))
    monkeypatch.setattr(module, "refuse_test_write", lambda *args, **kwargs: None)
    monkeypatch.setattr(module, "get_memory_cache", lambda: SimpleNamespace(invalidate_semantic=lambda: None))
    row = SemanticMemory(
        id=uuid.uuid4(), content="example", category="general", importance=0.7,
        metadata_json={"kept": True}, sensitivity="internal", created_at=datetime.now(timezone.utc),
    )

    class Database:
        def __init__(self):
            self.statements = []
            self.commits = 0

        async def execute(self, stmt):
            compiled = stmt.compile(dialect=postgresql.dialect())
            self.statements.append(str(compiled))
            allowed = next(value for key, value in compiled.params.items() if key.startswith("sensitivity"))
            selected = row if row.sensitivity in allowed else None
            return SimpleNamespace(scalars=lambda: SimpleNamespace(first=lambda: selected))

        async def commit(self):
            self.commits += 1

    db = Database()
    app = FastAPI()
    app.include_router(module.router)
    app.dependency_overrides[deps.get_db] = lambda: db
    app.dependency_overrides[caller_scope] = lambda: _as(scope, scope.AGENT_WORK)
    return SimpleNamespace(http=TestClient(app), db=db, row=row, scope=scope)


def test_weight_changes_are_reversible_audited_and_idempotent(weights):
    path = f"/memories/semantic/{weights.row.id}/weight"
    request_id = str(uuid.uuid4())
    body = {"weight": 0.0, "reason": "temporary priority change", "request_id": request_id}
    first = weights.http.post(path, json=body)
    assert first.status_code == 200
    assert first.json()["override"] == 0.0
    assert first.json()["history"][0]["actor"] == "aria"
    assert weights.row.importance == 0.7 and weights.row.metadata_json["kept"] is True
    assert "FOR UPDATE" in weights.db.statements[-1]
    duplicate = weights.http.post(path, json=body)
    assert duplicate.json()["duplicate"] is True
    assert weights.db.commits == 1
    assert weights.http.post(path, json={**body, "weight": 0.9}).status_code == 409
    reset = weights.http.post(path, json={"weight": None, "reason": "restore base"}).json()
    assert reset["override"] is None and reset["base_importance"] == 0.7
    assert reset["history"][-1]["previous"] == 0.0 and len(reset["history"]) == 2
    assert weights.http.get(path).json()["history"] == reset["history"]


def test_weight_route_refuses_invisible_rows_and_invalid_changes(weights):
    path = f"/memories/semantic/{weights.row.id}/weight"
    assert weights.http.post(path, json={"weight": 2, "reason": "bad"}).status_code == 422
    assert weights.http.post(path, json={"weight": 0.4, "reason": "  "}).status_code == 422
    weights.row.sensitivity = "personal"
    assert weights.http.get(path).status_code == 404
    assert weights.http.post(path, json={"weight": 0.4, "reason": "test"}).status_code == 404
    assert weights.db.commits == 0


@pytest.mark.asyncio
async def test_skill_exposes_inspect_set_and_reset_with_a_stable_request_id():
    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig

    client = AriaAPIClient(SkillConfig(name="api_client"))
    client._request_with_retry = AsyncMock(return_value=SimpleNamespace(json=lambda: {"ok": True}))
    assert (await client.manage_memory_weight("123", "set", weight=0.0, reason="evidence")).success
    call = client._request_with_retry.await_args
    assert call.args == ("POST", "/memories/semantic/123/weight")
    assert call.kwargs["json"]["weight"] == 0.0
    uuid.UUID(call.kwargs["json"]["request_id"])
    assert (await client.manage_memory_weight("123", "reset", reason="undo")).success
    assert client._request_with_retry.await_args.kwargs["json"]["weight"] is None
    assert (await client.manage_memory_weight("123", "inspect")).success
    assert client._request_with_retry.await_args.args[0] == "GET"
    assert not (await client.manage_memory_weight("123", "set", weight=0.5)).success
