"""U-3: on a new instance a job starts disabled and the operator's switch survives a restart; with the
setting off the file decides, as before. A fake session: no database."""
from __future__ import annotations

import asyncio
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import yaml

JOBS = [{"name": "morning_note", "every": "1h", "text": "write the note"},
        {"name": "weekly_look", "cron": "0 9 * * 1", "text": "look back"}]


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


def _sync(cron, tmp_path, monkeypatch, setting):
    """One start of the API: `weekly_look` is in the database, switched off by the operator."""
    path = tmp_path / "cron_jobs.yaml"
    path.write_text(yaml.safe_dump({"jobs": JOBS}), encoding="utf-8")
    monkeypatch.setenv("CRON_JOBS_YAML", str(path))
    if setting is None:
        monkeypatch.delenv("CRON_JOBS_START_DISABLED", raising=False)
    else:
        monkeypatch.setenv("CRON_JOBS_START_DISABLED", setting)
    row = SimpleNamespace(**{**cron._transform_job(JOBS[1]), "enabled": False}, updated_at=None)
    session = _Session([row])
    monkeypatch.setattr(cron, "AsyncSessionLocal", lambda: session)
    stats = asyncio.run(cron.sync_cron_jobs_from_yaml())
    return stats, session.added, row


def test_a_new_job_starts_disabled_and_the_operators_switch_survives_a_start(cron, tmp_path, monkeypatch):
    stats, added, row = _sync(cron, tmp_path, monkeypatch, "true")
    assert stats == {"inserted": 1, "updated": 0, "unchanged": 1}
    assert [(job.id, job.enabled) for job in added] == [("morning_note", False)]
    assert row.enabled is False and row.updated_at is None

    row.enabled = True  # the operator switches it on: the next start leaves it on
    session = _Session([row])
    monkeypatch.setattr(cron, "AsyncSessionLocal", lambda: session)
    asyncio.run(cron.sync_cron_jobs_from_yaml())
    assert row.enabled is True


@pytest.mark.parametrize("setting", [None, "false", ""])
def test_with_the_setting_off_the_file_decides_as_before(cron, tmp_path, monkeypatch, setting):
    stats, added, row = _sync(cron, tmp_path, monkeypatch, setting)
    assert stats == {"inserted": 1, "updated": 1, "unchanged": 0}
    assert [(job.id, job.enabled) for job in added] == [("morning_note", True)]
    assert row.enabled is True


def test_a_job_edited_in_the_app_stays_as_edited_until_it_is_reset(cron, tmp_path, monkeypatch):
    from aria_engine.job_attributes import EDITED_KEY

    _sync(cron, tmp_path, monkeypatch, "true")
    row = SimpleNamespace(**cron._transform_job(JOBS[1]), updated_at=None)
    row.schedule, row.metadata_json = "0 0 5 * * *", {**row.metadata_json, EDITED_KEY: "now"}
    monkeypatch.setattr(cron, "AsyncSessionLocal", lambda: _Session([row]))
    for reset in (None, "morning_note"):
        asyncio.run(cron.sync_cron_jobs_from_yaml(reset=reset))
        assert row.schedule == "0 0 5 * * *"
    asyncio.run(cron.sync_cron_jobs_from_yaml(reset="weekly_look"))
    assert row.schedule == JOBS[1]["cron"] and EDITED_KEY not in row.metadata_json