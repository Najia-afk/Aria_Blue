"""Revalidate a reserved delegation without starting external work."""
from __future__ import annotations

import hashlib
import json

from aria_engine import memory_scope, orchestration
from aria_engine.allowance import CLASSES
from aria_engine.config import AT_HOME
from aria_engine.tool_registry import is_agent_isolated
from aria_models import workspace


class ReservationRefused(ValueError):
    """A reserved turn is no longer authorized to start."""


def claim_context(child, payload) -> dict:
    """Snapshot execution settings without copying prompt, metadata, or task text."""
    def digest(value) -> str:
        encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                             separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    return {
        "agent_id": child.agent_id, "session_type": child.session_type, "model": child.model,
        "temperature": child.temperature, "max_tokens": child.max_tokens, "context_window": child.context_window,
        "owner_id": child.owner_id, "sensitivity": child.sensitivity, "provenance": child.provenance,
        "prompt_digest": digest(child.system_prompt), "metadata_digest": digest(child.metadata_json),
        "payload_digest": digest(payload),
    }


def prompt_of(payload: dict) -> str:
    """The message of a delegated turn, from its stored request: the rules, the task, and what was said to it since."""
    from aria_skills.agent_manager import AgentManagerSkill as Skill

    task, number = payload["task"], int(payload.get("round") or 1)
    limits = orchestration.turn_budget(payload.get("effort") == "long")
    if number > 1:
        text = Skill.ROUND_RULES.format(round=number, rounds=payload.get("rounds") or number) + task
    elif payload.get("effort") == "long":
        text = Skill.with_limits(Skill.LONG_RULES, limits, rounds=payload.get("rounds"), hours=payload.get("hours")) + task
    elif payload.get("session_id"):
        text = task
    else:
        text = Skill.with_limits(Skill._TASK_RULES, limits).removesuffix("TASK: ") + Skill.QUESTION_RULE + "TASK: " + task
    if payload.get("mail"):
        text += "\n\nSAID TO YOU SINCE by the orchestrator (part of your task):\n" + "\n".join(f"- {word}" for word in payload["mail"])
    return text


def chat_child_matches(parent, child, entry) -> bool:
    metadata = child.metadata_json
    payload = entry.work_payload
    return (
        parent.status == "active" and parent.privacy_mode in ("normal", "private") and parent.agent_id == entry.queued_by
        and isinstance(payload, dict) and payload.get("parent_owner") == parent.owner_id
        and payload.get("parent_sensitivity") == parent.sensitivity
        and parent.sensitivity in memory_scope.classes()
        and parent.sensitivity not in workspace.value("memory_scope", "refused_at_write")
        and child.status == "active" and child.privacy_mode == parent.privacy_mode and child.agent_id == entry.agent_id
        and child.owner_id == parent.owner_id
        and child.sensitivity in memory_scope.classes()
        and child.sensitivity not in workspace.value("memory_scope", "refused_at_write")
        and child.sensitivity in (AT_HOME, *memory_scope.classes_for(memory_scope.scope_of_session(parent).reader))
        and isinstance(metadata, dict) and metadata.get("started_by_session") == str(parent.id)
    )


def _declared_targets() -> set[str]:
    # The API and engine both mount this parser and its source catalog.
    from agents_sync import declared_agents

    return {
        agent_id for agent_id, details in declared_agents().items()
        if not details.get("isolated") and details.get("delegate_focus")
    }


async def validate_reserved_claim(db, parent, child, entry, now) -> str:
    """Return the authoritative prompt or refuse; caller owns sorted session then queue locks."""
    from aria_skills.agent_manager import AgentManagerSkill

    payload = entry.work_payload
    if (
        entry.entry_kind != "chat" or entry.ticket_id is not None or entry.state != "claimed"
        or entry.queued_by_session != parent.id or entry.session_id != child.id
        or not isinstance(child.model, str) or not child.model.strip()
        or entry.request_class not in CLASSES
        or not entry.lease_expires_at or entry.lease_expires_at <= now
        or entry.reservation_adopted_at is not None or not chat_child_matches(parent, child, entry)
        or not isinstance(payload.get("task"), str) or not payload["task"].strip()
        or not isinstance(payload.get("focus"), str) or payload["focus"] != entry.focus
        or not isinstance(payload.get("tools"), list)
        or any(not isinstance(tool, str) or not tool.strip() or len(tool) > 200 for tool in payload["tools"])
        or payload.get("session_id") not in (None, str(child.id))
    ):
        raise ReservationRefused("The reserved delegation no longer matches its sessions or request.")
    try:
        context_matches = isinstance(entry.claim_context, dict) and entry.claim_context == claim_context(child, payload)
    except (TypeError, ValueError):
        context_matches = False
    if not context_matches:
        raise ReservationRefused("The reserved specialist configuration changed.")
    if await is_agent_isolated(db, parent.agent_id) or await is_agent_isolated(db, child.agent_id):
        raise ReservationRefused("An isolated agent cannot start this delegation.")
    try:
        declared = _declared_targets()
    except Exception as exc:
        raise ReservationRefused("The specialist catalog could not be read.") from exc
    if child.agent_id not in declared:
        raise ReservationRefused("The specialist is no longer declared delegable.")
    if payload.get("model"):
        skill = AgentManagerSkill.__new__(AgentManagerSkill)
        model, refusal = skill._delegation_model(payload["model"])
        if refusal or model != child.model:
            raise ReservationRefused("The requested delegation model is no longer allowed or does not match.")
    return prompt_of(payload)
