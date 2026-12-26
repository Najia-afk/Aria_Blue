"""S-146: the gateway's quota block. Recognised by the provider's status together with its marker,
ended at the provider's reset, kept across a restart and never trusted beyond that reset, lifted
when it no longer stands, and visible in the allowance.

No database and no provider: a scripted database, a scripted provider, one clock for both.
"""
import ast
import asyncio
import calendar
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import litellm
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from aria_engine.circuit_breaker import CircuitBreaker
from aria_engine import allowance, llm_gateway
from aria_engine.config import EngineConfig
from aria_engine.exceptions import LLMError
from aria_engine.llm_gateway import LLMGateway, quota_deadline
from aria_models import loader

ROOT = Path(__file__).resolve().parents[2]
NOW = calendar.timegm((2026, 12, 17, 14, 55, 31))    # the quota error measured on that day
MIDNIGHT = calendar.timegm((2026, 12, 18, 0, 0, 0))  # the reset the provider stated in it
HOUR = 3600
MESSAGES = [{"role": "user", "content": "hi"}]
API_KEY, ADMIN_KEY = "api-key-for-tests", "admin-key-for-tests"
ALLOWANCE = loader.load_catalog()["allowance"]
KEY = ALLOWANCE["quota_key"]
POLICY = next(m["retry_policy"] for m in loader.load_catalog()["models"].values()
              if (m.get("retry_policy") or {}).get("quota_key") == KEY)
MARGIN = POLICY["quota_reset_margin_seconds"]
DAILY = {k: POLICY[k] for k in ("quota_reset", "quota_reset_header", "quota_reset_margin_seconds")}


def _text(reset=MIDNIGHT * 1000, per="day-high-balance", source="openrouter_free_tier_daily") -> str:
    """The provider's refusal, in the shape the gateway logged on 2026-12-17."""
    stated = f',"X-RateLimit-Reset":"{reset}"' if reset is not None else ""
    return (
        'OpenrouterException - {"error":{"message":"Rate limit exceeded: free-models-per-' + per + '. ","code":429,'
        '"metadata":{"headers":{"X-RateLimit-Limit":"1000","X-RateLimit-Remaining":"0"' + stated + '},'
        '"limit_source":"' + source + '"}}}'
    )


def _refusal(**shape) -> Exception:
    """That refusal as the SDK raises it: its rate-limit error, HTTP status 429."""
    return litellm.RateLimitError(message=_text(**shape), llm_provider="openrouter", model="any")


def _utc(epoch):
    return datetime.fromtimestamp(epoch, tz=timezone.utc)


def _sql(statement) -> str:
    compiled = statement.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
    return " ".join(str(compiled).split())


class _Rows:
    def __init__(self, rows):
        self.rows = list(rows)

    def all(self):
        return self.rows

    def one(self):
        return self.rows[0] if self.rows else (0, None)

    def first(self):
        return self.rows[0] if self.rows else None

    def mappings(self):
        return self


class _Database:
    """Stands in for the database engine: the one row of the quota state is scripted, writes are kept."""

    def __init__(self):
        self.blocks, self.state_now, self.written = [], None, []

    @property
    def stored(self):
        """What was written about the block (the provider's report is stored in the same row by S-147)."""
        return [sql for sql in self.written if "blocked_until" in sql]

    def connect(self):
        return _Connection(self, writes=False)

    def begin(self):
        return _Connection(self, writes=True)


class _Connection:
    def __init__(self, database, writes):
        self.database, self.writes = database, writes

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, statement):
        db, sql = self.database, _sql(statement)
        if self.writes:
            db.written.append(sql)
            return _Rows([])
        if "provider_quota_state" in sql and "reported_limit" not in sql:
            if sql.startswith("SELECT aria_engine.provider_quota_state.quota_key"):
                return _Rows(db.blocks)  # the restore at start: every row
            return _Rows([db.state_now] if db.state_now else [])  # the review: (blocked_until, updated_at)
        return _Rows([])


@pytest.fixture
def world(monkeypatch):
    """A gateway with a database, a provider that refuses or answers, a counter, and one clock."""
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    monkeypatch.setenv("OPEN_ROUTER_KEY", "provider-key-for-tests")
    import db.models  # noqa: F401  (the real ORM for the statements below)

    clock = SimpleNamespace(now=float(NOW))
    monkeypatch.setattr(llm_gateway, "_wall_clock", lambda: clock.now)
    monkeypatch.setattr(allowance, "_now", lambda: clock.now)
    counter = SimpleNamespace(remaining=0, asked=0, status=200)

    async def ask_provider(url, headers, timeout):
        counter.asked += 1
        if counter.status != 200:
            return counter.status, {"error": {"message": "API key expired."}}
        used = 1000 - counter.remaining
        return 200, {"data": {"free_model_daily_requests": {"used": used, "limit": 1000, "remaining": counter.remaining}}}

    monkeypatch.setattr(allowance, "ask_provider", ask_provider)
    usage = []

    async def _written():
        return None

    def _log_model_usage(_db_factory, **row):
        usage.append(row)
        return _written()

    monkeypatch.setattr("aria_engine.telemetry.log_model_usage", _log_model_usage)
    provider = SimpleNamespace(outcomes=[], calls=[])

    async def acompletion(**kwargs):
        provider.calls.append(kwargs["model"])
        outcome = provider.outcomes.pop(0) if provider.outcomes else None
        if isinstance(outcome, Exception):
            raise outcome
        if kwargs.get("stream"):
            async def chunks():
                delta = SimpleNamespace(content="ok", reasoning_content=None, tool_calls=None)
                yield SimpleNamespace(choices=[SimpleNamespace(delta=delta, finish_reason="stop")])
            return chunks()
        message = SimpleNamespace(content="ok", tool_calls=None, reasoning_content=None)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=message, finish_reason="stop")],
            usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1), _hidden_params={}, model="vendor/model",
        )

    monkeypatch.setattr("aria_engine.llm_gateway.acompletion", acompletion)
    database = _Database()

    def gateway():
        made = LLMGateway(EngineConfig())
        made._db_engine = made.allowance._engine = database
        catalog = loader.load_catalog()
        primary_id = loader.get_primary_model()
        backup_id = "example_free_fallback"
        models = {**catalog["models"], backup_id: dict(catalog["models"][primary_id])}
        made._models_config = {**catalog, "models": models}
        monkeypatch.setattr(made, "_get_fallback_chain", lambda: [backup_id])
        return made

    first = gateway()
    primary, backup = first._build_model_candidates(None)[:2]

    async def ask(path="complete", on=first):
        if path == "complete":
            return (await on.complete(messages=MESSAGES, model=primary)).content
        return "".join([chunk.content async for chunk in on.stream(messages=MESSAGES, model=primary)])

    async def settled():
        for _ in range(5):  # let what was started in the background finish
            await asyncio.sleep(0)

    return SimpleNamespace(
        gateway=first, new_gateway=gateway, db=database, clock=clock, counter=counter, usage=usage,
        provider=provider, primary=primary, backup=backup, ask=ask, settled=settled,
    )


# ── Until when: the catalog rule ─────────────────────────────────────────────

@pytest.mark.parametrize("policy, reset, expected", [
    (DAILY, MIDNIGHT * 1000, (MIDNIGHT + MARGIN, "provider_header")),               # epoch milliseconds, as sent
    (DAILY, MIDNIGHT, (MIDNIGHT + MARGIN, "provider_header")),                      # the same instant in seconds
    (DAILY, (NOW + 3 * HOUR) * 1000, (NOW + 3 * HOUR + MARGIN, "provider_header")),  # a reset before midnight
    (DAILY, None, (MIDNIGHT + MARGIN, "utc_midnight")),                             # nothing stated
    (DAILY, (MIDNIGHT + HOUR) * 1000, (MIDNIGHT + MARGIN, "utc_midnight")),         # later than the next 00:00 UTC
    (DAILY, (NOW - 30) * 1000, (MIDNIGHT + MARGIN, "utc_midnight")),                # in the past
    ({**DAILY, "quota_reset_header": ""}, MIDNIGHT * 1000, (MIDNIGHT + MARGIN, "utc_midnight")),
    ({"quota_reset": "utc_midnight"}, (NOW + 3 * HOUR) * 1000, (MIDNIGHT, "utc_midnight")),  # the header is not read
    ({"quota_cooldown_seconds": 600}, MIDNIGHT * 1000, (NOW + 600, "fixed")),       # a scope that is not daily: as before
    ({"quota_reset": "fixed"}, MIDNIGHT * 1000, (0.0, "fixed")),                    # no duration: no block
    ({"quota_reset": "every-full-moon", "quota_cooldown_seconds": 600}, None, (NOW + 600, "fixed")),
], ids=["header-ms", "header-seconds", "header-today", "no-header", "header-too-late", "header-past",
        "no-header-name", "midnight-rule", "fixed", "fixed-without-duration", "unknown-rule"])
def test_the_block_ends_at_the_instant_the_catalog_rule_gives(policy, reset, expected):
    assert quota_deadline(policy, _text(reset=reset), NOW) == expected


def test_the_catalog_names_the_status_the_rule_the_header_and_the_margin_for_the_free_router():
    models = loader.load_catalog()["models"]
    policies = [m["retry_policy"] for m in models.values() if (m.get("retry_policy") or {}).get("quota_key") == KEY]

    assert len(policies) == 1
    for policy in policies:
        assert policy["quota_reset"] == "provider_header" and policy["quota_error_status"] == [429]
        assert policy["quota_reset_header"] and policy["quota_reset_margin_seconds"] > 0
        assert "quota_cooldown_seconds" not in policy  # read for the rule "fixed" only


# ── What counts as exhaustion ────────────────────────────────────────────────

@pytest.mark.parametrize("error, quota", [
    (_refusal(), True),
    (Exception(_text()), False),                                                           # the marker alone
    (litellm.BadRequestError(message="invalid input: " + _text(), model="any", llm_provider="openrouter"), False),
    (_refusal(per="min", source="upstream_provider_shared_pool"), False),                  # the status alone
], ids=["status-and-marker", "marker-without-status", "marker-echoed-in-a-400", "per-minute-limit"])
@pytest.mark.asyncio
async def test_exhaustion_is_the_providers_status_together_with_its_marker(world, monkeypatch, error, quota):
    world.provider.outcomes = [error]
    failures = []
    monkeypatch.setattr(CircuitBreaker, "record_failure", lambda breaker: failures.append(error))

    if quota:
        with pytest.raises(LLMError, match="free-models-per-day"):
            await world.ask()
    else:
        assert await world.ask() == "ok"  # an ordinary failure: the backup model answers

    assert len(world.provider.calls) == (1 if quota else 2)
    assert [row["call_kind"] for row in world.usage] == (["quota_refused"] if quota else ["rotated", "final"])
    assert bool(world.gateway.quota_block(KEY)[0]) is quota
    assert len(failures) == (0 if quota else 1)  # exhaustion is no failure of the provider; anything else is


# ── Held back until the reset, in both paths ─────────────────────────────────

@pytest.mark.parametrize("path", ["complete", "stream"])
@pytest.mark.asyncio
async def test_both_free_models_are_held_back_until_the_providers_reset(world, path):
    world.provider.outcomes = [_refusal()]

    with pytest.raises(LLMError, match="free-models-per-day"):
        await world.ask(path)
    world.clock.now += 5 * HOUR
    with pytest.raises(LLMError, match="quota cooldown"):
        await world.ask(path)

    assert len(world.provider.calls) == 1  # the second call reached no provider
    assert world.gateway.quota_block(KEY) == (MIDNIGHT + MARGIN, "provider_header")
    left = MIDNIGHT + MARGIN - (NOW + 5 * HOUR)  # 4 h 05 min, where six hours from the error had ended at 20:55
    assert world.gateway._quota_cooldown_remaining(world.primary) == left
    assert world.gateway._quota_cooldown_remaining(world.backup) == left
    assert [row["call_kind"] for row in world.usage] == ["quota_refused", "not_sent"]

    world.clock.now = MIDNIGHT + MARGIN  # the provider's reset, plus the margin
    assert await world.ask(path) == "ok" and world.gateway.quota_block(KEY) == (0.0, "")


# ── Stored, restored, never trusted beyond the reset ─────────────────────────

@pytest.mark.asyncio
async def test_the_block_is_stored_as_a_wall_clock_instant_with_its_rule(world):
    world.provider.outcomes = [_refusal()]

    with pytest.raises(LLMError):
        await world.ask()
    await world.settled()

    assert world.db.stored == [
        "INSERT INTO aria_engine.provider_quota_state (quota_key, blocked_until, blocked_rule, updated_at) "
        f"VALUES ('{KEY}', '2026-12-18 00:01:00+00:00', 'provider_header', '2026-12-17 14:55:31+00:00') "
        "ON CONFLICT (quota_key) DO UPDATE SET blocked_until = '2026-12-18 00:01:00+00:00', "
        "blocked_rule = 'provider_header', updated_at = '2026-12-17 14:55:31+00:00'"
    ]  # the provider's last report in the same row is not touched


@pytest.mark.parametrize("stored, expected", [
    ([(KEY, _utc(MIDNIGHT + MARGIN), "provider_header")], (MIDNIGHT + MARGIN, "provider_header")),
    ([(KEY, _utc(MIDNIGHT + 72 * HOUR), "provider_header")], (MIDNIGHT + MARGIN, "provider_header")),  # bounded
    ([(KEY, _utc(MIDNIGHT + 72 * HOUR), None)], (MIDNIGHT + MARGIN, "restored")),
    ([(KEY, _utc(NOW - 60), "provider_header")], (0.0, "")),                                           # it has ended
    ([(KEY, None, "cleared_by_operator")], (0.0, "")),
    ([("a_quota_the_catalog_no_longer_names", _utc(MIDNIGHT + MARGIN), "provider_header")], (0.0, "")),
    ([], (0.0, "")),
], ids=["as-stored", "too-far-ahead", "no-rule-stored", "ended", "cleared", "unknown-key", "no-row"])
@pytest.mark.asyncio
async def test_a_restart_keeps_the_block_and_never_beyond_the_next_reset(world, stored, expected):
    world.db.blocks = stored
    restarted = world.new_gateway()

    await restarted.initialize(world.db)

    assert restarted.quota_block(KEY) == expected
    if expected[0]:
        with pytest.raises(LLMError, match="quota cooldown"):
            await world.ask(on=restarted)
        assert world.provider.calls == []  # no request is spent to find the block again
    else:
        assert await world.ask(on=restarted) == "ok"


# ── Ending it: the operator, the provider's counter, the stored state ────────

def _http(world, monkeypatch) -> TestClient:
    """The two routers mounted as src/api/main.py mounts them."""
    import auth
    import routers.engine_allowance as route

    monkeypatch.setattr(auth, "ARIA_API_KEY", API_KEY)
    monkeypatch.setattr(auth, "ARIA_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.setattr(route, "_gateway", world.gateway)
    app = FastAPI()
    app.include_router(route.router, dependencies=[Depends(auth.require_api_key)])
    app.include_router(route.admin_router, dependencies=[Depends(auth.require_admin_key)])
    return TestClient(app)


def test_the_operator_ends_a_block_with_the_admin_key(world, monkeypatch):
    world.gateway._quota_blocked_until[KEY] = MIDNIGHT + MARGIN
    world.gateway._quota_block_set[KEY] = (NOW, "provider_header")
    http, path = _http(world, monkeypatch), f"/engine/quota-block/{KEY}"

    refused = [http.delete(path, headers=headers) for headers in ({}, {"X-API-Key": API_KEY})]
    assert [answer.status_code for answer in refused] == [403, 403]  # the standard key is not enough
    assert world.gateway.quota_block(KEY)[0] == MIDNIGHT + MARGIN

    admin = {"X-API-Key": ADMIN_KEY}
    assert http.delete(path, headers=admin).json() == {"quota_key": KEY, "cleared": True}
    assert world.gateway.quota_block(KEY) == (0.0, "")
    assert world.db.stored[-1].endswith(
        "DO UPDATE SET blocked_until = NULL, blocked_rule = 'cleared_by_operator', updated_at = '2026-12-17 14:55:31+00:00'"
    )
    # Nothing stood here any more: it is stored all the same, for a process that still holds the block.
    assert http.delete(path, headers=admin).json() == {"quota_key": KEY, "cleared": False}
    assert len(world.db.stored) == 2
    assert http.delete("/engine/quota-block/no-such-quota", headers=admin).status_code == 404


def test_main_mounts_the_clear_route_with_the_admin_key():
    import routers.engine_allowance as route

    assert {(m, r.path) for r in route.admin_router.routes for m in r.methods} == {("DELETE", "/engine/quota-block/{quota_key}")}
    assert "DELETE" not in {m for r in route.router.routes for m in r.methods}
    main = ast.parse((ROOT / "src" / "api" / "main.py").read_text(encoding="utf-8"))
    mounts = [
        ast.unparse(node) for node in ast.walk(main)
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "include_router"
        and node.args and getattr(node.args[0], "id", "").startswith("engine_allowance_")
    ]
    assert mounts == [
        "app.include_router(engine_allowance_router, dependencies=_api_deps)",
        "app.include_router(engine_allowance_admin_router, dependencies=_admin_deps)",
    ]


@pytest.mark.asyncio
async def test_a_held_back_call_asks_the_counter_and_requests_remaining_end_the_block(world):
    world.provider.outcomes = [_refusal()]
    with pytest.raises(LLMError, match="free-models-per-day"):
        await world.ask()

    world.clock.now += 20 * 60
    with pytest.raises(LLMError, match="quota cooldown"):
        await world.ask()  # held back; the counter is asked in the background and still shows none left
    await world.settled()
    assert world.counter.asked == 1 and world.gateway.quota_block(KEY)[0]

    world.clock.now += 20 * 60
    world.gateway.allowance._asked = None  # the catalog period has passed
    world.counter.remaining = 880          # the provider counts requests remaining: the block is wrong by now
    with pytest.raises(LLMError, match="quota cooldown"):
        await world.ask()
    await world.settled()

    assert world.counter.asked == 2 and world.gateway.quota_block(KEY) == (0.0, "")
    assert "blocked_until = NULL, blocked_rule = 'cleared_by_counter'" in world.db.stored[-1]
    assert await world.ask() == "ok"
    assert len(world.provider.calls) == 2  # the refusal and this answer: no request was spent to probe


@pytest.mark.parametrize("report, asked, lifted", [
    ({"remaining": 880}, NOW + 10, True),
    ({"remaining": 880}, NOW - 10, False),   # asked before the block was set: an older view
    ({"remaining": 0}, NOW + 10, False),
    (None, NOW + 10, False),                 # the provider did not answer
], ids=["remaining", "asked-before-the-block", "none-remaining", "no-answer"])
@pytest.mark.asyncio
async def test_only_a_counter_asked_after_the_block_was_set_ends_it(world, report, asked, lifted):
    world.gateway._quota_blocked_until[KEY] = MIDNIGHT + MARGIN
    world.gateway._quota_block_set[KEY] = (NOW, "provider_header")

    await world.gateway._quota_review(KEY, report, asked)

    assert (world.gateway.quota_block(KEY) == (0.0, "")) is lifted


@pytest.mark.parametrize("stored, lifted", [
    ((None, _utc(NOW + 300)), True),                       # the operator, served by another process
    ((_utc(NOW - 5), _utc(NOW + 300)), True),
    ((None, _utc(NOW - 300)), False),                      # an older clearing: this block came after it
    ((_utc(MIDNIGHT + MARGIN), _utc(NOW + 300)), False),   # the stored block still stands
    (None, False),
], ids=["cleared-later", "ended-later", "cleared-earlier", "still-blocked", "no-row"])
@pytest.mark.asyncio
async def test_a_block_cleared_in_the_stored_state_after_it_was_set_is_lifted_here_too(world, stored, lifted):
    world.gateway._quota_blocked_until[KEY] = MIDNIGHT + MARGIN
    world.gateway._quota_block_set[KEY] = (NOW, "provider_header")
    world.db.state_now = stored
    world.clock.now += 600

    await world.gateway._quota_review(KEY, None, world.clock.now)

    assert (world.gateway.quota_block(KEY) == (0.0, "")) is lifted
    assert world.db.stored == []  # the state is taken over, not written again


# ── Visible to her: the same line and route ──────────────────────────────────

def test_the_line_and_the_skip_reason_say_until_when_nothing_is_sent():
    report = {"used": 1000, "limit": 1000, "remaining": 0, "read_at": NOW}
    block = {"blocked_until": MIDNIGHT + MARGIN, "blocked_rule": "provider_header"}

    blocked = allowance.balance(ALLOWANCE, report, {}, NOW, current=True, **block)
    shown_only = allowance.balance({**ALLOWANCE, "enforce": False}, report, {}, NOW, current=True, **block)
    free = allowance.balance(ALLOWANCE, report, {}, NOW, current=True)
    unknown = allowance.balance(ALLOWANCE, None, {}, NOW, current=False, **block)

    sentence = "The provider's quota is used up: nothing is sent before 00:01 UTC."
    assert (blocked["blocked_until"], blocked["blocked_rule"], blocked["start"]) == (MIDNIGHT + MARGIN, "provider_header", False)
    assert blocked["text"].startswith(
        "Yours now: 0 requests; 0 are still yours today (the provider counts 1000 of 1000 used, read 14:55 UTC). " + sentence
    )
    assert blocked["skip_text"] == f"Allowance: cycle not started. {sentence} No session was created and nothing failed."
    assert shown_only["start"] is True and sentence in shown_only["text"]
    assert (free["blocked_until"], free["blocked_rule"]) == (None, None) and sentence not in free["text"]
    assert unknown["text"].endswith(sentence) and unknown["start"] is True


@pytest.mark.asyncio
async def test_no_cycle_of_hers_starts_while_the_block_stands_even_when_her_balance_has_room(world):
    # The counter cannot be read, so the day is counted from the rows, and they show room.
    world.gateway.allowance._report = {"used": 0, "limit": 1000, "remaining": 1000, "read_at": NOW - 86400}
    world.gateway._quota_blocked_until[KEY] = MIDNIGHT + MARGIN
    world.gateway._quota_block_set[KEY] = (NOW, "provider_header")

    numbers = await world.gateway.allowance.snapshot()

    assert (numbers["basis"], numbers["agent"]["left_now"] > 0, numbers["start"]) == ("rows", True, False)
    assert numbers["skip_text"].startswith("Allowance: cycle not started. The provider's quota is used up")


def test_the_route_shows_the_block_as_she_reads_it(world, monkeypatch):
    world.gateway._quota_blocked_until[KEY] = MIDNIGHT + MARGIN
    world.gateway._quota_block_set[KEY] = (NOW, "provider_header")

    answer = _http(world, monkeypatch).get("/engine/allowance", headers={"X-API-Key": API_KEY}).json()

    assert (answer["blocked_until"], answer["blocked_rule"]) == ("2026-12-18T00:01:00Z", "provider_header")
    assert "nothing is sent before 00:01 UTC" in answer["text"]


# ── The provider refuses the key ─────────────────────────────────────────────

def _key_expired():
    import litellm
    return litellm.AuthenticationError(message="OpenrouterException - API key expired.", llm_provider="openrouter", model="any")


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["complete", "stream"])
async def test_a_refused_key_is_asked_once_and_the_circuit_of_the_other_models_stays_closed(world, path):
    from aria_engine.exceptions import LLMError

    world.provider.outcomes[:] = [_key_expired()]
    with pytest.raises(LLMError):
        await world.ask(path)
    with pytest.raises(LLMError, match="refuses the key"):
        await world.ask(path)

    assert len(world.provider.calls) == 1  # not the spare of the same key, and not again
    assert world.gateway.quota_block(KEY)[1] == "key_refused" and not any(b.failure_count for b in world.gateway._breakers.values())


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["complete", "stream"])
async def test_a_refused_key_is_named_since_its_first_refusal_until_the_provider_accepts_it(world, path):
    assert [key["refused_since"] for key in world.gateway.provider_keys()] == [None]
    world.provider.outcomes[:] = [_key_expired()]
    with pytest.raises(LLMError):
        await world.ask(path)
    world.clock.now += 5 * HOUR   # the block of one hour has ended and nobody asked: the key is still the old one
    assert world.gateway.quota_block(KEY) == (0.0, "")
    [key] = world.gateway.provider_keys()
    assert key == {"provider": "openrouter", "refused_since": NOW}  # nothing else: no key, no part of one

    world.provider.outcomes[:] = [_key_expired()]
    with pytest.raises(LLMError):
        await world.ask(path)
    assert world.gateway.provider_keys()[0]["refused_since"] == NOW   # not the time of the second refusal
    world.clock.now += 2 * HOUR
    assert await world.ask(path) == "ok"
    assert world.gateway.provider_keys() == [{"provider": "openrouter", "refused_since": None}]


@pytest.mark.asyncio
async def test_the_counter_says_when_a_key_is_refused_and_when_it_is_accepted_and_no_key_is_not_judged(world, monkeypatch):
    world.counter.status = 401
    await world.gateway.allowance.snapshot(refresh=True)
    assert world.gateway.provider_keys()[0]["refused_since"] == NOW
    world.counter.status, world.gateway.allowance._asked = 200, None
    world.clock.now += 2 * HOUR   # no block stands any more: only the answer of the counter can say it
    await world.gateway.allowance.snapshot(refresh=True)
    assert world.gateway.provider_keys()[0]["refused_since"] is None
    monkeypatch.delenv("OPEN_ROUTER_KEY")
    assert world.gateway.provider_keys() == []


@pytest.mark.asyncio
async def test_no_cycle_starts_on_a_refused_key_until_the_counter_answers_again(world):
    world.counter.status = 401
    numbers = await world.gateway.allowance.snapshot(refresh=True)
    assert (numbers["enforce"], numbers["start"]) == (True, False) and "refuses the key" in numbers["skip_text"]

    world.counter.status, world.counter.remaining = 200, 999
    world.gateway.allowance._asked = None
    assert (await world.gateway.allowance.snapshot(refresh=True))["start"] is True
    assert world.gateway.quota_block(KEY) == (0.0, "")


@pytest.mark.asyncio
async def test_a_model_without_that_key_answers_and_the_cycle_starts(world, monkeypatch):
    monkeypatch.setattr(world.gateway, "_quota_policy_key", lambda name: KEY if name == world.primary else None)
    world.provider.outcomes[:] = [_key_expired()]
    assert await world.ask() == "ok"
    assert await world.ask() == "ok" and len(world.provider.calls) == 3  # the second one goes there at once
    world.counter.status = 401
    assert (await world.gateway.allowance.snapshot(refresh=True))["start"] is True
