"""
Lessons Learned endpoints — error recovery system (S5-02).
"""

import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from aria_engine import runs as engine_runs
from aria_models import workspace as workspace_catalog
from db.models import EngineRun, LessonLearned, SkillInvocation
from deps import get_db
from pagination import paginate_query, build_paginated_response
from schemas.requests import CreateLesson, UpdateLesson

router = APIRouter(tags=["Lessons"])
logger = logging.getLogger("aria.api.lessons")


# ── Known error patterns — seeded on first POST /lessons/seed ──────────────

_KNOWN_PATTERNS = [
    {"error_pattern": "api_429_rate_limit", "error_type": "rate_limit",
     "resolution": "Wait 60s, retry with different model via model_switcher"},
    {"error_pattern": "litellm_timeout", "error_type": "timeout",
     "resolution": "Downgrade to faster local model, reduce max_tokens"},
    {"error_pattern": "tool_hallucinated_function", "error_type": "validation",
     "resolution": "Re-read TOOLS.md, use only documented tool names"},
    {"error_pattern": "db_connection_refused", "error_type": "connection",
     "resolution": "Check aria-db container health, wait 10s and retry"},
    {"error_pattern": "embedding_model_unavailable", "error_type": "model",
     "resolution": "Fallback to keyword search instead of semantic search"},
]

_UNRESOLVED_RESOLUTION = "unresolved — needs investigation"
_DERIVED_UNRESOLVED_PREFIX = "no resolution recorded yet."


@router.post("/lessons")
async def record_lesson(body: CreateLesson, db: AsyncSession = Depends(get_db)):
    """Record a new lesson or increment occurrence of existing one."""
    existing = await db.execute(
        select(LessonLearned).where(LessonLearned.error_pattern == body.error_pattern)
    )
    found = existing.scalar_one_or_none()

    if found:
        found.occurrences += 1
        found.last_occurred = func.now()
        if body.resolution:
            found.resolution = body.resolution
        await db.commit()
        return {"updated": True, "occurrences": found.occurrences, "id": str(found.id)}

    new_lesson = LessonLearned(
        error_pattern=body.error_pattern,
        error_type=body.error_type,
        resolution=body.resolution or "unresolved — needs investigation",
        skill_name=body.skill_name,
        context=body.context,
        resolution_code=body.resolution_code,
        effectiveness=body.effectiveness,
    )
    db.add(new_lesson)
    await db.commit()
    await db.refresh(new_lesson)
    return {"created": True, "id": str(new_lesson.id)}


@router.get("/lessons/check")
async def check_known_errors(
    error_type: str = None,
    skill_name: str = None,
    error_message: str = None,
    db: AsyncSession = Depends(get_db),
):
    """Return up to five matching lessons that have a recorded resolution."""
    stmt = select(LessonLearned)
    if error_type:
        stmt = stmt.where(LessonLearned.error_type == error_type)
    if skill_name:
        stmt = stmt.where(LessonLearned.skill_name == skill_name)
    normalized_resolution = func.lower(func.trim(LessonLearned.resolution))
    stmt = stmt.where(
        normalized_resolution != "",
        normalized_resolution != _UNRESOLVED_RESOLUTION,
        normalized_resolution.notlike(f"{_DERIVED_UNRESOLVED_PREFIX}%"),
    )
    stmt = stmt.order_by(LessonLearned.effectiveness.desc()).limit(5)

    result = await db.execute(stmt)
    lessons = result.scalars().all()
    return {
        "lessons": [l.to_dict() for l in lessons],
        "has_resolution": len(lessons) > 0,
    }


@router.get("/lessons")
async def list_lessons(
    page: int = 1,
    per_page: int = 25,
    db: AsyncSession = Depends(get_db),
):
    """List all lessons learned, most recent first."""
    base = select(LessonLearned).order_by(LessonLearned.last_occurred.desc())
    total = (await db.execute(select(func.count(LessonLearned.id)))).scalar() or 0
    stmt, _ = paginate_query(base, page, per_page)
    result = await db.execute(stmt)
    items = [l.to_dict() for l in result.scalars().all()]
    return build_paginated_response(items, total, page, per_page)


@router.post("/lessons/seed")
async def seed_lessons(db: AsyncSession = Depends(get_db)):
    """Seed known error patterns (idempotent)."""
    created = 0
    for pattern in _KNOWN_PATTERNS:
        stmt = pg_insert(LessonLearned).values(**pattern).on_conflict_do_nothing(
            constraint="uq_lesson_pattern"
        )
        result = await db.execute(stmt)
        created += max(0, result.rowcount)
    await db.commit()
    return {"seeded": created, "total": len(_KNOWN_PATTERNS)}


# ── Lessons derived from stored events (S-275) ─────────────────────────────
# Counted, not written by a model: a failure that repeats in the stored events becomes one row
# of lessons_learned that names the events it comes from (context.events, B-135). No new store:
# a derived row is a lesson like any other and is removed the same way, by DELETE /lessons/{id};
# nothing expires it. Its error_type is one of the two below, never the type of the error, so
# GET /lessons/check answers what it answered before.

_DERIVE = workspace_catalog.value("lessons", "derive")
DERIVED = "derived:"
REPEATED_TOOL_FAILURE = "repeated_tool_failure"
REPEATED_JOB_FAILURE = "repeated_job_failure"
UNRESOLVED = "No resolution recorded yet."


def _event_groups(invocations, runs) -> dict[str, dict]:
    """Failed events by what failed: the lesson's error_pattern -> what it is and its events, newest first."""
    groups: dict[str, dict] = {}
    for call in invocations:
        kind = call.error_type or "error"
        group = groups.setdefault(f"{DERIVED}tool:{call.skill_name}.{call.tool_name}:{kind}"[:200], {
            "error_type": REPEATED_TOOL_FAILURE, "skill_name": call.skill_name, "event_error": kind,
            "what": f"calls of {call.skill_name}__{call.tool_name} ({kind})",
            "table": SkillInvocation.__table__.fullname, "events": [],
        })
        group["events"].append((str(call.id), call.created_at))
    for run in runs:
        group = groups.setdefault(f"{DERIVED}job:{run.job_id}"[:200], {
            "error_type": REPEATED_JOB_FAILURE, "skill_name": None, "event_error": engine_runs.FAILED,
            "what": f"runs of the job {run.job_id}",
            "table": EngineRun.__table__.fullname, "events": [],
        })
        group["events"].append((str(run.id), run.started_at))
    return groups


def _derived(group: dict, known) -> dict | None:
    """What a group of failed events adds to its lesson; None when it adds nothing.

    An event is counted once: only events after the last one the lesson counted are new. Without
    a lesson, fewer than ``min_events`` of them are no lesson yet.
    """
    before = ((known.context or {}).get("events") or {}) if known is not None else {}
    counted_until = datetime.fromisoformat(before["last"]) if before.get("last") else None
    new = [event for event in group["events"] if counted_until is None or event[1] > counted_until]
    if not new or (known is None and len(new) < _DERIVE["min_events"]):
        return None
    count = int(before.get("count") or 0) + len(new)
    first = before.get("first") or min(when for _, when in new).isoformat()
    last = max(when for _, when in new)
    return {
        "new_events": len(new), "last": last,
        "events": {
            "table": group["table"], "error": group["event_error"], "count": count, "first": first,
            "last": last.isoformat(),
            "ids": ([ident for ident, _ in new] + list(before.get("ids") or []))[:_DERIVE["event_ids"]],
        },
        "resolution": (
            f"{UNRESOLVED} Derived from {count} failed {group['what']} between {first[:10]} and "
            f"{last.date().isoformat()}; context.events names them."
        ),
    }


@router.post("/lessons/derive")
async def derive_lessons(
    days: int | None = Query(None, ge=1, description="Length of the period in days, ending now."),
    db: AsyncSession = Depends(get_db),
):
    """Store the failures that repeat in the stored events of the period as lessons. No model call.

    Sources: failed tool calls (skill_invocations) and failed runs of scheduled jobs (runs). Each
    lesson names its events in ``context.events``; calling this again counts no event twice, and a
    resolution somebody recorded is kept.
    """
    days = min(days or _DERIVE["default_days"], _DERIVE["max_days"])
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    invocations = (await db.execute(
        select(SkillInvocation).where(SkillInvocation.success.is_(False), SkillInvocation.created_at >= since)
        .order_by(SkillInvocation.created_at.desc()).limit(_DERIVE["max_events"])
    )).scalars().all()
    runs = (await db.execute(
        select(EngineRun).where(EngineRun.kind == engine_runs.CRON, EngineRun.outcome == engine_runs.FAILED,
                                EngineRun.started_at >= since)
        .order_by(EngineRun.started_at.desc()).limit(_DERIVE["max_events"])
    )).scalars().all()
    groups = _event_groups(invocations, runs)
    known = {}
    if groups:
        found = await db.execute(select(LessonLearned).where(LessonLearned.error_pattern.in_(list(groups))))
        known = {lesson.error_pattern: lesson for lesson in found.scalars().all()}

    lessons: list[dict] = []
    largest = sorted(groups.items(), key=lambda item: len(item[1]["events"]), reverse=True)
    for pattern, group in largest[:_DERIVE["max_lessons"]]:
        row = known.get(pattern)
        derived = _derived(group, row)
        if derived is None:
            continue
        context = {**((row.context or {}) if row is not None else {}),
                   "derived": True, "derived_at": now.isoformat(), "events": derived["events"]}
        if row is None:
            row = LessonLearned(
                error_pattern=pattern, error_type=group["error_type"], skill_name=group["skill_name"],
                resolution=derived["resolution"], context=context, occurrences=derived["new_events"],
                last_occurred=derived["last"], effectiveness=0.0,
            )
            db.add(row)
        else:
            row.context = context
            row.occurrences = (row.occurrences or 0) + derived["new_events"]
            row.last_occurred = derived["last"]
            if (row.resolution or "").startswith(UNRESOLVED):
                row.resolution = derived["resolution"]
        lessons.append({
            "error_pattern": pattern, "error_type": row.error_type, "skill_name": row.skill_name,
            "occurrences": row.occurrences, "new_events": derived["new_events"],
            "created": pattern not in known, "resolution": row.resolution, "events": derived["events"],
        })
    await db.commit()
    return {
        "period": {"days": days, "since": since.isoformat(), "until": now.isoformat()},
        "events_read": {"failed_tool_calls": len(invocations), "failed_job_runs": len(runs)},
        "lessons": lessons,
        "created": sum(1 for lesson in lessons if lesson["created"]),
        "updated": sum(1 for lesson in lessons if not lesson["created"]),
        "note": (
            f"Counted by the API from stored events, without a model. A failure becomes a lesson at "
            f"{_DERIVE['min_events']} events in the period; an event is counted once."
        ),
    }


_NO_SKILL = {REPEATED_JOB_FAILURE: "scheduled jobs"}


def _resolved(lesson) -> bool:
    text = (lesson.resolution or "").strip()
    return bool(text) and not text.startswith(UNRESOLVED) and "unresolved" not in text.lower()


def _readable(lesson) -> str:
    """The failure in words: 'write_artifact: TypeError', 'job work_cycle', or the pattern as it is."""
    kind, _, rest = (lesson.error_pattern or "").removeprefix(DERIVED).partition(":")
    if lesson.error_type == REPEATED_JOB_FAILURE:
        return f"job {rest}"
    if lesson.error_type == REPEATED_TOOL_FAILURE:
        tool, _, error = rest.partition(":")
        return f"{tool.rsplit('.', 1)[-1].rsplit('__', 1)[-1]}: {error}"
    return lesson.error_pattern or ""


@router.get("/lessons/dashboard")
async def get_lessons_dashboard(db: AsyncSession = Depends(get_db)):
    """What failed, how often, and whether a fix is written down. Whether a fix helped is not measured, so nothing says it."""
    stmt = select(LessonLearned).order_by(LessonLearned.occurrences.desc()).limit(500)
    result = await db.execute(stmt)
    lessons = result.scalars().all()

    nodes: list[dict] = []
    edges: list[dict] = []
    skill_set: set = set()
    error_type_set: set = set()

    for ll in lessons:
        lesson_id = f"lesson_{ll.id}"
        nodes.append({
            "id": lesson_id,
            "label": _readable(ll)[:40],
            "type": "lesson",
            "occurrences": ll.occurrences,
            "resolved": _resolved(ll),
            "resolution": ll.resolution,
        })
        skill = ll.skill_name or _NO_SKILL.get(ll.error_type, "general")
        if skill not in skill_set:
            nodes.append({"id": f"skill_{skill}", "label": skill, "type": "skill"})
            skill_set.add(skill)
        edges.append({"from": f"skill_{skill}", "to": lesson_id, "type": "produces"})

        etype = ll.error_type or "generic"
        if etype not in error_type_set:
            nodes.append({"id": f"etype_{etype}", "label": etype, "type": "error_type"})
            error_type_set.add(etype)
        edges.append({"from": lesson_id, "to": f"etype_{etype}", "type": "classified_as"})

    total = len(lessons)
    total_occ = sum(ll.occurrences for ll in lessons)

    top_patterns = [
        {
            "pattern": ll.error_pattern,
            "name": _readable(ll),
            "skill": ll.skill_name,
            "occurrences": ll.occurrences,
            "resolved": _resolved(ll),
        }
        for ll in lessons[:15]
    ]

    skill_stats: dict = {}
    for ll in lessons:
        found = skill_stats.setdefault(ll.skill_name or _NO_SKILL.get(ll.error_type, "general"),
                                       {"count": 0, "total_occ": 0, "resolved": 0})
        found["count"] += 1
        found["total_occ"] += ll.occurrences
        found["resolved"] += _resolved(ll)

    return {
        "graph": {"nodes": nodes, "edges": edges},
        "stats": {
            "total_lessons": total,
            "with_resolution": sum(_resolved(ll) for ll in lessons),
            "total_occurrences": total_occ,
        },
        "top_patterns": top_patterns,
        "skill_breakdown": skill_stats,
    }


@router.delete("/lessons/{lesson_id}")
async def delete_lesson(lesson_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(LessonLearned).where(LessonLearned.id == lesson_id))
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Lesson not found")
    await db.delete(row)
    await db.commit()
    return {"deleted": True, "id": lesson_id}


@router.patch("/lessons/{lesson_id}")
async def update_lesson(lesson_id: str, body: UpdateLesson, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(LessonLearned).where(LessonLearned.id == lesson_id))
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Lesson not found")
    updates = body.model_dump(exclude_unset=True)
    for key, value in updates.items():
        setattr(row, key, value)
    await db.commit()
    await db.refresh(row)
    return row.to_dict()
