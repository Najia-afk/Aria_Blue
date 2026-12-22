"""Synthetic mutations against an explicitly marked, socket-only restored PostgreSQL copy."""
# ruff: noqa: E402

import asyncio
import os
import stat
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

if not os.environ.get("ARIA_PRIVATE_ERASURE_TEST_SOCKET"):
    pytest.skip("explicit isolated restored-copy socket not provided", allow_module_level=True)

from fastapi import HTTPException
from sqlalchemy import delete, event, insert, select, text, update
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from aria_engine import chat_attachments, durable_turns, private_session
from aria_engine.exceptions import EngineError, SessionError
from aria_engine.session_isolation import AgentSessionScope
from aria_engine.session_manager import NativeSessionManager
from db.models import (
    EngineChatDelegationBinding,
    EngineChatMessage,
    EngineChatMessageArchive,
    EngineChatSession,
    EngineChatSessionArchive,
    EngineChatTurnCompletion,
    EngineChatTurnOrigin,
    RecallLog,
    RequestLog,
    TicketQueueEntry,
)
from routers.ticket_queue import _finish_chat_entry
from schemas.requests import ExecutorResult

_FIXTURE_TOKEN = "19ed7b89-572c-4eba-b437-0bbbd9567924"
_DATABASE = "aria_erasure_fixture"


@pytest.fixture
def socket_path():
    value = os.environ.get("ARIA_PRIVATE_ERASURE_TEST_SOCKET")
    if not value:
        pytest.skip("explicit isolated restored-copy socket not provided")
    path = Path(value)
    assert path.is_absolute() and path.resolve() == path
    info = path.stat()
    assert info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700
    return path


async def _verified_engine(path):
    url = URL.create(
        "postgresql+asyncpg", username="aria_fixture_admin", database=_DATABASE,
        query={"host": str(path), "port": "65477"},
    )
    engine = create_async_engine(url, hide_parameters=True)
    async with engine.connect() as conn:
        settings = (await conn.execute(text(
            "SELECT current_database(), current_setting('data_directory'), "
            "current_setting('listen_addresses'), current_setting('unix_socket_directories'), "
            "current_setting('unix_socket_permissions'), inet_server_addr() IS NULL"
        ))).one()
        assert tuple(settings) == (_DATABASE, str(path / "data"), "", str(path), "0700", True)
        marker = await conn.scalar(text(
            "SELECT count(*) FROM aria_erasure_fixture_guard.identity WHERE token = :token"
        ), {"token": uuid.UUID(_FIXTURE_TOKEN)})
        assert marker == 1
    return engine


async def _seed(session, *, archived=True, mismatch=False):
    ids = {key: uuid.uuid4() for key in (
        "parent", "child", "unrelated", "entry", "turn", "generation", "claim", "message", "answer"
    )}
    now = datetime.now(timezone.utc)
    await session.execute(insert(EngineChatSession), [
        {"id": ids["parent"], "agent_id": "aria", "privacy_mode": "private",
         "owner_id": "fixture", "sensitivity": "personal", "metadata_json": {}, "active_turns": {}},
        {"id": ids["child"], "agent_id": "creator", "privacy_mode": "private",
         "owner_id": "fixture", "sensitivity": "internal",
         "metadata_json": {"started_by_session": str(ids["parent"])}, "active_turns": {}},
    ])
    await session.execute(insert(EngineChatMessage), [
        {"id": ids["message"], "session_id": ids["child"], "role": "user", "content": "synthetic input"},
        {"id": ids["answer"], "session_id": ids["child"], "role": "assistant", "content": "synthetic answer"},
    ])
    await session.execute(insert(EngineChatTurnOrigin), [{
        "session_id": ids["child"], "turn_id": ids["turn"], "user_message_id": ids["message"],
        "agent_id": "creator", "request_class": "agent",
    }])
    await session.execute(insert(EngineChatTurnCompletion), [{
        "session_id": ids["child"], "turn_id": ids["turn"], "assistant_message_id": ids["answer"],
    }])
    await session.execute(insert(TicketQueueEntry), [{
        "id": ids["entry"], "entry_kind": "chat", "queued_by_session": ids["parent"],
        "queued_by": "aria", "agent_id": "creator", "work_request_id": uuid.uuid4(),
        "work_payload": {"parent_owner": "fixture", "parent_sensitivity": "personal", "task": "synthetic"},
        "state": "queued", "request_class": "agent", "move_to": "chat", "paths": [],
    }])
    await session.execute(update(TicketQueueEntry).where(TicketQueueEntry.id == ids["entry"]).values(
        state="claimed", session_id=ids["child"], claim_key=ids["claim"],
        claim_generation=ids["generation"], reserved_turn_id=ids["turn"], claim_context={},
    ))
    if archived:
        await session.execute(insert(EngineChatSessionArchive), [
            {"id": ids["parent"], "agent_id": "aria", "session_type": "interactive", "status": "active",
             "owner_id": "fixture", "sensitivity": "personal", "created_at": now, "updated_at": now},
            {"id": ids["child"], "agent_id": "creator", "session_type": "interactive", "status": "active",
             "owner_id": "other" if mismatch else "fixture", "sensitivity": "internal",
             "created_at": now, "updated_at": now},
            {"id": ids["unrelated"], "agent_id": "aria", "session_type": "interactive", "status": "active",
             "owner_id": "unrelated", "sensitivity": "personal", "created_at": now, "updated_at": now},
        ])
        await session.execute(insert(EngineChatMessageArchive), [
            {"id": uuid.uuid4(), "session_id": sid, "role": "user", "content": "synthetic archive",
             "created_at": now}
            for sid in (ids["parent"], ids["child"], ids["unrelated"])
        ])
    await session.commit()
    return ids


async def _cleanup(factory, ids):
    async with factory() as session:
        async with session.begin():
            session_ids = [ids["parent"], ids["child"], ids["unrelated"]]
            await session.execute(delete(EngineChatMessageArchive).where(
                EngineChatMessageArchive.session_id.in_(session_ids)))
            await session.execute(delete(EngineChatSessionArchive).where(
                EngineChatSessionArchive.id.in_(session_ids)))
            await session.execute(delete(TicketQueueEntry).where(TicketQueueEntry.id == ids["entry"]))
            await session.execute(delete(EngineChatMessage).where(EngineChatMessage.session_id.in_(session_ids)))
            await session.execute(delete(RecallLog).where(RecallLog.session_id.in_(session_ids)))
            await session.execute(delete(RequestLog).where(
                RequestLog.session_id.in_([str(sid) for sid in session_ids])))
            await session.execute(text(
                "DELETE FROM aria_engine.sentiment_sync_queue WHERE session_id = ANY(:ids)"
            ), {"ids": session_ids})
            await session.execute(delete(EngineChatSession).where(EngineChatSession.id.in_(session_ids)))


def test_restored_copy_parent_child_archive_and_late_results(socket_path, monkeypatch):
    monkeypatch.setattr(chat_attachments, "remove_private_after_commit", lambda *args: None)

    async def scenario():
        engine = await _verified_engine(socket_path)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        ids = None
        try:
            async with factory() as session:
                ids = await _seed(session)
            manager = NativeSessionManager(engine)
            assert await manager._archive_session_once(str(ids["parent"])) is False
            async with factory() as eraser:
                assert await private_session.forget_messages(
                    eraser, EngineChatSession.id == ids["parent"]
                ) == (2, 2)
                async with factory() as late:
                    with pytest.raises(HTTPException) as busy:
                        await _finish_chat_entry(late, ids["entry"], ExecutorResult(
                            idempotency_key=str(ids["claim"]), status="unknown"
                        ))
                    assert busy.value.status_code == 503
                await eraser.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
                await eraser.commit()
            async with factory() as check:
                assert await check.get(EngineChatSession, ids["child"]) is None
                assert (await check.get(EngineChatSession, ids["parent"])).status == "ended"
                assert await check.get(TicketQueueEntry, ids["entry"]) is None
                assert await check.get(EngineChatDelegationBinding, ids["entry"]) is None
                assert await check.get(EngineChatMessage, ids["message"]) is None
                assert await check.get(EngineChatMessage, ids["answer"]) is None
                assert await check.get(EngineChatTurnOrigin, (ids["child"], ids["turn"])) is None
                assert await check.get(EngineChatTurnCompletion, (ids["child"], ids["turn"])) is None
                assert await check.scalar(text(
                    "SELECT count(*) FROM aria_engine.sentiment_sync_queue WHERE session_id = ANY(:ids)"
                ), {"ids": [ids["parent"], ids["child"]]}) == 0
                for sid in (ids["parent"], ids["child"]):
                    assert await check.get(EngineChatSessionArchive, sid) is None
                    assert await check.scalar(select(EngineChatMessageArchive.id).where(
                        EngineChatMessageArchive.session_id == sid)) is None
                assert await check.get(EngineChatSessionArchive, ids["unrelated"]) is not None
                assert await check.scalar(select(EngineChatMessageArchive.id).where(
                    EngineChatMessageArchive.session_id == ids["unrelated"])) is not None
                with pytest.raises(HTTPException) as missing:
                    await _finish_chat_entry(check, ids["entry"], ExecutorResult(
                        idempotency_key=str(ids["claim"]), status="unknown"
                    ))
                assert missing.value.status_code == 404
                reservation = durable_turns.QueueReservation(
                    ids["parent"], ids["entry"], ids["claim"], ids["generation"], ids["turn"]
                )
                turn = durable_turns.TrackedTurn(ids["child"], ids["turn"], ids["message"], "agent", reservation)
                late_message = EngineChatMessage(
                    id=uuid.uuid4(), session_id=ids["child"], role="assistant", content="synthetic late answer",
                    metadata_json={"turn_id": str(ids["turn"]), "turn_phase": "final"},
                )
                with pytest.raises(SessionError, match="unavailable"):
                    await durable_turns.complete_turn(check, turn, late_message)
                partial = EngineChatMessage(
                    id=uuid.uuid4(), session_id=ids["child"], role="tool", content="synthetic late partial",
                )
                with pytest.raises(SessionError, match="unavailable"):
                    await durable_turns.persist_turn_message(check, turn, partial)
            assert await manager._archive_session_once(str(ids["parent"])) is False
            with pytest.raises(EngineError, match="ended"):
                await AgentSessionScope("aria", engine).add_message(
                    str(ids["parent"]), "assistant", "synthetic late scoped message"
                )
            with pytest.raises(EngineError, match="ended"):
                await manager.add_message(str(ids["parent"]), "assistant", "synthetic late message")
        finally:
            if ids is not None:
                await _cleanup(factory, ids)
            await engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize("kind", ["recall", "request"])
def test_restored_copy_existing_private_telemetry_is_erased(socket_path, monkeypatch, kind):
    monkeypatch.setattr(chat_attachments, "remove_private_after_commit", lambda *args: None)

    async def scenario():
        engine = await _verified_engine(socket_path)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        ids = None
        try:
            async with factory() as session:
                ids = await _seed(session)
                await session.execute(insert(RecallLog), [{
                    "id": uuid.uuid4(), "session_id": ids["child"], "kind": "semantic",
                    "outcome": "sent", "items": [],
                }, {
                    "id": uuid.uuid4(), "session_id": ids["unrelated"], "kind": "semantic",
                    "outcome": "sent", "items": [],
                }])
                await session.execute(insert(RequestLog), [{
                    "session_id": str(ids["parent"]), "method": "POST", "route": "/synthetic",
                    "status": 200, "duration_ms": 1, "caller": "other",
                }])
                await session.commit()
                await private_session.forget_messages(session, EngineChatSession.id == ids["parent"])
                await session.commit()
                if kind == "recall":
                    remaining = await session.scalar(select(RecallLog.id).where(RecallLog.session_id == ids["child"]))
                    assert await session.scalar(select(RecallLog.id).where(
                        RecallLog.session_id == ids["unrelated"])) is not None
                    assert remaining is None
                else:
                    remaining = await session.scalar(select(RequestLog.id).where(
                        RequestLog.session_id == str(ids["parent"])))
                    assert remaining is None
        finally:
            if ids is not None:
                await _cleanup(factory, ids)
            await engine.dispose()

    asyncio.run(scenario())


def test_restored_copy_late_recall_writer_cannot_recreate_private_history(socket_path, monkeypatch):
    from aria_engine import recall_policy

    monkeypatch.setattr(chat_attachments, "remove_private_after_commit", lambda *args: None)
    monkeypatch.setattr(recall_policy, "_clean_up", AsyncMock())

    async def scenario():
        engine = await _verified_engine(socket_path)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        ids = None
        try:
            async with factory() as session:
                ids = await _seed(session)
                actor = SimpleNamespace(id=ids["child"], session_type="interactive", agent_id="creator")
                normal_actor = SimpleNamespace(id=ids["unrelated"], session_type="interactive", agent_id="aria")
                await session.execute(insert(EngineChatSession), [{
                    "id": ids["unrelated"], "agent_id": "aria", "privacy_mode": "normal",
                    "owner_id": "unrelated", "sensitivity": "personal", "metadata_json": {}, "active_turns": {},
                }])
                await recall_policy.log_recall(session, normal_actor, "semantic", "sent", items=[])
                assert await session.scalar(select(RecallLog.id).where(
                    RecallLog.session_id == ids["unrelated"])) is not None
                await recall_policy.log_recall(session, actor, "semantic", "sent", items=[])
                assert await session.scalar(select(RecallLog.id).where(
                    RecallLog.session_id == ids["child"])) is None
                await session.commit()
                await private_session.forget_messages(session, EngineChatSession.id == ids["parent"])
                await session.commit()
                await recall_policy.log_recall(session, actor, "semantic", "sent", items=[])
                ended = SimpleNamespace(id=ids["parent"], session_type="interactive", agent_id="aria")
                await recall_policy.log_recall(session, ended, "semantic", "sent", items=[])
                await session.commit()
                assert await session.scalar(select(RecallLog.id).where(
                    RecallLog.session_id.in_([ids["child"], ids["parent"]]))) is None
                assert await session.scalar(select(RecallLog.id).where(
                    RecallLog.session_id == ids["unrelated"])) is not None
        finally:
            if ids is not None:
                await _cleanup(factory, ids)
            await engine.dispose()

    asyncio.run(scenario())


def test_restored_copy_recall_cleanup_rolls_back_with_erasure(socket_path, monkeypatch):
    monkeypatch.setattr(chat_attachments, "remove_private_after_commit", lambda *args: None)

    async def scenario():
        engine = await _verified_engine(socket_path)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        ids = None
        try:
            async with factory() as session:
                ids = await _seed(session)
                await session.execute(insert(RecallLog), [{
                    "id": uuid.uuid4(), "session_id": ids["child"], "kind": "semantic",
                    "outcome": "sent", "items": [],
                }])
                await session.commit()
                await private_session.forget_messages(session, EngineChatSession.id == ids["parent"])
                assert await session.scalar(select(RecallLog.id).where(
                    RecallLog.session_id == ids["child"])) is None
                await session.rollback()
                assert await session.scalar(select(RecallLog.id).where(
                    RecallLog.session_id == ids["child"])) is not None
                assert await session.get(TicketQueueEntry, ids["entry"]) is not None
        finally:
            if ids is not None:
                await _cleanup(factory, ids)
            await engine.dispose()

    asyncio.run(scenario())


def test_restored_copy_inflight_recall_during_erasure_is_not_written(socket_path, monkeypatch):
    from aria_engine import recall_policy

    monkeypatch.setattr(chat_attachments, "remove_private_after_commit", lambda *args: None)
    monkeypatch.setattr(recall_policy, "_clean_up", AsyncMock())

    async def scenario():
        engine = await _verified_engine(socket_path)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        ids = None
        try:
            async with factory() as session:
                ids = await _seed(session)
            async with factory() as eraser:
                await private_session.forget_messages(eraser, EngineChatSession.id == ids["parent"])
                async with factory() as late:
                    actor = SimpleNamespace(id=ids["child"], session_type="interactive", agent_id="creator")
                    await asyncio.wait_for(
                        recall_policy.log_recall(late, actor, "semantic", "sent", items=[]), timeout=3
                    )
                    await late.commit()
                await eraser.commit()
            async with factory() as check:
                assert await check.scalar(select(RecallLog.id).where(
                    RecallLog.session_id == ids["child"])) is None
        finally:
            if ids is not None:
                await _cleanup(factory, ids)
            await engine.dispose()

    asyncio.run(scenario())


def test_restored_copy_buffered_request_does_not_name_an_erased_session(socket_path, monkeypatch):
    import request_log

    monkeypatch.setattr(chat_attachments, "remove_private_after_commit", lambda *args: None)
    monkeypatch.setattr(request_log, "settings", lambda: {"queue": 100, "batch": 10})

    async def scenario():
        engine = await _verified_engine(socket_path)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        ids = None
        try:
            async with factory() as session:
                ids = await _seed(session)
                recorder = request_log.Recorder()
                recorder.put({
                    "session_id": str(ids["child"]), "method": "POST", "route": "/synthetic",
                    "status": 200, "duration_ms": 1, "caller": "other",
                })
                await private_session.forget_messages(session, EngineChatSession.id == ids["parent"])
                await session.commit()
                assert await recorder.flush(factory) == 1
                assert await session.scalar(select(RequestLog.id).where(
                    RequestLog.session_id == str(ids["child"]))) is None
        finally:
            if ids is not None:
                await _cleanup(factory, ids)
            await engine.dispose()

    asyncio.run(scenario())


def test_restored_copy_open_recall_transaction_leaves_nothing_of_an_erased_session(socket_path, monkeypatch):
    from aria_engine import recall_policy

    monkeypatch.setattr(chat_attachments, "remove_private_after_commit", lambda *args: None)
    monkeypatch.setattr(recall_policy, "_clean_up", AsyncMock())

    async def scenario():
        engine = await _verified_engine(socket_path)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        ids = None
        try:
            async with factory() as session:
                ids = await _seed(session)
            async with factory() as old_writer:
                actor = SimpleNamespace(id=ids["child"], session_type="interactive", agent_id="creator")
                await recall_policy.log_recall(old_writer, actor, "semantic", "sent", items=[])
                assert await old_writer.scalar(select(RecallLog.id).where(
                    RecallLog.session_id == ids["child"])) is None   # a private session never leaves a row
                async with factory() as eraser:
                    await private_session.forget_messages(eraser, EngineChatSession.id == ids["parent"])
                    await eraser.commit()
                await old_writer.commit()
            async with factory() as check:
                assert await check.scalar(select(RecallLog.id).where(
                    RecallLog.session_id == ids["child"])) is None
        finally:
            if ids is not None:
                await _cleanup(factory, ids)
            await engine.dispose()

    asyncio.run(scenario())


def test_restored_copy_deleting_parent_also_deletes_child(socket_path, monkeypatch):
    monkeypatch.setattr(chat_attachments, "remove_private_after_commit", lambda *args: None)

    async def scenario():
        engine = await _verified_engine(socket_path)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        ids = None
        try:
            async with factory() as session:
                ids = await _seed(session)
            assert await NativeSessionManager(engine).delete_session(str(ids["parent"]))
            async with factory() as session:
                assert await session.get(EngineChatSession, ids["parent"]) is None
                assert await session.get(EngineChatSession, ids["child"]) is None
                assert await session.get(TicketQueueEntry, ids["entry"]) is None
                assert await session.get(EngineChatSessionArchive, ids["parent"]) is None
                assert await session.get(EngineChatSessionArchive, ids["child"]) is None
                assert await session.get(EngineChatSessionArchive, ids["unrelated"]) is not None
        finally:
            if ids is not None:
                await _cleanup(factory, ids)
            await engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize("operation", ["end_session", "delete_session"])
def test_restored_copy_scoped_lifecycle_erases_only_owned_private_session(socket_path, monkeypatch, operation):
    monkeypatch.setattr(chat_attachments, "remove_private_after_commit", lambda *args: None)

    async def scenario():
        engine = await _verified_engine(socket_path)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        ids = None
        try:
            async with factory() as session:
                ids = await _seed(session)
            assert not await getattr(AgentSessionScope("unrelated", engine), operation)(str(ids["parent"]))
            async with factory() as check:
                assert await check.get(TicketQueueEntry, ids["entry"]) is not None
            assert await getattr(AgentSessionScope("aria", engine), operation)(str(ids["parent"]))
            async with factory() as check:
                parent = await check.get(EngineChatSession, ids["parent"])
                assert parent is None if operation == "delete_session" else parent.status == "ended"
                assert await check.get(EngineChatSession, ids["child"]) is None
                assert await check.get(TicketQueueEntry, ids["entry"]) is None
                assert await check.get(EngineChatSessionArchive, ids["child"]) is None
        finally:
            if ids is not None:
                await _cleanup(factory, ids)
            await engine.dispose()

    asyncio.run(scenario())


def test_restored_copy_writers_wait_then_recheck_private_end(socket_path, monkeypatch):
    monkeypatch.setattr(chat_attachments, "remove_private_after_commit", lambda *args: None)

    async def scenario():
        engine = await _verified_engine(socket_path)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        ids = None
        try:
            async with factory() as session:
                ids = await _seed(session)
            manager = NativeSessionManager(engine)
            scoped = AgentSessionScope("aria", engine)
            await manager.add_message(str(ids["parent"]), "user", "synthetic active parent")
            await scoped.add_message(str(ids["parent"]), "user", "synthetic active scoped parent")
            async with factory() as eraser:
                await private_session.forget_messages(eraser, EngineChatSession.id == ids["parent"])
                attempted = asyncio.Event()
                count = 0

                def before_execute(_conn, _cursor, statement, _parameters, _context, _executemany):
                    nonlocal count
                    if statement.startswith("SELECT aria_engine.chat_sessions.id") and "FOR UPDATE" in statement:
                        count += 1
                        if count == 2:
                            attempted.set()

                event.listen(engine.sync_engine, "before_cursor_execute", before_execute)
                try:
                    writers = [
                        asyncio.create_task(manager.add_message(
                            str(ids["parent"]), "assistant", "synthetic blocked parent")),
                        asyncio.create_task(scoped.add_message(
                            str(ids["parent"]), "assistant", "synthetic blocked scoped parent")),
                    ]
                    await asyncio.wait_for(attempted.wait(), timeout=5)
                    await eraser.commit()
                    outcomes = await asyncio.wait_for(asyncio.gather(*writers, return_exceptions=True), timeout=5)
                    assert all(isinstance(outcome, EngineError) and "ended" in str(outcome) for outcome in outcomes)
                finally:
                    event.remove(engine.sync_engine, "before_cursor_execute", before_execute)
            async with factory() as check:
                assert await check.scalar(select(EngineChatMessage.id).where(
                    EngineChatMessage.session_id == ids["parent"])) is None
        finally:
            if ids is not None:
                await _cleanup(factory, ids)
            await engine.dispose()

    asyncio.run(scenario())


def test_restored_copy_rechecks_scoped_owner_after_waiting_for_lock(socket_path, monkeypatch):
    monkeypatch.setattr(chat_attachments, "remove_private_after_commit", lambda *args: None)

    async def scenario():
        engine = await _verified_engine(socket_path)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        ids = None
        try:
            async with factory() as session:
                ids = await _seed(session)
            async with factory() as owner_change, factory() as eraser:
                await owner_change.execute(update(EngineChatSession).where(
                    EngineChatSession.id == ids["parent"]
                ).values(agent_id="other"))
                waiting = asyncio.Event()

                def before_execute(_conn, _cursor, statement, _parameters, _context, _executemany):
                    if statement.startswith("SELECT aria_engine.chat_sessions.id,") and "FOR UPDATE" in statement:
                        waiting.set()

                event.listen(engine.sync_engine, "before_cursor_execute", before_execute)
                try:
                    task = asyncio.create_task(private_session.forget_messages(
                        eraser, EngineChatSession.id == ids["parent"], EngineChatSession.agent_id == "aria"
                    ))
                    await asyncio.wait_for(waiting.wait(), timeout=5)
                    await owner_change.commit()
                    with pytest.raises(SessionError, match="changed"):
                        await asyncio.wait_for(task, timeout=5)
                    await eraser.rollback()
                finally:
                    event.remove(engine.sync_engine, "before_cursor_execute", before_execute)
            async with factory() as check:
                assert await check.get(TicketQueueEntry, ids["entry"]) is not None
                assert await check.get(EngineChatMessage, ids["message"]) is not None
        finally:
            if ids is not None:
                await _cleanup(factory, ids)
            await engine.dispose()

    asyncio.run(scenario())


def test_restored_copy_sentiment_worker_lock_order_can_drain(socket_path, monkeypatch):
    monkeypatch.setattr(chat_attachments, "remove_private_after_commit", lambda *args: None)

    async def scenario():
        engine = await _verified_engine(socket_path)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        ids = None
        try:
            async with factory() as session:
                ids = await _seed(session)
            async with factory() as worker, factory() as eraser:
                assert await worker.scalar(text(
                    "SELECT message_id FROM aria_engine.sentiment_sync_queue "
                    "WHERE message_id = :message FOR UPDATE"
                ), {"message": ids["message"]}) == ids["message"]
                queue_delete_started = asyncio.Event()

                def before_execute(_conn, _cursor, statement, _parameters, _context, _executemany):
                    if statement.startswith("DELETE FROM aria_engine.sentiment_sync_queue"):
                        queue_delete_started.set()

                event.listen(engine.sync_engine, "before_cursor_execute", before_execute)
                try:
                    task = asyncio.create_task(private_session.forget_messages(
                        eraser, EngineChatSession.id == ids["parent"]
                    ))
                    await asyncio.wait_for(queue_delete_started.wait(), timeout=5)
                    assert await worker.scalar(select(EngineChatSession.id).where(
                        EngineChatSession.id == ids["child"]
                    ).with_for_update(read=True, key_share=True, skip_locked=True)) is None
                    assert await worker.scalar(select(EngineChatSession.id).where(
                        EngineChatSession.id == ids["child"]
                    )) == ids["child"]
                    await worker.execute(text(
                        "UPDATE aria_engine.sentiment_sync_queue SET queued_at = clock_timestamp() "
                        "WHERE message_id = :message"
                    ), {"message": ids["message"]})
                    await worker.commit()
                    assert await asyncio.wait_for(task, timeout=5) == (2, 2)
                    await eraser.commit()
                finally:
                    event.remove(engine.sync_engine, "before_cursor_execute", before_execute)
            async with factory() as check:
                assert await check.scalar(text(
                    "SELECT count(*) FROM aria_engine.sentiment_sync_queue WHERE session_id = ANY(:ids)"
                ), {"ids": [ids["parent"], ids["child"]]}) == 0
        finally:
            if ids is not None:
                await _cleanup(factory, ids)
            await engine.dispose()

    asyncio.run(scenario())


def test_restored_copy_ended_normal_session_still_accepts_messages(socket_path):
    async def scenario():
        engine = await _verified_engine(socket_path)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        sid = uuid.uuid4()
        try:
            async with factory() as session:
                await session.execute(insert(EngineChatSession), [{
                    "id": sid, "agent_id": "aria", "privacy_mode": "normal", "status": "active",
                    "owner_id": "fixture", "sensitivity": "personal", "metadata_json": {}, "active_turns": {},
                }])
                await session.commit()
            scoped = AgentSessionScope("aria", engine)
            assert await scoped.end_session(str(sid))
            await NativeSessionManager(engine).add_message(str(sid), "user", "synthetic normal message")
            await scoped.add_message(str(sid), "user", "synthetic scoped normal message")
            async with factory() as check:
                assert len((await check.execute(select(EngineChatMessage.id).where(
                    EngineChatMessage.session_id == sid))).all()) == 2
            assert await scoped.delete_session(str(sid))
        finally:
            async with factory() as session:
                async with session.begin():
                    await session.execute(delete(EngineChatMessage).where(EngineChatMessage.session_id == sid))
                    await session.execute(text(
                        "DELETE FROM aria_engine.sentiment_sync_queue WHERE session_id = :sid"
                    ), {"sid": sid})
                    await session.execute(delete(EngineChatSession).where(EngineChatSession.id == sid))
            await engine.dispose()

    asyncio.run(scenario())


def test_restored_copy_archive_scope_mismatch_rolls_back(socket_path, monkeypatch):
    monkeypatch.setattr(chat_attachments, "remove_private_after_commit", lambda *args: None)

    async def scenario():
        engine = await _verified_engine(socket_path)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        ids = None
        try:
            async with factory() as session:
                ids = await _seed(session, mismatch=True)
            async with factory() as session:
                with pytest.raises(SessionError, match="Archived session scope changed"):
                    await private_session.forget_messages(session, EngineChatSession.id == ids["parent"])
                await session.rollback()
                assert await session.get(TicketQueueEntry, ids["entry"]) is not None
                assert await session.get(EngineChatMessage, ids["message"]) is not None
                assert await session.get(EngineChatSessionArchive, ids["child"]) is not None
        finally:
            if ids is not None:
                await _cleanup(factory, ids)
            await engine.dispose()

    asyncio.run(scenario())


def test_restored_copy_request_log_names_only_sessions_that_are_kept(socket_path, monkeypatch):
    import request_log

    monkeypatch.setattr(request_log, "settings", lambda: {"queue": 100, "batch": 10})

    async def scenario():
        engine = await _verified_engine(socket_path)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        ids = None
        route = f"/synthetic/{uuid.uuid4()}"
        try:
            async with factory() as session:
                ids = await _seed(session)
                await session.commit()
            recorder = request_log.Recorder()
            for named in (str(ids["unrelated"]), str(ids["parent"]), str(uuid.uuid4()), "no-session", None):
                recorder.put({"session_id": named, "agent_id": "aria", "method": "GET", "route": route,
                              "status": 200, "duration_ms": 1, "caller": "other"})
            assert await recorder.flush(factory) == 5
            async with factory() as session:
                rows = (await session.execute(select(RequestLog.session_id, RequestLog.agent_id)
                                              .where(RequestLog.route == route).order_by(RequestLog.id))).all()
                assert [tuple(row) for row in rows] == [
                    (str(ids["unrelated"]), "aria"), (None, None), (None, None), (None, None), (None, "aria")]
        finally:
            async with factory() as session:
                await session.execute(delete(RequestLog).where(RequestLog.route == route))
                await session.commit()
            if ids is not None:
                await _cleanup(factory, ids)
            await engine.dispose()

    asyncio.run(scenario())


def test_restored_copy_dashboard_snapshot_shows_a_private_chats_work_until_it_is_erased(socket_path, monkeypatch):
    from delegation_projection import binding_schema_available, dashboard_delegation_snapshot

    monkeypatch.setattr(chat_attachments, "remove_private_after_commit", lambda *args: None)

    async def scenario():
        engine = await _verified_engine(socket_path)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        ids = None
        try:
            async with factory() as session:
                ids = await _seed(session)
                await session.execute(text(   # a restored copy holds its agents; a copy of the schema alone does not
                    "INSERT INTO aria_engine.agent_state (agent_id, model) VALUES ('aria', 'm'), ('creator', 'm') "
                    "ON CONFLICT (agent_id) DO NOTHING"))
                await session.commit()
                assert await binding_schema_available(session)
                assert str(ids["entry"]) in str(await dashboard_delegation_snapshot(session, ids["parent"]))
                await private_session.forget_messages(session, EngineChatSession.id == ids["parent"])
                await session.commit()
                session.expire_all()
                left = str(await dashboard_delegation_snapshot(session, ids["parent"]))
                assert str(ids["entry"]) not in left and str(ids["child"]) not in left
        finally:
            if ids is not None:
                await _cleanup(factory, ids)
            await engine.dispose()

    asyncio.run(scenario())
