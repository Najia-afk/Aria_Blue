"""S-185: GET /engine/sessions/stats answers the ghost count the session manager makes. No database."""
import pytest

pytest.importorskip("fastapi")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

# What NativeSessionManager.get_stats() returns (aria_engine/session_manager.py): six keys.
MANAGER_STATS = {"total_sessions": 82, "total_messages": 4021, "active_agents": 5, "ghost_sessions": 7,
                 "oldest_session": "2026-01-01T00:00:00+00:00", "newest_activity": None}


def _stats_answer(monkeypatch, stats):
    import routers.engine_sessions as engine_sessions

    class Manager:
        async def get_stats(self):
            return dict(stats)

    async def manager():
        return Manager()

    monkeypatch.setattr(engine_sessions, "_get_manager", manager)
    app = FastAPI()
    app.include_router(engine_sessions.router)
    return TestClient(app).get("/engine/sessions/stats")


def test_session_stats_answer_keeps_the_ghost_count_of_the_manager(monkeypatch):
    answer = _stats_answer(monkeypatch, MANAGER_STATS)

    assert answer.status_code == 200
    assert answer.json() == MANAGER_STATS


def test_session_stats_answer_does_not_invent_a_ghost_count(monkeypatch):
    stats = {key: value for key, value in MANAGER_STATS.items() if key != "ghost_sessions"}

    assert _stats_answer(monkeypatch, stats).json()["ghost_sessions"] is None
