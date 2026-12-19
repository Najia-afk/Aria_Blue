"""S-15S: the security events route refuses test rows, the operator's command removes the ones
that are there, and the page's Guards block is answered by the API. No database."""
from __future__ import annotations

import asyncio
import json
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql
from starlette.requests import Request

from routers import security
from schemas.requests import CreateSecurityEvent

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def real_db(monkeypatch):
    """The real db package in place of the stand-in of tests/unit/conftest.py, for this test."""
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    import db.models

    return db.models


def _request(headers: dict[str, str]) -> Request:
    raw = [(name.lower().encode(), value.encode()) for name, value in headers.items()]
    return Request({"type": "http", "method": "POST", "path": "/security-events", "headers": raw})


def _post(source: str, headers: dict[str, str] | None = None):
    db = MagicMock()
    db.commit = AsyncMock()
    try:
        answer = asyncio.run(security.create_security_event(CreateSecurityEvent(source=source), _request(headers or {}), db))
    except HTTPException as refused:
        answer = refused
    return answer, db


@pytest.mark.parametrize("source", ["pytest", "Integration-Suite", " audit ", "sandbox_test"])
def test_the_route_refuses_a_source_of_tests_and_stores_nothing(source):
    refused, db = _post(source)
    assert isinstance(refused, HTTPException) and refused.status_code == 422
    assert "nothing was stored" in refused.detail
    assert not db.add.called and not db.commit.called


def test_the_route_refuses_the_test_marker_and_stores_every_other_source():
    refused, db = _post("input_guard", {"X-Aria-Test": "1"})
    assert isinstance(refused, HTTPException) and refused.status_code == 422 and not db.add.called
    answer, db = _post("input_guard")
    assert answer["created"] is True and db.add.call_count == 1 and db.commit.await_count == 1


class _Rows:
    """Stands where AsyncSessionLocal stands: answers the SELECT with the rows, the DELETE with their ids."""

    def __init__(self, rows, exported):
        self.rows, self.exported, self.sql, self.commits = rows, exported, [], 0
        self.exported_before_delete = None

    def __call__(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *error):
        return False

    async def execute(self, statement):
        sql = str(statement.compile(dialect=postgresql.dialect()))
        self.sql.append(sql)
        answer = MagicMock()
        if sql.startswith("DELETE"):
            self.exported_before_delete = len(self.exported)
            answer.scalars.return_value.all.return_value = [row.id for row in self.rows]
        else:
            answer.scalars.return_value.all.return_value = list(self.rows)
        return answer

    async def commit(self):
        self.commits += 1


def _cleanup(real_db, monkeypatch, act: bool):
    import security_events_cleanup as command
    from routers import working_memory

    exported: list[tuple[str, list[str]]] = []
    monkeypatch.setattr(working_memory, "_append_lines", lambda name, lines: exported.append((name, lines)))
    rows = [real_db.SecurityEvent(id=uuid.uuid4(), threat_level="LOW", threat_type="route_audit", source=source)
            for source in ("pytest", "audit")]
    sessions = _Rows(rows, exported)
    return asyncio.run(command.cleanup(sessions, act)), sessions, exported, command


def test_the_dry_run_counts_and_changes_nothing(real_db, monkeypatch):
    report, sessions, exported, command = _cleanup(real_db, monkeypatch, act=False)
    assert report["found"] == 2 and report["by_source"] == {"pytest": 1, "audit": 1} and report["deleted"] == 0
    assert exported == [] and sessions.commits == 0 and not any(sql.startswith("DELETE") for sql in sessions.sql)
    assert "Dry run: nothing changed" in command.lines(report)[1]


def test_apply_exports_the_rows_whole_and_then_deletes_exactly_those(real_db, monkeypatch):
    report, sessions, exported, _ = _cleanup(real_db, monkeypatch, act=True)
    ((name, written),) = exported
    assert name.startswith("exports/security_events/") and report["file"] == name
    assert {json.loads(line)["id"] for line in written} == {str(row.id) for row in sessions.rows}
    assert {"source", "threat_type", "details", "created_at", "exported_at"} <= set(json.loads(written[0]))
    assert sessions.exported_before_delete == 1 and sessions.commits == 1 and report["deleted"] == 2
    assert "lower(btrim(" in sessions.sql[0] and "FOR UPDATE" in sessions.sql[0]
