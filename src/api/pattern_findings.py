"""The findings store (package 15-P): aria_data.pattern_findings, one row per kind and subject.

Detection (pattern_detection.py) writes the store through ``keep``; the analysis routes read it
through ``listed``. A finding is no semantic memory: nothing here is embedded and no recall reads
the table, so a finding reaches a prompt only as the answer of a tool that asked for it.

Clean-up rule: a finding that no detection found again for KEEP_DAYS is removed by the next
detection that stores. A finding is a count: the tickets, runs, calls and memories it counted stay.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta

from sqlalchemy import Float, cast, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert

from db.models import PatternFinding

# Where a finding was kept before the store: a semantic row of one of these sources, in this category.
FORMER_SOURCES = ("pattern_recognition", "analysis_api")
FORMER_CATEGORY = "pattern_detection"

# The period detection reads, and the events of one subject in it that make a finding.
PERIOD_DAYS = max(2, int(os.getenv("PATTERN_PERIOD_DAYS", "30")))
MIN_SUPPORT = max(2, int(os.getenv("PATTERN_MIN_SUPPORT", "3")))
KEEP_DAYS = max(PERIOD_DAYS, int(os.getenv("PATTERN_FINDING_KEEP_DAYS", "90")))
EVIDENCE_IDS = 20   # ids kept per finding and source, the newest first
LIST_LIMIT = 500
SUBJECT_CHARS = PatternFinding.__table__.c.subject.type.length

# The kinds, with what a finding of each counts. The page and her tools show these words.
TICKET_BLOCKED, TICKET_REOPENED, TITLE_REPEATED = "ticket_blocked", "ticket_reopened", "ticket_title_repeated"
JOB_FAILURE, TOOL_FAILURE, KNOWLEDGE_GAP, TOPIC = "job_failure", "tool_failure", "knowledge_gap", "topic_recurrence"
KINDS = {
    TICKET_BLOCKED: "Tickets of one kind that were moved to a blocked state",
    TICKET_REOPENED: "Tickets of one kind that were closed and then opened again",
    TITLE_REPEATED: "A ticket title that was made again",
    JOB_FAILURE: "A scheduled job that failed again with the same error",
    TOOL_FAILURE: "A tool that failed repeatedly for one agent",
    KNOWLEDGE_GAP: "A search or read tool that answered no rows repeatedly for one agent",
    TOPIC: "A subject that recurs in the memories, the words of job names and activity actions left out",
}
# The trends: the later half of the period against the earlier half.
NEW, RISING, STEADY, FALLING, QUIET = "new", "rising", "steady", "falling", "quiet"
TRENDS = {
    NEW: "Every event is of the later half of the period",
    RISING: "More events in the later half of the period than in the earlier half",
    STEADY: "About as many events in both halves of the period",
    FALLING: "Fewer events in the later half of the period than in the earlier half",
    QUIET: "The latest detection did not find it again; its figures are of the detection that last did",
}
# What a detection brings up to date in the row of a finding it found again.
_REFRESHED = ("support", "recent", "period_days", "trend", "confidence", "evidence", "details", "last_seen", "detected_at")


def upsert(rows: list[dict]):
    """One statement for the findings of a detection: a new row, or the row of that kind and subject brought up to date."""
    statement = insert(PatternFinding).values(rows)
    new = statement.excluded
    return statement.on_conflict_do_update(
        index_elements=[PatternFinding.kind, PatternFinding.subject],
        set_={**{name: new[name] for name in _REFRESHED},
              "first_seen": func.least(PatternFinding.first_seen, new.first_seen)},
    )


def not_found_again(kinds, now: datetime):
    """The findings of ``kinds`` that the detection of ``now`` did not find: they are called quiet."""
    return (
        update(PatternFinding)
        .where(PatternFinding.kind.in_(list(kinds)), PatternFinding.detected_at < now, PatternFinding.trend != QUIET)
        .values(trend=QUIET).execution_options(synchronize_session=False)
    )


def past_their_time(now: datetime):
    """The clean-up rule of the store, as a statement."""
    return (
        delete(PatternFinding).where(PatternFinding.detected_at < now - timedelta(days=KEEP_DAYS))
        .execution_options(synchronize_session=False)
    )


async def known(db) -> set[tuple[str, str]]:
    """The (kind, subject) of every finding the store holds."""
    return {(kind, subject) for kind, subject in (await db.execute(select(PatternFinding.kind, PatternFinding.subject))).all()}


async def keep(db, found: list[dict], kinds, now: datetime) -> dict:
    """Write what one detection found, call quiet what it did not find again, remove what is past its time."""
    if found:
        await db.execute(upsert([{**row, "detected_at": now} for row in found]))
    quiet = await db.execute(not_found_again(kinds, now))
    removed = await db.execute(past_their_time(now))
    await db.commit()
    return {"stored": len(found), "quiet": quiet.rowcount, "removed": removed.rowcount}


def as_item(row) -> dict:
    """A finding as a route answers it; every figure is the stored one or a quotient of two stored ones."""
    earlier = row.support - row.recent
    return {
        "id": str(row.id), "kind": row.kind, "subject": row.subject,
        "support": row.support, "period_days": row.period_days,
        "frequency_per_day": round(row.support / row.period_days, 3) if row.period_days else None,
        "recent": row.recent, "earlier": earlier,
        "growth_rate": round(row.recent / earlier, 2) if earlier else None,
        "trend": row.trend, "confidence": row.confidence,
        "evidence": row.evidence or {}, "details": row.details or {},
        "first_seen": row.first_seen.isoformat() if row.first_seen else None,
        "last_seen": row.last_seen.isoformat() if row.last_seen else None,
        "detected_at": row.detected_at.isoformat() if row.detected_at else None,
    }


def listing(kind: str | None = None, trend: str | None = None, min_frequency: float | None = None,
            min_growth_rate: float | None = None, limit: int = 100):
    """The findings, ranked: what the latest detection found first, then by how often."""
    where = []
    if kind:
        where.append(PatternFinding.kind == kind)
    if trend:
        where.append(PatternFinding.trend == trend)
    if min_frequency is not None:
        # The cast names the type of the number: beside an integer column PostgreSQL would read it as an integer.
        where.append(PatternFinding.support >= cast(min_frequency, Float) * PatternFinding.period_days)
    if min_growth_rate is not None:
        # recent against earlier (support - recent); a finding with no earlier event passes at any rate
        where += [PatternFinding.trend != QUIET,
                  PatternFinding.recent >= cast(min_growth_rate, Float) * (PatternFinding.support - PatternFinding.recent)]
    return (
        select(PatternFinding).where(*where)
        .order_by((PatternFinding.trend == QUIET).asc(), PatternFinding.support.desc(), PatternFinding.last_seen.desc())
        .limit(max(1, min(int(limit), LIST_LIMIT)))
    )


async def listed(db, **filters) -> dict:
    """The answer of the list route: the ranked findings and what the whole store holds, by kind and by trend."""
    rows = (await db.execute(listing(**filters))).scalars().all()
    counts = (await db.execute(
        select(PatternFinding.kind, PatternFinding.trend, func.count()).group_by(PatternFinding.kind, PatternFinding.trend)
    )).all()
    last = (await db.execute(select(func.max(PatternFinding.detected_at)))).scalar()
    by_kind: dict[str, int] = {}
    by_trend: dict[str, int] = {}
    for kind, trend, number in counts:
        by_kind[kind] = by_kind.get(kind, 0) + number
        by_trend[trend] = by_trend.get(trend, 0) + number
    return {
        "items": [as_item(row) for row in rows], "total": len(rows), "in_store": sum(by_kind.values()),
        "by_kind": by_kind, "by_trend": by_trend,
        "last_detected_at": last.isoformat() if last else None,
        "period_days": PERIOD_DAYS, "min_support": MIN_SUPPORT, "kinds": KINDS, "trends": TRENDS,
    }
