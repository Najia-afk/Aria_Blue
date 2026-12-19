"""
Telemetry — Write LLM usage and tool invocations to aria_data schema.

The aria_engine runtime persists messages in aria_engine.chat_sessions/chat_messages.
This module mirrors key telemetry into aria_data.model_usage and aria_data.skill_invocations
so the observability dashboards (/model-usage, /skill-stats) show real data from conversations.

Fire-and-forget: failures are logged but never break the chat flow.
"""
import logging
import uuid
from datetime import datetime, timezone

logger = logging.getLogger("aria.engine.telemetry")

# call_kind of aria_data.model_usage, defined here and nowhere else.
# A provider request is one attempt the gateway sent to a provider. A count of requests reads
# these kinds and no other row; only LLMGateway._record_attempt writes them.
PROVIDER_REQUEST_KINDS = frozenset({"tool_iteration", "final", "summary", "stream", "rotated", "failed"})
# Recorded, never counted as a request: quota_refused (the provider answered with its quota
# error), not_sent (refused before any provider: quota cooldown, circuit breaker),
# allowance_refused (kept back by the daily allowance: aria_engine/allowance.py), ws_turn (token
# estimates of a WebSocket turn), sentiment (the local scorer), external (POST /model-usage).
# NULL: the row was written before the column existed.
OTHER_USAGE_KINDS = frozenset({"quota_refused", "not_sent", "allowance_refused", "ws_turn", "sentiment", "external"})
_STORED_TEXT_LIMIT = 200


def stored_text(value) -> str | None:
    """Text a provider or a caller wrote, as it is stored: credentials redacted, then cut."""
    if not value:
        return None
    from aria_skills.outbound_guard import redact_secrets

    return redact_secrets(str(value))[:_STORED_TEXT_LIMIT]


def usage_row(
    *,
    model: str,
    call_kind: str,
    provider: str | None = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cost_usd: float = 0.0,
    latency_ms: int | None = None,
    success: bool = True,
    error_message: str | None = None,
    response_model: str | None = None,
    session_id=None,
    request_class: str | None = None,
    run_id=None,
    row_id=None,
):
    """The one place where a row of aria_data.model_usage is built; every writer calls it.

    call_kind is required: a row without a kind was written before the column existed.
    request_class is the class of the turn that made the request (aria_engine/allowance.py);
    only the gateway knows one. run_id is the run of the task that writes the row
    (aria_engine/runs.py), unless the writer names one.
    """
    from aria_engine.runs import current_run_id
    from db.models import ModelUsage

    return ModelUsage(
        id=row_id or uuid.uuid4(),
        model=model,
        provider=provider,
        response_model=stored_text(response_model),
        call_kind=call_kind,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_usd=cost_usd,
        latency_ms=latency_ms,
        success=success,
        error_message=stored_text(error_message),
        session_id=session_id,
        request_class=request_class,
        run_id=run_id if run_id is not None else current_run_id(),
    )


async def log_model_usage(
    db_factory,
    *,
    model: str,
    call_kind: str,
    provider: str | None = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cost_usd: float = 0.0,
    latency_ms: int | None = None,
    success: bool = True,
    error_message: str | None = None,
    response_model: str | None = None,
    request_class: str | None = None,
    row_id=None,
) -> None:
    """Log an LLM call to aria_data.model_usage. ``row_id``: the id the writer chose for the row."""
    try:
        row = usage_row(
            model=model or "unknown",
            call_kind=call_kind,
            provider=_infer_provider(model, provider),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost_usd,
            latency_ms=latency_ms,
            success=success,
            error_message=error_message,
            response_model=response_model,
            request_class=request_class,
            row_id=row_id,
            # session_id left NULL — FK targets aria_data.agent_sessions,
            # not aria_engine.chat_sessions
        )
        async with db_factory() as db:
            db.add(row)
            await db.commit()
    except ImportError as e:
        # db namespace unavailable (non-Docker / local dev) — expected, not a bug.
        logger.warning("telemetry.log_model_usage: db not available — telemetry is dark: %s", e)
    except Exception as e:
        logger.warning("telemetry.log_model_usage failed (non-fatal): %s", e)


async def log_skill_invocation(
    db_factory,
    *,
    skill_name: str,
    tool_name: str,
    agent_id: str | None = None,
    duration_ms: int | None = None,
    success: bool = True,
    error_type: str | None = None,
    tokens_used: int | None = None,
    model_used: str | None = None,
    result_count: int | None = None,
) -> None:
    """Log a tool/skill call to aria_data.skill_invocations."""
    try:
        from db.models import SkillInvocation

        async with db_factory() as db:
            row = SkillInvocation(
                id=uuid.uuid4(),
                skill_name=skill_name,
                tool_name=tool_name,
                agent_id=agent_id,
                duration_ms=duration_ms,
                success=success,
                error_type=error_type,
                tokens_used=tokens_used,
                model_used=model_used,
                result_count=result_count,
            )
            db.add(row)
            await db.commit()
    except ImportError as e:
        logger.warning("telemetry.log_skill_invocation: db not available — telemetry is dark: %s", e)
    except Exception as e:
        logger.warning("telemetry.log_skill_invocation failed (non-fatal): %s", e)


def _infer_provider(model: str, provider: str | None) -> str:
    """Best-effort provider inference from model name."""
    if provider:
        return provider
    # Try YAML-based lookup first (models.yaml is source of truth)
    try:
        from aria_models.loader import get_provider_label
        label = get_provider_label(model)
        if label != "unknown":
            return label
    except ImportError:
        pass
    # Generic fallback for models not in YAML (external providers)
    model_l = (model or "").lower()
    if "gpt" in model_l or "o1" in model_l or "o3" in model_l:
        return "openai"
    if "claude" in model_l:
        return "anthropic"
    if "gemini" in model_l:
        return "google"
    return "litellm"


def _parse_skill_from_tool(function_name: str) -> str:
    """Extract skill name from tool function name (e.g. 'memory__recall' -> 'memory')."""
    if "__" in function_name:
        return function_name.split("__")[0]
    return function_name


async def name_the_answer(db_factory, row_id, response_model: str) -> None:
    """Set the model that answered on a usage row written without one. Never raises.

    The LiteLLM service returns the name that was asked for; the provider says a few seconds
    later which model its router chose (LLMGateway._name_the_answer). Only an empty name is set.
    """
    try:
        from sqlalchemy import update
        from db.models import ModelUsage

        async with db_factory() as db:
            await db.execute(update(ModelUsage).where(ModelUsage.id == row_id, ModelUsage.response_model.is_(None))
                             .values(response_model=stored_text(response_model)))
            await db.commit()
    except Exception as e:
        logger.warning("telemetry.name_the_answer failed (non-fatal): %s", e)
