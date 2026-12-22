"""Engine-specific exceptions and fire-and-forget task utilities."""

import asyncio
import json
import logging

_ff_logger = logging.getLogger("aria.engine.fire_forget")

ERROR_CODE_HEADER = "X-Aria-Error-Code"
ALLOWANCE_REFUSED = "allowance_refused"


def is_allowance_refusal_tool_result(content: str) -> bool:
    """Recognize the structured failed skill result, not its human-readable detail."""
    try:
        payload = json.loads(content)
    except (TypeError, ValueError):
        return False
    return (
        isinstance(payload, dict)
        and payload.get("success") is False
        and isinstance(payload.get("data"), dict)
        and payload["data"].get("error_code") == ALLOWANCE_REFUSED
    )


def safe_fire_and_forget(coro, *, name: str = "") -> asyncio.Task:
    """Schedule a coroutine as a fire-and-forget task with error logging.

    Unlike bare ``asyncio.create_task`` / ``ensure_future``, exceptions are
    caught and logged at WARNING level so they never vanish silently.
    """
    task = asyncio.ensure_future(coro)
    if name:
        task.set_name(name)

    def _on_done(t: asyncio.Task) -> None:
        if t.cancelled():
            return
        exc = t.exception()
        if exc:
            _ff_logger.warning(
                "Fire-and-forget task %s failed: %s",
                name or t.get_name(),
                exc,
                exc_info=exc,
            )

    task.add_done_callback(_on_done)
    return task


class EngineError(Exception):
    """Base exception for aria_engine."""
    pass


class LLMError(EngineError):
    """LLM gateway errors (model unavailable, timeout, etc.)."""
    pass


class AllowanceRefusal(LLMError):
    """A request the daily allowance kept back: sent to no provider, and not a provider failure."""
    pass


class SessionError(EngineError):
    """Session management errors."""
    pass


class SessionBusy(SessionError):
    """A turn, or work handed on by one, still holds the session."""


class SchedulerError(EngineError):
    """Scheduler errors (job execution, scheduling)."""
    pass


class AgentError(EngineError):
    """Agent pool errors (spawn, terminate, routing)."""
    pass


class IsolatedAgentError(AgentError):
    """A change to what aria_mind/AGENTS.md declares for an isolated agent was refused."""
    pass


class ContextError(EngineError):
    """Context assembly errors."""
    pass


class ToolError(EngineError):
    """Tool calling errors."""
    pass
