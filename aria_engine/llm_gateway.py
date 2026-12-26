"""
Native LLM Gateway — Direct litellm SDK integration.

Zero-hop Python calls to litellm.
Features:
- Direct litellm.acompletion() with async streaming
- Model routing from models.yaml
- Fallback chain with automatic failover
- Token counting and cost tracking
- Thinking token support (Qwen3, Claude)
- Tool calling (function calling) support
- Circuit breaker for resilience
"""
import asyncio
import json
import logging
import os
import re
import time
import uuid
import warnings
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncEngine

import litellm
from litellm import acompletion, token_counter

from aria_engine import guard_events
from aria_engine.catalog_overlay import SERVICE_PREFIX
from aria_engine.allowance import KEY_REFUSED, KEY_REFUSED_TEXT, OPERATOR_CHAT, REFUSED_KIND, Allowance, ask_provider, guard_line, turn_class
from aria_engine.config import AT_HOME, NO_STAND_IN, EngineConfig
from aria_engine.env import env
from aria_engine.circuit_breaker import CircuitBreaker
from aria_engine.exceptions import AllowanceRefusal, LLMError, safe_fire_and_forget
from aria_engine.operator_notice import guard_label
from aria_models.loader import load_catalog, get_routing_config, normalize_model_id

# litellm's streaming Message/StreamingChoices models emit a Pydantic
# serializer warning on every tool-call chunk (known upstream quirk, not a
# real data issue) — silence it instead of spamming this on every request.
# NOTE: warnings.filterwarnings' message regex uses re.match without DOTALL,
# so a leading ".*" can't cross the newline in this multi-line warning text —
# anchor on the literal first line instead.
warnings.filterwarnings(
    "ignore",
    message="Pydantic serializer warnings:",
    category=UserWarning,
)

logger = logging.getLogger("aria.engine.llm")

# Who may answer the requests of this turn: NO_STAND_IN, AT_HOME or, when it is empty, any of the shared models.
_who_speaks: ContextVar[str] = ContextVar("aria_who_speaks", default="")
NOBODY_AT_HOME = ("Only a model at home may answer here, and there is none for this agent. Nothing was sent. The owner can "
                  "choose one for the agent, or name one under the fallbacks on the Models page.")
# What the model reads about itself (with_reader). "At home" is the tier ``local`` of the catalog.
READ_IN_THE_CLOUD = "a model in the cloud. What stands in this request leaves the house."
READ_AT_HOME = "a model at home. This request does not go to a cloud model; a later one of this session may, with what stands here."
READ_ONLY_AT_HOME = "a model at home. No request of this session goes to a cloud model."


async def only_at_home(db: Any, agent_id: str | None) -> bool:
    """Whether the Agents page says that only a model at home answers for this agent."""
    from db.models import EngineAgentState

    agent = await db.get(EngineAgentState, agent_id) if agent_id else None
    return getattr(agent, "fallback_model", None) == AT_HOME


@contextmanager
def speaking_for(choice: str | None):
    """Hold the choice of an agent (its fallback model) for the requests made inside."""
    token = _who_speaks.set(choice if choice in (NO_STAND_IN, AT_HOME) else "")
    try:
        yield
    finally:
        _who_speaks.reset(token)


async def begin_turn(db: Any, agent_id: str | None, sensitivity: str | None = None) -> None:
    """Who may answer the requests of this turn: as the Agents page says, and as the class of the session says."""
    choice = ""
    try:
        from db.models import EngineAgentState

        agent = await db.get(EngineAgentState, agent_id) if agent_id else None
        choice = getattr(agent, "fallback_model", None)
    except Exception as exc:
        logger.warning("Fallback setting of agent %s not read, the shared fallbacks apply: %s", agent_id, exc)
    choice = AT_HOME if sensitivity == AT_HOME else choice
    _who_speaks.set(choice if choice in (NO_STAND_IN, AT_HOME) else "")


@dataclass
class LLMResponse:
    """Response from LLM gateway."""
    content: str
    thinking: str | None = None
    tool_calls: list[dict[str, Any]] | None = None
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    finish_reason: str = ""
    answered_by: str = ""  # the catalog model that wrote it: another one when the model asked for failed


def unwrap_json_message_envelope(content: str) -> str:
    """Strip an accidental {"message": "..."} JSON envelope from model output.

    Some free-tier models may wrap
    their entire reply in a JSON object like {"message": "...", "user_name": "..."}
    instead of a real tool call or plain text, when given a large tool-calling
    context. Only unwraps when the WHOLE trimmed content is a single JSON object
    with a string "message" field — never touches partial/embedded JSON.
    """
    stripped = content.strip()
    if not (stripped.startswith("{") and stripped.endswith("}")):
        return content
    try:
        parsed = json.loads(stripped)
    except (json.JSONDecodeError, ValueError):
        return content
    if isinstance(parsed, dict) and isinstance(parsed.get("message"), str):
        logger.warning("Unwrapped stray JSON message envelope from model output")
        return parsed["message"]
    return content


@dataclass
class StreamChunk:
    """Single chunk from streaming response."""
    content: str = ""
    thinking: str = ""
    tool_call_delta: dict[str, Any] | None = None
    finish_reason: str | None = None
    is_thinking: bool = False
    answered_by: str = ""  # the catalog model that wrote it: another one when the model asked for failed


def _worth_asking_again(error: Exception) -> bool:
    """A failure of one provider behind the router: asked again, another one often answers.

    A timeout, and a provider whose constrained decoding cannot hold the tool schemas ("guided_decoding.structural_tag
    grammar is over 65536 bytes"): the same request is served by the others.
    """
    text = str(error).lower()
    return isinstance(error, asyncio.TimeoutError) or "structural_tag" in text or (
        "guided_decoding" in text and "grammar" in text)


def _reason_of(error: Exception, quota_exhausted: bool, key_refused: bool) -> str:
    """Why a model gave no answer, in the words of routing.stand_in_when (aria_models.loader.STAND_IN_REASONS)."""
    if quota_exhausted or key_refused:
        return "quota" if quota_exhausted else "key"
    return "timeout" if isinstance(error, asyncio.TimeoutError) else "error"


def _error_text(answer: Any) -> str:
    """The reason in an error answer of the LiteLLM service, on one short line."""
    try:
        said = answer.json()
        said = (said.get("error") or {}).get("message") or said
    except (ValueError, AttributeError):
        said = getattr(answer, "text", "")
    return " ".join(str(said).split())[:200]


def _wall_clock() -> float:
    """Epoch seconds: a quota block ends at a wall-clock instant, in whichever process reads it."""
    return time.time()


def _utc_text(epoch: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(epoch))


def quota_deadline(policy: dict[str, Any], error_text: str, now: float) -> tuple[float, str]:
    """Wall-clock end (epoch seconds) of a quota block, and the rule that set it.

    ``retry_policy.quota_reset`` chooses the rule. provider_header: the reset instant the provider
    states in its error under ``quota_reset_header``, when it lies between now and the next
    00:00 UTC; otherwise, and for utc_midnight, the next 00:00 UTC. Both plus
    ``quota_reset_margin_seconds``. fixed (also when the key is absent): ``quota_cooldown_seconds``
    from now, and 0.0 (no block) when none is configured.
    """
    def seconds(key: str) -> float:
        try:
            return max(0.0, float(policy.get(key) or 0))
        except (TypeError, ValueError):
            return 0.0

    rule = str(policy.get("quota_reset") or "fixed").strip().lower()
    if rule not in ("provider_header", "utc_midnight"):
        duration = seconds("quota_cooldown_seconds")
        return (now + duration if duration else 0.0), "fixed"
    margin, midnight = seconds("quota_reset_margin_seconds"), (now // 86400 + 1) * 86400
    header = str(policy.get("quota_reset_header") or "")
    if rule == "provider_header" and header:
        stated = re.search(re.escape(header) + r"\W{1,6}(\d{10,13})(?!\d)", error_text or "", re.IGNORECASE)
        if stated:
            value = float(stated.group(1))
            reset = value / 1000.0 if value >= 1e11 else value  # epoch milliseconds; a smaller number is seconds
            if now < reset <= midnight:
                return reset + margin, "provider_header"
    return midnight + margin, "utc_midnight"


def _local_seconds() -> float:
    try:
        return float(os.environ.get("LLM_LOCAL_TIMEOUT_SECONDS") or 600)
    except ValueError:
        return 600.0


def slow_start_seconds(model: str) -> float:
    """What a turn needs on top when its model runs on a machine of the owner's own: it reads the whole
    prompt before its first word, minutes on a processor. 0 for a cloud model."""
    from aria_models.loader import get_model_entry

    return _local_seconds() if (get_model_entry(model) or {}).get("tier") == "local" else 0.0


def with_reader(messages: list[dict[str, Any]], at_home: bool) -> list[dict[str, Any]]:
    """The messages with one line under the clock: whether this request stays at home or goes to a cloud model.

    Written here and not in the prompt, because only the gateway knows who answers when another model steps in.
    Messages without the server's context (a summary, a score) are left as they are.
    """
    from aria_engine.operator_notice import SEPARATOR
    from aria_engine.prompts import CONTEXT_HEADING

    first = messages[0] if messages else {}
    text = first.get("content")
    if first.get("role") != "system" or not isinstance(text, str):
        return messages
    before, mark, after = text.partition(SEPARATOR + CONTEXT_HEADING + "\n")
    if not mark:
        return messages
    reader = READ_IN_THE_CLOUD if not at_home else READ_ONLY_AT_HOME if _who_speaks.get() == AT_HOME else READ_AT_HOME
    return [{**first, "content": f"{before}{mark}- **Who reads this:** {reader}\n{after}"}, *messages[1:]]


def steady_first(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The messages with what changes from session to session moved from the instructions to before the question.

    A server at home keeps what it has read and reads on from the last message that is the same. The clock at the end
    of the instructions made it read all of them, with the tools, again: a quarter of an hour on a processor. The
    operator's notice stays: it says of itself that it stands in the instructions.
    """
    from aria_engine.operator_notice import _END, _LABEL_START, SEPARATOR
    from aria_engine.prompts import CONTEXT_HEADING

    first = messages[0] if messages else {}
    asked = next((i for i in range(len(messages) - 1, 0, -1) if messages[i].get("role") == "user"), None)
    text = first.get("content")
    if first.get("role") != "system" or not isinstance(text, str) or asked is None:
        return messages
    steady, mark, changing = text.partition(SEPARATOR + CONTEXT_HEADING)
    if not mark:
        return messages
    notice, rest = [], []
    for part in (CONTEXT_HEADING + changing).split(SEPARATOR):
        if part.startswith(_LABEL_START):
            # What was recalled for this turn stands right behind the last line of the notice, without a separator.
            body, end, behind = part.partition(f"\n({_END}")
            last, _, part = behind.partition("\n")
            notice.append(body + end + last)
        if part.strip():
            rest.append(part.strip("\n"))
    now = "[From the server, for this turn]\n" + SEPARATOR.join(rest) + "\n[End]\n\n"
    said = messages[asked]["content"]
    said = [{"type": "text", "text": now}, *said] if isinstance(said, list) else now + str(said or "")
    moved = list(messages)
    moved[0] = {**first, "content": SEPARATOR.join([steady, *notice])}
    moved[asked] = {**messages[asked], "content": said}
    return moved


async def slow_start_of_agent(db: Any, config: EngineConfig, agent_id: str, model: str | None = None) -> tuple[float, bool]:
    """What a job of this agent needs on top of its time limit, for the slowest machine at home that may answer it,
    and whether one will: its own model is there, or the quota of its own is blocked now."""
    from aria_engine.chat_engine import settings_of_agent
    from db.models import EngineAgentState, EngineProviderQuotaState

    names = [(await settings_of_agent(db, config, agent_id, model=model or None))["model"]]
    agent = await db.get(EngineAgentState, agent_id)
    if getattr(agent, "fallback_model", None) != NO_STAND_IN:
        names += [str(name) for name in get_routing_config().get("fallbacks", [])]
    slow = [slow_start_seconds(name) for name in names]
    if slow[0] or not max(slow) or getattr(agent, "fallback_model", None) == AT_HOME:
        return max(slow), bool(slow[0] or max(slow))
    entry = (load_catalog().get("models", {}) or {}).get(normalize_model_id(names[0])) or {}
    key = (entry.get("retry_policy") or {}).get("quota_key")
    held = await db.get(EngineProviderQuotaState, key) if key else None
    until = getattr(held, "blocked_until", None)
    return max(slow), bool(until and until.timestamp() > _wall_clock())


class LLMGateway:
    """
    Native LLM gateway using litellm SDK directly.

    Usage:
        gateway = LLMGateway(config)
        response = await gateway.complete(messages, model="primary-model-id")

        # Streaming:
        async for chunk in gateway.stream(messages, model="configured-sentiment-model"):
            print(chunk.content, end="")
    """

    _models_config: dict[str, Any] | None = None  # a catalog of its own; None: the one in force

    def __init__(self, config: EngineConfig, db_engine: "AsyncEngine | None" = None):
        self.config = config
        self._db_engine = db_engine          # set via initialize() at boot
        self._breakers: dict[str, CircuitBreaker] = {}   # one for each model: a dead one holds back no other
        self._latency_samples: list[float] = []
        self._spend_cache: tuple[float, float] | None = None  # (monotonic_ts, spend_usd)
        self._quota_blocked_until: dict[str, float] = {}          # wall-clock end of a block, per quota key
        self._quota_block_set: dict[str, tuple[float, str]] = {}  # when it was set or ended, and by what
        self._key_refused_since: dict[str, float] = {}           # the first refusal of a key that was not accepted since
        self.allowance = Allowance(self)     # the daily allowance (S-147); works once initialize() ran

        # Configure litellm
        # Note: Do NOT set litellm.api_base globally — each model specifies
        # its own api_base/api_key in models.yaml.  The global api_base would
        # override per-call kwargs for providers that use a different base URL.
        litellm.api_key = config.litellm_master_key
        litellm.drop_params = True  # Don't fail on unsupported params

    async def initialize(self, db_engine: "AsyncEngine") -> None:
        """Take the pauses of the models and the quota blocks from before the restart. Non-fatal."""
        self._db_engine = db_engine
        try:
            for name in self._build_model_candidates(None):
                self._breakers[name] = await CircuitBreaker.restore(f"llm:{name}", db_engine)
            logger.info("LLM circuit breakers restored from DB: %s", list(self._breakers.values()))
        except Exception as exc:
            logger.warning("CB restore failed (non-fatal), using fresh CB: %s", exc)
        try:
            await self._quota_restore()
        except Exception as exc:
            logger.warning("Quota block restore failed (non-fatal): %s", exc)
        await self.allowance.start(db_engine)

    def _breaker(self, model: str) -> CircuitBreaker:
        """The breaker of one model, with the numbers of ``routing`` that are in force now."""
        name, rule = normalize_model_id(model), get_routing_config()
        breaker = self._breakers.setdefault(name, CircuitBreaker(name=f"llm:{name}"))
        breaker.threshold = int(rule["pause_after"])
        breaker.reset_after, breaker.longest = (float(rule[key]) * 60 for key in ("pause_minutes", "pause_max_minutes"))
        return breaker

    def _awake(self, candidates: list[str]) -> list[str]:
        """The candidates without the ones that are paused because they gave no answer several times in a row.

        The next one steps in only when routing.stand_in_when names a failure as a reason. The owner's own
        chat asks a paused model when nobody else is left: that request says whether it is back.
        """
        awake = [name for name in candidates if not self._breaker(name).is_open()]
        if awake and awake[0] != candidates[0] and not {"timeout", "error"} & set(get_routing_config()["stand_in_when"]):
            awake = []
        return awake or (candidates[:1] if turn_class() == OPERATOR_CHAT else [])

    def paused(self) -> dict[str, float]:
        """The models of the general work that are paused now, and the epoch second at which each is asked again."""
        left = {name: self._breaker(name).seconds_left for name in self._build_model_candidates(None)}
        return {name: _wall_clock() + seconds for name, seconds in left.items() if seconds}

    def nobody_until(self) -> float:
        """The epoch second at which general work can be asked for again; 0.0 when a model can take it now."""
        names, paused = self._build_model_candidates(None), self.paused()
        others = {"timeout", "error"} & set(get_routing_config()["stand_in_when"])
        if names[0] not in paused or (others and len(paused) < len(names)):
            return 0.0
        return min(paused.values()) if others else paused[names[0]]

    def _paused_text(self, candidates: list[str]) -> str:
        ends = [_wall_clock() + self._breaker(name).seconds_left for name in candidates]
        return (f"Circuit breaker open — {', '.join(candidates)} gave no answer several times in a row. "
                f"Asked again at {_utc_text(min(ends))}")

    async def _cb_persist(self, model: str) -> None:
        """Fire-and-forget helper — persist the breaker of a model to DB."""
        if self._db_engine is None:
            return
        try:
            await self._breaker(model).persist(self._db_engine)
        except Exception as exc:
            logger.debug("CB persist failed (non-fatal): %s", exc)

    def _load_models(self) -> dict[str, Any]:
        """The catalog in force. The loader caches it, and drops its cache when the app changed a model."""
        return self._models_config if self._models_config is not None else load_catalog()

    def _resolve_model(self, model: str) -> tuple[str, dict[str, Any]]:
        """Resolve model alias to (litellm_model_string, extra_kwargs).

        Returns the litellm model identifier and any per-model overrides
        (``api_key``, ``api_base``, ``temperature``, etc.) from models.yaml:
        what the provider itself is called with. A request is sent there only when the
        catalog does not route the model through the LiteLLM service (``_through_service``);
        the allowance reads the provider's key from here to ask the provider its limit.
        """
        import os

        models = self._load_models()
        model_id = normalize_model_id(model)
        model_entries = models.get("models", {})
        model_def = model_entries.get(model_id, {})
        litellm_block = model_def.get("litellm", {})
        litellm_model = litellm_block.get("model", model)

        extra: dict[str, Any] = {}

        # Per-model api_key (supports "os.environ/VAR" syntax)
        raw_key = litellm_block.get("api_key", "")
        if raw_key:
            if raw_key.startswith("os.environ/"):
                env_var = raw_key.split("/", 1)[1]
                resolved_key = os.environ.get(env_var, "")
                if resolved_key:
                    extra["api_key"] = resolved_key
            else:
                extra["api_key"] = raw_key

        # Per-model api_base
        raw_base = litellm_block.get("api_base", "")
        if raw_base:
            extra["api_base"] = raw_base

        # Forward any other litellm params (temperature, max_tokens, etc.)
        _reserved = {"model", "api_key", "api_base"}
        for k, v in litellm_block.items():
            if k not in _reserved and v is not None:
                extra[k] = v

        return litellm_model, extra

    def _through_service(self, alias: str, kwargs: dict[str, Any], thinking: bool = False, at_once: bool = False) -> bool:
        """Send this request to the LiteLLM service when the catalog routes the model through it.

        The owner's design (19 December 2026): her gateway holds the guards, the LiteLLM service
        routes to a provider, and the catalog says so (``routeSkill: litellm`` on a model's entry,
        which this code ignored until now: it called the provider itself). The service knows each
        model by the catalog's alias and holds the provider's address and key, so the request
        names the alias and carries the service's key, not the provider's. An entry with another
        ``routeSkill``, or no address for the service, is sent to its provider as before.
        Returns True when ``kwargs`` now points at the service.
        """
        model_id = normalize_model_id(alias)
        entry = (self._load_models().get("models", {}) or {}).get(model_id, {}) or {}
        base = (env("LITELLM_URL") or "").rstrip("/")
        if str(entry.get("routeSkill") or "").lower() != "litellm" or not base:
            return False
        # A model added or changed in the app has a name of its own at the service (catalog_overlay.py).
        kwargs["model"] = f"openai/{entry.get('serviceName') or model_id}"  # the service speaks the OpenAI protocol
        kwargs["api_base"] = base if base.endswith("/v1") else f"{base}/v1"
        kwargs["api_key"] = env("LITELLM_MASTER_KEY") or "not-set"
        if entry.get("tier") == "local":
            # The library and the service each give up after ten minutes and ask again, twice, without a word. A slow
            # machine then starts to read from the beginning and never ends; what was given up keeps it busy.
            limit = int(self._time_for(model_id, kwargs.get("max_tokens") or self.config.default_max_tokens))
            kwargs.update(timeout=limit, max_retries=0)
            kwargs["extra_headers"] = {**kwargs.get("extra_headers", {}),
                                       "x-litellm-timeout": str(limit), "x-litellm-num-retries": "0"}
        if entry.get("tier") == "local" and (at_once or (entry.get("serviceName") and not entry.get("reasoning"))):
            # "Reasoning" is off for it on the Models page, or this request wants a plain answer. llama.cpp, vLLM and Strata read this switch; a model
            # that thinks anyway writes for minutes on a processor before its first word.
            body = kwargs.setdefault("extra_body", {})
            body["chat_template_kwargs"] = {**body.get("chat_template_kwargs", {}), "enable_thinking": thinking}
        return True

    @staticmethod
    def _answered_by(response: Any, alias: str, via_service: bool) -> str | None:
        """The model that answered, for the usage row; None when only the name asked for came back.

        The LiteLLM service stamps every answer with the name the request asked for, so through
        it the model a provider's router chose is not known: no name is stored in its place.
        """
        answered = getattr(response, "model", None)
        if not answered:
            return None
        asked = normalize_model_id(alias)
        name = str(answered).split("/", 1)[-1]
        if via_service and (normalize_model_id(name) == asked or name.startswith(SERVICE_PREFIX)):
            return None
        return answered

    def _get_fallback_chain(self) -> list[str]:
        """Get fallback model chain from models.yaml (alias IDs)."""
        routing = get_routing_config()
        fallbacks = routing.get("fallbacks", [])
        return [normalize_model_id(str(m)) for m in fallbacks]

    def _build_model_candidates(self, primary_model: str | None) -> list[str]:
        """Build ordered unique candidate list: the model asked for, the main model, the configured fallbacks.

        The main model does not step in where that would send work of a machine at home to the cloud.
        """
        main = normalize_model_id(self.config.default_model)
        primary = normalize_model_id(primary_model or main)
        candidates: list[str] = [primary]
        if main and main != primary and (self._is_local(main) or not self._is_local(primary)):
            candidates.append(main)
        for fallback in self._get_fallback_chain():
            if fallback and fallback not in candidates:
                candidates.append(fallback)
        return candidates

    def _may_answer(self, model: str | None, strict_model: bool) -> list[str]:
        """The candidates this turn allows. Raises when only a model at home may answer and there is none."""
        candidates = self._build_model_candidates(model)
        if strict_model or _who_speaks.get() == NO_STAND_IN:
            candidates = candidates[:1]
        if _who_speaks.get() == AT_HOME:
            candidates = [name for name in candidates if self._is_local(name)]
            if not candidates:
                raise self._refused(model, NOBODY_AT_HOME)
        return candidates

    def _is_paid_model(self, candidate: str) -> bool:
        """Whether a candidate (bare id, no 'litellm/' prefix) costs money: its tier says so, or its price."""
        bare = candidate.split("/", 1)[1] if "/" in candidate else candidate
        models = self._load_models().get("models", {})
        entry = (models.get(bare) if isinstance(models, dict) else None) or {}
        cost = entry.get("cost") or {}
        return entry.get("tier") == "paid" or any(float(cost.get(side) or 0) > 0 for side in ("input", "output"))

    async def _get_today_spend_usd(self) -> float:
        """Total model_usage.cost_usd since UTC midnight, cached for 5 minutes.

        Avoids a DB round-trip on every single LLM call while still giving
        the daily spend cap a real, reasonably fresh number to check against.
        """
        now = time.monotonic()
        cached = getattr(self, "_spend_cache", None)
        if cached and (now - cached[0]) < 300:
            return cached[1]
        if self._db_engine is None:
            return 0.0
        try:
            from sqlalchemy import text
            async with self._db_engine.connect() as conn:
                result = await conn.execute(text(
                    "SELECT COALESCE(SUM(cost_usd), 0) FROM aria_data.model_usage "
                    "WHERE created_at >= date_trunc('day', NOW())"
                ))
                spend = float(result.scalar() or 0.0)
        except Exception as exc:
            logger.debug("Daily spend lookup failed (non-fatal): %s", exc)
            spend = 0.0
        self._spend_cache = (now, spend)
        return spend

    async def _filter_candidates_by_budget(self, candidates: list[str]) -> list[str]:
        """Drop paid-tier FALLBACK candidates once the daily spend cap is reached.

        Safety rail for paid fallback models added to the auto
        fallback chain — without this, a sustained failure loop retrying a
        paid model every few minutes for hours could run up real cost with
        no ceiling. Disable via LLM_DAILY_SPEND_CAP_USD=0.

        Only ever filters candidates[1:] (the automatic fallback chain) —
        an explicitly requested primary model (candidates[0]) is always
        honored even if it's paid-tier, since that's a deliberate choice,
        not a runaway retry.
        """
        if len(candidates) < 2 or not any(self._is_paid_model(c) for c in candidates[1:]):
            return candidates
        try:
            cap = float(os.environ.get("LLM_DAILY_SPEND_CAP_USD", "3.0"))
        except ValueError:
            cap = 3.0
        if cap <= 0:
            return candidates  # cap disabled
        spend = await self._get_today_spend_usd()
        if spend < cap:
            return candidates
        primary, rest = candidates[0], candidates[1:]
        filtered_rest = [c for c in rest if not self._is_paid_model(c)]
        logger.warning(
            "Daily LLM spend cap reached ($%.2f >= $%.2f) — dropping paid fallback candidates: %s",
            spend, cap, [c for c in rest if c not in filtered_rest],
        )
        return [primary, *filtered_rest]

    def _get_retry_policy(self, candidate: str) -> dict[str, Any]:
        """Return the candidate's declarative provider retry policy."""
        model_id = normalize_model_id(candidate)
        entry = self._load_models().get("models", {}).get(model_id, {})
        policy = entry.get("retry_policy", {})
        return policy if isinstance(policy, dict) else {}

    def _quota_policy_key(self, candidate: str) -> str | None:
        """Return the shared quota key for a candidate, if configured."""
        value = self._get_retry_policy(candidate).get("quota_key")
        return str(value) if value else None

    def _quota_policy(self, key: str) -> dict[str, Any]:
        """The retry policy of a catalog model that draws on this quota key; {} when none does."""
        for entry in self._load_models().get("models", {}).values():
            policy = entry.get("retry_policy") if isinstance(entry, dict) else None
            if isinstance(policy, dict) and str(policy.get("quota_key") or "") == key:
                return policy
        return {}

    def _is_quota_error(self, exc: Exception, candidate: str) -> bool:
        """Quota exhaustion: the provider's HTTP status together with one of its markers (catalog policy).

        A marker alone never counts: error text can repeat what a request contained. The status
        alone does not either: a per-minute limit answers with the same status.
        """
        policy = self._get_retry_policy(candidate)
        markers = policy.get("quota_error_markers", [])
        message = str(exc).lower()
        if not markers or not any(str(marker).lower() in message for marker in markers):
            return False
        statuses = policy.get("quota_error_status") or []
        statuses = statuses if isinstance(statuses, list) else [statuses]
        return str(getattr(exc, "status_code", "")) in {str(status) for status in statuses}

    def _quota_cooldown_remaining(self, candidate: str) -> int:
        """Return remaining cooldown seconds for the candidate's quota scope."""
        key = self._quota_policy_key(candidate)
        if not key:
            return 0
        return max(0, int(self._quota_blocked_until.get(key, 0.0) - _wall_clock()))

    def _activate_quota_cooldown(self, candidate: str, error: object = "") -> None:
        """Hold back the requests of a shared quota until the instant the catalog rule gives."""
        key = self._quota_policy_key(candidate)
        if not key:
            return
        now = _wall_clock()
        deadline, rule = quota_deadline(self._get_retry_policy(candidate), str(error), now)
        if deadline > now:
            self._quota_blocked_until[key] = deadline
            self._quota_block_set[key] = (now, rule)
            logger.warning("Quota %s exhausted; requests held back until %s (%s)", key, _utc_text(deadline), rule)
            safe_fire_and_forget(self._quota_persist(key), name="quota-block-persist")

    def _key_is_refused(self, exc: Exception, candidate: str) -> bool:
        """Whether the provider of a shared quota does not know the key (any more): every request on it will fail."""
        return getattr(exc, "status_code", None) == 401 and self._quota_policy_key(candidate) is not None

    def refuse_key(self, key: str) -> None:
        """Hold back the requests of a quota whose key the provider refuses, as for a quota that is used up.
        The provider's counter lifts it once it answers again: a new key needs no other step."""
        now = _wall_clock()
        if self.quota_block(key)[1] != KEY_REFUSED:
            logger.error("Quota %s: %s", key, KEY_REFUSED_TEXT)
        self._quota_blocked_until[key], self._quota_block_set[key] = now + 3600, (now, KEY_REFUSED)
        self._key_refused_since.setdefault(key, now)
        safe_fire_and_forget(self._quota_persist(key), name="quota-block-persist")

    def accept_key(self, key: str | None) -> None:
        """The provider answered with this key: it is not refused (any more)."""
        self._key_refused_since.pop(key or "", None)

    def provider_keys(self) -> list[dict[str, Any]]:
        """Per provider key this process can judge (a quota key of the catalog): the provider's label, and since when
        (epoch seconds) the key is refused, None when no refusal was seen. The block of an hour can have ended: until
        the provider accepts the key it counts as refused. Never the key itself. A provider without a key is left out."""
        found: dict[str, dict[str, Any]] = {}
        for alias, entry in self._load_models().get("models", {}).items():
            key = self._quota_policy_key(alias)
            if not key or key in found:
                continue
            since = self._key_refused_since.get(key)
            if since is not None or self._resolve_model(alias)[1].get("api_key"):
                found[key] = {"provider": str(entry.get("provider_label") or key), "refused_since": since}
        return list(found.values())

    def quota_block(self, key: str) -> tuple[float, str]:
        """(wall-clock end, rule) of the block that stands on this quota key; (0.0, "") when none does."""
        until = self._quota_blocked_until.get(key, 0.0)
        return (until, self._quota_block_set.get(key, (0.0, ""))[1]) if until > _wall_clock() else (0.0, "")

    async def clear_quota_block(self, key: str, by: str) -> bool:
        """End the block on a quota key now and store that; True when one stood here. ``by``: operator, counter."""
        stood = self._quota_blocked_until.pop(key, 0.0) > _wall_clock()
        self._quota_block_set[key] = (_wall_clock(), f"cleared_by_{by}")
        self.accept_key(key)
        if stood:
            logger.warning("Quota %s: block ended by the %s", key, by)
        await self._quota_persist(key)
        return stood

    async def _quota_persist(self, key: str) -> None:
        """Store the block of a quota key in aria_engine.provider_quota_state (ORM, non-fatal)."""
        if self._db_engine is None:
            return
        try:
            from datetime import datetime, timezone
            from sqlalchemy.dialects.postgresql import insert as pg_insert
            from db.models import EngineProviderQuotaState

            until = self._quota_blocked_until.get(key)
            values = {
                "blocked_until": datetime.fromtimestamp(until, tz=timezone.utc) if until else None,
                "blocked_rule": self._quota_block_set.get(key, (0.0, None))[1],
                "updated_at": datetime.fromtimestamp(_wall_clock(), tz=timezone.utc),
            }
            statement = pg_insert(EngineProviderQuotaState).values(quota_key=key, **values)
            async with self._db_engine.begin() as conn:
                await conn.execute(statement.on_conflict_do_update(index_elements=["quota_key"], set_=values))
        except Exception as exc:
            logger.warning("Quota block not stored (non-fatal): %s", exc)

    async def _quota_restore(self) -> None:
        """Take over the blocks an earlier process stored and that have not ended.

        A stored deadline is never trusted beyond the one the catalog rule would set at this moment
        (for a daily quota: the next 00:00 UTC plus the margin).
        """
        from sqlalchemy import select
        from db.models import EngineProviderQuotaState as State

        async with self._db_engine.connect() as conn:
            rows = (await conn.execute(select(State.quota_key, State.blocked_until, State.blocked_rule))).all()
        now = _wall_clock()
        for key, until, rule in rows:
            policy = self._quota_policy(key)
            if not policy or until is None or until.timestamp() <= now or rule == KEY_REFUSED:
                continue  # a key the catalog no longer names, a block that has ended, or a restart with a new key
            bound = quota_deadline(policy, "", now)[0]
            if min(until.timestamp(), bound) > now:
                self._quota_blocked_until[key] = min(until.timestamp(), bound)
                self._quota_block_set[key] = (now, rule or "restored")
        logger.info("Quota blocks restored from DB: %d", len(self._quota_blocked_until))

    async def _quota_review(self, key: str, report: dict[str, Any] | None, asked: float) -> None:
        """Lift a block that no longer stands; called after each question to the provider's counter.

        Either the counter, asked after the block was set, shows requests remaining; or the stored
        state was cleared after this process set its block (the operator, another API process).
        """
        if self._quota_blocked_until.get(key, 0.0) <= _wall_clock():
            return
        since = self._quota_block_set.get(key, (0.0, ""))[0]
        if report and report.get("remaining", 0) > 0 and asked >= since:
            await self.clear_quota_block(key, by="counter")
            return
        from sqlalchemy import select
        from db.models import EngineProviderQuotaState as State

        async with self._db_engine.connect() as conn:
            row = (await conn.execute(
                select(State.blocked_until, State.updated_at).where(State.quota_key == key)
            )).first()
        ended = row is not None and (row[0] is None or row[0].timestamp() <= _wall_clock())
        if ended and row[1] is not None and row[1].timestamp() > since:
            self._quota_blocked_until.pop(key, None)
            self.accept_key(key)
            logger.warning("Quota %s: block ended in the stored state (the operator or another process)", key)

    def _filter_quota_cooldown_candidates(self, candidates: list[str]) -> list[str]:
        """Skip candidates whose configured shared quota is cooling down."""
        available: list[str] = []
        for candidate in candidates:
            remaining = self._quota_cooldown_remaining(candidate)
            if remaining:
                logger.info("Skipping %s during quota cooldown (%ss remaining)", candidate, remaining)
                # Does the block still stand? The provider's counter is asked, at most once per catalog period.
                self.allowance.keep_fresh(self._quota_policy_key(candidate))
                continue
            available.append(candidate)
        return available

    def _record_attempt(
        self,
        candidate: str | None,
        call_kind: str,
        *,
        started: float | None = None,
        answer: LLMResponse | None = None,
        error: object = None,
        response_model: str | None = None,
        answer_id: str | None = None,
    ) -> None:
        """Write one aria_data.model_usage row for one attempt. Never raises, never waits.

        ``answer_id``: the id of an answer that came back without the name of the model that gave
        it (through the LiteLLM service); the row is written at once and named afterwards.

        The kinds are in aria_engine/telemetry.py. latency_ms is this attempt alone, counted from
        ``started`` (NULL when nothing was sent); ``response_model`` is the model id in the
        provider's answer. Without a database engine nothing is written.
        """
        if self._db_engine is None:
            return
        try:
            from sqlalchemy.ext.asyncio import AsyncSession
            from aria_engine.telemetry import log_model_usage

            engine = self._db_engine
            if isinstance(error, BaseException):
                error = f"{type(error).__name__}: {error}".rstrip(": ")
            sessions = lambda: AsyncSession(engine, expire_on_commit=False)  # noqa: E731
            row_id = uuid.uuid4()
            if answer_id and not response_model and error is None:
                safe_fire_and_forget(self._name_the_answer(sessions, row_id, candidate, answer_id),
                                     name="telemetry-llm-answered-by")
            safe_fire_and_forget(log_model_usage(
                sessions,
                row_id=row_id,
                model=normalize_model_id(candidate or self.config.default_model),
                input_tokens=int(getattr(answer, "input_tokens", 0) or 0),
                output_tokens=int(getattr(answer, "output_tokens", 0) or 0),
                cost_usd=float(getattr(answer, "cost_usd", 0.0) or 0.0),
                latency_ms=None if started is None else int((time.monotonic() - started) * 1000),
                success=error is None,
                error_message=str(error) if error else None,
                call_kind=call_kind,
                response_model=response_model,
                request_class=turn_class(),
            ), name=f"telemetry-llm-{call_kind}")
        except Exception as exc:
            logger.warning("Usage row of a %s attempt was not written (non-fatal): %s", call_kind, exc)

    async def _model_that_answered(self, alias: str | None, answer_id: str) -> str | None:
        """Ask the provider which model gave the answer ``answer_id``. None when it does not say.

        The catalog names, by ``provider_label``, the provider that can be asked and how
        (``answered_by`` in aria_models/models.yaml). It is asked with its own key and no other
        credential, after the waits the catalog gives: it knows an answer a few seconds late.
        Not a model call: nothing here is counted against an allowance.
        """
        catalog = self._load_models()
        entry = (catalog.get("models", {}) or {}).get(normalize_model_id(alias or self.config.default_model), {}) or {}
        how = (catalog.get("answered_by") or {}).get(str(entry.get("provider_label") or ""))
        key = self._resolve_model(alias or self.config.default_model)[1].get("api_key")
        if not how or not key or not answer_id:
            return None
        url = f"{how['url']}?{how.get('id_param', 'id')}={answer_id}"
        for wait in how.get("wait_seconds") or [5]:
            await asyncio.sleep(float(wait))
            status, body = await ask_provider(url, {"Authorization": f"Bearer {key}"}, float(how.get("timeout_seconds", 6)))
            if status == 200:
                value: Any = body
                for part in str(how.get("field", "data.model")).split("."):
                    value = value.get(part) if isinstance(value, dict) else None
                return str(value) if value else None
        return None

    async def _name_the_answer(self, sessions, row_id, alias: str | None, answer_id: str) -> None:
        """Set, on the usage row just written, the model the provider says answered. Never raises."""
        try:
            answered = await self._model_that_answered(alias, answer_id)
            if answered:
                from aria_engine.telemetry import name_the_answer
                await name_the_answer(sessions, row_id, answered)
        except Exception as exc:
            logger.info("The model that answered %s was not learned (non-fatal): %s", answer_id, exc)

    def _why_nobody(self, model: str | None) -> str:
        rules = {self.quota_block(key)[1] for name in self._build_model_candidates(model) if (key := self._quota_policy_key(name))}
        return KEY_REFUSED_TEXT if KEY_REFUSED in rules else "All configured LLM candidates are in quota cooldown"

    def _refused(self, model: str | None, reason: str) -> LLMError:
        """The error of a call that was sent to no provider; its usage row is marked not_sent."""
        self._record_attempt(model, "not_sent", error=reason)
        return LLMError(reason)

    def _outside_quota_of(self, candidate: str, others: list[str]) -> list[str]:
        """The models of ``others`` that draw on another quota than ``candidate``, or on none."""
        key = self._quota_policy_key(candidate)
        return [other for other in others if self._quota_policy_key(other) != key]

    def _who_follows(self, error: Exception, reason: str, asked: list[str], rest: list[str]) -> list[str]:
        """Who is asked after the last of ``asked`` gave no answer, as routing.retries and routing.stand_in_when say."""
        rule, last = get_routing_config(), asked[-1]
        if reason in ("quota", "key"):  # the rest of that quota is used up too; a model outside it can still answer
            rest = self._outside_quota_of(last, rest)
        elif _worth_asking_again(error) and not self._is_local(last) and asked.count(last) <= int(rule["retries"]):
            return [last, *rest]
        return rest if reason in rule["stand_in_when"] else []

    def _not_held_back(self, candidates: list[str]) -> list[str]:
        """The candidates without the ones whose quota is blocked; the others only when that is a reason to step in."""
        free = self._filter_quota_cooldown_candidates(candidates)
        if free and candidates[0] not in free:
            rule = self.quota_block(self._quota_policy_key(candidates[0]))[1]
            if ("key" if rule == KEY_REFUSED else "quota") not in get_routing_config()["stand_in_when"]:
                return []
        return free

    def unmetered_models(self, key: str) -> list[str]:
        """The models general work would be sent to that need nothing of this quota and cost nothing."""
        names = self._build_model_candidates(None)
        return [name for name in (names if "quota" in get_routing_config()["stand_in_when"] else names[:1])
                if self._quota_policy_key(name) != key and not self._is_paid_model(name) and not self._breaker(name).seconds_left]

    async def _allowance_gate(self, candidates: list[str]) -> list[str]:
        """Keep back a request the daily allowance does not cover (S-147); returns who may be asked.

        A free model outside the quota (one of the owner's own) is asked instead when there is one.
        Otherwise raises AllowanceRefusal with the allowance's own text and marks the usage row
        allowance_refused. It is not a provider failure: neither the circuit breaker nor the
        quota cooldown hears of it.
        """
        reason = await self.allowance.refusal(turn_class(), candidates)
        if reason:
            others = [c for c in self._outside_quota_of(candidates[0], candidates) if not self._is_paid_model(c)]
            if others and "quota" in get_routing_config()["stand_in_when"]:
                return others
            self._record_attempt(candidates[0], REFUSED_KIND, error=reason)
            guard_events.record("allowance", "request_kept_back", reason, source="llm_gateway",
                                period=guard_events.DAY)
            raise AllowanceRefusal(reason)
        return candidates

    def _is_circuit_open(self) -> bool:
        """Whether no model takes general work now."""
        return bool(self.nobody_until())

    @staticmethod
    def _provider_safe_tool_call(call: Any) -> Any:
        """A stored tool call in the shape strict providers require.

        Adds the missing "type", and wraps arguments that are not a JSON object
        (a model cut off mid-call leaves truncated JSON): providers reject the
        whole request for one such call, which failed every later turn of the session.
        """
        if not isinstance(call, dict):
            return call
        safe = call if call.get("type") else {**call, "type": "function"}
        function = safe.get("function")
        if isinstance(function, dict):
            arguments = function.get("arguments")
            try:
                valid = isinstance(arguments, str) and isinstance(json.loads(arguments), dict)
            except ValueError:
                valid = False
            if not valid:
                repaired = json.dumps(arguments) if isinstance(arguments, dict) else json.dumps(
                    {"_unparseable_arguments": str(arguments)[:500]}
                )
                safe = {**safe, "function": {**function, "arguments": repaired}}
        return safe

    @staticmethod
    def _normalize_messages_for_provider(
        messages: list[dict[str, Any]],
        *,
        enable_thinking: bool,
    ) -> list[dict[str, Any]]:
        """Normalize outbound messages for provider compatibility.

        Moonshot/Kimi rejects assistant tool-call messages when thinking mode is
        enabled and ``reasoning_content`` is absent. We defensively ensure that
        field exists for every assistant tool-call message.

        Some OpenAI-compatible backends (e.g. local mlx_lm.server) reject any
        request containing more than one ``system`` message, or a ``system``
        message that isn't first. Aria's context builder appends several
        system-role messages (session prompt, memory recall, archive recall,
        context-monitor warnings, delegation guidance, etc.) throughout the
        message list, so we coalesce all of them into a single leading system
        message here rather than at every call site.
        """
        normalized: list[dict[str, Any]] = []
        system_parts: list[str] = []
        for message in messages:
            if not isinstance(message, dict):
                normalized.append(message)
                continue

            entry: dict[str, Any] = dict(message)
            if entry.get("role") == "assistant" and entry.get("tool_calls"):
                entry.setdefault("content", "")
                # Strict providers ignore a tool call without "type" and then reject the
                # tool result that follows ("No function call found for function call output").
                entry["tool_calls"] = [
                    LLMGateway._provider_safe_tool_call(call) for call in entry["tool_calls"]
                ]
                if enable_thinking and "reasoning_content" not in entry:
                    entry["reasoning_content"] = entry.get("thinking") or "[reasoning_unavailable]"

            if entry.get("role") == "system":
                content = entry.get("content")
                if content:
                    system_parts.append(str(content))
                continue

            normalized.append(entry)

        if system_parts:
            normalized.insert(0, {"role": "system", "content": "\n\n".join(system_parts)})

        return normalized

    def estimate_tokens_for_messages(
        self,
        *,
        model: str | None,
        messages: list[dict[str, Any]],
    ) -> int:
        """Estimate prompt tokens for telemetry/accounting when provider usage is missing."""
        resolved_model, _ = self._resolve_model(model or self.config.default_model)
        try:
            estimated = token_counter(model=resolved_model, messages=messages)
            return int(estimated or 0)
        except Exception:
            text = " ".join(str(m.get("content", "")) for m in messages)
            return max(1, int(len(text.split()) * 1.35)) if text.strip() else 0

    def estimate_tokens_for_text(
        self,
        *,
        model: str | None,
        text: str,
    ) -> int:
        """Estimate completion tokens for plain generated text."""
        if not text or not text.strip():
            return 0
        resolved_model, _ = self._resolve_model(model or self.config.default_model)
        try:
            estimated = token_counter(
                model=resolved_model,
                messages=[{"role": "assistant", "content": text}],
            )
            return int(estimated or 0)
        except Exception:
            return max(1, int(len(text.split()) * 1.35))

    def _is_local(self, candidate: str) -> bool:
        """Whether a candidate runs on a machine of the owner's own (tier ``local``)."""
        entry = (self._load_models().get("models", {}) or {}).get(normalize_model_id(candidate)) or {}
        return entry.get("tier") == "local"

    def _patience(self, candidate: str) -> float:
        """Seconds without a sign of life from a candidate.

        A machine at home reads the whole prompt before its first word, and may have to load the model
        before that: that is slow, not broken. One that is off refuses the connection at once.
        """
        limit = float(get_routing_config()["timeout"])
        return max(limit, _local_seconds()) if self._is_local(candidate) else limit

    def _time_for(self, candidate: str, max_tokens: int) -> float:
        """Seconds for one answer of at most ``max_tokens``: a longer answer than the usual gets more, in proportion."""
        return self._patience(candidate) * max(1.0, max_tokens / self.config.default_max_tokens)

    async def complete(
        self,
        messages: list[dict[str, str]],
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        tools: list[dict[str, Any]] | None = None,
        tools_at_home: list[dict[str, Any]] | None = None,
        enable_thinking: bool = False,
        call_kind: str | None = None,
        strict_model: bool = False,
        at_once: bool = False,
    ) -> LLMResponse:
        """
        Send a completion request to the LLM.

        Args:
            messages: Chat messages [{role, content}]
            model: Model to use (resolved via models.yaml)
            temperature: Override temperature
            max_tokens: Override max tokens
            tools: Tool definitions for function calling
            tools_at_home: The shorter list a model at home gets in their place (deferred.py)
            enable_thinking: Request thinking/reasoning tokens
            call_kind: Kind of the usage row when the caller knows it ("summary");
                otherwise the answer decides (tool_iteration or final)
            strict_model: Do not silently rotate to another catalog model.
            at_once: A model at home answers without thinking first, whatever its page says.

        Returns:
            LLMResponse with content, thinking, tool_calls, usage stats
        """
        candidates = self._may_answer(model, strict_model)
        candidates = await self._filter_candidates_by_budget(candidates)
        candidates = self._not_held_back(candidates)
        if not candidates:
            raise self._refused(model, self._why_nobody(model))
        reachable, candidates = candidates, self._awake(candidates)
        if not candidates:
            raise self._refused(model, self._paused_text(reachable))
        candidates = await self._allowance_gate(candidates)
        last_error: Exception | None = None

        for idx, candidate in enumerate(candidates):
            resolved_model, model_extra = self._resolve_model(candidate)

            provider_messages = self._normalize_messages_for_provider(
                messages,
                enable_thinking=enable_thinking,
            )
            # Only the server writes the operator-notice label (S-277) and the allowance label (S-147).
            provider_messages = guard_line(guard_label(provider_messages, self.config))
            provider_messages = with_reader(provider_messages, self._is_local(candidate))
            if self._is_local(candidate):
                provider_messages = steady_first(provider_messages)

            kwargs: dict[str, Any] = {
                "model": resolved_model,
                "messages": provider_messages,
                "temperature": self.config.default_temperature if temperature is None else temperature,
                "max_tokens": max_tokens or self.config.default_max_tokens,
                "drop_params": True,  # let litellm drop unsupported params per provider
            }
            kwargs.update(model_extra)

            offered = tools if tools_at_home is None or not self._is_local(candidate) else tools_at_home
            if offered:
                kwargs["tools"] = offered
                kwargs["tool_choice"] = "auto"

            if enable_thinking:
                from aria_engine.thinking import build_thinking_params
                thinking_params = build_thinking_params(resolved_model, enable=True)
                kwargs.update(thinking_params)

            via_service = self._through_service(candidate, kwargs, thinking=enable_thinking, at_once=at_once)
            time_limit = self._time_for(candidate, max_tokens or self.config.default_max_tokens)
            start = time.monotonic()
            try:
                response = await asyncio.wait_for(
                    acompletion(**kwargs),
                    timeout=time_limit,
                )
                elapsed_ms = int((time.monotonic() - start) * 1000)
                self._breaker(candidate).record_success()
                self.accept_key(self._quota_policy_key(candidate))
                safe_fire_and_forget(self._cb_persist(candidate), name="cb-persist-success")
                self._latency_samples.append(elapsed_ms)

                choice = response.choices[0]
                content = choice.message.content or ""
                thinking = getattr(choice.message, "reasoning_content", None)

                if not thinking:
                    from aria_engine.thinking import extract_thinking_from_response
                    thinking = extract_thinking_from_response(response)
                    if thinking:
                        from aria_engine.thinking import strip_thinking_from_content
                        content = strip_thinking_from_content(content)

                tool_calls_raw = getattr(choice.message, "tool_calls", None)
                if not tool_calls_raw:
                    content = unwrap_json_message_envelope(content)
                tool_calls = None
                if tool_calls_raw:
                    tool_calls = [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }
                        for tc in tool_calls_raw
                    ]

                usage = response.usage or {}

                if idx > 0:
                    logger.info(
                        "LLM completion fallback succeeded on candidate %s (attempt %d/%d)",
                        candidate,
                        idx + 1,
                        len(candidates),
                    )
                    # ARIA-REV-117: Record fallback metric
                    try:
                        from aria_engine.metrics import METRICS
                        METRICS.llm_fallback_total.labels(
                            primary_model=candidates[0],
                            fallback_model=candidate,
                        ).inc()
                    except Exception:
                        pass

                answer = LLMResponse(
                    content=content,
                    thinking=thinking,
                    tool_calls=tool_calls,
                    model=resolved_model,
                    answered_by=candidate,
                    input_tokens=getattr(usage, "prompt_tokens", 0),
                    output_tokens=getattr(usage, "completion_tokens", 0),
                    cost_usd=(getattr(response, "_hidden_params", {}).get("response_cost") or 0.0),
                    latency_ms=elapsed_ms,
                    finish_reason=choice.finish_reason or "",
                )
                self._record_attempt(
                    candidate, call_kind or ("tool_iteration" if tool_calls else "final"),
                    started=start, answer=answer, response_model=self._answered_by(response, candidate, via_service),
                    answer_id=str(getattr(response, "id", "") or "") if via_service else None,
                )
                return answer

            except asyncio.CancelledError:
                # The caller stopped waiting (its own time limit); the request was sent all the same.
                self._record_attempt(candidate, "failed", started=start, error="cancelled by the caller")
                raise
            except Exception as e:
                last_error = e
                quota_exhausted = self._is_quota_error(e, candidate)
                key_refused = not quota_exhausted and self._key_is_refused(e, candidate)
                if quota_exhausted:
                    self._activate_quota_cooldown(candidate, e)
                elif key_refused:
                    self.refuse_key(self._quota_policy_key(candidate))
                candidates[idx + 1:] = self._who_follows(
                    e, _reason_of(e, quota_exhausted, key_refused), candidates[:idx + 1], candidates[idx + 1:])
                has_next = idx < len(candidates) - 1
                if not (quota_exhausted or key_refused):  # neither says that the models cannot be reached
                    self._breaker(candidate).record_failure()
                    safe_fire_and_forget(self._cb_persist(candidate), name="cb-persist-failure")
                self._record_attempt(
                    candidate, "quota_refused" if quota_exhausted else "rotated" if has_next else "failed",
                    started=start, error=e,
                )
                # Candidate-specific errors can recover on another free model; an account-wide
                # free quota only on a model that does not draw on it.
                if has_next:
                    logger.info(
                        "LLM candidate %s failed; rotating to fallback %s: %s",
                        candidate,
                        candidates[idx + 1],
                        e,
                    )
                    continue
                if quota_exhausted:
                    logger.info("Provider quota exhausted; skipping remaining candidates in that quota scope")
                else:
                    logger.error(
                        "LLM completion failed on candidate %s (attempt %d/%d): %s",
                        candidate,
                        idx + 1,
                        len(candidates),
                        e,
                    )
                if isinstance(e, asyncio.TimeoutError):
                    raise LLMError(f"LLM completion timed out after {time_limit:g}s")
                raise LLMError(f"LLM completion failed: {e}") from e

        if isinstance(last_error, asyncio.TimeoutError):
            raise LLMError(f"LLM completion timed out after {self._patience(candidates[-1]):g}s")
        raise LLMError(f"LLM completion failed: {last_error}")

    async def make_image(self, prompt: str, *, model: str, size: str, timeout: float) -> bytes:
        """One picture from the image model ``model``, through the LiteLLM service like every other call.

        No other model steps in. A server that draws and is broken says nothing about the chat models, so the
        circuit breaker hears of nothing here. Neither the log nor the usage row holds the prompt.
        """
        import base64
        import binascii

        import httpx

        if not self._filter_quota_cooldown_candidates([model]):
            raise self._refused(model, "The quota of the image model is used up")
        await self._allowance_gate([model])
        call: dict[str, Any] = {}
        if not self._through_service(model, call):
            raise self._refused(model, f"The image model {model} has no route through the LiteLLM service")
        # num_retries: the service would ask three times, and a server at home would draw three times. It also drops
        # response_format for a model it does not know, and some servers answer with an address then.
        body = {"model": call["model"].split("/", 1)[1], "prompt": prompt, "size": size, "n": 1, "num_retries": 0}
        if self._is_local(model):
            body["extra_body"] = {"response_format": "b64_json"}
        start = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=10.0)) as client:
                answer = await client.post(f"{call['api_base']}/images/generations", json=body,
                                           headers={"Authorization": f"Bearer {call['api_key']}"})
            if answer.status_code != 200:
                raise LLMError(f"The image model answered HTTP {answer.status_code}: {_error_text(answer)}")
            data = base64.b64decode(answer.json()["data"][0]["b64_json"], validate=True)
            cost = float(answer.headers.get("x-litellm-response-cost") or 0)
        except asyncio.CancelledError:
            self._record_attempt(model, "image", started=start, error="cancelled by the caller")
            raise
        except LLMError as exc:
            self._record_attempt(model, "image", started=start, error=exc)
            raise
        except httpx.TimeoutException as exc:
            self._record_attempt(model, "image", started=start, error=type(exc).__name__)
            raise LLMError(f"The image model gave no picture within {timeout:g}s") from exc
        except httpx.HTTPError as exc:
            self._record_attempt(model, "image", started=start, error=type(exc).__name__)
            raise LLMError(f"The LiteLLM service could not be asked ({type(exc).__name__})") from exc
        except (ValueError, KeyError, IndexError, TypeError, binascii.Error) as exc:
            self._record_attempt(model, "image", started=start, error=f"no picture in the answer ({type(exc).__name__})")
            raise LLMError("The image model answered without a picture (it must give b64_json)") from exc
        self._record_attempt(model, "image", started=start, answer=LLMResponse(content="", cost_usd=cost))
        return data

    async def stream(
        self,
        messages: list[dict[str, str]],
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        tools: list[dict[str, Any]] | None = None,
        tools_at_home: list[dict[str, Any]] | None = None,
        enable_thinking: bool = False,
        call_kind: str | None = None,
        strict_model: bool = False,
    ) -> AsyncIterator[StreamChunk]:
        """
        Stream a completion response chunk by chunk.

        Yields StreamChunk objects with content/thinking deltas.
        """
        candidates = self._may_answer(model, strict_model)
        candidates = await self._filter_candidates_by_budget(candidates)
        candidates = self._not_held_back(candidates)
        if not candidates:
            raise self._refused(model, self._why_nobody(model))
        reachable, candidates = candidates, self._awake(candidates)
        if not candidates:
            raise self._refused(model, self._paused_text(reachable))
        candidates = await self._allowance_gate(candidates)
        last_error: Exception | None = None

        for idx, candidate in enumerate(candidates):
            resolved_model, model_extra = self._resolve_model(candidate)

            provider_messages = self._normalize_messages_for_provider(
                messages,
                enable_thinking=enable_thinking,
            )
            # Only the server writes the operator-notice label (S-277) and the allowance label (S-147).
            provider_messages = guard_line(guard_label(provider_messages, self.config))
            provider_messages = with_reader(provider_messages, self._is_local(candidate))
            if self._is_local(candidate):
                provider_messages = steady_first(provider_messages)

            kwargs: dict[str, Any] = {
                "model": resolved_model,
                "messages": provider_messages,
                "temperature": self.config.default_temperature if temperature is None else temperature,
                "max_tokens": max_tokens or self.config.default_max_tokens,
                "stream": True,
                "drop_params": True,  # let litellm drop unsupported params per provider
            }
            kwargs.update(model_extra)

            offered = tools if tools_at_home is None or not self._is_local(candidate) else tools_at_home
            if offered:
                kwargs["tools"] = offered
                kwargs["tool_choice"] = "auto"

            if enable_thinking:
                from aria_engine.thinking import build_thinking_params
                thinking_params = build_thinking_params(resolved_model, enable=True)
                kwargs.update(thinking_params)

            self._through_service(candidate, kwargs, thinking=enable_thinking)
            streamed_any_chunk = False
            time_limit = self._patience(candidate)
            start = time.monotonic()
            try:
                response = await asyncio.wait_for(
                    acompletion(**kwargs),
                    timeout=time_limit,
                )

                chunks = response.__aiter__()
                while True:  # the limit is for each chunk: a provider that falls silent does not hold the turn
                    try:
                        chunk = await asyncio.wait_for(anext(chunks), timeout=time_limit)
                    except StopAsyncIteration:
                        break
                    streamed_any_chunk = True
                    delta = chunk.choices[0].delta if chunk.choices else None
                    if not delta:
                        continue

                    tool_call_delta = None
                    delta_tool_calls = getattr(delta, "tool_calls", None)
                    if delta_tool_calls:
                        first_tc = delta_tool_calls[0]
                        tool_call_delta = {
                            "index": getattr(first_tc, "index", None),
                            "id": getattr(first_tc, "id", None),
                            "function": {
                                "name": getattr(getattr(first_tc, "function", None), "name", None),
                                "arguments": getattr(getattr(first_tc, "function", None), "arguments", None),
                            },
                        }

                    yield StreamChunk(
                        content=getattr(delta, "content", "") or "",
                        thinking=getattr(delta, "reasoning_content", "") or "",
                        tool_call_delta=tool_call_delta,
                        finish_reason=chunk.choices[0].finish_reason,
                        is_thinking=bool(getattr(delta, "reasoning_content", "")),
                        answered_by=candidate,
                    )

                self._breaker(candidate).record_success()
                self.accept_key(self._quota_policy_key(candidate))
                safe_fire_and_forget(self._cb_persist(candidate), name="cb-persist-stream-ok")
                if idx > 0:
                    logger.info(
                        "LLM streaming fallback succeeded on candidate %s (attempt %d/%d)",
                        candidate,
                        idx + 1,
                        len(candidates),
                    )
                    # ARIA-REV-117: Record fallback metric
                    try:
                        from aria_engine.metrics import METRICS
                        METRICS.llm_fallback_total.labels(
                            primary_model=candidates[0],
                            fallback_model=candidate,
                        ).inc()
                    except Exception:
                        pass
                # No response_model: on a stream the SDK puts the model it was asked for on every chunk.
                self._record_attempt(candidate, call_kind or "stream", started=start)
                return

            except (asyncio.CancelledError, GeneratorExit):
                # The caller stopped reading (client gone, time limit); the request was sent all the same.
                self._record_attempt(
                    candidate, "failed", started=start, error="stream closed by the caller before its end",
                )
                raise
            except Exception as e:
                last_error = e

                # If we've already emitted any chunk, we cannot safely switch
                # providers mid-stream without breaking turn semantics.
                if streamed_any_chunk:
                    self._record_attempt(candidate, "failed", started=start, error=e)
                    if isinstance(e, asyncio.TimeoutError):
                        raise LLMError(f"LLM streaming timed out after {time_limit:g}s")
                    raise LLMError(f"LLM streaming failed: {e}") from e

                quota_exhausted = self._is_quota_error(e, candidate)
                key_refused = not quota_exhausted and self._key_is_refused(e, candidate)
                if quota_exhausted:
                    self._activate_quota_cooldown(candidate, e)
                elif key_refused:
                    self.refuse_key(self._quota_policy_key(candidate))
                candidates[idx + 1:] = self._who_follows(
                    e, _reason_of(e, quota_exhausted, key_refused), candidates[:idx + 1], candidates[idx + 1:])
                has_next = idx < len(candidates) - 1
                if not (quota_exhausted or key_refused):
                    self._breaker(candidate).record_failure()
                    safe_fire_and_forget(self._cb_persist(candidate), name="cb-persist-stream-fail")
                self._record_attempt(
                    candidate, "quota_refused" if quota_exhausted else "rotated" if has_next else "failed",
                    started=start, error=e,
                )
                # Same reasoning as complete(): try the next candidate on any
                # pre-stream error (before any chunk has been emitted), not
                # just retriable ones.
                if has_next:
                    logger.info(
                        "LLM streaming candidate %s failed; rotating to fallback %s: %s",
                        candidate,
                        candidates[idx + 1],
                        e,
                    )
                    continue
                if quota_exhausted:
                    logger.info("Provider quota exhausted; skipping remaining candidates in that quota scope")
                else:
                    logger.error(
                        "LLM streaming failed on candidate %s (attempt %d/%d): %s",
                        candidate,
                        idx + 1,
                        len(candidates),
                        e,
                    )
                if isinstance(e, asyncio.TimeoutError):
                    raise LLMError(f"LLM streaming timed out after {time_limit:g}s")
                raise LLMError(f"LLM streaming failed: {e}") from e

        if isinstance(last_error, asyncio.TimeoutError):
            raise LLMError(f"LLM streaming timed out after {self._patience(candidates[-1]):g}s")
        raise LLMError(f"LLM streaming failed: {last_error}")

    def get_stats(self) -> dict[str, Any]:
        """Return gateway statistics."""
        return {
            "circuit_breaker": {name: breaker.state for name, breaker in self._breakers.items()},
            "circuit_open": self._is_circuit_open(),
            "latency_samples": len(self._latency_samples),
        }
