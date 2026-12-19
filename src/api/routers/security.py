"""
Security events endpoints — CRUD + stats.
"""

import json as json_lib
import logging
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import Integer, and_, case, cast, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from aria_engine import guard_events
from db.models import SecurityEvent
from deps import TEST_WRITE_SOURCES, get_db, refuse_test_write
from pagination import paginate_query, build_paginated_response
from schemas.requests import CreateSecurityEvent as CreateSecurityEventBody

router = APIRouter(tags=["Security"])
logger = logging.getLogger("aria.api.security")

# S-15S.3: the sources of test rows, in lower case. A POST that names one is answered 422 and
# stores nothing; security_events_cleanup.py exports and then deletes the rows that carry one.
TEST_SOURCES = TEST_WRITE_SOURCES | {"integration-suite", "integration_suite"}
TEST_SOURCE_REFUSED = "Write refused, nothing was stored: source '{source}' is a source of tests."


def is_test_source(source: str | None) -> bool:
    return (source or "").strip().lower() in TEST_SOURCES


def _parse_jsonb(val, default):
    if val is None:
        return default
    if isinstance(val, str):
        try:
            return json_lib.loads(val)
        except (json_lib.JSONDecodeError, TypeError):
            return default
    return val


def _guard_rows(guard: str, events=None):
    """The rows of one guard (aria_engine/guard_events.py): by its name, or the blocked rows of its source.
    ``events``: the model of the stored events when a reader of another module (the flow) brings its own."""
    events = SecurityEvent if events is None else events
    source = guard_events.BY_SOURCE.get(guard)
    if source:
        return and_(events.source == source, events.blocked == True)  # noqa: E712
    return events.threat_type == guard


def _refusals(events=None):
    """How many refusals one row stands for: the count the helper wrote on its own row, else one."""
    events = SecurityEvent if events is None else events
    return case(
        (events.details["guard"].astext == events.threat_type,
         cast(events.details["count"].astext, Integer)),
        else_=1,
    )


def _latest(created, counted_again: str | None) -> str | None:
    """When a guard last refused: its newest row, or the last time a row's count was raised."""
    stamps = [stamp for stamp in (created.isoformat() if created else None, counted_again) if stamp]
    try:
        return max(stamps, key=datetime.fromisoformat) if stamps else None
    except ValueError:
        return created.isoformat() if created else None


@router.get("/security-events/guards")
async def api_security_guards(db: AsyncSession = Depends(get_db)):
    """S-15S.4: one line for each guard: its last refusal and its refusals in 24 hours and in 7 days.

    A row the helper wrote carries the count of the same refusal (details.count) and counts in the
    window its row began in; any other row is one refusal. A guard without a row answers null.
    """
    now = datetime.now(timezone.utc)
    refusals = _refusals()

    def within(**age):
        return func.coalesce(func.sum(refusals).filter(SecurityEvent.created_at > now - timedelta(**age)), 0)

    guards = []
    for guard, label in guard_events.GUARDS.items():
        created, counted_again, day, week = (await db.execute(
            select(func.max(SecurityEvent.created_at), func.max(SecurityEvent.details["last_at"].astext),
                   within(hours=24), within(days=7)).where(_guard_rows(guard))
        )).one()
        guards.append({"guard": guard, "label": label, "last_refusal": _latest(created, counted_again),
                       "last_24h": int(day or 0), "last_7d": int(week or 0)})
    return {"guards": guards, "same_refusal_seconds": guard_events.SAME_REFUSAL_SECONDS}


@router.get("/security-events")
async def api_security_events(
    page: int = 1,
    limit: int = 25,
    threat_level: str | None = None,
    blocked_only: bool = False,
    guard: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    base = select(SecurityEvent).order_by(SecurityEvent.created_at.desc())
    if guard:
        if guard not in guard_events.GUARDS:
            raise HTTPException(422, f"Unknown guard '{guard}'. The guards: {', '.join(guard_events.GUARDS)}.")
        base = base.where(_guard_rows(guard))
    if threat_level:
        base = base.where(SecurityEvent.threat_level == threat_level.upper())
    if blocked_only:
        base = base.where(SecurityEvent.blocked == True)  # noqa: E712

    count_stmt = select(func.count()).select_from(base.subquery())
    total = (await db.execute(count_stmt)).scalar() or 0

    stmt, _ = paginate_query(base, page, limit)
    items = [
        {
            "id": str(e.id),
            "threat_level": e.threat_level,
            "threat_type": e.threat_type,
            "threat_patterns": _parse_jsonb(e.threat_patterns, []),
            "input_preview": e.input_preview,
            "source": e.source,
            "user_id": e.user_id,
            "blocked": e.blocked,
            "details": _parse_jsonb(e.details, {}),
            "created_at": e.created_at.isoformat() if e.created_at else None,
        }
        for e in (await db.execute(stmt)).scalars().all()
    ]
    return build_paginated_response(items, total, page, limit)


@router.post("/security-events")
async def create_security_event(
    body: CreateSecurityEventBody, request: Request = None, db: AsyncSession = Depends(get_db),
):
    if request is not None:
        refuse_test_write(request)
    if is_test_source(body.source):
        raise HTTPException(422, TEST_SOURCE_REFUSED.format(source=body.source))
    input_preview = body.input_preview or ""
    if input_preview and len(input_preview) > 500:
        input_preview = input_preview[:500] + "..."
    event = SecurityEvent(
        id=uuid.uuid4(),
        threat_level=body.threat_level,
        threat_type=body.threat_type,
        threat_patterns=body.threat_patterns,
        input_preview=input_preview,
        source=body.source,
        user_id=body.user_id,
        blocked=body.blocked,
        details=body.details,
    )
    db.add(event)
    await db.commit()
    return {"id": str(event.id), "created": True}


@router.get("/security-events/stats")
async def api_security_stats(db: AsyncSession = Depends(get_db)):
    total = (await db.execute(select(func.count(SecurityEvent.id)))).scalar() or 0
    blocked = (
        await db.execute(
            select(func.count(SecurityEvent.id)).where(SecurityEvent.blocked == True)  # noqa: E712
        )
    ).scalar() or 0

    by_level_result = await db.execute(
        select(SecurityEvent.threat_level, func.count(SecurityEvent.id))
        .group_by(SecurityEvent.threat_level)
        .order_by(func.count(SecurityEvent.id).desc())
    )
    by_type_result = await db.execute(
        select(SecurityEvent.threat_type, func.count(SecurityEvent.id))
        .group_by(SecurityEvent.threat_type)
        .order_by(func.count(SecurityEvent.id).desc())
        .limit(10)
    )
    recent = (  # noqa: E712
        await db.execute(
            select(func.count(SecurityEvent.id)).where(
                SecurityEvent.created_at > text("NOW() - INTERVAL '24 hours'")
            )
        )
    ).scalar() or 0

    return {
        "total_events": total,
        "blocked_count": blocked,
        "last_24h": recent,
        "by_level": {r[0]: r[1] for r in by_level_result.all()},
        "by_type": {r[0]: r[1] for r in by_type_result.all()},
    }


@router.delete("/security-events/{event_id}")
async def delete_security_event(event_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(SecurityEvent).where(SecurityEvent.id == event_id))
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Security event not found")
    await db.delete(row)
    await db.commit()
    return {"deleted": True, "id": event_id}
