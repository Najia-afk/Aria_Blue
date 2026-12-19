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


@pytest.mark.parametrize("source", ["pytest", "Integration-Suite", " integration_suite ", "sandbox_test"])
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
            for source in ("pytest", "integration-suite")]
    sessions = _Rows(rows, exported)
    return asyncio.run(command.cleanup(sessions, act)), sessions, exported, command


def test_the_dry_run_counts_and_changes_nothing(real_db, monkeypatch):
    report, sessions, exported, command = _cleanup(real_db, monkeypatch, act=False)
    assert report["found"] == 2 and report["by_source"] == {"pytest": 1, "integration-suite": 1} and report["deleted"] == 0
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


# ── S-15S.4: the Guards block of the page ────────────────────────────────────

class _Answers:
    """A database that answers every statement with one answer and keeps what it was asked."""

    def __init__(self, one=(None, None, 0, 0)):
        self.one, self.sql = one, []

    async def execute(self, statement):
        self.sql.append(str(statement.compile(dialect=postgresql.dialect())))
        answer = MagicMock()
        answer.one.return_value = self.one
        answer.scalar.return_value = 0
        answer.scalars.return_value.all.return_value = []
        return answer


def test_every_guard_has_a_line_and_one_that_never_refused_says_so(real_db, monkeypatch):
    from datetime import datetime, timezone

    from aria_engine import guard_events

    monkeypatch.setattr(security, "SecurityEvent", real_db.SecurityEvent)
    never = asyncio.run(security.api_security_guards(_Answers()))
    assert [line["guard"] for line in never["guards"]] == list(guard_events.GUARDS)
    assert all(line["last_refusal"] is None and line["last_24h"] == 0 and line["last_7d"] == 0 for line in never["guards"])

    began = datetime(2026, 12, 19, 8, 0, tzinfo=timezone.utc)
    again = "2026-12-19T08:07:00+00:00"
    db = _Answers((began, again, 3, 7))
    line = asyncio.run(security.api_security_guards(db))["guards"][1]
    assert (line["last_refusal"], line["last_24h"], line["last_7d"]) == (again, 3, 7)
    assert "blocked" in db.sql[list(guard_events.GUARDS).index("chat_screening")]
    assert "threat_type =" in db.sql[list(guard_events.GUARDS).index("consent_gate")]


def test_the_list_filters_by_guard_and_refuses_a_guard_it_does_not_know(real_db, monkeypatch):
    monkeypatch.setattr(security, "SecurityEvent", real_db.SecurityEvent)
    db = _Answers()
    answer = asyncio.run(security.api_security_events(1, 25, None, False, "consent_gate", db))
    assert answer["items"] == [] and all("threat_type =" in sql for sql in db.sql)
    unfiltered = _Answers()
    asyncio.run(security.api_security_events(1, 25, None, False, None, unfiltered))
    assert not any("threat_type =" in sql for sql in unfiltered.sql)
    with pytest.raises(HTTPException) as refused:
        asyncio.run(security.api_security_events(1, 25, None, False, "no_such_guard", db))
    assert refused.value.status_code == 422


def test_the_page_shows_the_guards_first_from_the_api_and_without_innerhtml():
    page = (ROOT / "src" / "web" / "templates" / "security.html").read_text(encoding="utf-8")
    assert page.index('id="guards-body"') < page.index('id="advisories-table"') < page.index('id="events-table"')
    block = page[page.index("async function loadGuards"):page.index("document.getElementById('guard-filter').addEventListener")]
    assert "/security-events/guards" in block and "'never'" in block and "not available" in block
    assert "innerHTML" not in block and "textContent" in page[page.index("function guardCell"):page.index("async function loadGuards")]
    assert "&guard=${encodeURIComponent(guard)}" in page
