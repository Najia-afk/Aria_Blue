"""S-236: a turn does not open or drive a session of an isolated agent, or one without an agent.

Such a session holds the public-channel tools, or every tool. The API refuses a request that
names a turn (the headers of S-220a) and answers every other request as before: the scheduler's
jobs and the operator's dashboard name no turn. Real routes on a minimal FastAPI app, the real
skill and API client, the real scheduler; a stand-in for the engine and for the two tables the
refusal reads. Which agents are isolated is computed from aria_mind/AGENTS.md. No database.
"""
from __future__ import annotations

import asyncio
import contextvars
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

import deps
from agents_sync import _parse_agents_md
from aria_engine.chat_engine import ChatEngine, ChatResponse
from aria_engine.chat_attachments import AttachmentError
from aria_engine.exceptions import AllowanceRefusal, LLMError, SessionError
from aria_engine.scheduler import EngineScheduler
from aria_engine.streaming import StreamManager
from aria_engine.exceptions import is_allowance_refusal_tool_result
from aria_engine.tool_registry import ToolRegistry
from aria_skills.agent_manager import AgentManagerSkill
from aria_skills.api_client import AriaAPIClient
from aria_skills.base import SkillConfig
from aria_skills.turn_identity import AGENT_HEADER, SESSION_HEADER, begin_turn
from routers import engine_chat

ROOT = Path(__file__).resolve().parents[2]
DECLARED = _parse_agents_md((ROOT / "aria_mind" / "AGENTS.md").read_text(encoding="utf-8"))
ISOLATED = [a["agent_id"] for a in DECLARED if a["isolated"]]
OTHERS = [a["agent_id"] for a in DECLARED if not a["isolated"]]
DELEGATES = tuple(a["agent_id"] for a in DECLARED if a["delegate_focus"])
FOCUS_TO_DELEGATE = {focus: a["agent_id"] for a in DECLARED for focus in a["delegate_focus"]}
NO_AGENT = ""
CALLER = "11111111-0000-4000-8000-000000000001"
REFUSED = {"detail": deps.ISOLATED_SESSION_REFUSED}
# How a request can name a turn: both names (api_client), one of them, a name that is not registered.
TURNS = [
    {AGENT_HEADER: "aria", SESSION_HEADER: CALLER},
    {AGENT_HEADER: "aria"},
    {SESSION_HEADER: CALLER},
    {AGENT_HEADER: "an-agent-without-a-row"},
    {SESSION_HEADER: "not-a-session-id"},
]
# What the scheduler and the dashboard send: a key, a browser's trace header, blank names.
NO_TURN = [{}, {"X-API-Key": "k"}, {"X-Aria-Session-Id": CALLER}, {AGENT_HEADER: " ", SESSION_HEADER: ""}]


class _Tables:
    """aria_engine.agent_state and aria_engine.chat_sessions, answered from the compiled statement."""

    def __init__(self):
        self.agents = {a["agent_id"]: ({"isolated": True} if a["isolated"] else {},) for a in DECLARED}
        self.sessions, self.queries, self.broken, self.open = {}, [], "", 0

    async def __aenter__(self):
        self.open += 1
        return self

    async def __aexit__(self, *exc):
        self.open -= 1
        return False

    async def execute(self, statement):
        compiled = statement.compile(dialect=postgresql.dialect())
        sql, key = " ".join(str(compiled).split()), next(iter(compiled.params.values()))
        self.queries.append(sql)
        if self.broken and self.broken in sql:
            raise RuntimeError("database is away")
        if sql.startswith("SELECT aria_engine.agent_state.metadata FROM aria_engine.agent_state WHERE"):
            row = self.agents.get(key)
        elif sql.startswith("SELECT aria_engine.chat_sessions.agent_id FROM aria_engine.chat_sessions WHERE"):
            row = self.sessions.get(str(key))
        elif sql.startswith("SELECT aria_engine.chat_sessions.privacy_mode FROM"):
            self.queries.pop()  # S-176: whether the calling session is private; test_private_helpers.py
            row = ("normal",)
        elif sql.startswith(("SELECT aria_engine.chat_sessions.metadata,", "SELECT aria_engine.cron_jobs.metadata ")):
            self.queries.pop()  # S-147 reads the class of a session's requests: not a lookup of this rule
            row = ({}, "interactive") if "chat_sessions" in sql else None
        else:
            raise AssertionError(f"unexpected statement: {sql}")
        return SimpleNamespace(first=lambda: row)


class _Engine:
    """Stands in for ChatEngine behind the routes: what was opened and what was sent."""

    def __init__(self, tables):
        self._tables, self.opened, self.sent, self.lookups_open = tables, [], [], []

    async def create_session(self, **fields):
        self.lookups_open.append(self._tables.open)
        session_id = str(uuid.uuid4())
        self._tables.sessions[session_id] = (fields["agent_id"],)
        self.opened.append(fields)
        return {"id": session_id, "agent_id": fields["agent_id"], "model": fields["model"],
                "status": "active", "session_type": fields["session_type"]}

    async def send_message(self, session_id, content, **_options):
        if session_id not in self._tables.sessions:
            raise SessionError(f"Session {session_id} not found")
        self.lookups_open.append(self._tables.open)
        self.sent.append((session_id, content))
        return ChatResponse(message_id="m", session_id=session_id, content="ok", finish_reason="stop")

    async def end_session(self, session_id):
        return {"id": session_id}


@pytest.fixture
def api(monkeypatch):
    """The chat routes with a recording engine; the refusal reads the stand-in tables."""
    for name in list(sys.modules):  # other unit tests leave a MagicMock in place of the `db` package
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import db.models  # noqa: F401  the real models: the statements of the refusal are compiled

    tables = _Tables()
    engine = _Engine(tables)
    monkeypatch.setattr(deps, "AsyncSessionLocal", lambda: tables)
    from aria_engine import orchestration

    async def top_of_a_chain(db, session_id, target, **_):  # the depth of a chain: test_orchestration_postgres.py
        return "", []

    monkeypatch.setattr(orchestration, "refusal", top_of_a_chain)
    app = FastAPI()
    app.include_router(engine_chat.router)
    app.dependency_overrides[engine_chat._get_engine] = lambda: engine
    app.dependency_overrides[engine_chat._get_prompt_assembler] = lambda: None
    return SimpleNamespace(app=app, http=TestClient(app, raise_server_exceptions=False), engine=engine, tables=tables)


def _stored(api, agent_id):
    """A session of ``agent_id`` that exists already, as a scheduled job or the operator opened it."""
    session_id = str(uuid.uuid4())
    api.tables.sessions[session_id] = (agent_id,)
    return session_id


def _open(api, agent_id, headers):
    return api.http.post("/engine/chat/sessions", json={"agent_id": agent_id}, headers=headers)


def _drive(api, session_id, headers):
    return api.http.post(f"/engine/chat/sessions/{session_id}/messages", json={"content": "post this"}, headers=headers)


def _drive_with_attachment(api, session_id):
    return api.http.post(
        f"/engine/chat/sessions/{session_id}/messages",
        json={"content": "post this", "attachment_ids": [str(uuid.uuid4())]},
    )


@pytest.mark.parametrize("status", [400, 403, 404])
def test_attachment_session_http_refusal_preserves_response(api, monkeypatch, status):
    from routers import chat_attachments

    check = AsyncMock(side_effect=HTTPException(
        status_code=status, detail={"reason": "attachment session refused"}, headers={"X-Test-Refusal": "present"},
    ))
    monkeypatch.setattr(chat_attachments, "_session", check)
    monkeypatch.setattr(api.engine, "_db_factory", lambda: api.tables, raising=False)
    session_id = _stored(api, OTHERS[0])

    response = _drive_with_attachment(api, session_id)

    assert response.status_code == status
    assert response.json() == {"detail": {"reason": "attachment session refused"}}
    assert response.headers["X-Test-Refusal"] == "present"
    check.assert_awaited_once()
    assert api.engine.sent == [] and api.tables.open == 0


@pytest.mark.parametrize("wrapped", [False, True])
def test_allowance_refusal_after_attachment_check_remains_429(api, monkeypatch, wrapped):
    from routers import chat_attachments

    check = AsyncMock()
    monkeypatch.setattr(chat_attachments, "_session", check)
    monkeypatch.setattr(api.engine, "_db_factory", lambda: api.tables, raising=False)

    async def fail(*args, **kwargs):
        refusal = AllowanceRefusal("Allowance refused")
        if wrapped:
            raise SessionError("message failed") from refusal
        raise refusal

    monkeypatch.setattr(api.engine, "send_message", fail)
    response = _drive_with_attachment(api, _stored(api, OTHERS[0]))

    assert response.status_code == 429
    assert response.json()["detail"] == "Allowance refused"
    assert response.headers["X-Aria-Error-Code"] == "allowance_refused"
    check.assert_awaited_once()


@pytest.mark.parametrize(
    ("error", "status"),
    [(AttachmentError("attachment failed"), 400), (LLMError("provider failed"), 502),
     (RuntimeError("unexpected failure"), 500)],
)
def test_other_message_errors_keep_existing_responses(api, monkeypatch, error, status):
    async def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(api.engine, "send_message", fail)
    response = _drive(api, _stored(api, OTHERS[0]), {})

    assert response.status_code == status
    assert response.json()["detail"] == str(error)
    assert "X-Aria-Error-Code" not in response.headers


@pytest.mark.parametrize(
    ("cause", "expected_status"),
    [(LLMError("LLM completion timed out"), 502),
     (AllowanceRefusal("Allowance refused"), 429),
     (None, 404)],
)
def test_message_errors_distinguish_provider_failures_from_session_errors(api, monkeypatch, cause, expected_status):
    async def fail(*args, **kwargs):
        raise SessionError("message failed") from cause

    monkeypatch.setattr(api.engine, "send_message", fail)
    response = _drive(api, _stored(api, OTHERS[0]), {})
    assert response.status_code == expected_status
    if expected_status == 429:
        assert response.headers["X-Aria-Error-Code"] == "allowance_refused"
        assert response.json()["detail"] == str(cause)
    else:
        assert "X-Aria-Error-Code" not in response.headers


def test_direct_allowance_refusal_returns_429(api, monkeypatch):
    async def fail(*args, **kwargs):
        raise AllowanceRefusal("Allowance refused")

    monkeypatch.setattr(api.engine, "send_message", fail)
    response = _drive(api, _stored(api, OTHERS[0]), {})
    assert response.status_code == 429
    assert response.headers["X-Aria-Error-Code"] == "allowance_refused"
    assert response.json()["detail"] == "Allowance refused"


@pytest.mark.asyncio
async def test_real_client_returns_full_allowance_detail_without_retry(api, skill, monkeypatch):
    detail = "First line\n" + "x" * 320
    effects = []

    async def fail(*args, **kwargs):
        effects.append(1)
        raise AllowanceRefusal(detail)

    monkeypatch.setattr(api.engine, "send_message", fail)
    skill._api._max_retries = 3
    skill._api._base_backoff_seconds = 0
    skill._api._circuit_failure_threshold = 1
    result = await skill._api.post(f"/engine/chat/sessions/{_stored(api, OTHERS[0])}/messages", data={"content": "x"})
    await skill._api._client.aclose()
    assert not result.success and result.error == detail
    assert result.data == {"error_code": "allowance_refused"}
    assert effects == [1] and not skill._api._is_circuit_open()


@pytest.mark.asyncio
async def test_refusal_discriminator_survives_real_tool_registry(api, skill, monkeypatch):
    async def fail(*args, **kwargs):
        raise AllowanceRefusal("task send failed: allowance")

    monkeypatch.setattr(api.engine, "send_message", fail)
    registry = ToolRegistry()
    registry.register_tool("agent_manager__send_to_agent", "send", {}, skill.send_to_agent)
    result = await registry.execute("call", "agent_manager__send_to_agent", {
        "session_id": _stored(api, OTHERS[0]), "message": "Go on",
    })
    await skill._api._client.aclose()
    assert not result.success and is_allowance_refusal_tool_result(result.content)
    assert json.loads(result.content)["error"] == "task send failed: allowance"


def test_direct_provider_failure_remains_502(api, monkeypatch):
    async def fail(*args, **kwargs):
        raise LLMError("provider unavailable")

    monkeypatch.setattr(api.engine, "send_message", fail)
    response = _drive(api, _stored(api, OTHERS[0]), {})
    assert response.status_code == 502
    assert "X-Aria-Error-Code" not in response.headers


@pytest.mark.asyncio
@pytest.mark.parametrize("wrapped", [False, True])
@pytest.mark.parametrize("focused", [False, True])
async def test_allowance_refusal_is_not_replayed_or_treated_as_channel_failure(api, skill, monkeypatch, wrapped, focused):
    detail = "HTTP 403: aria_mind/AGENTS.md\nReason: " + "x" * 320
    attempts = []

    async def fail(*args, **kwargs):
        attempts.append("tool effect")
        refusal = AllowanceRefusal(detail)
        if wrapped:
            raise SessionError("message failed") from refusal
        raise refusal

    monkeypatch.setattr(api.engine, "send_message", fail)
    skill._api._max_retries = 3
    skill._api._base_backoff_seconds = 0
    skill._api._circuit_failure_threshold = 1
    if focused:
        result = await skill.spawn_focused_agent(task="Write x", focus="research", persistent=True)
    else:
        result = await skill.send_to_agent(session_id=_stored(api, OTHERS[0]), message="Go on")
    await skill._api._client.aclose()

    assert not result.success and detail in result.error
    assert result.data["error_code"] == "allowance_refused"
    assert attempts == ["tool effect"]
    assert skill._subagent_circuit_until is None
    assert not skill._api._is_circuit_open()
    assert not any(engine._is_blocking_delegation_failure(result.error) for engine in (ChatEngine, StreamManager))


@pytest.mark.asyncio
@pytest.mark.parametrize("persistent", [True, False])
async def test_focused_allowance_refusal_retains_session(api, skill, monkeypatch, persistent):
    detail = "Allowance refused after a tool action"
    effects = []

    async def fail(session_id, content, **kwargs):
        effects.append(session_id)
        raise SessionError("message failed") from AllowanceRefusal(detail)

    monkeypatch.setattr(api.engine, "send_message", fail)
    with patch.object(skill._api, "delete", wraps=skill._api.delete) as delete:
        result = await skill.spawn_focused_agent(task="Write x", focus="research", persistent=persistent)
    await skill._api._client.aclose()

    assert not result.success and result.error == detail
    assert result.data["error_code"] == "allowance_refused"
    assert effects == [result.data["session_id"]]
    assert result.data["session_id"] in api.tables.sessions
    assert skill._subagent_circuit_until is None
    delete.assert_not_awaited()
    assert result.data["session_retained"] is True


@pytest.mark.asyncio
async def test_follow_up_propagates_other_failure_and_opens_circuit(api, skill, monkeypatch):
    async def fail(*args, **kwargs):
        raise SessionError("message failed") from LLMError("provider unavailable")

    monkeypatch.setattr(api.engine, "send_message", fail)
    result = await skill.send_to_agent(session_id=_stored(api, OTHERS[0]), message="Go on")
    await skill._api._client.aclose()
    assert not result.success and "HTTP 502" in result.error
    assert "No response" not in result.error
    assert skill._subagent_circuit_until is not None


# ── The rule, on the two routes ───────────────────────────────────────────────

def test_agents_md_declares_an_isolated_agent_and_others():
    assert ISOLATED and OTHERS and NO_AGENT not in ISOLATED + OTHERS


@pytest.mark.parametrize("headers", TURNS, ids=lambda headers: "+".join(headers))
def test_a_turn_cannot_open_or_drive_a_session_of_an_isolated_agent_or_of_no_agent(api, headers):
    for agent_id in [*ISOLATED, NO_AGENT]:
        session_id = _stored(api, agent_id)

        answers = [_open(api, agent_id, headers), _drive(api, session_id, headers)]

        assert [(r.status_code, r.json()) for r in answers] == [(403, REFUSED)] * 2
    assert api.engine.opened == [] and api.engine.sent == []
    assert "aria_mind/AGENTS.md" in deps.ISOLATED_SESSION_REFUSED


@pytest.mark.parametrize("headers", TURNS, ids=lambda headers: "+".join(headers))
def test_a_turn_opens_and_drives_every_other_session_as_before(api, headers):
    for agent_id in [*OTHERS, "sub-research"]:  # the last: a delegate without a row in the agent table
        opened = _open(api, agent_id, headers)
        driven = _drive(api, opened.json()["id"], headers)

        if headers.get(SESSION_HEADER) not in (None, CALLER):  # whose share it is cannot be said: nothing is sent
            assert (opened.status_code, driven.status_code) == (201, 503) and api.engine.sent == []
            continue
        assert (opened.status_code, driven.status_code, driven.json()["content"]) == (201, 200, "ok")
    assert [fields["agent_id"] for fields in api.engine.opened] == [*OTHERS, "sub-research"]
    assert len(api.engine.sent) in (0, len(OTHERS) + 1)
    assert api.tables.queries and not any(api.engine.lookups_open)  # the lookup is closed before a turn runs


@pytest.mark.parametrize("headers", NO_TURN, ids=lambda headers: "+".join(headers) or "no header")
def test_a_request_that_names_no_turn_is_not_looked_at(api, headers):
    for agent_id in [*ISOLATED, NO_AGENT, *OTHERS]:
        opened = _open(api, agent_id, headers)
        driven = _drive(api, opened.json()["id"], headers)

        assert (opened.status_code, driven.status_code) == (201, 200)
    assert api.tables.queries == []  # no lookup: nothing new can fail for the scheduler or the dashboard


def test_a_session_that_is_not_stored_is_answered_by_the_engine_as_before(api):
    turn = TURNS[0]

    unknown = _drive(api, str(uuid.uuid4()), turn)
    malformed = _drive(api, "the-publisher-session", turn)

    assert (unknown.status_code, malformed.status_code) == (404, 404)  # the stand-in engine's "not found"
    assert len(api.tables.queries) == 2  # isolation and chain each look once; the id that is no UUID is not looked up


def test_an_agent_that_cannot_be_read_counts_as_isolated_and_a_session_that_cannot_is_a_failure(api):
    turn, session_id = TURNS[0], _stored(api, OTHERS[0])

    api.tables.broken = "agent_state"
    by_agent = [_open(api, OTHERS[0], turn), _drive(api, session_id, turn)]
    api.tables.broken = "chat_sessions"
    by_session = _drive(api, session_id, turn)

    assert [(r.status_code, r.json()) for r in by_agent] == [(403, REFUSED)] * 2
    assert by_session.status_code == 500
    assert api.engine.opened == [] and api.engine.sent == []


# ── The scheduler's own job for an isolated agent ─────────────────────────────

class _Answer:
    """An aiohttp response context over a request to the app."""

    def __init__(self, pending):
        self._pending = pending

    async def __aenter__(self):
        self._response = await self._pending
        self.status = self._response.status_code
        return self

    async def __aexit__(self, *exc):
        return False

    async def json(self):
        return self._response.json()

    async def text(self):
        return self._response.text


class _SchedulerHttp:
    """Stands in for the scheduler's aiohttp session: each request reaches the app as it was sent."""

    def __init__(self, app):
        self._client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://api")
        self.requests = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self._client.aclose()
        return False

    def _send(self, method, url, json=None, params=None, headers=None):
        path = url.split("/api", 1)[1]
        self.requests.append((method, path, dict(headers or {})))
        return _Answer(self._client.request(method, path, json=json, params=params, headers=headers))

    def get(self, url, **sent):
        return self._send("GET", url, **sent)

    def post(self, url, **sent):
        return self._send("POST", url, **sent)

    def delete(self, url, **sent):
        return self._send("DELETE", url, **sent)


@pytest.mark.asyncio
@pytest.mark.parametrize("agent_id", ISOLATED)
async def test_the_scheduled_job_of_an_isolated_agent_runs_as_before(api, agent_id, monkeypatch):
    monkeypatch.setenv("ARIA_API_KEY", "k")
    scheduler = EngineScheduler.__new__(EngineScheduler)
    scheduler._session_factory = _Tables  # the scheduler's own lookup, apart from the routes'
    http = _SchedulerHttp(api.app)

    with patch("aiohttp.ClientSession", return_value=http):
        result = await scheduler._dispatch_to_agent("test_job", agent_id, "prompt", "Publish the draft.", "isolated")

    assert result["content"] == "ok"
    assert [(fields["agent_id"], fields["session_type"]) for fields in api.engine.opened] == [(agent_id, "cron")]
    assert [content for _, content in api.engine.sent] == ["Publish the draft."]
    assert [(method, path.rsplit("/", 1)[-1] if method == "POST" else "") for method, path, _ in http.requests] == [
        ("POST", "sessions"), ("POST", "messages"), ("DELETE", ""),
    ]
    # It names no turn: the key, and since the request log (16-R) what kind of caller it is, which is
    # a description and names neither an agent nor a session.
    assert all(set(headers) == {"X-API-Key", "X-Aria-Caller"} for _, _, headers in http.requests)
    assert {headers["X-Aria-Caller"] for _, _, headers in http.requests} == {"scheduler"}
    assert api.tables.queries == []


# ── The whole path: skill, api_client, routes ────────────────────────────────

@pytest.fixture
def skill(api):
    skill = AgentManagerSkill(SkillConfig(name="agent_manager"))
    skill._api = AriaAPIClient(SkillConfig(name="api_client", config={"max_retries": 1}))
    skill._api._client = httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://api")
    # The app of this file holds the chat routes only: the delegates as GET /engine/agents serves them (S-255)
    skill._delegation_read = (datetime.now(timezone.utc), DELEGATES, FOCUS_TO_DELEGATE)
    return skill


async def _on_a_turn(call):
    """Run ``call`` as the engine runs a tool: in a task whose turn names its agent and session."""
    async def turn():
        begin_turn("aria", CALLER)
        return await call()
    return await asyncio.create_task(turn())


async def _outside_a_turn(call):
    return await asyncio.create_task(call(), context=contextvars.Context())


@pytest.mark.asyncio
async def test_her_tools_answer_the_refusal_in_words_and_the_delegation_channel_stays_open(api, skill):
    sessions = {agent_id: _stored(api, agent_id) for agent_id in [*ISOLATED, NO_AGENT]}

    opened = [await _on_a_turn(lambda a=a: skill.spawn_agent(agent_type=a)) for a in sessions]
    driven = [await _on_a_turn(lambda s=s: skill.send_to_agent(session_id=s, message="post this")) for s in sessions.values()]
    await skill._api._client.aclose()

    for result, said in [(r, "No session was opened. ") for r in opened] + [(r, "The message was not sent. ") for r in driven]:
        assert not result.success and result.error.startswith(said + deps.ISOLATED_SESSION_REFUSED)  # whole, not cut
        assert result.error.endswith(f"{', '.join(DELEGATES)} (agent_manager__spawn_focused_agent).")
        # Not one of the failures on which the engines close delegation for the rest of the turn.
        assert not any(engine._is_blocking_delegation_failure(result.error) for engine in (ChatEngine, StreamManager))
    assert api.engine.opened == [] and api.engine.sent == []
    assert skill._subagent_circuit_until is None  # a refusal is an answer, not a failed channel


@pytest.mark.asyncio
async def test_her_delegations_and_follow_ups_work_on_a_turn_as_before(api, skill):
    delegated = await _on_a_turn(lambda: skill.spawn_focused_agent(task="Write x", focus="research", persistent=True))
    follow_up = await _on_a_turn(lambda: skill.send_to_agent(session_id=delegated.data["session_id"], message="Go on"))
    raw = await _on_a_turn(lambda: skill.spawn_agent(agent_type=OTHERS[0]))
    await skill._api._client.aclose()

    assert delegated.success and follow_up.success and raw.success
    assert (delegated.data["status"], follow_up.data["content"]) == ("done", "ok")
    assert [fields["agent_id"] for fields in api.engine.opened] == ["creator", OTHERS[0]]
    assert len(api.engine.sent) == 2


@pytest.mark.asyncio
async def test_the_same_skill_outside_a_turn_is_answered_as_before(api, skill):
    """A scheduled skill job, or a script: the rule is the turn, not the skill."""
    opened = await _outside_a_turn(lambda: skill.spawn_agent(agent_type=ISOLATED[0]))
    driven = await _outside_a_turn(lambda: skill.send_to_agent(session_id=opened.data["id"], message="post this"))
    await skill._api._client.aclose()

    assert opened.success and driven.success and driven.data["content"] == "ok"
    assert api.tables.queries == []
