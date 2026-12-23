"""S-15S: a refusal of a guard is one security event, and the event never changes the refusal.

Each guard refuses three times: with the event noted, with the helper raising, and with the write
failing. The three answers are equal. No database: the write gets a stand-in session.
"""
from __future__ import annotations

import asyncio
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql
from starlette.requests import Request

import deps
from aria_engine import guard_events, memory_scope, private_session
from aria_engine.exceptions import AllowanceRefusal
from aria_engine.llm_gateway import LLMGateway
from aria_engine.tool_registry import ToolRegistry
from aria_models import workspace
from aria_skills.turn_identity import AGENT_HEADER, SESSION_HEADER, SIGNATURE_HEADER
from routers import artifacts, engine_chat, engine_sessions, memories


@pytest.fixture
def real_db(monkeypatch):
    """The real db package in place of the stand-in of tests/unit/conftest.py, for this test."""
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    import db.models
    import db.session

    return db.session


def _request(headers: dict[str, str]) -> Request:
    raw = [(name.lower().encode(), value.encode()) for name, value in headers.items()]
    return Request({"type": "http", "method": "POST", "path": "/", "headers": raw})


def _answers(value):
    async def answer(*args, **kwargs):
        return value
    return answer


async def _refused(call) -> tuple:
    with pytest.raises(HTTPException) as refusal:
        result = call()
        if asyncio.iscoroutine(result):
            await result
    return refusal.value.status_code, refusal.value.detail


async def _consent_gate(monkeypatch):
    name = next(n for n in ("x__delete_everything", "x__drop_table") if ToolRegistry._is_high_impact(n)[0])
    registry = ToolRegistry()
    registry._consent_mode = "enforced"
    registry._tools[name] = SimpleNamespace(skill_name="x", _handler=lambda **kwargs: None)
    registry._initialized_skills.add("x")
    monkeypatch.setattr(registry, "_queue_pending_consent_action", _answers(None))
    result = await registry.execute("call-1", name, {"what": "all"})
    return result.content, result.success, result.error_type


async def _signed_identity(monkeypatch):
    monkeypatch.setattr("aria_engine.turn_signing.ensure_signing_key", _answers(None))
    request = _request({SIGNATURE_HEADER: "not-a-signature", AGENT_HEADER: "aria", SESSION_HEADER: str(uuid.uuid4())})
    return await deps.verified_caller(request)


async def _isolated_session(monkeypatch):
    monkeypatch.setattr(deps, "_is_isolated_session", _answers(True))
    return await _refused(lambda: deps.refuse_isolated_session_on_a_turn(_request({AGENT_HEADER: "aria"}), agent_id="x"))


async def _allowance(monkeypatch):
    gateway = LLMGateway.__new__(LLMGateway)
    gateway.allowance = SimpleNamespace(refusal=_answers("Kept back: what is left today belongs to the reserves."))
    gateway._record_attempt = lambda *args, **kwargs: None
    with pytest.raises(AllowanceRefusal) as refusal:
        await gateway._allowance_gate(["candidate"])
    return str(refusal.value)


async def _memory_scope(monkeypatch):
    refused = list(workspace.value("memory_scope", "refused_at_write"))
    if not refused:
        pytest.skip("the catalog refuses no class at write")
    return await _refused(lambda: memories._class_of_write(memory_scope.operator_scope(), refused[0]))


async def _private_session(monkeypatch):
    manager = SimpleNamespace(archive_session=_answers(False),
                              get_session=_answers({"privacy_mode": private_session.PRIVATE}))
    monkeypatch.setattr(engine_sessions, "_get_manager", _answers(manager))
    return await _refused(lambda: engine_sessions.archive_session(str(uuid.uuid4())))


async def _memory_path(monkeypatch):
    return await _refused(lambda: artifacts._validate_path_segment("../outside"))


async def _schema_step(monkeypatch):
    import db.session as schema

    monkeypatch.setattr(schema, "_schema_report", {"ran": False, "steps": 0, "failed": []})
    monkeypatch.setattr(schema, "_steps", {"recorded": set(), "last": 0, "there": frozenset(), "seen": {}})
    ran = await schema._run_isolated(None, "s15s.refused_step", "DROP TABLE aria_data.nothing_of_this_name")
    return ran, list(schema._schema_report["failed"])


async def _hand_on(monkeypatch):
    from contextlib import nullcontext

    from aria_engine import orchestration

    async def too_far(*_args, **_kwargs):
        return "Refused: this task was handed on 2 times already.", []

    monkeypatch.setattr(deps, "AsyncSessionLocal", lambda: nullcontext())
    monkeypatch.setattr(orchestration, "refusal", too_far)
    return await _refused(lambda: deps.refuse_hand_on(_request({SESSION_HEADER: str(uuid.uuid4())}), agent_id="analyst"))


REFUSALS = {
    "hand_on": _hand_on,
    "consent_gate": _consent_gate, "signed_identity": _signed_identity, "isolated_session": _isolated_session,
    "allowance": _allowance, "memory_scope": _memory_scope, "private_session": _private_session,
    "memory_path": _memory_path, "schema_step": _schema_step,
}


def _raises(*args, **kwargs):
    raise RuntimeError("the event store is down")


def test_every_guard_of_the_helper_has_a_refusal_here():
    assert set(REFUSALS) == set(guard_events.GUARDS) - set(guard_events.BY_SOURCE)


@pytest.mark.parametrize("guard", sorted(REFUSALS))
def test_a_guard_refuses_the_same_with_the_helper_raising(guard, monkeypatch, request):
    if guard == "schema_step":
        request.getfixturevalue("real_db")

    real_record = guard_events._record

    async def three_times():
        noted = []
        monkeypatch.setattr(guard_events, "_record", lambda *args: noted.append(args[0]))
        first = await REFUSALS[guard](monkeypatch)
        monkeypatch.setattr(guard_events, "_record", _raises)
        second = await REFUSALS[guard](monkeypatch)
        monkeypatch.setattr(guard_events, "_record", real_record)
        monkeypatch.setattr(guard_events, "_session_factory", _raises)
        third = await REFUSALS[guard](monkeypatch)
        await asyncio.gather(*guard_events._tasks)
        return noted, first, second, third

    noted, first, second, third = asyncio.run(three_times())
    assert noted == [guard]
    assert first == second == third
    assert not guard_events._pending


def test_private_session_on_a_turn_is_refused_the_same_with_the_helper_raising(monkeypatch):
    monkeypatch.setattr(deps, "_is_isolated_session", _answers(False))
    monkeypatch.setattr(guard_events, "_record", _raises)
    body = SimpleNamespace(private=True, agent_id="aria", session_type=private_session.SESSION_TYPE)
    refused = asyncio.run(_refused(lambda: engine_chat.create_session(body, request=_request({AGENT_HEADER: "aria"}))))
    assert refused == (403, private_session.NOT_ON_A_TURN)


class _Db:
    def __init__(self, store):
        self.store = store

    async def __aenter__(self):
        return self

    async def __aexit__(self, *error):
        return False

    async def execute(self, statement, params=None):
        self.store["sql"].append(str(statement.compile(dialect=postgresql.dialect())))
        return SimpleNamespace(scalar_one_or_none=lambda: self.store["rows"][-1] if self.store["rows"] else None)

    def add(self, row):
        self.store["rows"].append(row)

    async def commit(self):
        self.store["commits"] += 1


def _store(monkeypatch) -> dict:
    store = {"rows": [], "sql": [], "commits": 0}
    monkeypatch.setattr(guard_events, "_session_factory", lambda: lambda: _Db(store))
    return store


def test_the_same_refusal_is_one_row_that_carries_the_count(monkeypatch, real_db):
    store = _store(monkeypatch)

    async def refuse(times: int, **more):
        for _ in range(times):
            guard_events.record("consent_gate", "x__delete_everything", "Tool held.", source="tool_registry",
                                agent="aria", **more)
        written_before_the_guard_answered = len(store["rows"])
        await asyncio.gather(*guard_events._tasks)
        return written_before_the_guard_answered

    assert asyncio.run(refuse(3)) == 0
    assert asyncio.run(refuse(1)) == 1
    (row,) = store["rows"]
    assert (row.threat_type, row.source, row.blocked, row.user_id) == ("consent_gate", "tool_registry", True, "aria")
    assert row.details["count"] == 4 and row.details["reason"] == "x__delete_everything"
    assert "created_at >" in store["sql"][1] and "pg_advisory_xact_lock" in store["sql"][0]

    asyncio.run(refuse(1, period=guard_events.DAY))
    assert "created_at >" not in store["sql"][-1] and row.details["count"] == 5


def test_record_outside_a_loop_and_a_preview_with_a_token(monkeypatch):
    guard_events.record("memory_path", "invalid_segment", "refused")
    assert not guard_events._pending
    preview = guard_events.clean_preview("Authorization: Bearer abc.def.ghi  key " + "A1b2" * 12 + " " + "word " * 80)
    assert len(preview) <= guard_events.PREVIEW_CHARS
    assert "abc.def.ghi" not in preview and "A1b2A1b2" not in preview and "[withheld]" in preview
