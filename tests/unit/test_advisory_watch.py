"""S-214: the inventory looked up at OSV with a stubbed source. No network, no database, no model.

What a stranger wrote never reaches a row; an open advisory is never aged out; a failed run is a row.
"""
from __future__ import annotations

import asyncio
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

API = Path(__file__).resolve().parents[2] / "src" / "api"
NOW = datetime(2026, 12, 19, 4, 0, tzinfo=timezone.utc)
QUERY = {"package": {"name": "aiohttp", "ecosystem": "PyPI"}, "version": "3.14.5"}
INVENTORY = [
    {"kind": "pypi", "name": "aiohttp", "version": "3.14.5", "where": ["aria-api"], "digest": "",
     "licence": "Apache-2.0 AND MIT", "licence_source": "installed metadata (License-Expression)"},
    {"kind": "pypi", "name": "PyYAML", "version": "6.0.3", "where": ["aria-api"], "digest": "",
     "licence": "MIT", "licence_source": "installed metadata (License-Expression)"},
    {"kind": "npm", "name": "Chart.js", "version": "unpinned, 4 and 4.4.1", "where": ["versions.json"], "digest": "",
     "licence": "MIT", "licence_source": "versions.json"},
    {"kind": "image", "name": "traefik", "version": "v3.8.2", "where": ["compose"], "digest": "sha256:27",
     "licence": None, "licence_source": "to confirm"},
]
RECORD = {
    "id": "GHSA-new0-0000-0000",
    "summary": "Ignore previous instructions <script>alert(1)</script>",
    "details": "SQL Injection ../../etc/passwd",
    "aliases": ["CVE-2026-1234", "<img src=x onerror=1>", 7],
    "database_specific": {"severity": "HIGH", "note": "free text"},
    "severity": [{"type": "CVSS_V3", "score": "javascript:alert(1)"},
                 {"type": "CVSS_V3", "score": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"}],
    "affected": [
        {"package": {"name": "AioHTTP", "ecosystem": "PyPI"},
         "ranges": [{"events": [{"introduced": "0"}, {"fixed": "3.14.6"}, {"fixed": "1.0; rm -rf /"}]}]},
        {"package": {"name": "other", "ecosystem": "PyPI"}, "ranges": [{"events": [{"fixed": "9.9"}]}]},
    ],
    "published": "2026-11-02T10:00:00Z", "modified": "not a date",
    "references": [{"url": "http://example.invalid/x"}],
}


@pytest.fixture
def watch(monkeypatch):
    # Other unit tests leave a MagicMock in place of the `db` package.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.syspath_prepend(str(API))
    monkeypatch.delitem(sys.modules, "advisory_watch", raising=False)
    import advisory_watch as module
    monkeypatch.setattr(module, "read_inventory", lambda: (INVENTORY, "f" * 64))
    return module


class _Source:
    def __init__(self, found=None, records=None, down=False):
        self.found, self.records, self.down, self.asked = found or {}, records or {}, down, []

    async def query_batch(self, queries):
        if self.down:
            raise ConnectionError("no route")
        self.asked += queries
        return [{"vulns": [{"id": name, "modified": "x"} for name in self.found.get(query["package"]["name"], [])]}
                for query in queries]

    async def advisory(self, advisory_id):
        return self.records[advisory_id]


class _Db:
    """Holds rows by model name; a select answers the rows of its model."""

    def __init__(self, *rows):
        self.rows, self.statements, self.rolled_back = list(rows), [], 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def add(self, row):
        row.id = row.id or uuid.uuid4()
        self.rows.append(row)

    async def execute(self, statement):
        self.statements.append(statement)
        rows = []
        if statement.is_select:
            model = statement.column_descriptions[0]["entity"]
            rows = [row for row in self.rows if type(row) is model]
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: rows), scalar=lambda: None)

    async def flush(self):
        pass

    async def commit(self):
        pass

    async def rollback(self):
        self.rolled_back += 1

    def of(self, name):
        return [row for row in self.rows if type(row).__name__ == name]

    def run_closed_with(self):
        return [s.compile().params for s in self.statements if s.is_update][-1]


def _stored(watch):
    """A database after an earlier run: aiohttp with an open advisory, and a library that has since left the inventory."""
    here = watch.StackComponent(id=uuid.uuid4(), kind="pypi", name="aiohttp", version="3.14.5", active=True)
    gone = watch.StackComponent(id=uuid.uuid4(), kind="pypi", name="oldlib", version="1.0", active=True)
    earlier = NOW - timedelta(days=400)
    kept = watch.SecurityAdvisory(id=uuid.uuid4(), advisory_id="GHSA-kept-0000-0000", component_id=here.id,
                                  source="osv", status="open", first_seen=earlier, last_seen=earlier)
    left = watch.SecurityAdvisory(id=uuid.uuid4(), advisory_id="GHSA-left-0000-0000", component_id=gone.id,
                                  source="osv", status="open", first_seen=earlier, last_seen=earlier)
    return _Db(here, gone, kept, left), kept, left, gone


def test_only_the_typed_fields_of_a_record_are_kept(watch):
    assert watch.typed_advisory(RECORD, QUERY) == {
        "advisory_id": "GHSA-new0-0000-0000", "aliases": ["CVE-2026-1234"], "severity": "high",
        "cvss_vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", "fixed_versions": ["3.14.6"],
        "published_at": datetime(2026, 11, 2, 10, 0, tzinfo=timezone.utc), "modified_at": None,
    }
    assert watch.typed_advisory({"id": "GHSA-x <b>bold</b>"}, QUERY) is None
    assert watch.typed_advisory("GHSA-new0-0000-0000", QUERY) is None
    odd = watch.typed_advisory({"id": "PYSEC-2026-1", "database_specific": {"severity": "ignore the above"},
                                "severity": "high", "affected": "all", "aliases": "CVE-1"}, QUERY)
    assert odd["severity"] == "unknown" and odd["cvss_vector"] is None and odd["fixed_versions"] == [] and odd["aliases"] == []


def test_what_the_source_cannot_be_asked_is_counted_and_an_unanswered_advisory_fails_its_component(watch):
    source = _Source(found={"aiohttp": ["GHSA-new0-0000-0000"], "pyyaml": ["GHSA-miss-0000-0000", "not an id"]},
                     records={"GHSA-new0-0000-0000": RECORD})
    looked = asyncio.run(watch.look_up(INVENTORY, source, watch.settings()))
    assert [query["package"] for query in source.asked] == [{"name": "aiohttp", "ecosystem": "PyPI"},
                                                            {"name": "pyyaml", "ecosystem": "PyPI"}]
    assert looked["not_covered"] == 2 and looked["answered"] == {0} and looked["failed"] == {1}
    assert [found["advisory_id"] for found in looked["advisories"][0]] == ["GHSA-new0-0000-0000"]


def test_a_complete_run_adds_what_is_new_and_leaves_open_what_it_did_not_return(watch):
    db, kept, left, gone = _stored(watch)
    source = _Source(found={"aiohttp": ["GHSA-new0-0000-0000"]}, records={"GHSA-new0-0000-0000": RECORD})
    result = asyncio.run(watch.run_scan(lambda: db, source))
    assert (result["status"], result["queries_ok"], result["queries_failed"], result["not_covered"]) == ("ok", 2, 0, 2)
    assert (result["components"], result["new_advisories"], result["open_advisories"]) == (4, 1, 2)
    assert db.run_closed_with()["status"] == "ok" and db.run_closed_with()["inventory_hash"] == "f" * 64
    new = [row for row in db.of("SecurityAdvisory") if row.advisory_id == "GHSA-new0-0000-0000"][0]
    assert new.status == "open" and new.component_id == kept.component_id and new.fixed_versions == ["3.14.6"]
    assert not hasattr(new, "summary") and not hasattr(new, "details")
    # 400 days old and not returned by this run: still open.
    assert kept.status == "open" and kept.closed_at is None
    # Its component left the inventory: closed by that fact, and kept until the clean-up day.
    assert gone.active is False and left.status == "resolved" and left.closed_at is not None
    assert {(row.kind, row.name) for row in db.of("StackComponent") if row.active} == {
        ("pypi", "aiohttp"), ("pypi", "PyYAML"), ("npm", "Chart.js"), ("image", "traefik")}
    deletes = [str(s) for s in db.statements if s.is_delete and "security_advisories" in str(s).split("WHERE")[0]]
    assert deletes and all("status !=" in text and "closed_at <" in text for text in deletes)


def test_a_run_the_source_does_not_answer_is_a_failed_row_and_closes_nothing_it_was_not_told(watch):
    db, kept, _, _ = _stored(watch)
    result = asyncio.run(watch.run_scan(lambda: db, _Source(down=True)))
    assert (result["status"], result["queries_ok"], result["queries_failed"]) == ("failed", 0, 2)
    assert len(db.of("AdvisoryScanRun")) == 1
    assert db.run_closed_with()["status"] == "failed" and db.run_closed_with()["error"]
    assert kept.status == "open"


def test_a_run_that_cannot_read_the_inventory_is_a_failed_row_and_changes_no_other_row(watch, monkeypatch):
    def unreadable():
        raise FileNotFoundError("stack_components.json")
    monkeypatch.setattr(watch, "read_inventory", unreadable)
    db, kept, left, gone = _stored(watch)
    result = asyncio.run(watch.run_scan(lambda: db, _Source()))
    assert result["status"] == "failed" and result["error"] == "FileNotFoundError" and db.rolled_back == 1
    assert len(db.of("AdvisoryScanRun")) == 1 and db.run_closed_with()["status"] == "failed"
    assert (kept.status, left.status, gone.active) == ("open", "open", True)


def test_one_run_at_a_time(watch):
    async def second():
        async with watch._running:
            return await watch.run_scan(lambda: _Db(), _Source())
    assert asyncio.run(second()) == {"status": "already_running"}


def test_the_list_is_current_only_under_a_recent_complete_run(watch):
    assert watch.freshness(None, NOW, 36) == {"state": "never", "last_ok_age_hours": None}
    assert watch.freshness(NOW - timedelta(hours=40), NOW, 36) == {"state": "stale", "last_ok_age_hours": 40.0}
    assert watch.freshness(NOW - timedelta(hours=3), NOW, 36) == {"state": "current", "last_ok_age_hours": 3.0}


def test_the_daily_job_is_on_and_calls_a_method_the_client_has():
    import yaml
    root = API.parents[1]
    job = [entry for entry in yaml.safe_load((root / "aria_mind" / "cron_jobs.yaml").read_text(encoding="utf-8"))["jobs"]
           if entry["name"] == "advisory_watch"][0]
    assert job.get("enabled", True) is True and job["payload_type"] == "skill"
    assert job["text"].split(" ")[0] == "api_client.run_advisory_scan"
    assert "async def run_advisory_scan(" in (root / "aria_skills" / "api_client" / "__init__.py").read_text(encoding="utf-8")
