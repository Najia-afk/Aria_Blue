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


@pytest.mark.parametrize("bad", ["", None, "aria\r\nX-API-Key: x", "ari\u00e9", "a" * 101, "tab\tname"])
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


def test_a_browser_cannot_send_the_identity_headers_through_the_dashboard():
    """The dashboard proxy forwards only its listed X-Aria-* headers: these two are not on the list."""
    source = (ROOT / "src/web/app.py").read_text()
    listed = source.split("_browser_aria_headers = frozenset({", 1)[1].split("})", 1)[0].lower()
    assert AGENT_HEADER.lower() not in listed and SESSION_HEADER.lower() not in listed
    assert "startswith('x-aria-')" in source
