"""Package 15-P: detection reads what happened, and its figures come from what it counted.

The detectors are run on rows given here; one whole detection runs against a database that
compiles every statement for PostgreSQL and answers it by the table it reads.
"""
import asyncio
import sys
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
from sqlalchemy.dialects import postgresql

from tests.unit.test_cleanup_commands import models  # noqa: F401

NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)


def _ago(days: float) -> datetime:
    return NOW - timedelta(days=days)


@pytest.fixture
def detection(models, monkeypatch):  # noqa: F811
    """pattern_detection, imported with the real models."""
    for name in ("pattern_findings", "pattern_detection"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    import pattern_detection

    return pattern_detection


class _Db:
    """Answers a SELECT by the table it reads; counts what else is sent."""

    def __init__(self, **tables):
        self.tables, self.sent, self.commits = tables, [], 0

    async def commit(self):
        self.commits += 1

    async def execute(self, statement):
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = " ".join(str(compiled).split())
        self.sent.append((sql, compiled.params))
        result = MagicMock(rowcount=0)
        if sql.startswith("SELECT"):
            result.all.return_value = self.tables.get(self._read(sql), [])
        return result

    @staticmethod
    def _read(sql: str) -> str:
        table = sql.split(" FROM ")[1].split()[0].split(".")[1]
        if table == "skill_invocations":
            return "call_totals" if "GROUP BY" in sql else "empty_calls" if "result_count =" in sql else "failed_calls"
        return table

    def written(self) -> list:
        return [(sql, params) for sql, params in self.sent if not sql.startswith("SELECT")]


def _what_happened():
    call = lambda skill, tool, days, error=None: (uuid.uuid4(), skill, tool, "aria", error, _ago(days))  # noqa: E731
    return dict(
        ticket_events=[(f"T-{n}", "code", "ready", "blocked", _ago(n)) for n in (1, 2, 3)],
        tickets=[("T-7", "Fix the cache", _ago(2)), ("T-8", " fix the  Cache ", _ago(20))],
        runs=[(uuid.uuid4(), "memory_bridge", f"Timeout after {300 + n} s in session {uuid.uuid4()}", _ago(n)) for n in range(4)],
        failed_calls=[call("tickets", "close", n, "ValidationError") for n in (1, 2, 20)],
        empty_calls=[call("unified_search", "search", n) for n in (16, 18, 20)],
        call_totals=[("tickets", "close", "aria", 10), ("unified_search", "search", "aria", 40)],
        semantic_memories=[(uuid.uuid4(), "Kubernetes rollout: goal progress", "general", _ago(n), {}) for n in range(4)],
        cron_jobs=[("goal_check", "Goal Progress")], activity_log=[("goal_work",)],
        pattern_findings=[("job_failure", "memory_bridge: Timeout after # s in session #")],
    )


# ── From events to findings ──────────────────────────────────────────────────

def test_confidence_comes_from_the_support_and_the_trend_from_the_two_halves_of_the_period(detection):
    seen = lambda subject, days: [(subject, _ago(day), "calls", f"{subject}-{day}") for day in days]  # noqa: E731
    found = {finding["subject"]: finding for finding in detection.findings_of("tool_failure", [
        *seen("twice", (1, 2)), *seen("new", (1, 2, 3)), *seen("rising", (1, 2, 3, 4, 20, 25)),
        *seen("falling", (1, 20, 21, 22, 23)), *seen("steady", (1, 2, 20, 21)), *seen("before", (31, 40, 50)),
    ], NOW)}
    assert sorted(found) == ["falling", "new", "rising", "steady"]  # fewer than the minimum, or before the period: no finding
    assert {name: finding["trend"] for name, finding in found.items()} == {name: name for name in found}
    assert [found[name]["confidence"] for name in ("new", "steady", "falling", "rising")] == [0.5, 0.571, 0.625, 0.667]
    assert (found["rising"]["support"], found["rising"]["recent"], found["rising"]["period_days"]) == (6, 4, detection.PERIOD_DAYS)
    assert (found["rising"]["first_seen"], found["rising"]["last_seen"]) == (_ago(25), _ago(1))
    many = detection.findings_of("tool_failure", seen("many", range(1, 29)) + seen("many", (1, 1)), NOW)[0]
    assert many["support"] == 30 and many["details"] == {"distinct": 28}
    assert len(many["evidence"]["calls"]) == detection.EVIDENCE_IDS and many["evidence"]["calls"][0] == "many-1"


def test_tickets_blocked_and_reopened_count_by_kind_and_a_title_made_again_is_a_finding(detection):
    events = [
        ("T-1", "code", "ready", "blocked", _ago(1)), ("T-1", "code", "triage", "blocked", _ago(3)),
        ("T-2", "code", None, "blocked", _ago(4)), ("T-2", "code", "blocked", "blocked", _ago(4)),
        ("T-3", "goal", "ready", "blocked", _ago(5)),
        ("T-4", "goal", "done", "ready", _ago(2)), ("T-4", "goal", "rejected", "triage", _ago(6)),
        ("T-5", "goal", "archived", "triage", _ago(7)), ("T-6", "goal", "ready", "done", _ago(8)),
    ]
    tickets = [("T-7", "Fix the cache", _ago(2)), ("T-8", " fix the  Cache ", _ago(20)), ("T-9", "Something else", _ago(3))]
    found = {(finding["kind"], finding["subject"]): finding for finding in detection.ticket_findings(events, tickets, NOW)}
    assert sorted(found) == [("ticket_blocked", "code"), ("ticket_reopened", "goal"), ("ticket_title_repeated", "fix the cache")]
    blocked = found["ticket_blocked", "code"]
    assert (blocked["support"], blocked["details"]["distinct"], blocked["evidence"]) == (3, 2, {"tickets": ["T-1", "T-2"]})
    assert found["ticket_reopened", "goal"]["evidence"] == {"tickets": ["T-4", "T-5"]}
    assert found["ticket_title_repeated", "fix the cache"]["evidence"] == {"tickets": ["T-7", "T-8"]}


def test_the_same_failure_of_a_job_is_one_finding_and_a_failing_tool_one_per_agent(detection):
    happened = _what_happened()
    [job] = detection.job_findings(happened["runs"] + [(uuid.uuid4(), "memory_bridge", "Another error", _ago(1))], NOW)
    assert job["subject"] == "memory_bridge: Timeout after # s in session #" and job["support"] == 4
    assert job["details"]["job_id"] == "memory_bridge" and len(job["evidence"]["runs"]) == 4
    other_agent = [(uuid.uuid4(), "tickets", "close", "analyst", "ValidationError", _ago(1))]
    found = detection.call_findings(happened["failed_calls"] + other_agent, happened["empty_calls"], happened["call_totals"], NOW)
    assert [(finding["kind"], finding["subject"], finding["trend"]) for finding in found] == [
        ("tool_failure", "tickets__close by aria", "rising"), ("knowledge_gap", "unified_search__search by aria", "falling")]
    assert found[0]["details"] == {"distinct": 3, "calls_in_period": 10, "error_types": {"ValidationError": 3}}
    assert found[1]["details"] == {"distinct": 3, "calls_in_period": 40}


def test_the_subjects_of_memories_leave_out_the_words_of_job_names_and_actions(detection):
    memories = [{"id": f"m{n}", "content": "Kubernetes rollout: goal progress", "category": "general",
                 "timestamp": _ago(n).isoformat(), "metadata": {}} for n in range(4)]
    memories += [{"id": f"f{n}", "content": "Pattern detected: topic_recurrence — Vault", "category": "pattern_detection",
                  "timestamp": _ago(n).isoformat()} for n in range(4)]
    as_before, read = detection.topic_findings(memories, frozenset(), NOW)
    assert read == 4 and "goals" in {finding["subject"] for finding in as_before}
    own = detection.words_of(["goal_check", "Goal Progress", "goal_work", None])
    assert own == {"goal_check", "goal", "check", "goal_progress", "progress", "goal_work", "work"}
    found, _ = detection.topic_findings(memories, own, NOW)
    assert sorted(finding["subject"] for finding in found) == ["infrastructure", "kubernetes"]
    assert found[0]["support"] == 4 and found[0]["evidence"] == {"memories": ["m0", "m1", "m2", "m3"]}
    assert "vault" not in {finding["subject"] for finding in as_before}  # a finding of the old detection is no observation


# ── One detection ────────────────────────────────────────────────────────────

def test_a_detection_reads_the_four_sources_and_writes_the_findings_store_only(detection):
    db = _Db(**_what_happened())
    answer = asyncio.run(detection.detect(db, now=NOW))
    by_kind = {pattern["kind"]: pattern for pattern in answer["patterns"]}
    assert set(by_kind) == {"ticket_blocked", "ticket_title_repeated", "job_failure", "tool_failure", "knowledge_gap",
                            "topic_recurrence"}
    assert all(pattern["confidence"] == round(pattern["support"] / (pattern["support"] + detection.MIN_SUPPORT), 3)
               for pattern in answer["patterns"]) and len({pattern["confidence"] for pattern in answer["patterns"]}) > 1
    assert by_kind["job_failure"]["type"] == "job_failure" and by_kind["job_failure"]["frequency_per_day"] == round(4 / 30, 3)
    assert (answer["patterns_found"], answer["new_patterns"], answer["persistent_patterns"]) == (7, 6, 1)
    assert answer["memories_analyzed"] == 4 and answer["read"]["failed_runs"] == {"rows": 4, "reached_limit": False}
    insert, quiet, removed = db.written()
    assert all("aria_data.pattern_findings" in sql and "semantic_memories" not in sql for sql, _ in db.written())
    assert insert[0].startswith("INSERT INTO aria_data.pattern_findings ") and "ON CONFLICT (kind, subject) DO UPDATE" in insert[0]
    assert quiet[0].startswith("UPDATE ") and removed[0].startswith("DELETE ") and db.commits == 1
    assert answer["stored"] == {"stored": 7, "quiet": 0, "removed": 0, "subjects_of_memories_kept": True}
    # What is read is the period, the public tickets and the failed runs of jobs; no run row is written.
    reads = {db._read(sql): sql for sql, _ in db.sent if sql.startswith("SELECT")}
    assert "tickets.private IS false" in reads["ticket_events"] and "IS DISTINCT FROM" in reads["ticket_events"]
    assert "runs.kind =" in reads["runs"] and "runs.outcome =" in reads["runs"]
    assert "semantic_memories.category IS DISTINCT FROM" in reads["semantic_memories"]


def test_given_memories_are_answered_and_not_kept_and_a_detection_that_does_not_store_writes_nothing(detection):
    given = [{"id": f"m{n}", "content": "Vault rotation notes", "timestamp": _ago(n).isoformat()} for n in range(3)]
    db = _Db(**_what_happened())
    answer = asyncio.run(detection.detect(db, memories=given, min_confidence=0.55, now=NOW))
    assert [pattern["kind"] for pattern in answer["patterns"]] == ["job_failure"] and answer["below_min_confidence"] == 5
    assert answer["memories_analyzed"] == 3 and answer["stored"]["subjects_of_memories_kept"] is False
    insert, quiet, _ = db.written()
    assert "topic_recurrence" not in [value for key, value in insert[1].items() if key.startswith("kind_m")]
    assert len([key for key in insert[1] if key.startswith("kind_m")]) == 5
    assert "topic_recurrence" not in quiet[1]["kind_1"] and "job_failure" in quiet[1]["kind_1"]
    assert not [sql for sql, _ in db.sent if "FROM aria_data.semantic_memories" in sql]
    silent = _Db(**_what_happened())
    answer = asyncio.run(detection.detect(silent, keep=False, limit=2, now=NOW))
    assert silent.written() == [] and silent.commits == 0 and answer["stored"] is None
    assert 2 in next(params for sql, params in silent.sent if "FROM aria_data.semantic_memories" in sql).values()


def test_findings_are_made_only_of_memories_that_agent_work_may_read_and_that_are_in_use():
    import pattern_detection

    query = pattern_detection.memories_read(_ago(14), None, 10).compile(dialect=postgresql.dialect())
    values = list(query.params.values())
    assert "sensitivity IN" in str(query) and ["public", "internal"] in values
    assert "embedding_space" in values and "retired-v1" in values and "IS DISTINCT FROM" in str(query)
