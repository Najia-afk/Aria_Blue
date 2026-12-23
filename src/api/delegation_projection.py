"""Current background-delegation snapshot for the existing dashboard access model.

This is not a historical receipt. The dashboard has no login; enabling it exposes results to
anyone who can reach the dashboard proxy or holds its standard API key.
One SELECT returns every active entry and the latest terminal entries per agent without
a cap. Its potentially unbounded cost is an activation blocker. Results are
current only at the read snapshot; clients must hide stale results on errors,
scope loss, session changes, and known erasure. Delivered results cannot be revoked.
"""

from datetime import datetime, timezone

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.orm import aliased

from aria_engine import memory_scope
from aria_engine.durable_turns import INTERRUPTED
from aria_engine.tickets.delegation_guard import chat_child_matches
from aria_engine.tool_registry import metadata_marks_isolated
from aria_engine.turn_outcome import UNANSWERED, fault_of, unanswered
from aria_models import workspace
from aria_skills.agent_manager import AgentManagerSkill
from db.models import (
    EngineAgentState,
    EngineChatMessage,
    EngineChatDelegationBinding,
    EngineChatSession,
    EngineChatTurnCompletion,
    EngineChatTurnOrigin,
    TicketQueueEntry,
)

_CONTENT_LIMIT = 100000
_TERMINAL_PER_AGENT = 5  # tasks run side by side: the newest one that ended would hide the others
_STATES = frozenset({"queued", "claimed", "unknown", "withdrawn", "abandoned", "not_started"})
_ACTIVE_STATES = ("queued", "claimed", "unknown", "abandoned")
_BINDING_TRIGGERS = text("""
    SELECT count(*)
    FROM pg_catalog.pg_trigger AS t
    JOIN pg_catalog.pg_class AS c ON c.oid = t.tgrelid
    JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
    JOIN pg_catalog.pg_proc AS p ON p.oid = t.tgfoid
    WHERE NOT t.tgisinternal AND t.tgenabled IN ('O', 'A')
      AND (n.nspname, c.relname, t.tgname, p.proname, t.tgtype) IN (
        ('aria_engine', 'chat_delegation_bindings', 'validate_delegation_binding', 'protect_delegation_binding', 7),
        ('aria_engine', 'chat_delegation_bindings', 'protect_delegation_binding_update', 'protect_delegation_binding', 19),
        ('aria_engine', 'chat_delegation_bindings', 'protect_delegation_binding_delete', 'protect_delegation_binding', 11),
        ('aria_data', 'ticket_queue', 'bind_delegation_claim', 'bind_delegation_claim', 17),
        ('aria_data', 'ticket_queue', 'protect_delegation_queue_identity', 'protect_delegation_queue_identity', 19)
      )
""")
_BINDING_CONSTRAINTS = text("""
    SELECT count(*)
    FROM pg_catalog.pg_constraint
    WHERE conrelid = 'aria_engine.chat_delegation_bindings'::regclass
      AND convalidated
      AND (conname, contype) IN (
        ('chat_delegation_bindings_pkey', 'p'), ('ck_chat_delegation_binding_version', 'c'),
        ('uq_chat_delegation_binding_turn', 'u'), ('fk_chat_delegation_entry', 'f'),
        ('fk_chat_delegation_parent', 'f'), ('fk_chat_delegation_child', 'f')
      )
""")


async def binding_schema_available(db):
    """Check declared v1 prerequisites; this is not proof of trigger bodies or privileges."""
    await db.execute(select(EngineChatDelegationBinding).limit(0))
    return (
        (await db.execute(_BINDING_TRIGGERS)).scalar_one() == 5
        and (await db.execute(_BINDING_CONSTRAINTS)).scalar_one() == 6
    )


def _snapshot_statement(parent_id):
    parent = aliased(EngineChatSession)
    child = aliased(EngineChatSession)
    parent_agent = aliased(EngineAgentState)
    child_agent = aliased(EngineAgentState)
    answer = aliased(EngineChatMessage)
    input_message = aliased(EngineChatMessage)
    entry = TicketQueueEntry
    terminal = aliased(TicketQueueEntry)
    origin = EngineChatTurnOrigin
    completion = EngineChatTurnCompletion
    binding = EngineChatDelegationBinding
    ranked_terminal = (
        select(
            terminal.id.label("id"),
            func.row_number().over(
                partition_by=terminal.agent_id,
                order_by=(terminal.ended_at.desc().nullslast(), terminal.id.desc()),
            ).label("position"),
        )
        .where(terminal.queued_by_session == parent_id, terminal.entry_kind == "chat", terminal.work_state["continued"].astext.is_(None),
               terminal.state.not_in(_ACTIVE_STATES), terminal.ended_at.is_not(None))
        .subquery()
    )
    return (
        select(parent, entry, child, origin, completion, answer, input_message, binding,
               parent_agent.metadata_json, child_agent.metadata_json)
        .select_from(parent)
        .outerjoin(entry, and_(
            entry.queued_by_session == parent.id,
            entry.entry_kind == "chat", entry.work_state["continued"].astext.is_(None),
            or_(entry.state.in_(_ACTIVE_STATES), entry.ended_at.is_(None), entry.id.in_(
                select(ranked_terminal.c.id).where(ranked_terminal.c.position <= _TERMINAL_PER_AGENT),
            )),
        ))
        .outerjoin(child, child.id == entry.session_id)
        .outerjoin(binding, and_(
            binding.entry_id == entry.id, binding.parent_session_id == parent.id,
            binding.child_session_id == entry.session_id,
            binding.claim_generation == entry.claim_generation,
            binding.turn_id == entry.reserved_turn_id, binding.binding_version == 1,
        ))
        .outerjoin(origin, and_(origin.session_id == child.id, origin.turn_id == entry.reserved_turn_id))
        .outerjoin(completion, and_(completion.session_id == origin.session_id,
                                    completion.turn_id == origin.turn_id))
        .outerjoin(answer, and_(answer.session_id == completion.session_id,
                                answer.id == completion.assistant_message_id))
        .outerjoin(input_message, and_(input_message.session_id == origin.session_id,
                                       input_message.id == origin.user_message_id))
        .outerjoin(parent_agent, parent_agent.agent_id == parent.agent_id)
        .outerjoin(child_agent, child_agent.agent_id == child.agent_id)
        .where(parent.id == parent_id, parent.status == "active",
               parent.privacy_mode.in_(("normal", "private")))
        .order_by(entry.agent_id.asc().nullslast(), entry.created_at.desc().nullslast(),
                  entry.id.desc().nullslast())
        .execution_options(populate_existing=True)
    )


def _permitted_parent(parent, agent_metadata):
    sensitivity = parent.sensitivity
    return (
        isinstance(agent_metadata, dict)
        and not metadata_marks_isolated(agent_metadata)
        and sensitivity in memory_scope.classes()
        and sensitivity not in workspace.value("memory_scope", "refused_at_write")
        and sensitivity in memory_scope.classes_for(memory_scope.scope_of_session(parent).reader)
    )


def _completion(entry, child, origin, completion, answer, input_message):
    """Return only the final answer proven by the current queue reservation."""
    if not all((entry.reservation_adopted_at, entry.claim_generation, entry.reserved_turn_id,
                child, origin, completion, answer, input_message)):
        return None
    metadata = answer.metadata_json
    input_metadata = input_message.metadata_json
    if (
        origin.session_id != child.id
        or origin.turn_id != entry.reserved_turn_id
        or origin.agent_id != child.agent_id
        or origin.request_class != entry.request_class
        or origin.user_message_id != input_message.id
        or input_message.session_id != child.id
        or input_message.role != "user"
        or not isinstance(input_metadata, dict)
        or input_metadata.get("turn_id") != str(entry.reserved_turn_id)
        or input_metadata.get("turn_phase") != "input"
        or completion.session_id != child.id
        or completion.turn_id != entry.reserved_turn_id
        or completion.assistant_message_id != answer.id
        or answer.session_id != child.id
        or answer.role != "assistant"
        or not isinstance(answer.content, str)
        or not isinstance(metadata, dict)
        or metadata.get("turn_id") != str(entry.reserved_turn_id)
        or metadata.get("turn_phase") != "final"
        or metadata.get("turn_resolution") not in (None, INTERRUPTED)
    ):
        return None
    if metadata.get("turn_resolution") == INTERRUPTED:
        return {
            "session_id": str(child.id), "turn_id": str(entry.reserved_turn_id),
            "assistant_message_id": str(answer.id),
            "completed_at": completion.completed_at.isoformat() if completion.completed_at else None,
            "outcome": "failed", "answer": {"content": answer.content, "content_truncated": False},
        }
    details = metadata.get("turn_completion")
    details = details if isinstance(details, dict) else {}
    if not isinstance(answer.tool_calls or [], list) or not isinstance(answer.tool_results or [], list):
        return None
    outcome = AgentManagerSkill._delegate_outcome(AgentManagerSkill.__new__(AgentManagerSkill), {
        "finish_reason": details.get("finish_reason"),
        "tool_calls": answer.tool_calls or [],
        "tool_results": answer.tool_results or [],
    })
    fault = fault_of(answer.content)
    if fault or details.get("finish_reason") == UNANSWERED or (entry.work_result or {}).get("status") == "failed":
        # Never the raw text of a call: that there is no answer, and why. Older entries were stored as done or cut.
        return {
            "session_id": str(child.id), "turn_id": str(entry.reserved_turn_id), "assistant_message_id": str(answer.id),
            "completed_at": completion.completed_at.isoformat() if completion.completed_at else None,
            "outcome": "cut" if outcome["status"] == "cut" else "failed", "no_answer": True,
            "answer": {"content_truncated": False, "content": unanswered(fault, bool(answer.tool_calls)) if fault
                       else (entry.work_result or {}).get("reason") or answer.content},
        }
    result = entry.work_result
    content = answer.content[:_CONTENT_LIMIT]
    truncated = len(answer.content) > len(content)
    if (
        not isinstance(result, dict)
        or outcome["status"] not in ("done", "cut", "failed", "blocked")
        or result.get("status") != outcome["status"]
        or result.get("content") != content
        or result.get("content_truncated") is not truncated
        or result.get("error")
    ):
        return None
    return {
        "session_id": str(child.id),
        "turn_id": str(entry.reserved_turn_id),
        "assistant_message_id": str(answer.id),
        "completed_at": completion.completed_at.isoformat() if completion.completed_at else None,
        "outcome": outcome["status"],
        "answer": {"content": content, "content_truncated": truncated},
    }


def _project_row(row, now):
    parent, entry, child, origin, completion, answer, input_message, binding, _, child_agent = row
    payload = entry.work_payload
    if (
        entry.ticket_id is not None
        or entry.queued_by_session != parent.id
        or entry.queued_by != parent.agent_id
        or not isinstance(payload, dict)
        or payload.get("parent_owner") != parent.owner_id
        or payload.get("parent_sensitivity") != parent.sensitivity
    ):
        return None
    if entry.session_id is not None and (
        child is None or not isinstance(child_agent, dict) or metadata_marks_isolated(child_agent)
        or not chat_child_matches(parent, child, entry)
    ):
        return None
    state = entry.state
    if binding is None and (entry.claim_generation is not None
                            or state in ("claimed", "unknown", "abandoned", "closed")):
        state = "unavailable"
    lease = entry.lease_expires_at
    if state == "claimed" and lease:
        if lease.tzinfo is None:
            lease = lease.replace(tzinfo=timezone.utc)
        if lease < now:
            state = "unknown"
    final = None
    if state == "closed":
        final = _completion(entry, child, origin, completion, answer, input_message)
        if final is None:
            state = "unavailable"
    elif state not in _STATES:
        state = "unavailable"
    return {
        "entry_id": str(entry.id),
        "agent_id": entry.agent_id,
        "request_id": str(entry.work_request_id),
        "state": state,
        "terminal_time_known": entry.ended_at is not None if state not in _ACTIVE_STATES else None,
        "claim_generation": str(entry.claim_generation) if entry.claim_generation else None,
        "reserved_turn_id": str(entry.reserved_turn_id) if entry.reserved_turn_id else None,
        "child_session_id": str(entry.session_id) if entry.session_id else None,
        "adopted": entry.reservation_adopted_at is not None,
        "completion": final,
    }


async def dashboard_delegation_snapshot(db, parent_id):
    """Return all active entries and the latest terminal entries per agent from one SELECT."""
    rows = (await db.execute(_snapshot_statement(parent_id))).all()
    empty = {"parent_session_id": str(parent_id), "scope_available": False,
             "complete": True, "entries": []}
    if not rows or not _permitted_parent(rows[0][0], rows[0][8]):
        return empty
    now = datetime.now(timezone.utc)
    entries = []
    complete = True
    for row in rows:
        if row[1] is not None:
            projected = _project_row(row, now)
            if projected is not None:
                entries.append(projected)
            else:
                complete = False
    return {"parent_session_id": str(parent_id), "scope_available": True,
            "complete": complete, "entries": entries}
