"""S-220a: the engine names the acting agent and session; api_client sends them; deps reads them."""
import ast
import asyncio
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from aria_skills import turn_identity
from aria_skills.turn_identity import AGENT_HEADER, SESSION_HEADER, begin_turn, turn_headers
from aria_skills.turn_identity import SIGNATURE_HEADER, SIGNED_AT_HEADER, NONCE_HEADER

ROOT = Path(__file__).resolve().parents[2]
SESSION = "3f2b1c9e-8d47-4c1a-9b6e-0a1d2c3e4f50"


def _in_a_fresh_task(function):
    """Run in a task of its own, so the names set here never reach another test."""
    async def body():
        return function()
    return asyncio.run(body())


def test_no_headers_outside_a_turn():
    assert _in_a_fresh_task(turn_headers) == {}


def test_a_turn_names_its_agent_and_session():
    def turn():
        begin_turn("aria", uuid.UUID(SESSION))
        return turn_headers(), turn_identity.acting_agent(), turn_identity.acting_session()
    assert _in_a_fresh_task(turn) == ({AGENT_HEADER: "aria", SESSION_HEADER: SESSION}, "aria", SESSION)


@pytest.mark.parametrize("bad", ["", None, "aria\r\nX-API-Key: x", "ari\u00e9", "a" * 101, "tab\tname", " aria", "aria "])
def test_a_name_that_is_not_a_plain_header_value_is_not_sent(bad):
    def turn():
        begin_turn(bad, SESSION)
        return turn_headers()
    assert _in_a_fresh_task(turn) == {SESSION_HEADER: SESSION}


def test_two_turns_at_once_keep_their_own_names():
    async def turn(agent, wait):
        begin_turn(agent, SESSION)
        await asyncio.sleep(wait)
        return turn_headers()[AGENT_HEADER]

    async def both():
        return await asyncio.gather(turn("aria", 0.02), turn("creator", 0.0))
    assert asyncio.run(both()) == ["aria", "creator"]


def test_a_task_started_inside_a_turn_carries_the_turn():
    async def turn():
        begin_turn("aria", SESSION)
        return await asyncio.create_task(asyncio.to_thread(turn_headers))
    assert asyncio.run(turn()) == {AGENT_HEADER: "aria", SESSION_HEADER: SESSION}


def _client():
    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig

    client = AriaAPIClient(SkillConfig(name="api_client"))
    response = MagicMock(status_code=200)
    client._client = SimpleNamespace(request=AsyncMock(return_value=response))
    return client


def test_api_client_sends_the_names_with_every_request_of_the_turn():
    async def turn():
        client = _client()
        begin_turn("creator", SESSION)
        await client._request_with_retry("GET", "/goals")
        await client._request_with_retry("POST", "/memories", json={}, headers={"X-Other": "kept", AGENT_HEADER: "forged"})
        return client._client.request.await_args_list
    first, second = asyncio.run(turn())
    assert first.kwargs["headers"] == {AGENT_HEADER: "creator", SESSION_HEADER: SESSION}
    assert second.kwargs["headers"] == {"X-Other": "kept", AGENT_HEADER: "creator", SESSION_HEADER: SESSION}


def test_api_client_sends_no_identity_outside_a_turn():
    async def call():
        client = _client()
        await client._request_with_retry("GET", "/goals")
        return client._client.request.await_args
    assert "headers" not in asyncio.run(call()).kwargs


@pytest.mark.parametrize("module,function", [
    ("aria_engine/chat_engine.py", "send_message"), ("aria_engine/streaming.py", "_handle_message"),
])
def test_both_engines_name_the_turn_from_the_session_row(module, function):
    tree = ast.parse((ROOT / module).read_text())
    body = next(n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and n.name == function)
    calls = [n for n in ast.walk(body) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "begin_turn"]
    assert len(calls) == 1
    assert ast.unparse(calls[0].args[0]) == "session.agent_id"   # from the database, not from a request field


def _request(headers):
    return SimpleNamespace(headers=headers)


def test_the_api_reads_a_session_only_when_it_is_a_uuid():
    import deps
    assert deps.calling_session_id(_request({SESSION_HEADER: f" {SESSION.upper()} "})) == SESSION
    for value in ("", "not-a-uuid", "' OR 1=1 --"):
        assert deps.calling_session_id(_request({SESSION_HEADER: value})) == ""
    assert deps.calling_session_id(_request({})) == ""


@pytest.mark.asyncio
@pytest.mark.parametrize("name,row,expected", [
    ("creator", ("creator",), "creator"), ("stranger", None, ""), ("", ("x",), ""), ("a" * 101, ("x",), ""),
])
async def test_a_caller_is_a_registered_agent_or_nobody(name, row, expected, monkeypatch):
    import sys
    import deps

    monkeypatch.setitem(sys.modules, "db.models", SimpleNamespace(EngineAgentState=SimpleNamespace(agent_id=MagicMock())))
    import sqlalchemy
    monkeypatch.setattr(sqlalchemy, "select", MagicMock())
    db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(first=lambda: row)))
    assert await deps.registered_caller(_request({AGENT_HEADER: name}), db) == expected
    if not name or len(name) > 100:
        db.execute.assert_not_awaited()


# ── S-220: the names are signed, and the API verifies them ───────────────────

KEY = "0f" * 32


@pytest.fixture
def signing(monkeypatch):
    """A process that holds the signing key, for one test."""
    monkeypatch.setattr(turn_identity, "_signing_key", KEY.encode())
    turn_identity._used_signatures.clear()


def _signed_turn(agent="aria", session=SESSION):
    def turn():
        begin_turn(agent, session)
        return turn_headers()
    return _in_a_fresh_task(turn)


def test_a_turn_is_signed_when_the_process_holds_the_key(signing):
    headers = _signed_turn()
    assert set(headers) == {AGENT_HEADER, SESSION_HEADER, SIGNED_AT_HEADER, NONCE_HEADER, SIGNATURE_HEADER}
    assert turn_identity.verified_turn(headers) == ("aria", SESSION)
    assert KEY not in "".join(headers.values())
    assert turn_identity.verified_turn(_signed_turn(agent=None)) == ("", SESSION)  # a session without an agent


@pytest.mark.parametrize("change", [
    {AGENT_HEADER: "creator"},                       # another agent under her signature
    {AGENT_HEADER: ""},                              # the agent left out
    {SESSION_HEADER: SESSION.replace("3", "4", 1)},  # another session
    {SIGNED_AT_HEADER: "1700000000"},                # another time
    {SIGNED_AT_HEADER: "soon"},
    {SIGNATURE_HEADER: "0" * 64},                    # a guess
    {SIGNATURE_HEADER: "\u00e9" * 64},
    {SIGNATURE_HEADER: ""},                          # no signature: the request of before S-220
])
def test_a_changed_or_unsigned_name_is_not_verified(signing, change):
    assert turn_identity.verified_turn({**_signed_turn(), **change}) is None


def test_a_signed_turn_cannot_be_replayed(signing):
    headers = _signed_turn()
    assert turn_identity.verified_turn(headers) == ("aria", SESSION)
    assert turn_identity.verified_turn(headers) is None


def test_a_signature_holds_for_a_short_time_and_only_under_the_same_key(signing, monkeypatch):
    headers = _signed_turn()
    made, limit = int(headers[SIGNED_AT_HEADER]), turn_identity.SIGNATURE_MAX_AGE_SECONDS
    assert turn_identity.verified_turn(headers, now=made + limit) == ("aria", SESSION)
    assert turn_identity.verified_turn(headers, now=made + limit + 1) is None
    assert turn_identity.verified_turn(headers, now=made - limit - 1) is None
    for key in (b"another key", b""):  # another holder of the API key; a process without the key
        monkeypatch.setattr(turn_identity, "_signing_key", key)
        assert turn_identity.verified_turn(headers, now=made) is None


def test_api_client_signs_every_request_of_the_turn_and_a_tool_cannot_pass_a_signature(signing):
    async def turn():
        client = _client()
        begin_turn("creator", SESSION)
        await client._request_with_retry("GET", "/goals", headers={SIGNATURE_HEADER: "forged", SIGNED_AT_HEADER: "1"})
        return client._client.request.await_args.kwargs["headers"]
    assert turn_identity.verified_turn(asyncio.run(turn())) == ("creator", SESSION)


def test_the_api_offers_a_verified_caller_for_a_good_signature_and_for_the_operator_key(signing, monkeypatch):
    import auth
    import deps
    from aria_engine import turn_signing

    monkeypatch.setattr(auth, "ARIA_ADMIN_KEY", "admin-key")
    read = AsyncMock(return_value=True)
    monkeypatch.setattr(turn_signing, "ensure_signing_key", read)
    stored = AsyncMock(return_value="creator")  # the signed session stores this agent, a registered one
    monkeypatch.setattr(deps, "_registered_agent_of_session", stored)
    caller = lambda headers: asyncio.run(deps.verified_caller(_request(headers)))
    signed = _signed_turn("creator", SESSION.upper())

    assert caller(signed) == deps.VerifiedCaller(agent="creator", session=SESSION)
    assert caller({**signed, AGENT_HEADER: "aria"}) == deps.VerifiedCaller()  # a name changed after signing
    assert read.await_count == 2
    assert caller({AGENT_HEADER: "creator", SESSION_HEADER: SESSION}) == deps.VerifiedCaller()  # unsigned: as before
    assert read.await_count == 2  # the key is asked for only when a signature came
    assert caller({"X-Operator-Key": "admin-key"}) == deps.VerifiedCaller(operator=True)
    assert caller({"X-Operator-Key": "a guess", **signed}) == deps.VerifiedCaller()
    assert deps.calling_session_id(_request(signed)) == SESSION  # today's readers answer as they did
    stored.assert_awaited_with(SESSION)

    # A good signature proves an agent only when the signed session stores that agent, as it is stored.
    for held in ("aria", "unknown", "", " creator", AsyncMock(side_effect=RuntimeError("no database"))):
        monkeypatch.setattr(deps, "_registered_agent_of_session", held if callable(held) else AsyncMock(return_value=held))
        turn_identity._used_signatures.clear()
        assert caller(signed) == deps.VerifiedCaller(session=SESSION)
    assert caller(_signed_turn(None, SESSION)) == deps.VerifiedCaller(session=SESSION)  # a session without an agent


@pytest.mark.asyncio
@pytest.mark.parametrize("session_row, agent_row, expected", [
    (("creator",), ("creator",), "creator"),
    (("creator",), None, ""),   # its agent has no row in agent_state
    ((None,), ("x",), ""),      # a session without an agent
    (("",), ("x",), ""),
    (None, ("x",), ""),         # no such session
])
async def test_the_agent_of_a_signed_session_is_its_stored_agent_when_registered(session_row, agent_row, expected, monkeypatch):
    import sys
    import deps
    import sqlalchemy

    models = SimpleNamespace(EngineAgentState=SimpleNamespace(agent_id=MagicMock()),
                             EngineChatSession=SimpleNamespace(agent_id=MagicMock(), id=MagicMock()))
    monkeypatch.setitem(sys.modules, "db.models", models)
    monkeypatch.setattr(sqlalchemy, "select", MagicMock())
    answers = iter([session_row, agent_row])

    class Db:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def execute(self, statement):
            row = next(answers)
            return SimpleNamespace(first=lambda: row)

    monkeypatch.setattr(deps, "AsyncSessionLocal", Db)
    assert await deps._registered_agent_of_session(SESSION) == expected
    assert await deps._registered_agent_of_session("not-a-uuid") == ""


class _KeyRow:
    """Stands in for a session factory: one session whose SELECT gives the stored key or fails."""

    def __init__(self, secret=None, error=None):
        self.secret, self.error, self.reads = secret, error, 0

    def __call__(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, statement):
        self.reads += 1
        if self.error:
            raise self.error
        return SimpleNamespace(scalar_one_or_none=lambda: self.secret)


def test_the_key_is_read_once_from_its_row_and_a_failed_read_waits(monkeypatch, caplog):
    import sys
    import sqlalchemy
    from aria_engine import turn_signing

    monkeypatch.setitem(sys.modules, "db.models", SimpleNamespace(EngineSigningKey=MagicMock()))
    monkeypatch.setattr(sqlalchemy, "select", MagicMock())
    monkeypatch.setattr(turn_identity, "_signing_key", b"")
    monkeypatch.setattr(turn_signing, "_next_read", 0.0)
    read = lambda store: asyncio.run(turn_signing.ensure_signing_key(store))

    away = _KeyRow(error=RuntimeError("password=hunter2"))
    assert read(away) is False and read(away) is False
    assert away.reads == 1 and "hunter2" not in caplog.text  # not asked again at once; no error text in the log
    assert _signed_turn() == {AGENT_HEADER: "aria", SESSION_HEADER: SESSION}  # the turn runs, unsigned

    monkeypatch.setattr(turn_signing, "_next_read", 0.0)
    stored = _KeyRow(secret=KEY)
    assert read(stored) is True and read(stored) is True and stored.reads == 1
    assert turn_identity.verified_turn(_signed_turn()) == ("aria", SESSION)


def test_the_key_row_is_read_in_one_place_and_served_by_no_route_tool_or_skill():
    readers = sorted(
        str(path.relative_to(ROOT)) for folder in ("src", "aria_engine", "aria_skills", "aria_mind", "aria_agents")
        for path in (ROOT / folder).rglob("*.py")
        if "EngineSigningKey" in path.read_text(encoding="utf-8", errors="ignore")
    )
    assert readers == ["aria_engine/turn_signing.py", "src/api/db/models.py", "src/api/db/session.py"]
    assert "signing_keys" not in (ROOT / "src/api/routers/records.py").read_text()


def test_a_browser_cannot_send_the_identity_headers_through_the_dashboard():
    """The dashboard proxy forwards only its listed X-Aria-* headers: these four are not on the list."""
    source = (ROOT / "src/web/app.py").read_text()
    listed = source.split("_browser_aria_headers = frozenset({", 1)[1].split("})", 1)[0].lower()
    assert AGENT_HEADER.lower() not in listed and SESSION_HEADER.lower() not in listed
    assert SIGNATURE_HEADER.lower() not in listed and SIGNED_AT_HEADER.lower() not in listed
    assert "startswith('x-aria-')" in source
