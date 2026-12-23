"""E13-S144: a memory write is refused only on an explicit test marker, with a reason."""
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import deps
from deps import get_db
from routers import goals, knowledge, memories

MARK = {"X-Aria-Test": "1"}
REAL = [
    ("/goals", {"title": "Update test coverage after the dry run", "description": "pin abc123"}),
    ("/memories", {"key": "test_results_2026-12-18", "value": "3 unit test failures in test_api.py"}),
    ("/memories/semantic", {"content": "The failing test passed after pinning abc123; x: 1 stays.", "source": "aria"}),
    ("/knowledge-graph/entities", {"name": "pytest", "type": "tool", "properties": {"runs": "the unit test suite"}}),
]
REFUSED = [(path, body, MARK, "header X-Aria-Test") for path, body in REAL] + [
    ("/knowledge-graph/relations", {"from_entity": "a", "to_entity": "b", "relation_type": "tested by"}, MARK, "header X-Aria-Test"),
    ("/memories/semantic", {"content": "fixture row for the suite", "source": "pytest"}, {}, "source 'pytest'"),
]

@pytest.fixture
def api(monkeypatch):
    found = MagicMock()
    found.scalar_one_or_none.return_value = None
    db = MagicMock(execute=AsyncMock(return_value=found), commit=AsyncMock(), refresh=AsyncMock())
    row = MagicMock(return_value=MagicMock(id="row-1", goal_id="goal-1"))
    for module, name in ((memories, "select"), (memories, "Memory"), (memories, "SemanticMemory"), (knowledge, "KnowledgeEntity"), (goals, "Goal")):
        monkeypatch.setattr(module, name, row)
    monkeypatch.setattr(knowledge, "_same_entity", AsyncMock(return_value=None))
    monkeypatch.setattr(memories, "generate_embedding", AsyncMock(return_value=[0.1] * 768))

    async def _fake_db():
        yield db

    app = FastAPI()
    for router in (memories.router, knowledge.router, goals.router):
        app.include_router(router)
    app.dependency_overrides[get_db] = _fake_db
    return TestClient(app), db

@pytest.mark.parametrize("path, body", REAL)
def test_text_about_tests_is_stored(api, path, body):
    http, db = api
    resp = http.post(path, json=body)
    assert resp.status_code == 200 and "skipped" not in resp.json()
    db.add.assert_called_once()

@pytest.mark.parametrize("path, body, headers, marker", REFUSED)
def test_marked_write_is_refused_with_a_reason(api, path, body, headers, marker):
    http, db = api
    resp = http.post(path, json=body, headers=headers)
    assert resp.status_code == 422 and marker in resp.json()["detail"]
    db.add.assert_not_called()

@pytest.mark.parametrize("method, path, body", [
    ("patch", "/goals/goal-1", {"description": "Acceptance criteria:\n- [x] dry run of the update test", "progress": 50}),
    ("post", "/hourly-goals", {"hour_slot": "14", "goal_type": "test goal", "description": "dry run"}),
])
def test_goal_update_and_hourly_goal_follow_the_same_rule(api, monkeypatch, method, path, body):
    http, db = api
    monkeypatch.setattr(goals, "update", MagicMock())
    stored = getattr(http, method)(path, json=body)
    assert stored.status_code == 200 and "skipped" not in stored.json()
    db.commit.assert_awaited_once()
    refused = getattr(http, method)(path, json=body, headers=MARK)
    assert refused.status_code == 422 and "header X-Aria-Test" in refused.json()["detail"]
    db.commit.assert_awaited_once()

def test_marker_can_only_refuse_never_grant():
    """Guard: X-Aria-Test is read in one place, and that place returns nothing or raises 422."""
    from pathlib import Path
    from types import SimpleNamespace
    from fastapi import HTTPException
    readers = sorted(p.name for p in Path(deps.__file__).parent.rglob("*.py") if "X-Aria-Test" in p.read_text(encoding="utf-8"))
    assert readers == ["deps.py"]
    assert deps.refuse_test_write(SimpleNamespace(headers={})) is None
    with pytest.raises(HTTPException) as refused:
        deps.refuse_test_write(SimpleNamespace(headers=MARK))
    assert refused.value.status_code == 422
