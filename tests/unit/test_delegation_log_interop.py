"""In-process interoperability of the hard-off delegation privacy prototypes."""
import asyncio
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy.exc import DBAPIError

import deps
import request_log
from aria_engine import tool_registry
from aria_models import workspace
from aria_skills import request_origin, turn_identity
from routers import engine_chat
from tests.unit.test_delegation_output_replay import OTHER, PARENT, _QueueStore, _headers, api


@pytest.fixture
def integrated(api, monkeypatch):
    from routers import ticket_queue

    store = _QueueStore()
    app = api.client.app
    app.dependency_overrides[engine_chat._get_engine] = lambda: SimpleNamespace(_db_factory=lambda: store)
    app.add_middleware(request_log.RequestLogMiddleware)
    monkeypatch.setattr(
        request_log, "_settings",
        {**request_log.checked(workspace.value("request_log")), "enabled": True},
    )
    recorder = request_log.Recorder()
    put = MagicMock(wraps=recorder.put)
    monkeypatch.setattr(recorder, "put", put)
    monkeypatch.setattr(request_log, "recorder", recorder)
    observe = MagicMock(wraps=request_log.observe_delegation_privacy)
    seal = MagicMock(wraps=request_log.complete_delegation_privacy)
    monkeypatch.setattr(request_log, "observe_delegation_privacy", observe)
    monkeypatch.setattr(request_log, "complete_delegation_privacy", seal)
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    monkeypatch.setattr(engine_chat, "_DELEGATION_PRIVACY_PRODUCER_ENABLED", True)
    monkeypatch.setattr(request_log, "_PRIVATE_DELEGATION_LOG_GUARD_ENABLED", True)
    monkeypatch.setattr(ticket_queue, "_agent_of_focus", lambda: {"research": "creator"})
    monkeypatch.setattr(tool_registry, "is_agent_isolated", AsyncMock(return_value=False))
    monkeypatch.setattr(deps, "calling_session_class", AsyncMock(return_value="agent"))

    @app.get("/unrelated")
    async def unrelated():
        return {}

    @app.get("/refused")
    async def refused():
        raise HTTPException(401)

    return SimpleNamespace(
        app=app, client=api.client, store=store, recorder=recorder, put=put, observe=observe, seal=seal,
    )


def _body(**extra):
    return {"request_id": str(uuid.uuid4()), "task": "Synthetic task.", "focus": "research", **extra}


def _redacted(row):
    assert row["route"] == request_log.PRIVATE_ROUTE
    assert (row["agent_id"], row["session_id"], row["skill"], row["tool"], row["signed"]) == (
        None, None, None, None, False,
    )
    assert row["tables_read"] == row["tables_written"] == []


def test_producer_and_guard_are_both_off_by_default():
    assert engine_chat._DELEGATION_PRIVACY_PRODUCER_ENABLED is False
    assert request_log._PRIVATE_DELEGATION_LOG_GUARD_ENABLED is False


@pytest.mark.parametrize(("producer", "guard"), [(False, False), (False, True), (True, False), (True, True)])
def test_real_producer_and_guard_are_independently_gated(integrated, monkeypatch, producer, guard):
    integrated.store.sessions[PARENT].privacy_mode = "private"
    monkeypatch.setattr(engine_chat, "_DELEGATION_PRIVACY_PRODUCER_ENABLED", producer)
    monkeypatch.setattr(request_log, "_PRIVATE_DELEGATION_LOG_GUARD_ENABLED", guard)
    response = integrated.client.post("/engine/chat/delegations", json=_body(), headers=_headers())
    assert response.status_code == 202 and response.json()["state"] == "queued"
    assert len(integrated.store.entries) == 1
    assert integrated.observe.call_count == int(producer)
    integrated.seal.assert_not_called()
    row = integrated.put.call_args.args[0]
    assert row is integrated.recorder.rows[0]
    if guard:
        _redacted(row)
    else:
        assert row["route"] == "/engine/chat/delegations" and row["session_id"] == str(PARENT)


@pytest.mark.parametrize(
    ("stored_privacy", "claimed_privacy", "expected"),
    [("private", "normal", request_log.PRIVATE_DELEGATION), ("normal", "private", request_log.UNKNOWN)],
)
def test_enqueue_uses_real_producer_and_redacts_before_recorder_put(
    integrated, stored_privacy, claimed_privacy, expected,
):
    integrated.store.sessions[PARENT].privacy_mode = stored_privacy
    headers = {**_headers(), "X-Aria-Privacy": claimed_privacy}
    response = integrated.client.post("/engine/chat/delegations", json=_body(), headers=headers)
    assert response.status_code == 202 and response.json()["repeated"] is False
    assert integrated.observe.call_count == 1
    _, classification, ids = integrated.observe.call_args.args
    assert (classification, ids) == (expected, (PARENT,))
    integrated.seal.assert_not_called()
    integrated.put.assert_called_once()
    _redacted(integrated.put.call_args.args[0])


def test_reused_private_child_is_observed_from_locked_server_rows(integrated):
    parent, child = integrated.store.sessions[PARENT], integrated.store.sessions[OTHER]
    parent.privacy_mode = child.privacy_mode = "private"
    child.sensitivity = parent.sensitivity
    child.metadata_json = {"started_by_session": str(PARENT)}
    integrated.store.entries.append(SimpleNamespace(
        id=uuid.uuid4(), entry_kind="chat", queued_by_session=PARENT, session_id=OTHER,
        work_request_id=uuid.uuid4(), state="closed", ended_at=datetime.now(timezone.utc),
    ))
    response = integrated.client.post(
        "/engine/chat/delegations", json=_body(session_id=str(OTHER)), headers=_headers(),
    )
    assert response.status_code == 202 and len(integrated.store.entries) == 2
    _, classification, ids = integrated.observe.call_args.args
    assert classification == request_log.PRIVATE_DELEGATION and ids == (PARENT, OTHER)
    integrated.seal.assert_not_called()
    _redacted(integrated.put.call_args.args[0])


def test_unobserved_repeat_unsigned_missing_child_and_unrelated_telemetry(integrated):
    integrated.store.sessions[PARENT].privacy_mode = "private"
    body = _body()
    first = integrated.client.post("/engine/chat/delegations", json=body, headers=_headers())
    repeated = integrated.client.post("/engine/chat/delegations", json=body, headers=_headers())
    unsigned = integrated.client.post("/engine/chat/delegations", json=_body(), headers={"X-Aria-Privacy": "normal"})
    missing = integrated.client.post("/engine/chat/delegations", json=_body(session_id=str(uuid.uuid4())), headers=_headers())
    unrelated = integrated.client.get("/unrelated", headers={"X-Aria-Caller": "dashboard"})
    unrelated_tool = integrated.client.get("/unrelated", headers={
        turn_identity.AGENT_HEADER: "aria", request_origin.SKILL_HEADER: "tickets",
        request_origin.TOOL_HEADER: "tickets__read",
    })
    refused = integrated.client.get("/refused", headers=_headers())
    assert (first.status_code, repeated.status_code, unsigned.status_code, missing.status_code) == (202, 202, 403, 409)
    assert repeated.json()["repeated"] is True
    assert (unrelated.status_code, unrelated_tool.status_code, refused.status_code) == (200, 200, 401)
    assert integrated.observe.call_count == 1
    for row in list(integrated.recorder.rows)[:4]:
        _redacted(row)
    unrelated_row, tool_row, refused_row = list(integrated.recorder.rows)[4:]
    assert (unrelated_row["route"], unrelated_row["caller"]) == ("/unrelated", "dashboard")
    assert (tool_row["route"], tool_row["agent_id"], tool_row["tool"]) == ("/unrelated", "aria", "tickets__read")
    assert (refused_row["agent_id"], refused_row["session_id"], refused_row["signed"]) == (None, None, False)


def test_worker_gate_failure_redacts_without_query(integrated, monkeypatch):
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", False)
    response = integrated.client.post("/engine/chat/delegations", json=_body(), headers=_headers())
    assert response.status_code == 503 and integrated.store.statements == []
    integrated.observe.assert_not_called()
    _redacted(integrated.put.call_args.args[0])


def test_stored_parent_agent_mismatch_is_unobserved_and_redacted(integrated):
    integrated.store.sessions[PARENT].agent_id = "creator"
    response = integrated.client.post("/engine/chat/delegations", json=_body(), headers=_headers())
    assert response.status_code == 404
    integrated.observe.assert_not_called()
    _redacted(integrated.put.call_args.args[0])


def test_committed_observation_keeps_privacy_facts_captured_before_commit(integrated):
    parent = integrated.store.sessions[PARENT]
    parent.privacy_mode = "private"

    async def commit_then_change_session():
        parent.privacy_mode = "normal"

    integrated.store.commit = AsyncMock(side_effect=commit_then_change_session)
    response = integrated.client.post("/engine/chat/delegations", json=_body(), headers=_headers())
    assert response.status_code == 202
    assert integrated.observe.call_args.args[1:] == (request_log.PRIVATE_DELEGATION, (PARENT,))
    _redacted(integrated.put.call_args.args[0])


@pytest.mark.parametrize("failure", ["capture", "observation", "commit"])
def test_producer_or_commit_failure_never_enqueues_identifying_log_row(integrated, monkeypatch, failure):
    import delegation_privacy_producer

    integrated.store.sessions[PARENT].privacy_mode = "private"

    def fail(*args):
        raise RuntimeError("synthetic failure")

    if failure == "capture":
        monkeypatch.setattr(delegation_privacy_producer, "capture_session_facts", fail)
    elif failure == "observation":
        monkeypatch.setattr(request_log, "observe_delegation_privacy", fail)
    else:
        integrated.store.commit = AsyncMock(side_effect=DBAPIError("commit", {}, Exception("synthetic")))
    response = integrated.client.post("/engine/chat/delegations", json=_body(), headers=_headers())
    assert response.status_code == (503 if failure == "commit" else 202)
    _redacted(integrated.put.call_args.args[0])


def test_concurrent_enqueues_do_not_share_request_privacy_scope(integrated):
    integrated.store.sessions[PARENT].privacy_mode = "private"

    async def scenario():
        both_started = asyncio.Event()
        commits = 0

        async def overlapping_commits():
            nonlocal commits
            commits += 1
            if commits == 2:
                both_started.set()
            await asyncio.wait_for(both_started.wait(), timeout=5)

        integrated.store.commit = AsyncMock(side_effect=overlapping_commits)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=integrated.app), base_url="http://testserver") as client:
            responses = await asyncio.gather(
                client.post("/engine/chat/delegations", json=_body(), headers=_headers()),
                client.post("/engine/chat/delegations", json=_body(), headers=_headers("creator", OTHER)),
            )
        assert [response.status_code for response in responses] == [202, 202]

    asyncio.run(scenario())
    assert {call.args[1:] for call in integrated.observe.call_args_list} == {
        (request_log.PRIVATE_DELEGATION, (PARENT,)), (request_log.UNKNOWN, (OTHER,)),
    }
    assert integrated.seal.call_count == 0 and integrated.put.call_count == 2
    for row in integrated.recorder.rows:
        _redacted(row)


def test_cancelled_enqueue_redacts_before_buffer_and_propagates(integrated):
    integrated.store.sessions[PARENT].privacy_mode = "private"

    async def scenario():
        started = asyncio.Event()

        async def blocked_commit():
            started.set()
            await asyncio.Event().wait()

        integrated.store.commit = AsyncMock(side_effect=blocked_commit)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=integrated.app), base_url="http://testserver") as client:
            task = asyncio.create_task(client.post("/engine/chat/delegations", json=_body(), headers=_headers()))
            await asyncio.wait_for(started.wait(), timeout=5)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    asyncio.run(scenario())
    integrated.observe.assert_not_called()
    integrated.put.assert_called_once()
    _redacted(integrated.put.call_args.args[0])
