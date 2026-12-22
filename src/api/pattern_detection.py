"""Pattern detection (package 15-P): what recurs in what happened.

Read here because a skill reads no table: the tickets and their events, the runs of scheduled
jobs, the tool calls, and the subjects of the memories. A detector counts the events of one
subject in the last PERIOD_DAYS; MIN_SUPPORT of them make a finding. Its confidence comes from
that number and its trend from the two halves of the period. The findings go to the store
(pattern_findings.py) and never to semantic memory.

  ticket_blocked         ticket events into a blocked state, by kind of ticket
  ticket_reopened        ticket events from a closed state to an open one, by kind of ticket
  ticket_title_repeated  tickets made in the period under a title another of them has
  job_failure            failed runs of a scheduled job, by job and error
  tool_failure           failed tool calls, by tool and agent
  knowledge_gap          calls of a search or read tool that answered no rows, by tool and agent
  topic_recurrence       memories that name a subject; the words of the job names and of the
                         activity actions are left out, read from the stored jobs and activities

A private ticket is not read, nor a memory that agent work does not receive. Run rows are only read here (aria_engine/runs.py writes them).
"""
from __future__ import annotations

import os
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

import pattern_findings as store
from aria_engine import memory_scope, runs as engine_runs
from aria_engine.memory_v2 import RETIRED_SPACE
from aria_engine.tickets import catalog
from db.models import ActivityLog, EngineCronJob, EngineRun, SemanticMemory, SkillInvocation, Ticket, TicketEvent
from pattern_findings import (
    EVIDENCE_IDS, FALLING, FORMER_CATEGORY, JOB_FAILURE, KINDS, KNOWLEDGE_GAP, MIN_SUPPORT, NEW, PERIOD_DAYS, RISING,
    STEADY, SUBJECT_CHARS, TICKET_BLOCKED, TICKET_REOPENED, TITLE_REPEATED, TOOL_FAILURE, TOPIC,
)

# Rows read per source, the newest first; a source that reached it says so in the answer.
READ_LIMIT = max(1, int(os.getenv("PATTERN_READ_LIMIT", "5000")))
MEMORY_READ_LIMIT = max(1, int(os.getenv("PATTERN_MEMORY_READ_LIMIT", "1000")))
TOPIC_FINDINGS = 20       # the most frequent subjects of the memories that one detection keeps
TITLE_MIN_SUPPORT = 2     # a title made twice is a title made again
RISING_RATIO = 1.5        # one half of the period against the other, for rising and falling
SIGNATURE_CHARS = 120
UNKNOWN = "unknown"
# The keys of a finding's evidence: where the ids it holds are rows.
TICKETS, RUNS, CALLS, MEMORIES = "tickets", "runs", "calls", "memories"
# What differs between two occurrences of one error: ids and numbers.
_VARIABLE = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|\b[0-9a-f]{12,}\b|\d+", re.IGNORECASE)


# ── From events to findings ──────────────────────────────────────────────────

def trend_of(recent: int, earlier: int) -> str:
    """The later half of the period against the earlier half."""
    if not earlier:
        return NEW
    if recent >= earlier * RISING_RATIO:
        return RISING
    return FALLING if earlier >= recent * RISING_RATIO else STEADY


def confidence_of(support: int) -> float:
    """From the support alone: one half at the support that makes a finding, nearer to one with every event more."""
    return round(support / (support + MIN_SUPPORT), 3)


def _aware(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def findings_of(kind: str, seen, now: datetime, min_support: int = MIN_SUPPORT) -> list[dict]:
    """The findings of one kind. ``seen`` holds one (subject, time, evidence key, id) per event of the period."""
    since, half = now - timedelta(days=PERIOD_DAYS), now - timedelta(days=PERIOD_DAYS / 2)
    events: dict[str, list] = defaultdict(list)
    for subject, at, source, ref in seen:
        if at is not None and _aware(at) >= since:
            events[str(subject)[:SUBJECT_CHARS]].append((_aware(at), source, str(ref)))
    found = []
    for subject, group in events.items():
        if len(group) < min_support:
            continue
        group.sort(reverse=True)
        recent = sum(at >= half for at, _, _ in group)
        evidence: dict[str, list] = {}
        for _, source, ref in group:
            ids = evidence.setdefault(source, [])
            if ref not in ids and len(ids) < EVIDENCE_IDS:
                ids.append(ref)
        found.append({
            "kind": kind, "subject": subject, "support": len(group), "recent": recent, "period_days": PERIOD_DAYS,
            "trend": trend_of(recent, len(group) - recent), "confidence": confidence_of(len(group)),
            "evidence": evidence, "details": {"distinct": len({ref for _, _, ref in group})},
            "first_seen": group[-1][0], "last_seen": group[0][0],
        })
    return found


def ticket_findings(events, tickets, now: datetime) -> list[dict]:
    """``events``: (ticket id, kind, state left, state entered, time); ``tickets``: (ticket id, title, time)."""
    states = catalog.load_catalog()["states"]
    blocked = {name for name, entry in states.items() if entry.get("needs") == "block_kind"}
    open_states = {name for name, entry in states.items() if entry.get("open")}
    closed = set(states) - open_states
    into_block = [(kind, at, TICKETS, ticket) for ticket, kind, left, entered, at in events
                  if entered in blocked and left not in blocked]
    reopened = [(kind, at, TICKETS, ticket) for ticket, kind, left, entered, at in events
                if left in closed and entered in open_states]
    titles = [(" ".join(title.lower().split()), at, TICKETS, ticket) for ticket, title, at in tickets if (title or "").strip()]
    return (findings_of(TICKET_BLOCKED, into_block, now) + findings_of(TICKET_REOPENED, reopened, now)
            + findings_of(TITLE_REPEATED, titles, now, TITLE_MIN_SUPPORT))


def signature(error: str | None) -> str:
    """An error text without what differs from one occurrence to the next."""
    return " ".join(_VARIABLE.sub("#", error or "no error text").split())[:SIGNATURE_CHARS]


def job_findings(failed, now: datetime) -> list[dict]:
    """``failed``: (run id, job id, error, time) of the failed runs of scheduled jobs."""
    found = findings_of(JOB_FAILURE, [(f"{job or UNKNOWN}: {signature(error)}", at, RUNS, run)
                                      for run, job, error, at in failed], now)
    jobs = {f"{job or UNKNOWN}: {signature(error)}"[:SUBJECT_CHARS]: job for _, job, error, _ in failed}
    for finding in found:
        finding["details"]["job_id"] = jobs.get(finding["subject"])
    return found


def _tool(skill: str, tool: str, agent: str | None) -> str:
    name = tool if tool.startswith(f"{skill}__") else f"{skill}__{tool}"
    return f"{name} by {agent or UNKNOWN}"[:SUBJECT_CHARS]


def call_findings(failed, empty, totals, now: datetime) -> list[dict]:
    """``failed`` and ``empty``: (call id, skill, tool, agent, error type, time); ``totals``: (skill, tool, agent, calls)."""
    calls = {_tool(skill, tool, agent): number for skill, tool, agent, number in totals}
    errors: dict[str, Counter] = defaultdict(Counter)
    for _, skill, tool, agent, error, _ in failed:
        errors[_tool(skill, tool, agent)][error or UNKNOWN] += 1
    found = []
    for kind, rows in ((TOOL_FAILURE, failed), (KNOWLEDGE_GAP, empty)):
        for finding in findings_of(kind, [(_tool(skill, tool, agent), at, CALLS, call)
                                          for call, skill, tool, agent, _, at in rows], now):
            finding["details"]["calls_in_period"] = calls.get(finding["subject"])
            if kind == TOOL_FAILURE:
                finding["details"]["error_types"] = dict(errors[finding["subject"]])
            found.append(finding)
    return found


def words_of(names) -> frozenset[str]:
    """The words of names as they are stored: each name whole and each of its parts, in lower case."""
    words: set[str] = set()
    for name in names:
        parts = re.findall(r"[a-z0-9]+", (name or "").lower())
        words.update(["_".join(parts), *parts])
    return frozenset(word for word in words if word)


def topic_findings(memories: list, leave_out: frozenset, now: datetime) -> tuple[list[dict], int]:
    """The subjects that recur in ``memories`` (dicts), and how many memories were read for them.

    A memory counts once per subject. A finding of the old detection and a reference example are
    no observations; a subject that is one of the words of ``leave_out`` is no subject.
    """
    from aria_skills.pattern_recognition import DERIVED_CATEGORIES, MemoryItem, TopicExtractor

    items = []
    for memory in memories:
        try:
            item = MemoryItem.from_dict(memory)
        except (AttributeError, TypeError, ValueError):
            continue
        if item.category not in DERIVED_CATEGORIES and not (item.metadata or {}).get("is_reference"):
            items.append(item)
    mentions = {(mention.topic, mention.memory_id): mention for mention in TopicExtractor().extract(items, leave_out)}
    found = findings_of(TOPIC, [(mention.topic, mention.timestamp, MEMORIES, mention.memory_id)
                                for mention in mentions.values()], now)
    found.sort(key=lambda finding: finding["support"], reverse=True)
    return found[:TOPIC_FINDINGS], len(items)


# ── What is read ─────────────────────────────────────────────────────────────

def ticket_events_read(since: datetime):
    return (
        select(Ticket.ticket_id, Ticket.kind, TicketEvent.from_state, TicketEvent.to_state, TicketEvent.created_at)
        .select_from(TicketEvent).join(Ticket, Ticket.id == TicketEvent.ticket_id)
        .where(TicketEvent.created_at >= since, TicketEvent.to_state.isnot(None),
               TicketEvent.from_state.is_distinct_from(TicketEvent.to_state), Ticket.private.is_(False))
        .order_by(TicketEvent.created_at.desc()).limit(READ_LIMIT)
    )


def tickets_read(since: datetime):
    return (
        select(Ticket.ticket_id, Ticket.title, Ticket.created_at)
        .where(Ticket.created_at >= since, Ticket.private.is_(False))
        .order_by(Ticket.created_at.desc()).limit(READ_LIMIT)
    )


def failed_runs_read(since: datetime):
    return (
        select(EngineRun.id, EngineRun.job_id, EngineRun.error, EngineRun.started_at)
        .where(EngineRun.kind == engine_runs.CRON, EngineRun.outcome == engine_runs.FAILED, EngineRun.started_at >= since)
        .order_by(EngineRun.started_at.desc()).limit(READ_LIMIT)
    )


def _calls_read(since: datetime, *where):
    return (
        select(SkillInvocation.id, SkillInvocation.skill_name, SkillInvocation.tool_name, SkillInvocation.agent_id,
               SkillInvocation.error_type, SkillInvocation.created_at)
        .where(SkillInvocation.created_at >= since, *where)
        .order_by(SkillInvocation.created_at.desc()).limit(READ_LIMIT)
    )


def failed_calls_read(since: datetime):
    return _calls_read(since, SkillInvocation.success.is_(False))


def empty_calls_read(since: datetime):
    """result_count is NULL for a call whose answer is no list: only a search or read tool holds 0."""
    return _calls_read(since, SkillInvocation.success.is_(True), SkillInvocation.result_count == 0)


def call_totals_read(since: datetime):
    tool = (SkillInvocation.skill_name, SkillInvocation.tool_name, SkillInvocation.agent_id)
    return select(*tool, func.count()).where(SkillInvocation.created_at >= since).group_by(*tool)


def memories_read(since: datetime, category: str | None, limit: int):
    where = [
        SemanticMemory.created_at >= since, SemanticMemory.category.is_distinct_from(FORMER_CATEGORY),
        # The findings are shared with every agent, so whoever asks, they are made of what agent work may read.
        memory_scope.readable(SemanticMemory, memory_scope.AGENT_WORK),
        SemanticMemory.metadata_json["embedding_space"].astext.is_distinct_from(RETIRED_SPACE),
    ]
    if category:
        where.append(SemanticMemory.category == category)
    return (
        select(SemanticMemory.id, SemanticMemory.content, SemanticMemory.category, SemanticMemory.created_at,
               SemanticMemory.metadata_json)
        .where(*where).order_by(SemanticMemory.created_at.desc()).limit(limit)
    )


async def own_words(db, since: datetime) -> frozenset[str]:
    """The words of her job names and of her activity actions, as the database holds them now."""
    jobs = (await db.execute(select(EngineCronJob.id, EngineCronJob.name))).all()
    actions = (await db.execute(select(ActivityLog.action).where(ActivityLog.created_at >= since).distinct())).all()
    return words_of([name for job in jobs for name in job] + [action for (action,) in actions])


# ── One detection ────────────────────────────────────────────────────────────

def as_pattern(finding: dict) -> dict:
    """A finding as the detect route answers it: the keys a pattern always had, and the figures behind them."""
    return {
        **finding, "type": finding["kind"],
        "frequency_per_day": round(finding["support"] / finding["period_days"], 3),
        "first_seen": finding["first_seen"].isoformat(), "last_seen": finding["last_seen"].isoformat(),
    }


async def detect(db, *, memories: list | None = None, category: str | None = None, limit: int | None = None,
                 min_confidence: float = 0.0, keep: bool = True, now: datetime | None = None) -> dict:
    """Read the four sources, answer what recurs, and with ``keep`` bring the store up to date.

    The subjects of the memories are kept only when the stored memories were read as they are:
    with ``memories``, ``category`` or ``limit`` they are answered and not kept, and the subjects
    in the store are left as they are.
    """
    now = now or datetime.now(timezone.utc)
    since, read = now - timedelta(days=PERIOD_DAYS), {}

    async def rows(name: str, statement, limit_of: int = READ_LIMIT) -> list:
        found = [tuple(row) for row in (await db.execute(statement)).all()]
        read[name] = {"rows": len(found), "reached_limit": len(found) >= limit_of}
        return found

    found = ticket_findings(await rows("ticket_events", ticket_events_read(since)), await rows("tickets", tickets_read(since)), now)
    found += job_findings(await rows("failed_runs", failed_runs_read(since)), now)
    found += call_findings(await rows("failed_calls", failed_calls_read(since)), await rows("empty_calls", empty_calls_read(since)),
                           [tuple(row) for row in (await db.execute(call_totals_read(since))).all()], now)
    as_stored = memories is None and not category and not (limit and limit > 0)
    if memories is None:
        most = min(limit, MEMORY_READ_LIMIT) if limit and limit > 0 else MEMORY_READ_LIMIT
        memories = [
            {"id": str(memory_id), "content": content or "", "category": kind or "general", "timestamp": at, "metadata": metadata or {}}
            for memory_id, content, kind, at, metadata in await rows("memories", memories_read(since, category, most), most)
        ]
    topics, analyzed = topic_findings(memories, await own_words(db, since), now)
    found += topics

    before = await store.known(db)
    shown = sorted((finding for finding in found if finding["confidence"] >= min_confidence),
                   key=lambda finding: finding["support"], reverse=True)
    new = sum((finding["kind"], finding["subject"]) not in before for finding in shown)
    answer = {
        "patterns_found": len(shown), "patterns": [as_pattern(finding) for finding in shown],
        "new_patterns": new, "persistent_patterns": len(shown) - new, "below_min_confidence": len(found) - len(shown),
        "memories_analyzed": analyzed, "period_days": PERIOD_DAYS, "min_support": MIN_SUPPORT, "read": read,
        "kinds": KINDS, "detected_at": now.isoformat(), "stored": None,
    }
    if keep:
        kinds = [kind for kind in KINDS if as_stored or kind != TOPIC]
        answer["stored"] = await store.keep(db, [finding for finding in found if finding["kind"] in kinds], kinds, now)
        answer["stored"]["subjects_of_memories_kept"] = as_stored
    return answer
