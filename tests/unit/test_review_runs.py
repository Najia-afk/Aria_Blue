"""S-15K: GET /performance/review-runs answers what her review jobs really ran, and writes nothing.

The route is called over HTTP on a session that records what it is sent: no database.
"""
import sys
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

NOW = datetime.now(timezone.utc)
SESSION = uuid.UUID("3f2b1c9e-8d47-4c1a-9b6e-0a1d2c3e4f50")


class _Recorder:
    """A session that records what it is sent. ``answers``: (text found in the SQL, rows) pairs."""

    def __init__(self, *answers):
        self.answers, self.sent, self.added, self.commits = answers, [], [], 0

    async def execute(self, statement, params=None):
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = " ".join(str(compiled).split())
        self.sent.append((sql, compiled.params))
        rows = next((rows for marker, rows in self.answers if marker in sql), [])
        result = MagicMock()
        result.all.return_value = result.scalars.return_value.all.return_value = list(rows)
        return result

    def add(self, row):
        self.added.append(row)

    async def commit(self):
        self.commits += 1


@pytest.fixture
def reviews(monkeypatch):
    for name in list(sys.modules):  # other unit tests leave a MagicMock in place of the `db` package
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import db.models  # noqa: F401
    from routers import reviews

    return reviews


def _get(reviews, session, path="/performance/review-runs"):
    from deps import get_db

    async def _session():
        yield session

    app = FastAPI()
    app.include_router(reviews.router)
    app.dependency_overrides[get_db] = _session
    return TestClient(app).get(path).json()


def test_each_run_of_a_stored_review_job_is_answered_with_its_closing_text_and_the_tickets_of_its_period(reviews):
    from db.models import EngineRun

    first = EngineRun(id=uuid.uuid4(), kind="cron", job_id="six_hour_review", session_id=SESSION, outcome="success",
                      started_at=NOW - timedelta(hours=12), ended_at=NOW - timedelta(hours=12) + timedelta(minutes=2))
    second = EngineRun(id=uuid.uuid4(), kind="cron", job_id="six_hour_review", session_id=uuid.uuid4(), outcome="failed",
                       error="the turn was cut", started_at=NOW - timedelta(hours=6), ended_at=NOW - timedelta(hours=6) + timedelta(minutes=1))
    open_run = EngineRun(id=uuid.uuid4(), kind="cron", job_id="six_hour_review", started_at=NOW - timedelta(minutes=1))
    moves = [
        (NOW - timedelta(hours=12) + timedelta(minutes=1), "done", "T-1", "Closed by the first review itself"),
        (NOW - timedelta(hours=9), "done", "T-2", "Closed between two reviews"),
        (NOW - timedelta(hours=8), "blocked", "T-3", "Waits for the operator"),
        (NOW - timedelta(hours=2), "rejected", "T-4", "Not worth doing"),
    ]
    session = _Recorder(
        ("FROM aria_engine.cron_jobs", ["six_hour_review"]),
        ("FROM aria_engine.runs", [(open_run, second.started_at), (second, first.started_at), (first, None)]),
        ("FROM aria_engine.chat_messages_archive", []),
        ("FROM aria_engine.chat_messages", [(SESSION, "Review done: one goal moved.")]),
        ("FROM aria_data.ticket_events", moves),
    )

    answer = _get(reviews, session, "/performance/review-runs?limit=3")

    assert session.added == [] and session.commits == 0
    assert all(sql.startswith("SELECT") for sql, _ in session.sent)
    assert answer["jobs"] == ["six_hour_review"] and answer["count"] == 3
    newest, middle, oldest = answer["runs"]
    assert (newest["state"], newest["ended_at"], newest["session_id"], newest["closing_text"]) == ("running", None, None, None)
    assert [t["ticket_id"] for t in newest["tickets_closed"]] == ["T-4"] and newest["tickets_blocked"] == []
    assert (middle["state"], middle["error"], middle["closing_text"]) == ("failed", "the turn was cut", None)  # its session is gone
    assert middle["period_start"] == first.started_at.isoformat() and middle["period_end"] == second.ended_at.isoformat()
    assert [t["ticket_id"] for t in middle["tickets_closed"]] == ["T-1", "T-2"]
    assert middle["tickets_blocked"] == [{"ticket_id": "T-3", "title": "Waits for the operator", "state": "blocked",
                                          "at": (NOW - timedelta(hours=8)).isoformat()}]
    assert (oldest["state"], oldest["closing_text"]) == ("success", "Review done: one goal moved.")
    assert oldest["period_start"] == first.started_at.isoformat()  # no run before it: its own duration
    assert [t["ticket_id"] for t in oldest["tickets_closed"]] == ["T-1"]

    jobs, runs, moved, archived, live = session.sent
    assert "ILIKE" in jobs[0] and "%review%" in jobs[1].values()  # the jobs are read from what is stored
    assert "lag(aria_engine.runs.started_at) OVER (PARTITION BY aria_engine.runs.job_id ORDER BY aria_engine.runs.started_at)" in runs[0]
    assert "cron" in runs[1].values() and ["six_hour_review"] in runs[1].values()
    assert sorted(next(value for value in moved[1].values() if isinstance(value, list))) == ["blocked", "done", "rejected"]
    assert live[0].startswith("SELECT DISTINCT ON (aria_engine.chat_messages.session_id)")
    assert "ORDER BY aria_engine.chat_messages.session_id, aria_engine.chat_messages.created_at DESC" in live[0]


def test_without_a_stored_review_job_the_answer_is_empty_and_no_run_is_read(reviews):
    session = _Recorder()
    assert _get(reviews, session) == {"jobs": [], "runs": [], "count": 0}
    assert len(session.sent) == 1 and "FROM aria_engine.cron_jobs" in session.sent[0][0]


def test_the_written_reviews_keep_their_route_and_the_page_asks_for_no_task():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    page = (root / "src/web/templates/performance.html").read_text()
    assert "/performance/review-runs" in page and "answerOf('/performance')" in page
    assert "/tasks" not in page and "innerHTML" not in page
    operations = (root / "src/api/routers/operations.py").read_text()
    assert '@router.get("/performance")' in operations and '@router.post("/performance")' in operations
