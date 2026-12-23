"""S-176: what a turn of a private chat starts is private too, or is refused where it would be kept."""
import asyncio
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import deps
import pytest
from aria_engine import private_session
from aria_skills.turn_identity import SESSION_HEADER
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from routers import engine_chat

PRIVATE_CHAT, NORMAL_CHAT, HELPER = (str(uuid.uuid4()) for _ in range(3))
MODES = {PRIVATE_CHAT: "private", NORMAL_CHAT: "normal", HELPER: "private"}


@pytest.fixture
def modes(monkeypatch):
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            sys.modules.pop(name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")

    class Db:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def execute(self, statement):
            (key,) = statement.compile().params.values()
            row = (MODES[str(key)],) if str(key) in MODES else None
            return SimpleNamespace(first=lambda: row)

    monkeypatch.setattr(deps, "AsyncSessionLocal", Db)
    monkeypatch.setattr(deps, "_is_isolated_session", AsyncMock(return_value=False))
    monkeypatch.setattr(deps, "_class_of_session", AsyncMock(return_value="operator_chat"))
    monkeypatch.setattr(deps, "refuse_hand_on", AsyncMock())  # how far work goes: test_orchestration_postgres.py


def _on_a_turn_of(session):
    return SimpleNamespace(headers={SESSION_HEADER: session} if session else {}, query_params={})


@pytest.mark.parametrize("caller, private", [(PRIVATE_CHAT, True), (NORMAL_CHAT, False), (None, False)])
def test_a_helper_takes_the_privacy_of_the_chat_that_opens_it(modes, monkeypatch, caller, private):
    engine = SimpleNamespace(create_session=AsyncMock(return_value={
        "id": HELPER, "agent_id": "creator", "status": "active", "session_type": "scoped"}))
    app = FastAPI()
    app.include_router(engine_chat.router)
    app.dependency_overrides[engine_chat._get_engine] = lambda: engine
    app.dependency_overrides[engine_chat._get_prompt_assembler] = lambda: None
    import caller_scope
    from aria_engine import memory_scope

    monkeypatch.setattr(caller_scope, "caller_scope", AsyncMock(return_value=memory_scope.operator_scope()))
    answer = TestClient(app).post("/engine/chat/sessions", json={"agent_id": "creator", "session_type": "scoped"},
                                  headers={SESSION_HEADER: caller} if caller else {})

    assert answer.status_code == 201
    made = engine.create_session.await_args.kwargs
    assert (made.get("privacy_mode") == "private") is private
    assert (private_session.NOTICE in (made["system_prompt"] or "")) is private


@pytest.mark.parametrize("caller, target, refused", [
    (PRIVATE_CHAT, NORMAL_CHAT, True), (PRIVATE_CHAT, HELPER, False),
    (NORMAL_CHAT, NORMAL_CHAT, False), (None, NORMAL_CHAT, False),
])
def test_a_private_chat_writes_into_private_sessions_only(modes, caller, target, refused):
    async def ask():
        await deps.refuse_from_private(_on_a_turn_of(caller), into_session=target)

    if refused:
        with pytest.raises(HTTPException) as said:
            asyncio.run(ask())
        assert said.value.status_code == 403 and said.value.detail == private_session.NOT_FROM_PRIVATE
    else:
        asyncio.run(ask())


def test_no_discussion_starts_from_a_private_chat(modes):
    from routers import engine_roundtable

    starts = [route for route in engine_roundtable.router.routes
              if "POST" in getattr(route, "methods", ()) and getattr(route.endpoint, "__name__", "").startswith("start_")]
    assert len(starts) == 4
    guard = Depends(engine_roundtable._not_from_private).dependency
    assert all(guard in [item.call for item in route.dependant.dependencies] for route in starts)
    with pytest.raises(HTTPException):
        asyncio.run(guard(_on_a_turn_of(PRIVATE_CHAT)))
    asyncio.run(guard(_on_a_turn_of(NORMAL_CHAT)))


@pytest.mark.parametrize("caller, kept", [(PRIVATE_CHAT, 0), (NORMAL_CHAT, 1)])
def test_a_search_of_a_private_chat_is_not_logged(modes, caller, kept):
    from routers import knowledge

    db = SimpleNamespace(add=MagicMock(), commit=AsyncMock(), rollback=AsyncMock())
    asyncio.run(knowledge._log_query(db, "kg_search", {"q": "synthetic"}, 0, request=_on_a_turn_of(caller)))
    assert db.add.call_count == kept


def test_an_unread_calling_session_refuses(modes, monkeypatch):
    monkeypatch.setattr(deps, "AsyncSessionLocal", MagicMock(side_effect=RuntimeError("away")))
    with pytest.raises(HTTPException) as said:
        asyncio.run(deps.called_from_private(_on_a_turn_of(PRIVATE_CHAT)))
    assert said.value.status_code == 503
