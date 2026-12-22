"""Recall policy (S-156): what a turn recalls, by session type and agent, and the log of what was sent.

memory_cache holds the two recalls (semantic memories, archived conversations) and the rule that
an isolated agent gets neither; that rule runs before this module and no setting here changes it.
For every other turn this module says which of the two run and what the query is, and writes one
row per recall into aria_engine.recall_log: ids and similarities, never text. What a policy no
longer sends stays reachable by the search tools (unified_search, backends semantic and archive).
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone

from aria_engine.memory_cache import in_savepoint
from aria_engine.runs import SCHEDULED_SESSION_TYPE

logger = logging.getLogger("aria.recall_policy")

SEMANTIC, ARCHIVE = "semantic", "archive"
# The recalls of memory_cache by the name of their function: the kind the policy and the log know.
KINDS = {"retrieve_semantic_memories": SEMANTIC, "retrieve_archived_conversations": ARCHIVE}
# What the query is made from: the message of the turn, or its task (the goal, else the job).
MESSAGE, TASK, GOAL, JOB = "message", "task", "goal", "job"
# Outcomes of one recall, as the log holds them.
SENT, NOTHING, OFF, ISOLATED = "sent", "nothing_found", "off_by_policy", "isolated_agent"
DELEGATED_SESSION_TYPE = "scoped"
GOAL_DESCRIPTION_CHARS = 300

# "default" holds every key; the entry of a session type, then the entry "agent:<id>", replace single
# keys. RECALL_POLICY (a JSON object of the same shape) replaces keys of these entries or adds entries.
DEFAULT_POLICY: dict[str, dict] = {
    "default": {SEMANTIC: True, ARCHIVE: True, "query": MESSAGE},
    # The message of a scheduled turn is its contract, which recalls memories about the contract and
    # archived copies of itself: the query is the task, and the archive is not asked.
    SCHEDULED_SESSION_TYPE: {ARCHIVE: False, "query": TASK},
    # The message of a delegated turn is its task; the archive matches a message only word for word.
    DELEGATED_SESSION_TYPE: {ARCHIVE: False},
}
# The clean-up rule of the log: a row is kept this many days.
RECALL_LOG_KEEP_DAYS = int(os.getenv("RECALL_LOG_KEEP_DAYS", "30"))
RECALL_LOG_CLEAN_UP_EVERY_SECONDS = 3600
_cleaned_up_at: datetime | None = None


def _configured_policy() -> dict[str, dict]:
    policy = {name: dict(entry) for name, entry in DEFAULT_POLICY.items()}
    setting = os.getenv("RECALL_POLICY", "").strip()
    if not setting:
        return policy
    try:
        for name, entry in json.loads(setting).items():
            policy.setdefault(name, {}).update(entry)
    except (ValueError, AttributeError, TypeError) as exc:
        logger.error("RECALL_POLICY is not a JSON object of objects (%s): the default policy applies", type(exc).__name__)
        return {name: dict(entry) for name, entry in DEFAULT_POLICY.items()}
    return policy


def policy_for(session_type: str | None, agent_id: str | None) -> dict:
    """The policy of one turn: the default, then its session type, then its agent."""
    configured = _configured_policy()
    policy = dict(configured["default"])
    policy.update(configured.get(session_type or "", {}))
    policy.update(configured.get(f"agent:{agent_id}", {}))
    return policy


async def task_query(db, session) -> tuple[str, str]:
    """The task of a turn and where it was read: the goal named first in the prompt, else the job."""
    goal = await _first_goal(db)
    if goal:
        return goal, GOAL
    job = (getattr(session, "metadata_json", None) or {}).get("job_name") or ""
    return str(job).replace("_", " ").strip(), JOB


async def _first_goal(db) -> str:
    from db.models import Goal
    from sqlalchemy import select

    from aria_engine.prompts import ACTIVE_GOAL_STATUSES

    result = await in_savepoint(db, "recall_goal", (
        select(Goal.title, Goal.description)
        .where(Goal.status.in_(ACTIVE_GOAL_STATUSES)).order_by(Goal.priority.asc()).limit(1)
    ))
    row = result.first() if result is not None else None
    return f"{row[0] or ''}\n{(row[1] or '')[:GOAL_DESCRIPTION_CHARS]}".strip() if row else ""


async def recall_by_policy(db, session, message: str, recall) -> str | None:
    """Run one recall of memory_cache for a turn as its policy says, and log what it sent."""
    kind = KINDS[recall.__name__]
    policy = policy_for(getattr(session, "session_type", None), getattr(session, "agent_id", None))
    if not policy.get(kind):
        await log_recall(db, session, kind, OFF)
        return None
    query, query_from = await task_query(db, session) if policy.get("query") == TASK else (message, MESSAGE)
    sent: list[dict] = []
    block = await recall(db, query, sent)
    await log_recall(db, session, kind, SENT if block else NOTHING, query_from, len(query or ""), sent)
    return block


async def log_recall(db, session, kind: str, outcome: str, query_from: str | None = None,
                     query_chars: int | None = None, items=()) -> None:
    """Write one row of the recall log. A row that cannot be written is lost; the turn is not."""
    try:
        from db.models import RecallLog
        from sqlalchemy import insert

        from aria_engine import private_session

        if private_session._DELETE_PRIVATE_DELEGATION_HISTORY:
            from db.models import EngineChatSession
            from sqlalchemy import select

            # Session privacy is immutable through the application. Missing or
            # unclassified sessions are not safe to log after private deletion.
            session_id = getattr(session, "id", None)
            if session_id is None:
                return
            result = await in_savepoint(db, "recall_session_privacy", (
                select(EngineChatSession.privacy_mode).where(EngineChatSession.id == session_id)
            ))
            if result is None or result.scalar_one_or_none() != private_session.NORMAL:
                return

        await in_savepoint(db, "recall_log_row", insert(RecallLog).values(
            session_id=getattr(session, "id", None), session_type=getattr(session, "session_type", None),
            agent_id=getattr(session, "agent_id", None), kind=kind, outcome=outcome,
            query_from=query_from, query_chars=query_chars, items=list(items),
        ))
        await _clean_up(db)
    except Exception as exc:
        logger.warning("Recall log row not written: %s", type(exc).__name__)


async def _clean_up(db) -> None:
    """Remove the rows older than RECALL_LOG_KEEP_DAYS, at most once an hour in this process."""
    global _cleaned_up_at
    now = datetime.now(timezone.utc)
    if _cleaned_up_at is not None and (now - _cleaned_up_at).total_seconds() < RECALL_LOG_CLEAN_UP_EVERY_SECONDS:
        return
    _cleaned_up_at = now
    from db.models import RecallLog
    from sqlalchemy import delete

    await in_savepoint(db, "recall_log_clean_up", (
        delete(RecallLog).where(RecallLog.created_at < now - timedelta(days=RECALL_LOG_KEEP_DAYS))
    ))
