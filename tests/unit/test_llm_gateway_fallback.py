"""Tests for LLMGateway's fallback-chain retry behavior.

Regression coverage for a real bug: the per-candidate retry loop in
complete()/stream() used to only advance to the next fallback candidate
for "retriable" errors (timeout/rate-limit/network-ish messages). A
non-retriable error on the primary model -- e.g. an unresolvable model
name, an expired/invalid API key, or exhausted provider credits -- would
abort the whole request immediately even though untried fallback
candidates were still available. These tests configure an example fallback
explicitly; the default catalog has none.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import re
import pytest

from aria_engine.config import EngineConfig
from aria_engine.llm_gateway import LLMGateway


def _quota_answer(text: str) -> Exception:
    """The provider's quota refusal as the SDK raises it: its rate-limit error, HTTP status 429."""
    import litellm

    return litellm.RateLimitError(message=text, llm_provider="openrouter", model="any")


def _fake_response(content: str = "ok") -> SimpleNamespace:
    message = SimpleNamespace(content=content, tool_calls=None, reasoning_content=None)
    choice = SimpleNamespace(message=message, finish_reason="stop")
    usage = SimpleNamespace(prompt_tokens=10, completion_tokens=5)
    return SimpleNamespace(choices=[choice], usage=usage, _hidden_params={})


def _rule(monkeypatch, **changed):
    """The block `routing` of models.yaml with other values."""
    from aria_engine import llm_gateway

    stated = llm_gateway.get_routing_config
    monkeypatch.setattr(llm_gateway, "get_routing_config", lambda *args: {**stated(*args), **changed})


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [False, True])
async def test_external_completion_timeout_is_reported_without_fallback_masking(monkeypatch, streaming):
    import asyncio
    from aria_engine.exceptions import LLMError

    gateway = LLMGateway(EngineConfig())
    _rule(monkeypatch, timeout=0.01)
    monkeypatch.setattr(gateway, "_get_fallback_chain", lambda: ["fallback-model"])

    async def times_out(**kwargs):
        await asyncio.sleep(1)

    with patch("aria_engine.llm_gateway.acompletion", side_effect=times_out):
        with pytest.raises(LLMError, match="timed out after 0.01s"):
            if streaming:
                async for _ in gateway.stream(
                    messages=[{"role": "user", "content": "hi"}],
                    model="selected",
                    strict_model=True,
                ):
                    pass
            else:
                await gateway.complete(
                    messages=[{"role": "user", "content": "hi"}],
                    model="selected",
                    strict_model=True,
                )


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [False, True])
async def test_strict_model_preserves_multimodal_payload_and_never_falls_back(monkeypatch, streaming):
    from aria_engine.exceptions import LLMError

    gateway = LLMGateway(EngineConfig())
    monkeypatch.setattr(gateway, "_get_fallback_chain", lambda: ["fallback-model"])
    sent = []
    content = [{"type": "text", "text": "Describe"},
               {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]

    async def fake_acompletion(**kwargs):
        sent.append(kwargs)
        raise ValueError("provider refused")

    with patch("aria_engine.llm_gateway.acompletion", side_effect=fake_acompletion):
        with pytest.raises(LLMError):
            if streaming:
                async for _ in gateway.stream(messages=[{"role": "user", "content": content}],
                                              model="selected", strict_model=True):
                    pass
            else:
                await gateway.complete(messages=[{"role": "user", "content": content}],
                                       model="selected", strict_model=True)
    assert len(sent) == 1
    assert next(m["content"] for m in sent[0]["messages"] if m["role"] == "user") == content
    assert sent[0].get("stream", False) is streaming


@pytest.mark.asyncio
async def test_complete_falls_through_on_non_retriable_error(monkeypatch):
    gateway = LLMGateway(EngineConfig())
    monkeypatch.setattr(gateway, "_get_fallback_chain", lambda: ["openrouter_free"])

    calls = []

    async def fake_acompletion(**kwargs):
        calls.append(kwargs["model"])
        if len(calls) == 1:
            # Not a timeout/rate-limit/network error -- e.g. an unresolvable
            # model name or an auth/billing failure from the provider.
            raise Exception("BadRequestError: model 'ghost-model' does not exist")
        return _fake_response("fallback worked")

    with patch("aria_engine.llm_gateway.acompletion", side_effect=fake_acompletion):
        response = await gateway.complete(
            messages=[{"role": "user", "content": "hi"}],
            model="ghost-model-not-in-catalog",
        )

    assert response.content == "fallback worked"
    assert len(calls) >= 2, "should have tried at least one fallback candidate"


@pytest.mark.asyncio
async def test_complete_raises_after_all_candidates_fail():
    gateway = LLMGateway(EngineConfig())

    async def always_fails(**kwargs):
        raise Exception("BadRequestError: nope")

    from aria_engine.exceptions import LLMError

    with patch("aria_engine.llm_gateway.acompletion", side_effect=always_fails):
        with pytest.raises(LLMError):
            await gateway.complete(
                messages=[{"role": "user", "content": "hi"}],
                model="ghost-model-not-in-catalog",
            )


@pytest.mark.asyncio
async def test_complete_stops_retrying_on_openrouter_daily_free_quota(monkeypatch):
    monkeypatch.setenv("LLM_DAILY_SPEND_CAP_USD", "3.0")
    gateway = LLMGateway(EngineConfig())
    calls = []

    async def quota_exhausted(**kwargs):
        calls.append(kwargs["model"])
        raise _quota_answer(
            "RateLimitError: free-models-per-day-high-balance; "
            "limit_source=openrouter_free_tier_daily"
        )

    from aria_engine.exceptions import LLMError

    with patch("aria_engine.llm_gateway.acompletion", side_effect=quota_exhausted):
        with pytest.raises(LLMError, match="free-models-per-day"):
            await gateway.complete(
                messages=[{"role": "user", "content": "hi"}],
                model="openrouter_free",
            )

    assert len(calls) == 1


@pytest.mark.asyncio
async def test_stream_stops_retrying_on_openrouter_daily_free_quota(monkeypatch):
    monkeypatch.setenv("LLM_DAILY_SPEND_CAP_USD", "3.0")
    gateway = LLMGateway(EngineConfig())
    calls = []

    async def quota_exhausted(**kwargs):
        calls.append(kwargs["model"])
        raise _quota_answer(
            "RateLimitError: free-models-per-day-high-balance; "
            "limit_source=openrouter_free_tier_daily"
        )

    from aria_engine.exceptions import LLMError

    with patch("aria_engine.llm_gateway.acompletion", side_effect=quota_exhausted):
        with pytest.raises(LLMError, match="free-models-per-day"):
            async for _ in gateway.stream(
                messages=[{"role": "user", "content": "hi"}],
                model="openrouter_free",
            ):
                pass

    assert len(calls) == 1


@pytest.mark.asyncio
async def test_quota_answer_without_a_stated_reset_blocks_until_the_next_utc_midnight():
    import time

    gateway = LLMGateway(EngineConfig())
    calls = []

    async def quota_exhausted(**kwargs):
        calls.append(kwargs["model"])
        raise _quota_answer(
            "RateLimitError: free-models-per-day-high-balance; "
            "limit_source=openrouter_free_tier_daily"
        )

    from aria_engine.exceptions import LLMError

    with patch("aria_engine.llm_gateway.acompletion", side_effect=quota_exhausted):
        with pytest.raises(LLMError, match="free-models-per-day"):
            await gateway.complete(
                messages=[{"role": "user", "content": "first"}],
                model="openrouter_free",
            )

        with pytest.raises(LLMError, match="quota cooldown"):
            await gateway.complete(
                messages=[{"role": "user", "content": "second"}],
                model="openrouter_free",
            )

    assert len(calls) == 1
    # The catalog rule (S-146): the next 00:00 UTC plus the margin, not a duration from the error.
    margin = gateway._get_retry_policy("openrouter_free")["quota_reset_margin_seconds"]
    until_reset = (time.time() // 86400 + 1) * 86400 + margin - time.time()
    assert abs(gateway._quota_cooldown_remaining("openrouter_free") - until_reset) <= 2


# ---------------------------------------------------------------------------
# Daily spend cap for the paid (kimi) fallback candidate.
#
# kimi (Moonshot, paid) was added as a last-resort auto-fallback after
# The free OpenRouter route and its configured fallback share one
# account-wide daily quota. This cap is the safety rail so a sustained
# failure loop can't run up unbounded real cost retrying a paid model.
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_budget_filter_keeps_paid_fallback_under_cap(monkeypatch):
    monkeypatch.setenv("LLM_DAILY_SPEND_CAP_USD", "3.0")
    gateway = LLMGateway(EngineConfig())
    gateway._get_today_spend_usd = AsyncMock(return_value=0.50)

    candidates = ["litellm/openrouter_free", "litellm/openrouter_free_fallback", "litellm/kimi"]
    result = await gateway._filter_candidates_by_budget(candidates)

    assert result == candidates


@pytest.mark.asyncio
async def test_budget_filter_drops_paid_fallback_over_cap(monkeypatch):
    monkeypatch.setenv("LLM_DAILY_SPEND_CAP_USD", "3.0")
    gateway = LLMGateway(EngineConfig())
    monkeypatch.setattr(gateway, "_load_models", lambda: {"models": {"kimi": {"tier": "paid"}}})
    gateway._get_today_spend_usd = AsyncMock(return_value=5.00)

    candidates = ["litellm/openrouter_free", "litellm/openrouter_free_fallback", "litellm/kimi"]
    result = await gateway._filter_candidates_by_budget(candidates)

    assert result == ["litellm/openrouter_free", "litellm/openrouter_free_fallback"]


@pytest.mark.asyncio
async def test_budget_filter_never_drops_explicit_paid_primary(monkeypatch):
    """An explicitly requested paid primary model is always honored —
    only the automatic fallback tail is subject to the spend cap."""
    monkeypatch.setenv("LLM_DAILY_SPEND_CAP_USD", "3.0")
    gateway = LLMGateway(EngineConfig())
    gateway._get_today_spend_usd = AsyncMock(return_value=5.00)

    candidates = ["litellm/kimi", "litellm/openrouter_free"]
    result = await gateway._filter_candidates_by_budget(candidates)

    assert result == candidates


@pytest.mark.asyncio
async def test_budget_filter_disabled_via_zero_cap(monkeypatch):
    monkeypatch.setenv("LLM_DAILY_SPEND_CAP_USD", "0")
    gateway = LLMGateway(EngineConfig())
    gateway._get_today_spend_usd = AsyncMock(return_value=999.0)

    candidates = ["litellm/openrouter_free", "litellm/kimi"]
    result = await gateway._filter_candidates_by_budget(candidates)

    assert result == candidates


# ---------------------------------------------------------------------------
# S-166: the gateway writes one usage row per attempt, and it alone.
#
# The allowance counts these rows, so each attempt that was sent must be one
# row (the alias tried, its own duration, the model that answered) and a call
# that was sent to no provider must be marked as such.
# ---------------------------------------------------------------------------

MESSAGES = [{"role": "user", "content": "hi"}]
ANSWERING = "vendor/answering-model"


@pytest.fixture
def usage(monkeypatch):
    """A gateway with a database engine, and the rows it asks telemetry to write."""
    rows = []

    async def _written():
        return None

    def _log_model_usage(_db_factory, **row):
        rows.append(row)  # kept when the gateway asks for the write, not when the task runs
        return _written()

    monkeypatch.setattr("aria_engine.telemetry.log_model_usage", _log_model_usage)
    gateway = LLMGateway(EngineConfig())
    gateway._db_engine = object()
    primary = gateway._build_model_candidates(None)[0]
    backup = "example_free_fallback"
    catalog = gateway._load_models()
    models = dict(catalog["models"])
    models["example_free_fallback"] = dict(models[primary.split("/", 1)[-1]])
    monkeypatch.setattr(gateway, "_load_models", lambda: {**catalog, "models": models})
    monkeypatch.setattr(gateway, "_get_fallback_chain", lambda: [primary, backup])
    return SimpleNamespace(gateway=gateway, rows=rows, primary=primary, backup=backup)


def _answered(tool_calls=None) -> SimpleNamespace:
    response = _fake_response()
    response.model = ANSWERING
    response.choices[0].message.tool_calls = tool_calls
    return response


def _chunk(content="hi", finish_reason=None) -> SimpleNamespace:
    delta = SimpleNamespace(content=content, reasoning_content=None, tool_calls=None)
    choice = SimpleNamespace(delta=delta, finish_reason=finish_reason)
    return SimpleNamespace(choices=[choice], model="the-model-the-sdk-was-asked-for")


def _provider(*outcomes):
    """A provider that gives one outcome per request: an answer, a list of chunks or an error."""
    calls, pending = [], list(outcomes)

    async def _stream(items):
        for item in items:
            if isinstance(item, Exception):
                raise item
            yield item

    async def acompletion(**kwargs):
        calls.append(kwargs["model"])
        outcome = pending.pop(0) if len(pending) > 1 else pending[0]
        if isinstance(outcome, Exception):
            raise outcome
        return _stream(outcome) if isinstance(outcome, list) else outcome

    return patch("aria_engine.llm_gateway.acompletion", side_effect=acompletion), calls


def _kinds(rows):
    return [(row["model"], row["call_kind"], row["success"]) for row in rows]


@pytest.mark.asyncio
async def test_answer_is_one_row_with_its_own_duration_and_the_answering_model(usage):
    provider, _ = _provider(_answered())
    with provider:
        await usage.gateway.complete(messages=MESSAGES, model=usage.primary)

    (row,) = usage.rows
    assert _kinds(usage.rows) == [(usage.primary, "final", True)]
    assert row["response_model"] == ANSWERING and row["error_message"] is None
    assert (row["input_tokens"], row["output_tokens"]) == (10, 5)
    assert 0 <= row["latency_ms"] < 1000


@pytest.mark.parametrize("named, tool_calls, kind", [
    (None, [SimpleNamespace(id="call_1", function=SimpleNamespace(name="notes__read", arguments="{}"))],
     "tool_iteration"),
    ("summary", None, "summary"),
], ids=["answer-with-tool-calls", "named-by-the-caller"])
@pytest.mark.asyncio
async def test_kind_follows_the_answer_unless_the_caller_names_it(usage, named, tool_calls, kind):
    provider, _ = _provider(_answered(tool_calls))
    with provider:
        await usage.gateway.complete(messages=MESSAGES, model=usage.primary, call_kind=named)

    assert _kinds(usage.rows) == [(usage.primary, kind, True)]


@pytest.mark.asyncio
async def test_rotated_attempt_and_the_answer_are_two_rows_each_with_its_own_duration(usage):
    import asyncio

    async def acompletion(**kwargs):
        if not usage.rows:
            await asyncio.sleep(0.06)
            raise Exception("BadRequestError: nope")
        return _answered()

    with patch("aria_engine.llm_gateway.acompletion", side_effect=acompletion):
        await usage.gateway.complete(messages=MESSAGES, model=usage.primary)

    failed, answered = usage.rows
    assert _kinds(usage.rows) == [(usage.primary, "rotated", False), (usage.backup, "final", True)]
    assert failed["latency_ms"] >= 50 > answered["latency_ms"]  # not the age of the call
    assert failed["error_message"] == "Exception: BadRequestError: nope" and failed["response_model"] is None


@pytest.mark.asyncio
async def test_last_attempt_that_fails_is_failed_and_both_count_as_requests(usage):
    from aria_engine.exceptions import LLMError
    from aria_engine.telemetry import PROVIDER_REQUEST_KINDS

    provider, calls = _provider(Exception("BadRequestError: nope"))
    with provider, pytest.raises(LLMError):
        await usage.gateway.complete(messages=MESSAGES, model=usage.primary)

    assert len(calls) == 2
    assert _kinds(usage.rows) == [(usage.primary, "rotated", False), (usage.backup, "failed", False)]
    assert {row["call_kind"] for row in usage.rows} <= PROVIDER_REQUEST_KINDS


@pytest.mark.asyncio
async def test_quota_answer_of_the_provider_is_recorded_and_not_counted(usage):
    from aria_engine.exceptions import LLMError
    from aria_engine.telemetry import OTHER_USAGE_KINDS

    marker = usage.gateway._get_retry_policy(usage.primary)["quota_error_markers"][0]
    provider, calls = _provider(_quota_answer(f"RateLimitError: limit_source={marker}"))
    with provider, pytest.raises(LLMError):
        await usage.gateway.complete(messages=MESSAGES, model=usage.primary)

    assert len(calls) == 1
    assert _kinds(usage.rows) == [(usage.primary, "quota_refused", False)]
    assert "quota_refused" in OTHER_USAGE_KINDS and usage.rows[0]["latency_ms"] is not None


@pytest.mark.parametrize("path, cause, refusal", [
    ("complete", "cooldown", "All configured LLM candidates are in quota cooldown"),
    ("stream", "cooldown", "All configured LLM candidates are in quota cooldown"),
    ("complete", "circuit", "Circuit breaker open — .* gave no answer several times in a row"),
])
@pytest.mark.asyncio
async def test_call_refused_before_any_provider_is_a_row_marked_not_sent(usage, monkeypatch, path, cause, refusal):
    from aria_engine.exceptions import LLMError
    from aria_engine.telemetry import OTHER_USAGE_KINDS

    if cause == "circuit":
        for name in usage.gateway._build_model_candidates(usage.primary):
            for _ in range(usage.gateway._breaker(name).threshold):
                usage.gateway._breaker(name).record_failure()
    else:  # far in the future on either clock
        usage.gateway._quota_blocked_until[usage.gateway._quota_policy_key(usage.primary)] = 4e9
    provider, calls = _provider(_answered())
    with provider, pytest.raises(LLMError, match=refusal):
        if path == "complete":
            await usage.gateway.complete(messages=MESSAGES, model=usage.primary)
        else:
            async for _ in usage.gateway.stream(messages=MESSAGES, model=usage.primary):
                pass

    (row,) = usage.rows
    assert calls == []
    assert _kinds(usage.rows) == [(usage.primary, "not_sent", False)]
    assert re.match(refusal, row["error_message"]) and row["latency_ms"] is None
    assert "not_sent" in OTHER_USAGE_KINDS


@pytest.mark.parametrize("outcomes, expected", [
    ([[_chunk("he"), _chunk("llo", "stop")]], [("primary", "stream", True)]),
    ([Exception("BadRequestError: nope"), [_chunk("hello", "stop")]],
     [("primary", "rotated", False), ("backup", "stream", True)]),
], ids=["read-to-its-end", "first-candidate-fails-before-any-chunk"])
@pytest.mark.asyncio
async def test_stream_is_one_row_per_attempt(usage, outcomes, expected):
    provider, _ = _provider(*outcomes)
    with provider:
        text = "".join([chunk.content async for chunk in usage.gateway.stream(messages=MESSAGES, model=usage.primary)])

    assert text == "hello"
    assert _kinds(usage.rows) == [(getattr(usage, alias), kind, ok) for alias, kind, ok in expected]
    assert usage.rows[-1]["latency_ms"] is not None
    assert (usage.rows[-1]["input_tokens"], usage.rows[-1]["output_tokens"]) == (0, 0)
    # The SDK puts the model it was asked for on every chunk: no answering model is claimed.
    assert usage.rows[-1]["response_model"] is None


@pytest.mark.parametrize("ending", ["provider-breaks-it", "caller-stops-reading"])
@pytest.mark.asyncio
async def test_stream_that_does_not_reach_its_end_is_one_failed_row(usage, ending):
    from aria_engine.exceptions import LLMError

    provider, calls = _provider([_chunk("he"), Exception("connection reset"), _chunk("llo", "stop")])
    with provider:
        stream = usage.gateway.stream(messages=MESSAGES, model=usage.primary)
        if ending == "provider-breaks-it":
            with pytest.raises(LLMError, match="connection reset"):
                async for _ in stream:
                    pass
        else:
            async for _ in stream:
                break
            await stream.aclose()

    (row,) = usage.rows
    assert len(calls) == 1  # no other candidate once a chunk was sent on
    assert _kinds(usage.rows) == [(usage.primary, "failed", False)]
    assert row["error_message"] == {
        "provider-breaks-it": "Exception: connection reset",
        "caller-stops-reading": "stream closed by the caller before its end",
    }[ending]


@pytest.mark.asyncio
async def test_call_its_caller_stops_waiting_for_is_one_failed_row(usage):
    import asyncio

    async def acompletion(**kwargs):
        await asyncio.sleep(30)

    with patch("aria_engine.llm_gateway.acompletion", side_effect=acompletion):
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(usage.gateway.complete(messages=MESSAGES, model=usage.primary), timeout=0.05)

    assert _kinds(usage.rows) == [(usage.primary, "failed", False)]
    assert usage.rows[0]["error_message"] == "cancelled by the caller"


@pytest.mark.asyncio
async def test_without_a_database_engine_nothing_is_written(usage):
    usage.gateway._db_engine = None
    provider, _ = _provider(_answered())
    with provider:
        await usage.gateway.complete(messages=MESSAGES, model=usage.primary)

    assert usage.rows == []


@pytest.mark.asyncio
async def test_usage_row_that_cannot_be_written_never_fails_the_call(usage, monkeypatch, caplog):
    def _broken(_db_factory, **row):
        raise RuntimeError("database is gone")

    monkeypatch.setattr("aria_engine.telemetry.log_model_usage", _broken)
    provider, calls = _provider(_answered())
    with provider:
        response = await usage.gateway.complete(messages=MESSAGES, model=usage.primary)

    assert response.content == "ok" and len(calls) == 1  # answered once: no rotation for a bookkeeping fault
    assert any(
        record.levelname == "WARNING" and "was not written (non-fatal): database is gone" in record.getMessage()
        for record in caplog.records
    )


@pytest.mark.asyncio
async def test_a_longer_answer_gets_more_time(monkeypatch):
    import asyncio

    gateway = LLMGateway(EngineConfig(default_max_tokens=4096))
    _rule(monkeypatch, timeout=0.1)
    monkeypatch.setattr(gateway, "_get_fallback_chain", lambda: [])

    async def writes_long(**kwargs):
        await asyncio.sleep(0.15)
        return _fake_response("a script")

    with patch("aria_engine.llm_gateway.acompletion", side_effect=writes_long):
        ask = {"messages": [{"role": "user", "content": "hi"}], "model": "selected", "strict_model": True}
        assert (await gateway.complete(**ask, max_tokens=8192)).content == "a script"
        with pytest.raises(Exception, match="timed out after 0.1s"):
            await gateway.complete(**ask, max_tokens=1000)


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [False, True])
async def test_a_model_that_did_not_answer_in_time_is_asked_once_more(monkeypatch, streaming):
    import asyncio

    gateway = LLMGateway(EngineConfig())
    _rule(monkeypatch, timeout=0.05)
    monkeypatch.setattr(gateway, "_get_fallback_chain", lambda: [])
    asked = []

    async def answers(**kwargs):
        asked.append(kwargs["model"])
        if len(asked) == 1:
            await asyncio.sleep(1)
        if not streaming:
            return _fake_response("second")

        async def chunks():
            delta = SimpleNamespace(content="second", tool_calls=None, reasoning_content=None)
            yield SimpleNamespace(choices=[SimpleNamespace(delta=delta, finish_reason="stop")])
        return chunks()

    with patch("aria_engine.llm_gateway.acompletion", side_effect=answers):
        if streaming:
            said = "".join([chunk.content async for chunk in gateway.stream(
                messages=[{"role": "user", "content": "hi"}], model="selected", strict_model=True)])
        else:
            said = (await gateway.complete(
                messages=[{"role": "user", "content": "hi"}], model="selected", strict_model=True)).content
    assert said == "second" and len(asked) == 2 and len(set(asked)) == 1


@pytest.mark.asyncio
async def test_a_stream_that_falls_silent_ends_with_an_error(monkeypatch):
    import asyncio

    from aria_engine.exceptions import LLMError

    gateway = LLMGateway(EngineConfig())
    _rule(monkeypatch, timeout=0.05)

    async def answers(**_kwargs):
        async def chunks():
            delta = SimpleNamespace(content="begun", tool_calls=None, reasoning_content=None)
            yield SimpleNamespace(choices=[SimpleNamespace(delta=delta, finish_reason=None)])
            await asyncio.sleep(5)
        return chunks()

    seen = []
    with patch("aria_engine.llm_gateway.acompletion", side_effect=answers), pytest.raises(LLMError, match="timed out"):
        async for chunk in gateway.stream(messages=[{"role": "user", "content": "hi"}], model="selected", strict_model=True):
            seen.append(chunk.content)
    assert seen == ["begun"]


# ---------------------------------------------------------------------------
# A used-up free quota and a model that does not draw on it (one on this computer)
# ---------------------------------------------------------------------------

@pytest.fixture
def cloud_then_local(monkeypatch):
    from aria_models import loader

    monkeypatch.setenv("ARIA_MODEL_SETUP", "openrouter-strata")
    monkeypatch.setenv("STRATA_API_KEY", "k")
    loader.reload_models()
    yield LLMGateway(EngineConfig())
    monkeypatch.undo()
    loader.reload_models()


@pytest.mark.asyncio
async def test_a_used_up_free_quota_is_answered_by_the_local_model_in_the_same_turn(cloud_then_local):
    calls = []

    async def answer(**kwargs):
        calls.append(kwargs["model"])
        if kwargs["model"].endswith("openrouter_free"):
            raise _quota_answer("free-models-per-day; limit_source=openrouter_free_tier_daily")
        return _fake_response("from this computer")

    with patch("aria_engine.llm_gateway.acompletion", side_effect=answer):
        first = await cloud_then_local.complete(messages=[{"role": "user", "content": "hi"}])
        second = await cloud_then_local.complete(messages=[{"role": "user", "content": "hi"}])
    assert first.content == second.content == "from this computer"
    assert [name.split("/")[-1] for name in calls] == ["openrouter_free", "strata_chat", "strata_chat"]


@pytest.mark.asyncio
@pytest.mark.parametrize("choice, asked", [(None, ["openrouter_free", "strata_chat"]), ("none", ["openrouter_free"]), ("home", ["strata_chat"])])
async def test_no_other_model_speaks_for_an_agent_that_waits_for_its_own(cloud_then_local, choice, asked):
    import asyncio

    from aria_engine import llm_gateway

    calls = []

    async def answer(**kwargs):
        calls.append(kwargs["model"].split("/")[-1])
        if calls[-1] == "openrouter_free":
            raise _quota_answer("free-models-per-day; limit_source=openrouter_free_tier_daily")
        return _fake_response("from this computer")

    await llm_gateway.begin_turn(SimpleNamespace(get=AsyncMock(return_value=SimpleNamespace(fallback_model=choice))), "publisher")
    try:
        with patch("aria_engine.llm_gateway.acompletion", side_effect=answer):
            said = await asyncio.gather(cloud_then_local.complete(messages=[{"role": "user", "content": "hi"}]), return_exceptions=True)
    finally:
        await llm_gateway.begin_turn(None, None)
    assert calls == asked and isinstance(said[0], Exception) == (choice == "none")


@pytest.mark.asyncio
async def test_what_the_allowance_keeps_back_goes_to_the_local_model(cloud_then_local, monkeypatch):
    monkeypatch.setattr(cloud_then_local.allowance, "refusal", AsyncMock(return_value="Allowance: not sent."))
    assert await cloud_then_local._allowance_gate(["openrouter_free", "strata_chat"]) == ["strata_chat"]
    assert cloud_then_local.unmetered_models("openrouter_free_tier_daily") == ["strata_chat"]


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [False, True])
async def test_a_slow_machine_at_home_gets_more_time_than_the_cloud_and_is_not_asked_twice(cloud_then_local, monkeypatch, streaming):
    import asyncio

    monkeypatch.setenv("LLM_LOCAL_TIMEOUT_SECONDS", "0.3")
    _rule(monkeypatch, timeout=0.05)
    asked = []

    async def slow(**kwargs):
        asked.append(kwargs["model"])
        await asyncio.sleep(0.15 if len(asked) == 1 else 5)
        if not streaming:
            return _fake_response("read it all")

        async def chunks():
            delta = SimpleNamespace(content="read it all", tool_calls=None, reasoning_content=None)
            yield SimpleNamespace(choices=[SimpleNamespace(delta=delta, finish_reason="stop")])
        return chunks()

    async def say():
        ask = {"messages": [{"role": "user", "content": "hi"}], "model": "strata_chat", "strict_model": True, "max_tokens": 100}
        if streaming:
            return "".join([chunk.content async for chunk in cloud_then_local.stream(**ask)])
        return (await cloud_then_local.complete(**ask)).content

    with patch("aria_engine.llm_gateway.acompletion", side_effect=slow):
        assert await say() == "read it all"
        with pytest.raises(Exception, match="timed out after 0.3s"):
            await say()
    assert len(asked) == 2


@pytest.mark.asyncio
async def test_a_temperature_of_zero_is_sent_as_zero():
    sent = AsyncMock(return_value=_fake_response())
    with patch("aria_engine.llm_gateway.acompletion", sent):
        await LLMGateway(EngineConfig()).complete(messages=[{"role": "user", "content": "hi"}], temperature=0.0)
    assert sent.call_args.kwargs["temperature"] == 0.0


def test_a_cycle_starts_when_a_model_needs_nothing_of_the_quota():
    from aria_engine.allowance import beside_the_quota

    kept_back = {"start": False, "skip_text": "not started", "text": "Yours now: 0 requests.", "moved": {"start_held": False}}
    assert beside_the_quota(kept_back, [], first=False) is kept_back
    numbers = beside_the_quota(kept_back, ["openrouter_free"], first=True)
    assert numbers["start"] is True and numbers["skip_text"] == "" and numbers["moved"]["start_held"] is True


@pytest.mark.parametrize("asked, local, order", [
    ("own", {"own", "main"}, ["own", "main", "spare"]),  # the server at home is off, the card beside it works
    ("cloud", set(), ["cloud", "main", "spare"]),
    ("own", {"own"}, ["own", "spare"]),                  # what stays at home does not go to the cloud by itself
    (None, set(), ["main", "spare"]),
])
def test_the_main_model_steps_in_for_an_agent_on_another_one(monkeypatch, asked, local, order):
    gateway = LLMGateway(EngineConfig(default_model="main"))
    monkeypatch.setattr(gateway, "_get_fallback_chain", lambda: ["spare"])
    monkeypatch.setattr(gateway, "_is_local", lambda name: name in local)
    assert gateway._build_model_candidates(asked) == order


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("when, retries, cloud, asked, answered", [
    (["quota", "key"], 1, ["slow", "ok"], ["cloud", "cloud"], True),
    (["quota", "key"], 1, ["slow", "slow"], ["cloud", "cloud"], False),
    (["quota", "key"], 2, ["slow", "slow", "ok"], ["cloud"] * 3, True),
    (["quota", "key"], 1, ["broken"], ["cloud"], False),
    (["quota", "key"], 1, ["used up"], ["cloud", "home"], True),
    (["quota", "key"], 1, ["slow", "used up"], ["cloud", "cloud", "home"], True),
    (["quota", "key", "timeout", "error"], 1, ["slow", "slow"], ["cloud", "cloud", "home"], True),
    (["quota", "key", "timeout", "error"], 0, ["slow"], ["cloud", "home"], True),
    (["timeout"], 0, ["used up"], ["cloud"], False),
])
async def test_the_setting_says_when_another_model_steps_in(cloud_then_local, monkeypatch, streaming, when, retries, cloud, asked, answered):
    import asyncio

    from aria_engine.exceptions import LLMError

    _rule(monkeypatch, timeout=0.05, retries=retries, stand_in_when=when)
    monkeypatch.setenv("LLM_LOCAL_TIMEOUT_SECONDS", "5")
    calls, left = [], list(cloud)

    async def answer(**kwargs):
        calls.append("cloud" if kwargs["model"].endswith("openrouter_free") else "home")
        turn = left.pop(0) if calls[-1] == "cloud" else "ok"
        if turn == "slow":
            await asyncio.sleep(1)
        if turn == "broken":
            raise RuntimeError("the provider fell over")
        if turn == "used up":
            raise _quota_answer("free-models-per-day; limit_source=openrouter_free_tier_daily")
        if not streaming:
            return _fake_response("said")

        async def chunks():
            delta = SimpleNamespace(content="said", tool_calls=None, reasoning_content=None)
            yield SimpleNamespace(choices=[SimpleNamespace(delta=delta, finish_reason="stop")])
        return chunks()

    async def ask():
        question = {"messages": [{"role": "user", "content": "hi"}], "max_tokens": 100}
        if streaming:
            return "".join([chunk.content async for chunk in cloud_then_local.stream(**question)])
        return (await cloud_then_local.complete(**question)).content

    with patch("aria_engine.llm_gateway.acompletion", side_effect=answer):
        if answered:
            assert await ask() == "said"
        else:
            with pytest.raises(LLMError):
                await ask()
        assert calls == asked
        if cloud == ["used up"]:  # and the next request, while the quota is blocked
            calls.clear()
            if answered:
                assert await ask() == "said" and calls == ["home"]
            else:
                with pytest.raises(LLMError):
                    await ask()
                assert calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [False, True])
async def test_a_model_that_is_down_is_paused_by_itself_and_asked_once_after_each_pause(cloud_then_local, monkeypatch, streaming):
    """The server at home was off for a day: it was asked at every cycle, and its failures held back the cloud too."""
    from aria_engine import circuit_breaker, llm_gateway
    from aria_engine.allowance import AGENT, OPERATOR_CHAT, beside_the_quota, nobody_answers
    from aria_engine.exceptions import LLMError

    gateway, calls, now, klass = cloud_then_local, [], [1000.0], [AGENT]
    monkeypatch.setattr(circuit_breaker.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(llm_gateway, "turn_class", lambda: klass[0])
    _rule(monkeypatch, retries=0, stand_in_when=["quota", "key"], pause_after=2, pause_minutes=5, pause_max_minutes=12)
    down = {"strata_chat"}

    async def answer(**kwargs):
        name = kwargs["model"].split("/")[-1]
        calls.append(name)
        if name in down:
            raise RuntimeError("Connection refused")
        if not streaming:
            return _fake_response("said")

        async def chunks():
            delta = SimpleNamespace(content="said", tool_calls=None, reasoning_content=None)
            yield SimpleNamespace(choices=[SimpleNamespace(delta=delta, finish_reason="stop")])
        return chunks()

    async def ask(model):
        calls.clear()
        question = {"messages": [{"role": "user", "content": "hi"}], "model": model, "strict_model": True}
        try:
            if streaming:
                [chunk async for chunk in gateway.stream(**question)]
            else:
                await gateway.complete(**question)
        except LLMError:
            pass
        return list(calls)

    key = gateway._quota_policy_key("openrouter_free")
    with patch("aria_engine.llm_gateway.acompletion", side_effect=answer):
        assert gateway.unmetered_models(key) == ["strata_chat"]
        assert [await ask("strata_chat") for _ in range(3)] == [["strata_chat"], ["strata_chat"], []]
        assert gateway.unmetered_models(key) == []                 # so a cycle is skipped, not started and failed
        assert await ask("openrouter_free") == ["openrouter_free"]  # the others work on
        for minutes in (5, 10, 12, 12):                             # one question after each pause, each pause longer
            now[0] += minutes * 60 - 1
            assert await ask("strata_chat") == []
            now[0] += 2
            assert await ask("strata_chat") == ["strata_chat"] and await ask("strata_chat") == []
        klass[0] = OPERATOR_CHAT
        down.clear()
        assert await ask("strata_chat") == ["strata_chat"]          # the owner may ask at any time, and that wakes it
        klass[0] = AGENT
        assert await ask("strata_chat") == ["strata_chat"] and gateway.paused() == {}

        down.add("openrouter_free")
        for _ in range(2):
            await ask("openrouter_free")
        numbers = beside_the_quota({"start": True, "skip_text": "", "text": "x"}, ["strata_chat"], first=False)
        told = nobody_answers(numbers, gateway.paused(), gateway.nobody_until())
        assert told["start"] is False and "nothing failed" in told["skip_text"] and told["paused"][0]["model"] == "openrouter_free"
        _rule(monkeypatch, stand_in_when=["quota", "key", "error"])
        assert nobody_answers(numbers, gateway.paused(), gateway.nobody_until())["start"] is True  # the one at home takes it
