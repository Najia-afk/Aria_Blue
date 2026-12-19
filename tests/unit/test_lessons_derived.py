"""S-275: lessons accumulate from the stored events, without a model, and name their events.

POST /lessons/derive runs on a session that answers from rows held here and keeps what is
added: no database, no model. Last: tasks/lessons.md is searchable, and the weekly job is
in the file, disabled, naming only registered tools.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from aria_models import workspace as workspace_catalog
from aria_skills.api_client import AriaAPIClient
from aria_skills.base import SkillConfig

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime.now(timezone.utc)
DERIVE = workspace_catalog.value("lessons", "derive")
READ = "derived:tool:api_client.read_artifact:HTTPStatusError"
JOB = "derived:job:work_cycle"


def _call(n, tool="read_artifact", kind="HTTPStatusError"):
    return SimpleNamespace(id=f"call-{tool}-{n}", skill_name="api_client", tool_name=tool, error_type=kind,
                           created_at=NOW - timedelta(hours=n))


def _run(n):
    return SimpleNamespace(id=f"run-{n}", job_id="work_cycle", started_at=NOW - timedelta(hours=n))


class _Session:
    def __init__(self, calls, runs, lessons=()):
        self.rows = {"aria_data.skill_invocations": calls, "aria_engine.runs": runs,
                     "aria_data.lessons_learned": list(lessons)}
        self.added, self.sent = [], []
        self.commit = AsyncMock()

    def add(self, row):
        self.added.append(row)

    async def execute(self, stmt):
        compiled = stmt.compile(dialect=postgresql.dialect())
        self.sent.append((str(compiled), dict(compiled.params)))
        result = MagicMock()
        result.scalars.return_value.all.return_value = self.rows[re.search(r"FROM (\S+)", str(compiled)).group(1)]
        return result


@pytest.fixture
def derive(monkeypatch):
    # Other unit tests leave a MagicMock in place of the `db` package; a lesson is a real ORM row here.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.delitem(sys.modules, "routers.lessons", raising=False)
    import routers.lessons as lessons
    from deps import get_db

    def _post(session, **params):
        async def _db():
            yield session

        app = FastAPI()
        app.include_router(lessons.router)
        app.dependency_overrides[get_db] = _db
        return TestClient(app).post("/lessons/derive", params=params).json()

    return lessons, _post


def test_a_failure_that_repeats_becomes_a_lesson_that_names_its_events(derive):
    lessons, post = derive
    session = _Session([_call(1), _call(2), _call(3), _call(1, tool="get_goal"), _call(2, tool="get_goal")],
                       [_run(1), _run(5), _run(9)])
    body = post(session)

    assert body["created"] == 2 and body["updated"] == 0 and body["period"]["days"] == DERIVE["default_days"]
    assert body["events_read"] == {"failed_tool_calls": 5, "failed_job_runs": 3}
    by_pattern = {lesson["error_pattern"]: lesson for lesson in body["lessons"]}
    assert set(by_pattern) == {READ, JOB}  # two failures of get_goal are no lesson yet
    assert by_pattern[READ]["events"]["ids"] == ["call-read_artifact-1", "call-read_artifact-2", "call-read_artifact-3"]
    assert by_pattern[READ]["events"]["table"] == "aria_data.skill_invocations" and by_pattern[READ]["events"]["count"] == 3
    assert by_pattern[JOB]["events"]["table"] == "aria_engine.runs" and by_pattern[JOB]["events"]["ids"][0] == "run-1"

    stored = {row.error_pattern: row for row in session.added}
    assert set(stored) == {READ, JOB} and session.commit.await_count == 1
    row = stored[READ]
    assert row.context["derived"] is True and row.context["events"] == by_pattern[READ]["events"]
    assert (row.occurrences, row.effectiveness, row.skill_name) == (3, 0.0, "api_client")
    assert row.resolution.startswith(lessons.UNRESOLVED) and "3 failed calls of api_client__read_artifact" in row.resolution
    # The type of a derived lesson is never the type of the error: GET /lessons/check answers as before.
    assert row.error_type == lessons.REPEATED_TOOL_FAILURE and stored[JOB].error_type == lessons.REPEATED_JOB_FAILURE
    # Only failed events of the period are read.
    calls_sql, calls_params = session.sent[0]
    assert "success IS false" in calls_sql and DERIVE["max_events"] in calls_params.values()
    assert {"cron", "failed"} <= set(session.sent[1][1].values())


def test_an_event_is_counted_once_and_a_recorded_resolution_is_kept(derive):
    lessons, post = derive
    first = _Session([_call(1), _call(2), _call(3)], [])
    post(first)
    known = first.added[0]
    known.resolution = "Raise the read limit; the file is larger than one page."

    again = _Session([_call(1), _call(2), _call(3)], [], [known])
    assert post(again)["lessons"] == [] and again.added == [] and known.occurrences == 3

    newer = SimpleNamespace(id="call-new", skill_name="api_client", tool_name="read_artifact",
                            error_type="HTTPStatusError", created_at=NOW + timedelta(minutes=5))
    later = _Session([newer, _call(1), _call(2), _call(3)], [], [known])
    body = post(later, days=10000)
    assert body["period"]["days"] == DERIVE["max_days"] and body["updated"] == 1 and later.added == []
    assert (body["lessons"][0]["new_events"], body["lessons"][0]["created"]) == (1, False)
    assert known.occurrences == 4 and known.context["events"]["count"] == 4
    assert known.context["events"]["ids"][:2] == ["call-new", "call-read_artifact-1"]
    assert known.resolution.startswith("Raise the read limit")


def test_tasks_lessons_md_is_searchable_by_her():
    from routers import workspace

    line = next(l for l in (ROOT / "tasks/lessons.md").read_text().splitlines() if len(l.strip("# ").split()) >= 3)
    query = " ".join(line.strip("# ").split()[:3])
    app = FastAPI()
    app.include_router(workspace.router)
    body = TestClient(app).get("/workspace/search", params={"q": query, "scope": "source", "path": "tasks"}).json()
    assert body["matches"] and all(match["path"] == "tasks/lessons.md" for match in body["matches"])


@pytest.mark.asyncio
async def test_the_weekly_job_is_in_the_file_disabled_and_names_registered_tools():
    jobs = {job["name"]: job for job in yaml.safe_load((ROOT / "aria_mind/cron_jobs.yaml").read_text())["jobs"]}
    job = jobs["weekly_lessons_reflection"]
    assert job["enabled"] is False and job["agent"] == "aria" and len(job["cron"].split()) == 6
    registered = {t["name"] for t in json.loads((ROOT / "aria_skills/api_client/skill.json").read_text())["tools"]}
    named = set(re.findall(r"api_client__([a-z_]+)", job["text"]))
    assert {"derive_lessons", "record_lesson", "workspace_search"} <= named <= registered and "get_lessons" in registered

    client = AriaAPIClient(SkillConfig(name="api_client", config={}))
    answer = MagicMock()
    answer.json.return_value = {"lessons": []}
    client._request_with_retry = AsyncMock(return_value=answer)
    assert (await client.derive_lessons(days=7)).success
    assert client._request_with_retry.call_args.args == ("POST", "/lessons/derive")
    assert client._request_with_retry.call_args.kwargs == {"params": {"days": 7}}
