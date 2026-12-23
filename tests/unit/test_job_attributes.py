"""S-256: what a job is beyond its schedule is written in aria_mind/cron_jobs.yaml and read from there.

The time limit of a run, the thought a job's answer leaves, the origin of the activity it logs
and its sign were sets of job names in the sync, the scheduler, a route and a template. The
sets this ticket found are written below once more, as the record that it moved them and
changed none. The real file, sync, scheduler method and route helper; a fake session.
"""
from __future__ import annotations

import ast
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import yaml

from aria_engine.job_attributes import ICON_KEY, ORIGIN_KEY, THOUGHT_KEY, job_attributes
from aria_engine.scheduler import EngineScheduler, parse_schedule

ROOT = Path(__file__).resolve().parents[2]
JOBS = yaml.safe_load((ROOT / "aria_mind" / "cron_jobs.yaml").read_text(encoding="utf-8"))["jobs"]

THOUGHT_JOBS_BEFORE = {"work_cycle", "social_post", "browser_research", "world_watch", "six_hour_review",
                       "morning_checkin", "daily_reflection", "weekly_summary", "morning_letter"}
CRON_ACTIONS_BEFORE = {"session_cleanup", "memory_consolidation", "db_maintenance", "memory_bridge"}
HEAVY_BEFORE = {"weekly_summary", "six_hour_review", "daily_reflection", "morning_checkin", "memory_consolidation"}


@pytest.fixture
def cron(monkeypatch):
    # Other unit tests leave a MagicMock in place of the `db` package.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.delitem(sys.modules, "cron_sync", raising=False)
    import cron_sync as module
    return module


class _Session:
    def __init__(self, rows):
        self.rows, self.added = rows, []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def begin(self):
        return self

    async def execute(self, statement):
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: self.rows))

    def add(self, row):
        self.added.append(row)


def test_the_file_states_what_the_code_typed():
    assert all(isinstance(job.get("max_duration_seconds"), int) for job in JOBS)
    limits = {job["name"]: job["max_duration_seconds"] for job in JOBS}
    assert {limits[name] for name in HEAVY_BEFORE - {"memory_consolidation"}} == {600}
    assert (limits["memory_consolidation"], limits["health_check"], limits["maintenance_cycle"]) == (600, 60, 300)
    thoughts = {job["name"]: job[THOUGHT_KEY] for job in JOBS if job.get(THOUGHT_KEY)}
    assert set(thoughts) == THOUGHT_JOBS_BEFORE
    assert {name: c for name, c in thoughts.items() if c != "reflection"} == {"work_cycle": "work_cycle"}
    assert {job["name"] for job in JOBS if job.get(ORIGIN_KEY) == "cron"} == CRON_ACTIONS_BEFORE


def test_every_schedule_of_the_file_is_understood_and_fits_its_column():
    for job in JOBS:
        schedule = str(job.get("every") or job["cron"])
        assert parse_schedule(schedule) and len(schedule) <= 100, job["name"]


def test_no_job_name_is_typed_where_the_file_is_read():
    names = {job["name"] for job in JOBS}
    for path in ("src/api/cron_sync.py", "src/api/routers/analysis.py", "src/api/routers/engine_cron.py"):
        tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
        typed = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and n.value in names}
        assert typed == set(), f"{path} types {sorted(typed)}"
    scheduler = (ROOT / "aria_engine" / "scheduler.py").read_text(encoding="utf-8")
    assert "_productive_jobs" not in scheduler and 'job_key == "work_cycle"' not in scheduler


def test_the_sync_keeps_the_attributes_in_the_row_and_drops_one_the_file_dropped(cron, tmp_path, monkeypatch):
    plain = {"name": "plain", "every": "1h", "text": "x"}
    assert cron._transform_job(plain)["max_duration_seconds"] == cron.DEFAULT_MAX_DURATION_SECONDS
    assert job_attributes(cron._transform_job(plain)["metadata_json"]) == {}
    stated = {**plain, "name": "stated", THOUGHT_KEY: "reflection", ICON_KEY: "⚡", "max_duration_seconds": 45}
    transformed = cron._transform_job(stated)
    assert transformed["max_duration_seconds"] == 45
    assert job_attributes(transformed["metadata_json"]) == {THOUGHT_KEY: "reflection", ICON_KEY: "⚡"}

    path = tmp_path / "cron_jobs.yaml"
    path.write_text(yaml.safe_dump({"jobs": [stated]}, allow_unicode=True), encoding="utf-8")
    monkeypatch.setenv("CRON_JOBS_YAML", str(path))
    monkeypatch.delenv("CRON_JOBS_START_DISABLED", raising=False)
    row = SimpleNamespace(**cron._transform_job({**plain, "name": "stated", "max_duration_seconds": 45}), updated_at=None)
    row.metadata_json = {**row.metadata_json, ORIGIN_KEY: "cron", "kept_by_another_writer": 1}
    monkeypatch.setattr(cron, "AsyncSessionLocal", lambda: _Session([row]))
    assert asyncio.run(cron.sync_cron_jobs_from_yaml()) == {"inserted": 0, "updated": 1, "unchanged": 0}
    assert job_attributes(row.metadata_json) == {THOUGHT_KEY: "reflection", ICON_KEY: "⚡"}
    assert row.metadata_json["kept_by_another_writer"] == 1
    assert asyncio.run(cron.sync_cron_jobs_from_yaml()) == {"inserted": 0, "updated": 0, "unchanged": 1}


def _scheduler(rows, fails=False):
    scheduler = EngineScheduler.__new__(EngineScheduler)

    def factory():
        if fails:
            raise RuntimeError("no database")
        return _Session(rows)
    scheduler._session_factory = factory
    return scheduler


def test_the_scheduler_reads_the_thought_of_a_job_from_its_row(monkeypatch):
    monkeypatch.setattr("aria_engine.scheduler.select", MagicMock())  # the statement is not what is tested
    read = lambda rows, **kw: asyncio.run(_scheduler(rows, **kw)._thought_category("work_cycle", "work_cycle"))
    assert read([{THOUGHT_KEY: "work_cycle", "request_class": "agent"}]) == "work_cycle"
    assert read([None, {THOUGHT_KEY: "reflection"}]) == "reflection"
    assert read([{"request_class": "operator_jobs"}]) == ""
    assert read([]) == ""
    assert read([], fails=True) == ""  # the job's result stands; it leaves no thought


def test_the_cron_route_serves_the_sign_of_a_job():
    from routers import engine_cron
    job = {"id": "work_cycle", "name": "Work Cycle", "schedule": "15m", "agent_id": "aria", "enabled": True,
           "payload_type": "prompt", "session_mode": "isolated"}
    assert engine_cron._as_response({**job, "metadata": {ICON_KEY: "⚡"}}).icon == "⚡"
    assert engine_cron._as_response({**job, "metadata": None}).icon is None
    assert engine_cron._as_response(job).icon is None


def test_the_jobs_route_of_the_heartbeat_page_serves_the_sign_too():
    from datetime import datetime, timezone
    from routers import operations
    row = SimpleNamespace(
        id="work_cycle", agent_id="aria", name="Work Cycle", enabled=False, schedule="15m", session_mode="isolated",
        payload_type="prompt", payload="x", last_run_at=datetime.now(timezone.utc), last_status="success",
        last_duration_ms=1, run_count=1, success_count=1, fail_count=0, max_duration_seconds=600,
        metadata_json={ICON_KEY: "⚡"},
    )
    assert operations._cron_job_to_dict(row)["icon"] == "⚡"
    row.metadata_json = None
    assert operations._cron_job_to_dict(row)["icon"] is None
