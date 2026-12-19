"""Package 15-P: findings have their own store, and the old finding rows leave semantic memory exported.

The migrate command runs against rows held in memory, as the clean-up commands do in
test_cleanup_commands.py: every statement is compiled for PostgreSQL and answered from those rows.
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.dialects import postgresql

from tests.unit.test_cleanup_commands import _Session, _answer, memory, models, store  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)


def _sql(statement) -> str:
    return " ".join(str(statement.compile(dialect=postgresql.dialect())).split())


class _FindingSession(_Session):
    """The session of test_cleanup_commands, which also answers the two reads of the migrate command."""

    async def execute(self, statement, params=None):
        store, compiled = self.store, statement.compile(dialect=postgresql.dialect())
        sql = " ".join(str(compiled).split())
        if sql.startswith("DELETE") or "pg_try_advisory_xact_lock" in sql:
            return await super().execute(statement, params)
        store.statements.append(sql)
        rows = [row for row in store.tables["semantic_memories"] if row.source in store.pm.FORMER_SOURCES]
        if "FOR UPDATE SKIP LOCKED" not in sql:
            return _answer(rows=[(row.source, row.category, row.metadata_json) for row in rows])
        limit = next(v for k, v in compiled.params.items() if k.startswith("param_") and type(v) is int)
        return _answer(rows=[row for row in rows if row.category == store.pm.FORMER_CATEGORY][:limit])


@pytest.fixture
def findings(models, monkeypatch):  # noqa: F811
    """pattern_findings, imported with the real models."""
    monkeypatch.delitem(sys.modules, "pattern_findings", raising=False)
    import pattern_findings

    return pattern_findings


@pytest.fixture
def migration(store, models, findings, monkeypatch):  # noqa: F811
    monkeypatch.delitem(sys.modules, "patterns_migrate", raising=False)
    import patterns_migrate as pm

    monkeypatch.setattr(pm, "SemanticMemory", models.SemanticMemory)
    store.pm = pm
    return store


@pytest.fixture
def finding(memory):  # noqa: F811
    """finding(subject, …) adds one semantic row as the old detection wrote it."""
    def add(subject, source="pattern_recognition", category="pattern_detection", **metadata):
        row = memory(f"Pattern detected: topic_recurrence — {subject} (confidence=1.00, freq=2.40/day)",
                     source=source, metadata={"subject": subject, **metadata})
        row.category = category
        return row
    return add


def _run(store, *argv):
    return store.pm.main(list(argv), sessions=lambda: _FindingSession(store))


# ── The migrate command ──────────────────────────────────────────────────────

def test_a_dry_run_counts_the_finding_rows_and_writes_exports_and_removes_nothing(migration, finding, memory, capsys):  # noqa: F811
    finding("goals", merged_copies=4)
    finding("coding", source="analysis_api")
    finding("a note", category="general")
    memory("a thought")
    assert _run(migration) == 0 and _run(migration, "--dry-run") == 0
    said = capsys.readouterr().out
    assert "DRY RUN" in said and "pattern findings: 2 (analysis_api 1, pattern_recognition 1)" in said
    assert "stand for 4 more rows" in said and "left as they are: 1" in said
    assert "a run with --apply writes 2 rows to aria_memories/exports/patterns/findings-" in said
    assert len(migration.tables["semantic_memories"]) == 4 and migration.written() == [] and migration.commits == 0
    assert not [sql for sql in migration.statements if not sql.startswith("SELECT") or "FOR UPDATE" in sql]


def test_apply_writes_every_finding_row_whole_before_it_removes_it_and_leaves_every_other_row(migration, finding, memory, capsys):  # noqa: F811
    first, second, third = finding("goals", merged_copies=4), finding("coding", source="analysis_api"), finding("progress")
    other_category, thought = finding("a note", category="general"), memory("a thought")
    assert _run(migration, "--apply", "--batch", "2") == 0
    lines = migration.written()
    assert [line["id"] for line in lines] == [str(row.id) for row in (first, second, third)]
    assert lines[0]["metadata"]["merged_copies"] == 4 and lines[0]["embedding"] == [0.25, -0.5, 1.0]
    assert lines[0]["content"].startswith("Pattern detected: topic_recurrence — goals")
    assert {line["reason"] for line in lines} == {"pattern_finding"}
    assert migration.tables["semantic_memories"] == [other_category, thought]
    assert migration.deleted_before_written == [] and migration.commits == 2
    read = next(sql for sql in migration.statements if "FOR UPDATE SKIP LOCKED" in sql)
    assert "semantic_memories.source IN" in read and "semantic_memories.category =" in read
    said = capsys.readouterr().out
    assert "then removed: 3 rows" in said and "finding rows left in semantic memory: 0" in said
    # A second run finds nothing and writes nothing more.
    assert _run(migration, "--apply") == 0 and len(migration.written()) == 3


def test_a_row_that_was_not_removed_stops_the_run_before_its_batch_is_committed(migration, finding, capsys):
    row = finding("goals")
    migration.unfound.add(row.id)
    assert _run(migration, "--apply") == 1
    assert migration.commits == 0 and migration.tables["semantic_memories"] == [row]
    assert "stopped, nothing more is changed" in capsys.readouterr().out


# ── The store ────────────────────────────────────────────────────────────────

def _row(findings, **values):
    return {"kind": findings.TOOL_FAILURE, "subject": "tickets__close by aria", "support": 4, "recent": 3,
            "period_days": 30, "trend": findings.RISING, "confidence": 0.571, "evidence": {"calls": ["c1"]},
            "details": {}, "first_seen": NOW - timedelta(days=20), "last_seen": NOW, "detected_at": NOW, **values}


def test_a_finding_is_one_row_per_kind_and_subject_brought_up_to_date_and_keeps_its_first_time(findings):
    sql = _sql(findings.upsert([_row(findings)]))
    assert sql.startswith("INSERT INTO aria_data.pattern_findings ")
    assert "ON CONFLICT (kind, subject) DO UPDATE SET " in sql
    assert "first_seen = least(aria_data.pattern_findings.first_seen, excluded.first_seen)" in sql
    assert all(f"{name} = excluded.{name}" in sql for name in ("support", "recent", "trend", "confidence", "evidence", "last_seen"))


def test_a_detection_writes_the_store_only_calls_quiet_what_it_missed_and_removes_what_is_past_its_time(findings):
    db, statements = MagicMock(), []

    async def execute(statement):
        statements.append(_sql(statement))
        return MagicMock(rowcount=2)

    db.execute, db.commit = execute, AsyncMock()
    report = __import__("asyncio").run(findings.keep(db, [_row(findings)], findings.KINDS, NOW))
    assert report == {"stored": 1, "quiet": 2, "removed": 2} and db.commit.await_count == 1
    insert, quiet, removed = statements
    assert insert.startswith("INSERT INTO aria_data.pattern_findings ")
    assert quiet.startswith("UPDATE aria_data.pattern_findings SET trend=") and "detected_at <" in quiet
    assert removed.startswith("DELETE FROM aria_data.pattern_findings WHERE aria_data.pattern_findings.detected_at <")
    assert not [sql for sql in statements if "semantic_memories" in sql]
    assert findings.past_their_time(NOW).compile().params["detected_at_1"] == NOW - timedelta(days=findings.KEEP_DAYS)


def test_the_list_is_ranked_and_filters_by_frequency_and_growth_in_the_database(findings):
    sql = _sql(findings.listing(kind=findings.JOB_FAILURE, min_frequency=0.3, min_growth_rate=2.0, limit=10_000))
    # A rate is sent as a float by name: beside an integer column PostgreSQL would take it for an integer.
    assert sql.count("AS FLOAT) * ") == 2 and "pattern_findings.support >= CAST(" in sql
    assert "AS FLOAT) * aria_data.pattern_findings.period_days" in sql and "pattern_findings.recent >= CAST(" in sql
    assert "AS FLOAT) * (aria_data.pattern_findings.support - aria_data.pattern_findings.recent)" in sql
    order = sql.split("ORDER BY ")[1]
    assert order.startswith("aria_data.pattern_findings.trend = ") and " ASC, aria_data.pattern_findings.support DESC, " in order
    assert findings.listing(limit=10_000).compile().params["param_1"] == findings.LIST_LIMIT
    item = findings.as_item(MagicMock(support=9, recent=6, period_days=30, first_seen=NOW, last_seen=NOW, detected_at=NOW))
    assert (item["frequency_per_day"], item["earlier"], item["growth_rate"]) == (0.3, 3, 2.0)
    assert findings.as_item(MagicMock(support=3, recent=3, period_days=30))["growth_rate"] is None


def test_no_recall_reads_the_findings_store():
    for name in ("aria_engine/memory_cache.py", "aria_engine/recall_policy.py"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "PatternFinding" not in text and "pattern_findings" not in text
