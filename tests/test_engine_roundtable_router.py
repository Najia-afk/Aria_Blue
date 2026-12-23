"""
Integration tests for the engine_roundtable router (S-155).

Tests roundtable/swarm REST endpoints using FastAPI TestClient with mocked
Roundtable engine and database. Covers: start, list, get, delete, status.
"""
from __future__ import annotations

import asyncio
import importlib.util
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

# Ensure src/api is importable
_api_dir = str(Path(__file__).resolve().parent.parent / "src" / "api")
if _api_dir not in sys.path:
    sys.path.insert(0, _api_dir)

# Stub out DB models before import
sys.modules.setdefault("db", MagicMock())
sys.modules.setdefault("db.models", MagicMock())
sys.modules.setdefault("aria_engine", MagicMock())
sys.modules.setdefault("aria_engine.roundtable", MagicMock())

from routers.engine_roundtable import (  # noqa: E402
    router,
    configure_roundtable,
    _running,
    _completed,
    _get_roundtable,
    RoundtableResponse,
    StartRoundtableRequest,
)


# ---------------------------------------------------------------------------
# Fake result objects
# ---------------------------------------------------------------------------

@dataclass
class FakeTurn:
    agent_id: str = "agent_a"
    round_number: int = 1
    content: str = "I think..."
    duration_ms: int = 500


@dataclass
class FakeRoundtableResult:
    session_id: str = "rt-001"
    topic: str = "Test topic"
    participants: list[str] = field(default_factory=lambda: ["agent_a", "agent_b"])
    rounds: int = 2
    turn_count: int = 4
    synthesis: str = "We agree on X."
    synthesizer_id: str = "main"
    total_duration_ms: int = 3000
    chunked_mode: bool = False
    chunk_count: int = 0
    chunk_notice: str | None = None
    chunk_kind: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime(2026, 2, 24, tzinfo=timezone.utc))
    turns: list[FakeTurn] = field(default_factory=lambda: [FakeTurn(), FakeTurn(agent_id="agent_b")])

    def to_dict(self):
        return {
            "session_id": self.session_id,
            "topic": self.topic,
            "participants": self.participants,
            "rounds": self.rounds,
            "turn_count": self.turn_count,
            "synthesis": self.synthesis,
            "synthesizer_id": self.synthesizer_id,
            "total_duration_ms": self.total_duration_ms,
            "chunked_mode": self.chunked_mode,
            "chunk_count": self.chunk_count,
            "chunk_notice": self.chunk_notice,
            "chunk_kind": self.chunk_kind,
            "created_at": self.created_at.isoformat(),
            "turns": [
                {"agent_id": t.agent_id, "round": t.round_number,
                 "content": t.content, "duration_ms": t.duration_ms}
                for t in self.turns
            ],
        }


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _cleanup_state():
    """Clean up module-level state between tests."""
    _running.clear()
    _completed.clear()
    yield
    _running.clear()
    _completed.clear()


@pytest.fixture
def mock_roundtable():
    rt = AsyncMock()
    rt.discuss = AsyncMock(return_value=FakeRoundtableResult())
    rt.list_roundtables = AsyncMock(return_value=[])
    return rt


@pytest.fixture
def app(mock_roundtable):
    _app = FastAPI()
    _app.include_router(router)
    # Override the dependency that provides the Roundtable instance
    _app.dependency_overrides[_get_roundtable] = lambda: mock_roundtable
    return _app


@pytest.fixture
def client(app):
    return TestClient(app)


# ---------------------------------------------------------------------------
# Start Roundtable (synchronous)
# ---------------------------------------------------------------------------

def test_start_roundtable_success(client, mock_roundtable):
    with patch("routers.engine_roundtable._validate_requested_agents", new_callable=AsyncMock):
        resp = client.post("/engine/roundtable", json={
            "topic": "Test discussion",
            "agent_ids": ["agent_a", "agent_b"],
            "rounds": 2,
        })
    assert resp.status_code == 201
    data = resp.json()
    assert data["session_id"] == "rt-001"
    assert data["topic"] == "Test topic"
    assert data["turn_count"] == 4
    assert data["synthesis"] == "We agree on X."


def test_start_roundtable_chunk_metadata_passthrough(client, mock_roundtable):
    fake_result = FakeRoundtableResult(
        chunked_mode=True,
        chunk_count=3,
        chunk_notice="Chunked synthesis mode activated.",
        chunk_kind="roundtable_synthesis",
    )
    mock_roundtable.discuss = AsyncMock(return_value=fake_result)

    with patch("routers.engine_roundtable._validate_requested_agents", new_callable=AsyncMock):
        resp = client.post("/engine/roundtable", json={
            "topic": "Chunky discussion",
            "agent_ids": ["agent_a", "agent_b"],
            "rounds": 2,
        })

    assert resp.status_code == 201
    data = resp.json()
    assert data["chunked_mode"] is True
    assert data["chunk_count"] == 3
    assert data["chunk_notice"] == "Chunked synthesis mode activated."
    assert data["chunk_kind"] == "roundtable_synthesis"


def test_start_roundtable_too_few_agents(client):
    resp = client.post("/engine/roundtable", json={
        "topic": "Bad",
        "agent_ids": ["only_one"],
        "rounds": 1,
    })
    assert resp.status_code == 422  # Pydantic validation error


def test_start_roundtable_missing_topic(client):
    resp = client.post("/engine/roundtable", json={
        "topic": "",
        "agent_ids": ["a", "b"],
    })
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# List Roundtables
# ---------------------------------------------------------------------------

def test_list_roundtables(client, mock_roundtable):
    resp = client.get("/engine/roundtable")
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data
    assert "total" in data
    assert data["page"] == 1


# ---------------------------------------------------------------------------
# Get Roundtable by ID
# ---------------------------------------------------------------------------

def test_get_roundtable_from_cache(client):
    _completed["rt-001"] = FakeRoundtableResult()
    resp = client.get("/engine/roundtable/rt-001")
    assert resp.status_code == 200
    data = resp.json()
    assert data["session_id"] == "rt-001"
    assert data["synthesis"] == "We agree on X."


def test_get_roundtable_not_found(client):
    with patch("routers.engine_roundtable._db_session", None):
        resp = client.get("/engine/roundtable/nonexistent")
    assert resp.status_code == 503  # DB not available


# ---------------------------------------------------------------------------
# Status (async tracking)
# ---------------------------------------------------------------------------

def test_get_status_running(client):
    _running["abc123"] = {
        "status": "running",
        "topic": "Test",
        "participants": ["a", "b"],
    }
    resp = client.get("/engine/roundtable/status/abc123")
    assert resp.status_code == 200
    assert resp.json()["status"] == "running"


def test_get_status_not_found(client):
    resp = client.get("/engine/roundtable/status/nonexistent")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Delete Roundtable
# ---------------------------------------------------------------------------

def test_delete_roundtable_no_db(client):
    with patch("routers.engine_roundtable._db_session", None):
        resp = client.delete("/engine/roundtable/rt-001")
    assert resp.status_code == 503


def _read_stored_swarm(client, vote_meta, consensus_meta, role="swarm-2"):
    row = SimpleNamespace(id="stored-swarm", title="Swarm: topic", created_at=None,
                          metadata_json={"participants": ["agent"]})
    messages = [
        SimpleNamespace(role=role, content="vote text", metadata_json=vote_meta),
        SimpleNamespace(role="consensus", content="summary", metadata_json=consensus_meta),
    ]
    session = MagicMock()
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)
    with patch("routers.engine_roundtable._swarm_completed", {}), \
         patch("routers.engine_roundtable._db_session", return_value=session), \
         patch("routers.engine_roundtable._load_any_session", new=AsyncMock(return_value=(row, False))), \
         patch("routers.engine_roundtable._load_messages_for_session", new=AsyncMock(return_value=messages)):
        response = client.get("/engine/roundtable/swarm/stored-swarm")
    assert response.status_code == 200
    return response.json()


@pytest.mark.parametrize("score,converged,confidence,duration,iterations", [
    (0.84, True, 0.9, 123, 3), (0.0, False, 0.0, 0, 0),
])
def test_get_swarm_fallback_restores_stored_vote_and_consensus(client, score, converged, confidence, duration, iterations):
    data = _read_stored_swarm(
        client, {"agent_id": "agent", "vote": "pivot", "confidence": confidence, "duration_ms": duration},
        {"consensus_score": score, "converged": converged, "iterations": iterations,
         "total_duration_ms": duration, "chunked_mode": True, "chunk_count": 2},
    )
    assert (data["consensus_score"], data["converged"], data["iterations"], data["total_duration_ms"]) == (
        score, converged, iterations, duration
    )
    assert data["outcome_available"] is True
    assert data["chunked_mode"] is True and data["chunk_count"] == 2
    assert data["votes"] == [{"agent_id": "agent", "iteration": 2, "content": "vote text",
                               "vote": "pivot", "confidence": confidence, "duration_ms": duration,
                               "outcome_available": True}]


def test_get_swarm_cached_result_remains_unchanged(client):
    payload = {"session_id": "cached", "votes": [{"vote": "agree"}], "converged": False}
    with patch("routers.engine_roundtable._swarm_completed", {"cached": SimpleNamespace(to_dict=lambda: payload)}):
        response = client.get("/engine/roundtable/swarm/cached")
    assert response.status_code == 200 and response.json() == payload


@pytest.mark.parametrize("vote_meta,consensus_meta", [
    ({"agent_id": "agent"}, {}),
    ({"agent_id": "agent", "vote": "agree", "confidence": 0.0},
     {"consensus_score": 0.0, "converged": False, "iterations": 0}),
    ([], []),
])
def test_get_swarm_fallback_keeps_legacy_defaults(client, vote_meta, consensus_meta):
    data = _read_stored_swarm(client, vote_meta, consensus_meta)
    assert data["outcome_available"] is False
    assert data["votes"][0]["outcome_available"] is False
    if isinstance(vote_meta, dict) and "vote" not in vote_meta:
        assert (data["votes"][0]["vote"], data["votes"][0]["confidence"],
                data["votes"][0]["duration_ms"]) == ("extend", 0.5, 0)
        assert (data["consensus_score"], data["converged"], data["total_duration_ms"]) == (0.0, False, 0)


@pytest.mark.parametrize("recorded_count", [0, 8])
def test_swarm_fallback_uses_recorded_vote_count_and_role_iteration(client, recorded_count):
    data = _read_stored_swarm(
        client,
        {"agent_id": "agent", "iteration": 2, "vote": "agree", "confidence": 0.5, "duration_ms": 5},
        {"iterations": 4, "vote_count": recorded_count, "consensus_score": 0.75, "converged": True, "total_duration_ms": 10},
    )
    assert data["vote_count"] == recorded_count
    assert data["vote_count_available"] is True
    assert data["votes"][0]["iteration"] == 2
    assert data["outcome_available"] is True
    assert data["votes"][0]["outcome_available"] is True


def test_swarm_conflicting_iteration_uses_role_and_marks_vote_unavailable(client, caplog):
    data = _read_stored_swarm(
        client,
        {"iteration": 4, "vote": "agree", "confidence": 0.5, "duration_ms": 5},
        {"iterations": 4, "consensus_score": 0.75, "converged": True, "total_duration_ms": 10},
    )
    assert data["vote_count"] == 1
    assert data["vote_count_available"] is False
    assert data["votes"][0]["iteration"] == 2
    assert data["votes"][0]["outcome_available"] is False
    assert data["outcome_available"] is True
    assert "iteration does not match" in caplog.text


@pytest.mark.parametrize("role", ["swarm-bad", "swarm--1", "swarm-2-extra"])
def test_swarm_invalid_role_iteration_is_unavailable(client, caplog, role):
    data = _read_stored_swarm(
        client, {"vote": "agree", "confidence": 0.5, "duration_ms": 5},
        {"iterations": 1, "consensus_score": 0.75, "converged": True, "total_duration_ms": 10},
        role=role,
    )
    assert data["votes"][0]["iteration"] == 0
    assert data["votes"][0]["iteration_available"] is False
    assert data["votes"][0]["outcome_available"] is False
    assert data["outcome_available"] is True
    assert "role has an invalid iteration" in caplog.text
    assert role not in caplog.text


@pytest.mark.parametrize("bad_count", [-5, True, "secret-invalid-count", None])
def test_swarm_invalid_count_is_not_a_recorded_total(client, caplog, bad_count):
    consensus = {"iterations": 1, "consensus_score": 0.75, "converged": True,
                 "total_duration_ms": 10, "vote_count": bad_count}
    data = _read_stored_swarm(client, {"vote": "agree", "confidence": 0.5, "duration_ms": 5}, consensus)
    assert data["vote_count"] == 1
    assert data["vote_count_available"] is False
    assert data["outcome_available"] is True
    assert "Stored swarm vote count is invalid" in caplog.text
    assert "secret-invalid-count" not in caplog.text


def test_swarm_missing_count_is_legacy_fallback_without_warning(client, caplog):
    data = _read_stored_swarm(
        client, {"vote": "agree", "confidence": 0.5, "duration_ms": 5},
        {"iterations": 1, "consensus_score": 0.75, "converged": True, "total_duration_ms": 10},
    )
    assert data["vote_count"] == 1
    assert data["vote_count_available"] is False
    assert data["outcome_available"] is True
    assert "vote count is invalid" not in caplog.text


@pytest.mark.parametrize("vote_meta,consensus_meta", [
    ({"vote": "agree", "confidence": "bad", "duration_ms": 1},
     {"iterations": 1, "consensus_score": "bad", "converged": "false", "total_duration_ms": 1}),
    ({"vote": "agree", "confidence": float("nan"), "duration_ms": -1},
     {"iterations": -1, "consensus_score": float("inf"), "converged": False, "total_duration_ms": -1}),
    ({"vote": "agree", "confidence": 10**400, "duration_ms": True},
     {"iterations": True, "consensus_score": 10**400, "converged": 0, "total_duration_ms": 0}),
    ({"vote": "agree", "confidence": False, "duration_ms": 1},
     {"iterations": 1, "consensus_score": -0.5, "converged": False, "total_duration_ms": 1}),
])
def test_swarm_invalid_metadata_is_unavailable_without_changing_wire_types(client, vote_meta, consensus_meta):
    data = _read_stored_swarm(client, vote_meta, consensus_meta)
    assert data["outcome_available"] is False
    assert data["votes"][0]["outcome_available"] is False
    assert data["consensus_score"] == 0.0
    assert data["converged"] is False
    assert data["votes"][0]["confidence"] == 0.5


@pytest.mark.parametrize("archived", [False, True])
def test_swarm_persists_evidence_and_recovers_it_from_both_stores(client, monkeypatch, archived):
    for name in ("aria_engine.agent_pool", "aria_engine.config", "aria_engine.exceptions", "aria_engine.routing"):
        monkeypatch.setitem(sys.modules, name, MagicMock())
    path = Path(__file__).resolve().parent.parent / "aria_engine" / "swarm.py"
    spec = importlib.util.spec_from_file_location("_test_swarm", path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "EngineChatMessage", SimpleNamespace)
    monkeypatch.setattr(module, "update", MagicMock())

    messages = []
    session = MagicMock()
    session.execute = AsyncMock()
    session.add.side_effect = messages.append
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)
    transaction = MagicMock()
    transaction.__aenter__ = AsyncMock(return_value=transaction)
    transaction.__aexit__ = AsyncMock(return_value=False)
    session.begin.return_value = transaction
    swarm = module.SwarmOrchestrator.__new__(module.SwarmOrchestrator)
    swarm._async_session = lambda: session
    swarm._create_session = AsyncMock()
    swarm._get_pheromone_weights = AsyncMock(return_value={})
    swarm._build_consensus = AsyncMock(return_value=("Consensus text", None))
    swarm._router = SimpleNamespace(update_scores=AsyncMock())
    swarm._pool = SimpleNamespace(process_with_agent=AsyncMock(side_effect=[
        {"content": "[VOTE: agree] [CONFIDENCE: 0.8]"},
        {"content": "[VOTE: disagree] [CONFIDENCE: 0.3]"},
    ]))
    result = asyncio.run(swarm.execute(
        topic="Example", agent_ids=["a", "b"], max_iterations=1,
        consensus_threshold=0.9, agent_timeout=5, total_timeout=30,
    ))
    assert messages[-1].metadata_json["vote_count"] == result.vote_count
    assert [m.metadata_json["iteration"] for m in messages[:-1]] == [v.iteration for v in result.votes]
    row = SimpleNamespace(id=result.session_id, title="Swarm: Example",
                          metadata_json={"participants": result.participants}, created_at=result.created_at)
    db = MagicMock()
    db.__aenter__ = AsyncMock(return_value=db)
    db.__aexit__ = AsyncMock(return_value=False)
    with (
        patch("routers.engine_roundtable._swarm_completed", {}),
        patch("routers.engine_roundtable._db_session", return_value=db),
        patch("routers.engine_roundtable._load_any_session", new=AsyncMock(return_value=(row, archived))),
        patch("routers.engine_roundtable._load_messages_for_session", new=AsyncMock(return_value=messages)) as load,
    ):
        response = client.get(f"/engine/roundtable/swarm/{row.id}")
    assert response.status_code == 200
    assert load.await_args.args[2] is archived
    data = response.json()
    assert data["vote_count"] == result.vote_count
    assert data["consensus_score"] == pytest.approx(result.consensus_score)
    assert data["converged"] is result.converged
    assert [v["iteration"] for v in data["votes"]] == [v.iteration for v in result.votes]
    assert all(v["outcome_available"] for v in data["votes"])
