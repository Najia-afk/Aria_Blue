"""S-15S: a refusal of a guard is one row of aria_data.security_events.

``record`` is called by a guard after it has decided, on the path that refuses. It is a plain
function: it puts the write on the running loop and returns. It never raises, the guard's answer
never waits for the write, and a write that fails is logged and dropped.

One row for the same guard, agent and reason in SAME_REFUSAL_SECONDS; the row carries the count
(details.count). A guard that refuses for a whole day (the allowance) passes ``period=DAY``: one
row for that day. The preview is a sentence the server wrote about the refusal, at most
PREVIEW_CHARS characters: no argument of a tool, no message, no header value; a bearer value or a
long opaque run is cut out of it.

No store of its own. What removes the rows: DELETE /security-events/{id}.
"""
from __future__ import annotations

import asyncio
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

logger = logging.getLogger("aria.engine.guard_events")

SAME_REFUSAL_SECONDS = 600
PREVIEW_CHARS = 200
DAY = "day"
LEVEL = "LOW"
# The guards, by the name their rows carry in threat_type, and the line the page shows for each.
GUARDS: dict[str, str] = {
    "chat_screening": "Chat screening: a message blocked by a pattern",
    "consent_gate": "Consent gate: a high-impact tool call held for the operator",
    "signed_identity": "Signed identity: a caller signature that was not accepted",
    "isolated_session": "A turn opening or driving a session of an isolated agent or of no agent",
    "allowance": "Allowance at the gateway: a request kept back",
    "memory_scope": "Memory scopes: a write of a refused class, a read of a withheld row",
    "hand_on": "Work handed on further than the chain of its task may go",
    "private_session": "Private session: opened on a turn, archived, or continued after its end",
    "memory_path": "Artifact path outside aria_memories/, or an operator-controlled file",
    "schema_step": "Schema step refused at start-up",
}
# A guard that wrote events before this module: its rows are the blocked rows of its source.
BY_SOURCE: dict[str, str] = {"chat_screening": "engine_chat"}

_SECRET = re.compile(r"(?i)bearer\s+\S+|\b(?:sk|pk|ghp|gho|xox[a-z])[-_][\w-]{8,}|[A-Za-z0-9_\-+/=]{32,}")
# Refusals waiting for the write of their key: one write runs for a key at a time.
_pending: dict[tuple[str, str, str, str], int] = {}
_tasks: set[asyncio.Task] = set()


def clean_preview(text: Any) -> str:
    return _SECRET.sub("[withheld]", " ".join(str(text or "").split()))[:PREVIEW_CHARS]


def record(guard: str, reason: str, preview: str = "", *, source: str = "api",
           agent: str | None = None, request: Any = None, period: str = "") -> None:
    """Note that ``guard`` refused, for ``reason`` (a short name the server chose). Never raises.

    ``agent``: the agent refused; else the one ``request`` names (as sent: a name, not a proof);
    else the agent of the running turn.
    """
    try:
        _record(guard, reason, preview, source, agent, request, period)
    except Exception as exc:
        logger.warning("Guard event not recorded (%s): %s", guard, type(exc).__name__)


def _record(guard, reason, preview, source, agent, request, period) -> None:
    loop = asyncio.get_running_loop()
    key = (str(guard)[:100], _agent(agent, request), str(reason)[:100], _period(period))
    waiting = key in _pending
    _pending[key] = _pending.get(key, 0) + 1
    if waiting:
        return
    try:
        task = loop.create_task(_drain(key, str(source)[:100], clean_preview(preview)))
    except Exception:
        _pending.pop(key, None)
        raise
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


def _agent(agent: Any, request: Any) -> str:
    if agent is None and request is not None:
        from aria_skills.turn_identity import AGENT_HEADER

        agent = request.headers.get(AGENT_HEADER)
    if agent is None:
        from aria_skills.turn_identity import acting_agent

        agent = acting_agent()
    return str(agent or "").strip()[:100]


def _period(period: str) -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d") if period == DAY else str(period or "")[:40]


async def _drain(key: tuple[str, str, str, str], source: str, preview: str) -> None:
    """Write what waits for ``key``, until nothing does. A failure is logged and what waited is dropped."""
    try:
        while count := _pending.get(key, 0):
            _pending[key] = 0
            await _write(*key, source, preview, count)
    except Exception as exc:
        logger.warning("Guard event not written (%s): %s", key[0], type(exc).__name__)
    finally:
        _pending.pop(key, None)


def _session_factory():
    from db.session import AsyncSessionLocal

    return AsyncSessionLocal


async def _write(guard: str, agent: str, reason: str, period: str, source: str, preview: str, count: int) -> None:
    """Add ``count`` to the row of this guard, agent and reason in the window or the period, or insert it."""
    from sqlalchemy import select, text

    from db.models import SecurityEvent

    now = datetime.now(timezone.utc)
    details = SecurityEvent.details
    same = [
        SecurityEvent.threat_type == guard, details["agent"].astext == agent, details["reason"].astext == reason,
        details["period"].astext == period if period
        else SecurityEvent.created_at > now - timedelta(seconds=SAME_REFUSAL_SECONDS),
    ]
    async with _session_factory()() as db:
        # Two processes that refuse the same thing at once still make one row.
        await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": "|".join((guard, agent, reason))})
        row = (await db.execute(
            select(SecurityEvent).where(*same).order_by(SecurityEvent.created_at.desc()).limit(1)
        )).scalar_one_or_none()
        if row is None:
            db.add(SecurityEvent(
                id=uuid.uuid4(), threat_level=LEVEL, threat_type=guard, threat_patterns=[reason],
                input_preview=preview, source=source, user_id=agent or None, blocked=True,
                details={"guard": guard, "agent": agent, "reason": reason, "count": count,
                         **({"period": period} if period else {})},
            ))
        else:
            held = row.details if isinstance(row.details, dict) else {}
            row.details = {**held, "count": int(held.get("count") or 1) + count, "last_at": now.isoformat()}
        await db.commit()
