import contextvars
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from aria_skills import turn_identity


def test_turn_bound_identity_is_verified_once_per_request(monkeypatch):
    monkeypatch.setattr(turn_identity, "_signing_key", b"synthetic-key")
    monkeypatch.setattr(turn_identity, "_used_signatures", set())
    sid, tid = str(uuid.uuid4()), str(uuid.uuid4())

    def run():
        turn_identity.begin_turn("aria", sid)
        token = turn_identity.bind_turn_id(tid)
        headers = turn_identity.turn_headers()
        scope = {}
        assert turn_identity.verified_turn_for_scope(scope, headers) == ("aria", sid, tid)
        assert turn_identity.verified_turn_for_scope(scope, headers) == ("aria", sid, tid)
        assert turn_identity.verified_turn_details(headers) is None
        turn_identity.reset_turn_id(token)
        assert turn_identity.TURN_HEADER not in turn_identity.turn_headers()

    contextvars.copy_context().run(run)


@pytest.mark.asyncio
@pytest.mark.parametrize("value", ["agent", None, "invalid"])
async def test_origin_class_uses_exact_verified_turn_and_fails_closed(monkeypatch, value):
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    import db.models  # noqa: F401
    import deps

    sid, tid = str(uuid.uuid4()), str(uuid.uuid4())
    caller = deps.VerifiedCaller(agent="aria", session=sid, turn_id=tid)
    monkeypatch.setattr(deps, "verified_caller", AsyncMock(return_value=caller))

    class Store:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def execute(self, statement):
            from sqlalchemy.dialects import postgresql

            params = statement.compile(dialect=postgresql.dialect()).params
            assert uuid.UUID(sid) in params.values() and uuid.UUID(tid) in params.values()
            return SimpleNamespace(scalar_one_or_none=lambda: value)

    monkeypatch.setattr(deps, "AsyncSessionLocal", Store)
    request = SimpleNamespace(headers={turn_identity.SESSION_HEADER: sid, turn_identity.TURN_HEADER: tid})
    if value == "agent":
        assert await deps.calling_session_class(request, require_durable=True) == "agent"
    else:
        with pytest.raises(HTTPException) as exc:
            await deps.calling_session_class(request, require_durable=True)
        assert exc.value.status_code == 503


@pytest.mark.asyncio
async def test_legacy_named_turn_preserves_existing_class_but_not_durable_admission(monkeypatch):
    import deps

    sid = str(uuid.uuid4())
    request = SimpleNamespace(headers={turn_identity.SESSION_HEADER: sid})
    lookup = AsyncMock(return_value="agent")
    monkeypatch.setattr(deps, "_class_of_session", lookup)
    monkeypatch.setattr(deps, "verified_caller", AsyncMock(return_value=deps.VerifiedCaller(
        agent="aria", session=sid,
    )))
    assert await deps.calling_session_class(request) == "agent"
    lookup.assert_awaited_once_with(sid)
    with pytest.raises(HTTPException):
        await deps.calling_session_class(request, require_durable=True)


@pytest.mark.asyncio
async def test_invalid_v2_identity_never_falls_back_to_legacy_class(monkeypatch):
    import deps

    lookup = AsyncMock(return_value="agent")
    monkeypatch.setattr(deps, "_class_of_session", lookup)
    monkeypatch.setattr(deps, "verified_caller", AsyncMock(return_value=deps.VerifiedCaller()))
    request = SimpleNamespace(headers={
        turn_identity.SESSION_HEADER: str(uuid.uuid4()),
        turn_identity.TURN_HEADER: str(uuid.uuid4()),
    })
    with pytest.raises(HTTPException):
        await deps.calling_session_class(request, require_durable=True)
    lookup.assert_not_awaited()


@pytest.mark.asyncio
async def test_legacy_routing_does_not_require_v2_origin_even_if_turn_header_present(monkeypatch):
    import deps

    sid = str(uuid.uuid4())
    lookup = AsyncMock(return_value="agent")
    verified = AsyncMock(side_effect=RuntimeError("v2 unavailable"))
    monkeypatch.setattr(deps, "_class_of_session", lookup)
    monkeypatch.setattr(deps, "verified_caller", verified)
    request = SimpleNamespace(headers={
        turn_identity.SESSION_HEADER: sid,
        turn_identity.TURN_HEADER: str(uuid.uuid4()),
    })
    assert await deps.calling_session_class(request) == "agent"
    lookup.assert_awaited_once_with(sid)
    verified.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("lookup_result", [None, "invalid", RuntimeError("database down")])
async def test_legacy_named_session_class_failures_are_not_treated_as_no_turn(monkeypatch, lookup_result):
    import deps

    lookup = AsyncMock(side_effect=lookup_result) if isinstance(lookup_result, Exception) else AsyncMock(return_value=lookup_result)
    monkeypatch.setattr(deps, "_class_of_session", lookup)
    request = SimpleNamespace(headers={turn_identity.SESSION_HEADER: str(uuid.uuid4())})
    with pytest.raises(HTTPException) as exc:
        await deps.calling_session_class(request)
    assert exc.value.status_code == 503
    malformed = SimpleNamespace(headers={turn_identity.SESSION_HEADER: "not-a-uuid"})
    with pytest.raises(HTTPException) as exc:
        await deps.calling_session_class(malformed)
    assert exc.value.status_code == 503


@pytest.mark.asyncio
@pytest.mark.parametrize("row", [(["bad"], "chat"), ({"request_class": "invalid"}, "chat"), ({}, None)])
async def test_malformed_stored_session_class_fails_closed(monkeypatch, row):
    import deps
    from aria_engine import allowance

    class Store:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def execute(self, _statement):
            return SimpleNamespace(first=lambda: row)

    monkeypatch.setattr(allowance, "class_of_running_turn", lambda _sid: None)
    monkeypatch.setattr(deps, "AsyncSessionLocal", Store)
    request = SimpleNamespace(headers={turn_identity.SESSION_HEADER: str(uuid.uuid4())})
    with pytest.raises(HTTPException) as exc:
        await deps.calling_session_class(request)
    assert exc.value.status_code == 503
