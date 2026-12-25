"""Actual queue functions against the opt-in disposable PostgreSQL fixture."""

import asyncio
import gzip
import os
import sys
import uuid
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine, select, text, update
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from tests.unit.test_chat_turn_provenance_postgres import ROOT


@pytest.fixture
def real_database(monkeypatch):
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    socket = os.environ.get("ARIA_PROVENANCE_TEST_SOCKET", "")
    if not socket:
        pytest.skip("disposable PostgreSQL socket not configured")
    if Path(socket).resolve() != ROOT / ".aria-pg-fixture/socket":
        pytest.fail("socket must resolve to this checkout's disposable fixture")
    assert not isinstance(create_async_engine, MagicMock)
    assert not isinstance(async_sessionmaker, MagicMock)
    url = URL.create("postgresql+psycopg", username="aria_fixture_admin",
                     database="aria_provenance_fixture", query={"host": socket, "port": "56479"})
    sync = create_engine(url)
    with sync.begin() as conn:
        assert conn.execute(text("SHOW listen_addresses")).scalar_one() == ""
        assert conn.execute(text("SELECT inet_server_addr() IS NULL")).scalar_one()
        assert conn.execute(text("SELECT current_user")).scalar_one() == "aria_fixture_admin"
        assert conn.execute(text("SELECT current_database()")).scalar_one() == "aria_provenance_fixture"
        assert conn.execute(text("SHOW data_directory")).scalar_one() == str(ROOT / ".aria-pg-fixture/data")
        assert conn.execute(text("SHOW transaction_isolation")).scalar_one() == "read committed"
        assert conn.execute(text(
            "SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname=current_database()"
        )).scalar_one() == "aria-disposable-provenance-test"
        conn.execute(text('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"'))
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        conn.execute(text("CREATE SCHEMA aria_engine"))
        conn.execute(text("CREATE SCHEMA aria_data"))
        conn.execute(text("CREATE TABLE aria_data.tickets (id UUID PRIMARY KEY, state VARCHAR(30))"))
        conn.execute(text("CREATE TABLE aria_data.ticket_runs (id UUID PRIMARY KEY)"))
        conn.execute(text("CREATE TABLE aria_data.agent_sessions (id UUID PRIMARY KEY)"))
        from db.models import (EngineAgentState, EngineChatMessage, EngineChatMessageArchive,
                               EngineChatSession, EngineChatSessionArchive,
                               EngineRun, ExternalActorPrincipal, ExternalActorTask, FocusProfileEntry,
                               ModelUsage, RecallLog, RequestLog, TicketQueueEntry)
        for table in (EngineChatSession.__table__, EngineChatMessage.__table__,
                      EngineAgentState.__table__, ExternalActorPrincipal.__table__,
                      ExternalActorTask.__table__, TicketQueueEntry.__table__, EngineRun.__table__,
                      ModelUsage.__table__, FocusProfileEntry.__table__, RecallLog.__table__,
                      EngineChatSessionArchive.__table__, EngineChatMessageArchive.__table__,
                      RequestLog.__table__):
            table.create(conn)
        conn.execute(text("CREATE TABLE aria_engine.sentiment_sync_queue (message_id UUID PRIMARY KEY, "
                          "session_id UUID NOT NULL, queued_at TIMESTAMPTZ NOT NULL DEFAULT now())"))
        for script in ("chat_turn_provenance.sql", "chat_delegation_binding.sql"):
            conn.connection.driver_connection.execute((ROOT / "src/api/db/sql" / script).read_text())
    try:
        yield url
    finally:
        with sync.begin() as conn:
            conn.execute(text("DROP SCHEMA aria_data CASCADE"))
            conn.execute(text("DROP SCHEMA aria_engine CASCADE"))
        sync.dispose()


@pytest.fixture
def legacy_database(monkeypatch):
    import importlib.util

    socket = os.environ.get("ARIA_PROVENANCE_TEST_SOCKET", "")
    if not socket:
        pytest.skip("disposable PostgreSQL socket not configured")
    if Path(socket).resolve() != ROOT / ".aria-pg-fixture/socket":
        pytest.fail("socket must resolve to this checkout's disposable fixture")
    url = URL.create("postgresql+psycopg", username="aria_fixture_admin",
                     database="aria_provenance_fixture", query={"host": socket, "port": "56479"})
    sync = create_engine(url)
    legacy_path = ROOT / ".aria-pg-fixture/legacy_models_bdbe.py"
    assert not legacy_path.exists()
    verified = False
    try:
        # The models as they were on 21 December 2026, before the columns this upgrade adds.
        source = gzip.decompress((ROOT / "tests/fixtures/models_of_20261221.py.gz").read_bytes()).decode()
        legacy_path.write_text(source)
        spec = importlib.util.spec_from_file_location("aria_fixture_legacy_models", legacy_path)
        legacy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(legacy)
        with sync.begin() as conn:
            assert conn.execute(text("SHOW listen_addresses")).scalar_one() == ""
            assert conn.execute(text("SELECT inet_server_addr() IS NULL")).scalar_one()
            assert conn.execute(text("SELECT current_user")).scalar_one() == "aria_fixture_admin"
            assert conn.execute(text("SELECT current_database()")).scalar_one() == "aria_provenance_fixture"
            assert conn.execute(text("SHOW data_directory")).scalar_one() == str(ROOT / ".aria-pg-fixture/data")
            assert conn.execute(text("SHOW transaction_isolation")).scalar_one() == "read committed"
            assert conn.execute(text(
                "SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname=current_database()"
            )).scalar_one() == "aria-disposable-provenance-test"
            verified = True
            conn.execute(text('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"'))
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
            conn.execute(text("CREATE SCHEMA aria_engine"))
            conn.execute(text("CREATE SCHEMA aria_data"))
            conn.execute(text("CREATE TABLE aria_data.tickets (id UUID PRIMARY KEY, state VARCHAR(30))"))
            conn.execute(text("CREATE TABLE aria_data.ticket_runs (id UUID PRIMARY KEY)"))
            conn.execute(text("CREATE TABLE aria_data.agent_sessions (id UUID PRIMARY KEY)"))
            for model in (legacy.EngineChatSession, legacy.EngineChatMessage, legacy.EngineAgentState,
                          legacy.ExternalActorPrincipal, legacy.ExternalActorTask, legacy.TicketQueueEntry,
                          legacy.EngineRun, legacy.ModelUsage, legacy.FocusProfileEntry, legacy.RecallLog):
                model.__table__.create(conn)
        yield url
    finally:
        if verified:
            with sync.begin() as conn:
                conn.execute(text("DROP SCHEMA IF EXISTS aria_data CASCADE"))
                conn.execute(text("DROP SCHEMA IF EXISTS aria_engine CASCADE"))
        sync.dispose()
        legacy_path.unlink(missing_ok=True)


def test_legacy_bdbe_data_upgrades_in_order_then_supports_normal_chat(legacy_database, monkeypatch):
    import socket

    from aria_engine.chat_engine import ChatEngine
    from aria_engine.config import EngineConfig
    from aria_engine.llm_gateway import LLMResponse
    from db.models import EngineChatMessage, EngineChatSession, EngineChatTurnCompletion, TicketQueueEntry

    monkeypatch.setattr(socket.socket, "connect", lambda *_args, **_kwargs: (_ for _ in ()).throw(
        RuntimeError("network denied")))
    session_id, message_id, ticket_id, entry_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    sync = create_engine(legacy_database)
    with sync.begin() as conn:
        conn.execute(text(
            "INSERT INTO aria_engine.chat_sessions(id,agent_id,status) VALUES (:id,'aria','active')"
        ), {"id": session_id})
        conn.execute(text(
            "INSERT INTO aria_engine.chat_messages(id,session_id,role,content) "
            "VALUES (:id,:session,'user','synthetic legacy message')"
        ), {"id": message_id, "session": session_id})
        conn.execute(text("INSERT INTO aria_data.tickets(id,state) VALUES (:id,'ready')"), {"id": ticket_id})
        conn.execute(text(
            "INSERT INTO aria_data.ticket_queue(id,ticket_id,state,queued_by,agent_id,move_to) "
            "VALUES (:id,:ticket,'queued','aria','creator','review')"
        ), {"id": entry_id, "ticket": ticket_id})
        driver = conn.connection.driver_connection
        driver.execute((ROOT / "src/api/db/sql/chat_turn_provenance.sql").read_text())
        driver.execute((ROOT / "scripts/chat_delegation_queue.sql").read_text())
    sync.dispose()

    async def scenario():
        db_engine = create_async_engine(legacy_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)

        class FakeProvider:
            def estimate_tokens_for_messages(self, **_kwargs):
                return 1

            async def complete(self, **_kwargs):
                return LLMResponse(content="Synthetic migrated answer", model="test", finish_reason="stop")

        config = EngineConfig(default_model="test", default_temperature=0.2, default_max_tokens=1000)
        engine = ChatEngine(config, FakeProvider(), SimpleNamespace(), factory)
        response = await engine.send_message(
            session_id, "synthetic migrated turn", enable_tools=False,
            context_messages=[{"role": "user", "content": "synthetic migrated turn"}],
        )
        assert response.content == "Synthetic migrated answer"
        async with factory() as db:
            assert (await db.get(EngineChatMessage, message_id)).content == "synthetic legacy message"
            assert (await db.get(TicketQueueEntry, entry_id)).entry_kind == "ticket"
            assert (await db.get(EngineChatSession, session_id)).active_turns == {}
            assert len((await db.execute(select(EngineChatTurnCompletion).where(
                EngineChatTurnCompletion.session_id == session_id))).scalars().all()) == 1
        await db_engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize("privacy", ["normal", "private"])
def test_actual_claim_lock_recovery_and_child_privacy(real_database, privacy):
    from db.models import EngineAgentState, EngineChatMessage, EngineChatSession, TicketQueueEntry
    from routers import ticket_queue

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        parent_id, entry_id = uuid.uuid4(), uuid.uuid4()
        payload = {"task": "Synthetic private task", "focus": "research", "tools": [],
                   "model": None, "session_id": None, "parent_owner": "owner",
                   "parent_sensitivity": "personal"}
        async with factory() as db:
            db.add(EngineAgentState(agent_id="creator", model="litellm/sentiment_local", temperature=0.0, max_tokens=700))
            db.add(EngineChatSession(id=parent_id, agent_id="aria", privacy_mode=privacy,
                                     owner_id="owner", sensitivity="personal", status="active"))
            db.add(TicketQueueEntry(id=entry_id, entry_kind="chat", queued_by="aria",
                                    queued_by_session=parent_id, state="queued",
                                    request_class="operator_chat", agent_id="creator",
                                    focus="research", move_to="chat", work_request_id=uuid.uuid4(),
                                    work_payload=payload, paths=[], attempts=0))
            await db.commit()
        engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                        default_max_tokens=1000), _db_factory=factory)
        async with factory() as locker, factory() as contender:
            await locker.execute(select(EngineChatSession).where(EngineChatSession.id == parent_id).with_for_update())
            assert await ticket_queue._claim_chat_entry(contender, entry_id, engine, None) is None
            await locker.rollback()
        async with factory() as locker, factory() as contender:
            await locker.execute(select(TicketQueueEntry).where(TicketQueueEntry.id == entry_id).with_for_update())
            assert await ticket_queue._claim_chat_entry(contender, entry_id, engine, None) is None
            await locker.rollback()
        async def claim():
            async with factory() as db:
                return await ticket_queue._claim_chat_entry(db, entry_id, engine, None)
        claimed = [result for result in await asyncio.gather(claim(), claim()) if result is not None]
        assert len(claimed) == 1
        async with factory() as db:
            entry = await db.get(TicketQueueEntry, entry_id)
            child = await db.get(EngineChatSession, entry.session_id)
            assert entry.state == "claimed" and entry.attempts == 1
            # What the Agents page says of it, and the time a model at home needs to read the prompt.
            assert (child.model, child.temperature, child.max_tokens) == ("sentiment_local", 0.0, 700)
            assert claimed[0]["timeout_seconds"] > 600 and entry.lease_expires_at - entry.claimed_at > timedelta(seconds=claimed[0]["timeout_seconds"])
            assert child.privacy_mode == privacy and child.metadata_json["started_by_session"] == str(parent_id)
            assert child.active_turns == {str(entry.reserved_turn_id): "running"}
            if privacy == "private":
                assert child.title == "Private session" and payload["task"] not in child.title
            await db.execute(update(TicketQueueEntry).where(TicketQueueEntry.id == entry_id)
                             .values(lease_expires_at=text("now() - interval '1 minute'")))
            await db.commit()
        async with factory() as db:
            outcome = await ticket_queue._recover_chat_entry(db, entry_id)
            assert outcome["state"] == "unknown"
        async with factory() as db:
            entry = await db.get(TicketQueueEntry, entry_id)
            assert entry.state == "unknown" and entry.attempts == 1 and entry.ended_at is None
            assert (await db.execute(select(EngineChatMessage).where(
                EngineChatMessage.session_id == parent_id))).scalars().all() == []
            assert await ticket_queue._recover_chat_entry(db, entry_id) is None
        await db_engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize(("parent_privacy", "child_privacy"), [("private", "normal"), ("normal", "private")])
def test_actual_claim_rejects_mixed_privacy_child(real_database, parent_privacy, child_privacy):
    from db.models import EngineChatSession, TicketQueueEntry
    from routers import ticket_queue

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        parent_id, child_id, entry_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            db.add_all([
                EngineChatSession(id=parent_id, agent_id="aria", privacy_mode=parent_privacy,
                                  owner_id="owner", sensitivity="personal", status="active"),
                EngineChatSession(id=child_id, agent_id="creator", privacy_mode=child_privacy,
                                  owner_id="owner", sensitivity="internal", status="active", model="test",
                                  metadata_json={"started_by_session": str(parent_id),
                                                 "request_class": "operator_chat"}),
                TicketQueueEntry(id=entry_id, entry_kind="chat", queued_by="aria",
                                 queued_by_session=parent_id, session_id=child_id, state="queued",
                                 request_class="operator_chat", agent_id="creator", focus="research",
                                 move_to="chat", work_request_id=uuid.uuid4(), paths=[], attempts=0,
                                 work_payload={"task": "Synthetic task", "focus": "research", "tools": [],
                                               "model": None, "session_id": str(child_id),
                                               "parent_owner": "owner", "parent_sensitivity": "personal"}),
            ])
            await db.commit()
        engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                        default_max_tokens=1000), _db_factory=factory)
        async with factory() as db:
            assert await ticket_queue._claim_chat_entry(db, entry_id, engine, None) is None
        async with factory() as db:
            entry = await db.get(TicketQueueEntry, entry_id)
            assert entry.state == "not_started" and entry.attempts == 0 and entry.claim_key is None and entry.reason
        await db_engine.dispose()

    asyncio.run(scenario())


def test_actual_queue_finish_requires_committed_child_completion(real_database):
    from fastapi import HTTPException
    from db.models import (EngineChatMessage, EngineChatSession, EngineChatTurnCompletion,
                           EngineChatTurnOrigin, TicketQueueEntry)
    from routers import ticket_queue
    from schemas.requests import ExecutorResult

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        parent_id, entry_id = uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            db.add(EngineChatSession(id=parent_id, agent_id="aria", privacy_mode="private",
                                     owner_id="owner", sensitivity="personal", status="active"))
            db.add(TicketQueueEntry(
                id=entry_id, entry_kind="chat", queued_by="aria", queued_by_session=parent_id,
                state="queued", request_class="operator_chat", agent_id="creator",
                focus="research", move_to="chat", work_request_id=uuid.uuid4(), paths=[], attempts=0,
                work_payload={"task": "Synthetic task", "focus": "research", "tools": [], "model": None,
                              "session_id": None, "parent_owner": "owner", "parent_sensitivity": "personal"},
            ))
            await db.commit()
        engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                        default_max_tokens=1000), _db_factory=factory)
        async with factory() as db:
            claim = await ticket_queue._claim_chat_entry(db, entry_id, engine, None)
        report = ExecutorResult(idempotency_key=claim["idempotency_key"], status="done", content="Synthetic answer")
        async with factory() as db:
            with pytest.raises(HTTPException) as error:
                await ticket_queue._finish_chat_entry(db, entry_id, report)
            assert error.value.status_code == 409
        async with factory() as db:
            unknown = ExecutorResult(idempotency_key=claim["idempotency_key"], status="unknown", error="timeout")
            assert (await ticket_queue._finish_chat_entry(db, entry_id, unknown))["state"] == "unknown"
        async with factory() as db:
            entry = await db.get(TicketQueueEntry, entry_id)
            user_id, answer_id = uuid.uuid4(), uuid.uuid4()
            db.add_all([
                EngineChatMessage(id=user_id, session_id=entry.session_id, role="user", content="Synthetic task"),
                EngineChatMessage(id=answer_id, session_id=entry.session_id, role="assistant",
                                  content="Synthetic answer", tool_calls=[], tool_results=[],
                                  metadata_json={"turn_id": str(entry.reserved_turn_id), "turn_phase": "final",
                                                 "turn_completion": {"finish_reason": "stop"}}),
            ])
            await db.flush()
            db.add(EngineChatTurnOrigin(session_id=entry.session_id, turn_id=entry.reserved_turn_id,
                                        user_message_id=user_id, agent_id="creator", request_class="operator_chat"))
            await db.flush()
            db.add(EngineChatTurnCompletion(session_id=entry.session_id, turn_id=entry.reserved_turn_id,
                                            assistant_message_id=answer_id))
            entry.reservation_adopted_at = text("now()")
            await db.commit()
        async with factory() as db:
            wrong = ExecutorResult(idempotency_key=str(uuid.uuid4()), status="done", content="Synthetic answer")
            with pytest.raises(HTTPException) as error:
                await ticket_queue._finish_chat_entry(db, entry_id, wrong)
            assert error.value.status_code == 409
        async with factory() as db:
            result = await ticket_queue._finish_chat_entry(db, entry_id, report)
            assert result["state"] == "closed" and result["result"]["content"] == "Synthetic answer"
        async with factory() as db:
            assert (await ticket_queue._finish_chat_entry(db, entry_id, report))["repeated"]
            assert (await db.execute(select(EngineChatMessage).where(
                EngineChatMessage.session_id == parent_id))).scalars().all() == []
        await db_engine.dispose()

    asyncio.run(scenario())


def test_private_end_locks_lower_child_before_parent_and_fences_claim(real_database, monkeypatch):
    from db.models import EngineChatMessage, EngineChatSession, TicketQueueEntry
    from aria_engine.session_manager import NativeSessionManager

    attachments = ROOT / ".aria-pg-fixture/attachment-root"
    attachments.mkdir(exist_ok=True)
    monkeypatch.setenv("ARIA_MEMORIES_PATH", str(attachments))

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        parent = uuid.UUID("ffffffff-ffff-4fff-8fff-ffffffffffff")
        child = uuid.UUID("00000000-0000-4000-8000-000000000001")
        entry_id, turn_id = uuid.uuid4(), uuid.uuid4()
        for session_id in (parent, child):
            folder = attachments / ".chat_attachments" / str(session_id)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "synthetic").write_text("private fixture", encoding="utf-8")
        async with factory() as db:
            db.add_all([
                EngineChatSession(id=parent, agent_id="aria", privacy_mode="private",
                                  owner_id="owner", sensitivity="personal", status="active"),
                EngineChatSession(id=child, agent_id="creator", privacy_mode="private",
                                  owner_id="owner", sensitivity="internal", status="active",
                                  active_turns={str(turn_id): "running"},
                                  metadata_json={"started_by_session": str(parent),
                                                 "request_class": "operator_chat"}),
                EngineChatMessage(id=uuid.uuid4(), session_id=parent, role="user", content="parent secret"),
                EngineChatMessage(id=uuid.uuid4(), session_id=child, role="assistant", content="child secret"),
                TicketQueueEntry(id=entry_id, entry_kind="chat", queued_by="aria", queued_by_session=parent,
                                 session_id=child, state="queued", request_class="operator_chat",
                                 agent_id="creator", focus="research", move_to="chat",
                                 work_request_id=uuid.uuid4(), paths=[], attempts=1,
                                 work_payload={"task": "private secret", "parent_owner": "owner",
                                               "parent_sensitivity": "personal"}),
            ])
            await db.commit()
            await db.execute(update(TicketQueueEntry).where(TicketQueueEntry.id == entry_id).values(
                state="claimed", work_result={"content": "private result"}, claim_generation=uuid.uuid4(),
                reserved_turn_id=turn_id, claim_key=uuid.uuid4(), claim_context={"secret": "private context"}))
            await db.commit()
        manager = NativeSessionManager(db_engine)
        async with factory() as holder:
            await holder.execute(select(EngineChatSession).where(EngineChatSession.id == child).with_for_update())
            end_task = asyncio.create_task(manager.end_session(str(parent)))
            try:
                async with factory() as observer:
                    async def wait_for_blocked_query():
                        while not end_task.done():
                            await observer.execute(text("SELECT pg_stat_clear_snapshot()"))
                            blocked = (await observer.execute(text(
                                "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() "
                                "AND wait_event_type='Lock' AND state='active'"
                            ))).scalar_one()
                            if blocked:
                                return True
                            await asyncio.sleep(0.02)
                        return False
                    assert await asyncio.wait_for(wait_for_blocked_query(), timeout=5), \
                        "private end did not wait for the lower UUID child"
                    await observer.execute(select(EngineChatSession).where(
                        EngineChatSession.id == parent).with_for_update(nowait=True))
                    await observer.rollback()
            finally:
                await holder.rollback()
                ended = await asyncio.wait_for(end_task, timeout=5)
            assert ended
        async with factory() as db:
            entry = await db.get(TicketQueueEntry, entry_id)
            child_row, parent_row = await db.get(EngineChatSession, child), await db.get(EngineChatSession, parent)
            assert entry is None and child_row is None and parent_row.status == "ended"
            assert (await db.execute(select(EngineChatMessage).where(
                EngineChatMessage.session_id.in_([parent, child])))).scalars().all() == []
        assert all(not (attachments / ".chat_attachments" / str(s)).exists() for s in (parent, child))
        await db_engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize("erase_before_final", [False, True])
def test_actual_writer_adoption_and_finalization_or_erase_fence(real_database, monkeypatch, erase_before_final):
    from aria_engine.durable_turns import QueueReservation, authorize_turn_work, complete_turn, track_turn
    from aria_engine.exceptions import SessionError
    from aria_engine.session_manager import NativeSessionManager
    from db.models import (EngineChatMessage, EngineChatSession, EngineChatTurnCompletion,
                           EngineChatTurnOrigin, TicketQueueEntry)
    from routers import ticket_queue

    attachments = ROOT / ".aria-pg-fixture/attachment-root"
    attachments.mkdir(exist_ok=True)
    monkeypatch.setenv("ARIA_MEMORIES_PATH", str(attachments))

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        parent_id, entry_id = uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            db.add(EngineChatSession(id=parent_id, agent_id="aria", privacy_mode="private",
                                     owner_id="owner", sensitivity="personal", status="active"))
            db.add(TicketQueueEntry(
                id=entry_id, entry_kind="chat", queued_by="aria", queued_by_session=parent_id,
                state="queued", request_class="operator_chat", agent_id="creator",
                focus="research", move_to="chat", work_request_id=uuid.uuid4(), paths=[], attempts=0,
                work_payload={"task": "Synthetic task", "focus": "research", "tools": [], "model": None,
                              "session_id": None, "parent_owner": "owner", "parent_sensitivity": "personal"},
            ))
            await db.commit()
        engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                        default_max_tokens=1000), _db_factory=factory)
        async with factory() as db:
            claim = await ticket_queue._claim_chat_entry(db, entry_id, engine, None)
        child_id = uuid.UUID(claim["session_id"])
        reservation = QueueReservation(parent_session_id=parent_id, entry_id=entry_id,
                                       claim_key=claim["idempotency_key"],
                                       claim_generation=claim["claim_generation"],
                                       turn_id=claim["reserved_turn_id"])
        input_id = uuid.uuid4()
        async with factory() as db:
            def fail_start(_session):
                raise RuntimeError("synthetic start rollback")

            with pytest.raises(RuntimeError, match="synthetic start rollback"):
                await track_turn(
                    db, session_id=child_id, request_class="operator_chat", reservation=reservation,
                    user_message=EngineChatMessage(id=input_id, session_id=child_id, role="user",
                                                   content=claim["prompt"], client_message_id="synthetic-id"),
                    update_session=fail_start,
                )
            await db.rollback()
        async with factory() as db:
            assert await db.get(EngineChatMessage, input_id) is None
            assert await db.get(EngineChatTurnOrigin, (child_id, reservation.turn_id)) is None
            assert (await db.get(TicketQueueEntry, entry_id)).reservation_adopted_at is None
            assert (await db.get(EngineChatSession, child_id)).message_count == 0
        async with factory() as db:
            tracked = await track_turn(
                db, session_id=child_id, request_class="operator_chat", reservation=reservation,
                user_message=EngineChatMessage(id=input_id, session_id=child_id, role="user",
                                               content=claim["prompt"], client_message_id="synthetic-id"),
                update_session=lambda session: setattr(session, "message_count", session.message_count + 1),
            )
            # The committed start must not hold session, queue, or input FK row locks.
            async with factory() as probe:
                await probe.execute(select(EngineChatSession).where(
                    EngineChatSession.id.in_([parent_id, child_id])).order_by(EngineChatSession.id)
                                    .with_for_update(nowait=True))
                await probe.execute(select(TicketQueueEntry).where(TicketQueueEntry.id == entry_id)
                                    .with_for_update(nowait=True))
                await probe.execute(select(EngineChatMessage).where(EngineChatMessage.id == input_id)
                                    .with_for_update(nowait=True))
                await probe.rollback()
        async with factory() as db:
            entry = await db.get(TicketQueueEntry, entry_id)
            origin = await db.get(EngineChatTurnOrigin, (child_id, reservation.turn_id))
            child = await db.get(EngineChatSession, child_id)
            assert entry.reservation_adopted_at is not None
            assert origin.user_message_id == input_id and child.message_count == 1
            assert child.active_turns == {str(reservation.turn_id): "running"}
        await authorize_turn_work(factory, tracked)
        if erase_before_final:
            assert await NativeSessionManager(db_engine).end_session(str(parent_id))
            with pytest.raises(SessionError):
                await authorize_turn_work(factory, tracked)
        final_id = uuid.uuid4()
        async with factory() as db:
            final = EngineChatMessage(id=final_id, session_id=child_id, role="assistant", content="Synthetic final",
                                      metadata_json={"turn_id": str(reservation.turn_id), "turn_phase": "final",
                                                     "turn_completion": {"finish_reason": "stop"}})
            if erase_before_final:
                with pytest.raises(SessionError):
                    await complete_turn(db, tracked, final)
            else:
                await complete_turn(db, tracked, final)
        async with factory() as db:
            completion = await db.get(EngineChatTurnCompletion, (child_id, reservation.turn_id))
            entry = await db.get(TicketQueueEntry, entry_id)
            if erase_before_final:
                assert completion is None and entry is None
                assert (await db.execute(select(EngineChatMessage).where(
                    EngineChatMessage.session_id == child_id))).scalars().all() == []
            else:
                assert completion.assistant_message_id == final_id
                assert (await db.get(EngineChatSession, child_id)).active_turns == {}
        await db_engine.dispose()

    asyncio.run(scenario())


def test_actual_writer_constraint_failure_rolls_back_and_frees_the_session(real_database):
    from sqlalchemy.exc import IntegrityError
    from aria_engine.durable_turns import QueueReservation, settle_turn, track_turn
    from db.models import EngineChatMessage, EngineChatSession, EngineChatTurnOrigin, TicketQueueEntry
    from routers import ticket_queue

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        parent_id, entry_id, duplicate_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            db.add(EngineChatSession(id=parent_id, agent_id="aria", privacy_mode="private",
                                     owner_id="owner", sensitivity="personal", status="active"))
            db.add(EngineChatMessage(id=duplicate_id, session_id=parent_id, role="user", content="existing"))
            db.add(TicketQueueEntry(
                id=entry_id, entry_kind="chat", queued_by="aria", queued_by_session=parent_id,
                state="queued", request_class="operator_chat", agent_id="creator",
                focus="research", move_to="chat", work_request_id=uuid.uuid4(), paths=[], attempts=0,
                work_payload={"task": "Synthetic task", "focus": "research", "tools": [], "model": None,
                              "session_id": None, "parent_owner": "owner", "parent_sensitivity": "personal"},
            ))
            await db.commit()
        engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                        default_max_tokens=1000), _db_factory=factory)
        async with factory() as db:
            claim = await ticket_queue._claim_chat_entry(db, entry_id, engine, None)
        child_id = uuid.UUID(claim["session_id"])
        reservation = QueueReservation(parent_session_id=parent_id, entry_id=entry_id,
                                       claim_key=claim["idempotency_key"],
                                       claim_generation=claim["claim_generation"],
                                       turn_id=claim["reserved_turn_id"])
        async with factory() as db:
            with pytest.raises(IntegrityError):
                await track_turn(db, session_id=child_id, request_class="operator_chat", reservation=reservation,
                                 user_message=EngineChatMessage(id=duplicate_id, session_id=child_id,
                                                                role="user", content=claim["prompt"]))
            await db.rollback()
        async with factory() as db:
            entry = await db.get(TicketQueueEntry, entry_id)
            assert entry.state == "claimed" and entry.reservation_adopted_at is None
            assert await db.get(EngineChatTurnOrigin, (child_id, reservation.turn_id)) is None
            child = await db.get(EngineChatSession, child_id)
            assert child.message_count == 0 and child.active_turns == {str(reservation.turn_id): "running"}
            assert (await db.get(EngineChatMessage, duplicate_id)).session_id == parent_id
        assert await settle_turn(factory, child_id, reservation.turn_id)
        async with factory() as db:
            entry = await db.get(TicketQueueEntry, entry_id)
            assert entry.state == "not_started" and entry.attempts == 1
            assert (await db.get(EngineChatSession, child_id)).active_turns == {}
        await db_engine.dispose()

    asyncio.run(scenario())


def test_actual_chat_fake_provider_cannot_restore_erased_private_turn(real_database, monkeypatch):
    from aria_engine.chat_engine import ChatEngine
    from aria_engine.config import EngineConfig
    from aria_engine.durable_turns import QueueReservation
    from aria_engine.exceptions import SessionError
    from aria_engine.llm_gateway import LLMResponse
    from aria_engine.session_manager import NativeSessionManager
    from db.models import (EngineChatMessage, EngineChatSession, EngineChatTurnCompletion,
                           EngineChatTurnOrigin, TicketQueueEntry)
    from routers import ticket_queue

    attachments = ROOT / ".aria-pg-fixture/attachment-root"
    attachments.mkdir(exist_ok=True)
    monkeypatch.setenv("ARIA_MEMORIES_PATH", str(attachments))

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        parent_id, entry_id = uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            db.add(EngineChatSession(id=parent_id, agent_id="aria", privacy_mode="private",
                                     owner_id="owner", sensitivity="personal", status="active"))
            db.add(TicketQueueEntry(
                id=entry_id, entry_kind="chat", queued_by="aria", queued_by_session=parent_id,
                state="queued", request_class="operator_chat", agent_id="creator",
                focus="research", move_to="chat", work_request_id=uuid.uuid4(), paths=[], attempts=0,
                work_payload={"task": "Synthetic task", "focus": "research", "tools": [], "model": None,
                              "session_id": None, "parent_owner": "owner", "parent_sensitivity": "personal"},
            ))
            await db.commit()
        config = EngineConfig(default_model="test", default_temperature=0.2, default_max_tokens=1000)
        claim_engine = SimpleNamespace(config=config, _db_factory=factory)
        async with factory() as db:
            claim = await ticket_queue._claim_chat_entry(db, entry_id, claim_engine, None)
        child_id = uuid.UUID(claim["session_id"])
        reservation = QueueReservation(parent_session_id=parent_id, entry_id=entry_id,
                                       claim_key=claim["idempotency_key"],
                                       claim_generation=claim["claim_generation"],
                                       turn_id=claim["reserved_turn_id"])
        entered, release = asyncio.Event(), asyncio.Event()

        class FakeProvider:
            def estimate_tokens_for_messages(self, **_kwargs):
                return 1

            async def complete(self, **_kwargs):
                async with factory() as probe:
                    await probe.execute(select(EngineChatSession).where(
                        EngineChatSession.id.in_([parent_id, child_id])).order_by(EngineChatSession.id)
                                        .with_for_update(nowait=True))
                    await probe.execute(select(TicketQueueEntry).where(TicketQueueEntry.id == entry_id)
                                        .with_for_update(nowait=True))
                    await probe.rollback()
                entered.set()
                await release.wait()
                return LLMResponse(content="late synthetic result", model="test", finish_reason="stop")

        engine = ChatEngine(config, FakeProvider(), SimpleNamespace(), factory)
        turn = asyncio.create_task(engine.send_message(
            child_id, claim["prompt"], enable_tools=False, reservation=reservation,
            context_messages=[{"role": "user", "content": claim["prompt"]}],
        ))
        try:
            await asyncio.wait_for(entered.wait(), timeout=10)
            assert await NativeSessionManager(db_engine).end_session(str(parent_id))
        finally:
            release.set()
        with pytest.raises(SessionError):
            await asyncio.wait_for(turn, timeout=10)
        async with factory() as db:
            assert await db.get(TicketQueueEntry, entry_id) is None
            assert await db.get(EngineChatTurnOrigin, (child_id, reservation.turn_id)) is None
            assert await db.get(EngineChatTurnCompletion, (child_id, reservation.turn_id)) is None
            assert (await db.execute(select(EngineChatMessage).where(
                EngineChatMessage.session_id.in_([parent_id, child_id])))).scalars().all() == []
        await db_engine.dispose()

    asyncio.run(scenario())


def test_actual_private_end_erases_nested_private_descendants(real_database, monkeypatch):
    from aria_engine.session_manager import NativeSessionManager
    from db.models import EngineChatMessage, EngineChatSession, TicketQueueEntry

    attachments = ROOT / ".aria-pg-fixture/attachment-root"
    attachments.mkdir(exist_ok=True)
    monkeypatch.setenv("ARIA_MEMORIES_PATH", str(attachments))

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        root, child, grandchild = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            for sid, agent, starter in ((root, "aria", None), (child, "creator", root), (grandchild, "researcher", child)):
                db.add(EngineChatSession(id=sid, agent_id=agent, privacy_mode="private",
                                         owner_id="owner", sensitivity="personal", status="active",
                                         metadata_json={"started_by_session": str(starter)} if starter else {}))
                db.add(EngineChatMessage(id=uuid.uuid4(), session_id=sid, role="user", content="synthetic secret"))
            for parent, target, owner, agent in ((root, child, "aria", "creator"),
                                                  (child, grandchild, "creator", "researcher")):
                db.add(TicketQueueEntry(
                    id=uuid.uuid4(), entry_kind="chat", queued_by=owner, queued_by_session=parent,
                    session_id=target, state="queued", request_class="operator_chat", agent_id=agent,
                    focus="research", move_to="chat", work_request_id=uuid.uuid4(), paths=[], attempts=0,
                    work_payload={"task": "nested synthetic secret", "parent_owner": "owner",
                                  "parent_sensitivity": "personal"},
                ))
            await db.commit()
        assert await NativeSessionManager(db_engine).end_session(str(root))
        async with factory() as db:
            sessions = (await db.execute(select(EngineChatSession).where(
                EngineChatSession.id.in_([root, child, grandchild])))).scalars().all()
            entries = (await db.execute(select(TicketQueueEntry).where(
                TicketQueueEntry.queued_by_session.in_([root, child])))).scalars().all()
            assert [(row.id, row.status) for row in sessions] == [(root, "ended")] and entries == []
            assert (await db.execute(select(EngineChatMessage).where(
                EngineChatMessage.session_id.in_([root, child, grandchild])))).scalars().all() == []
        await db_engine.dispose()

    asyncio.run(scenario())


def test_actual_competing_writer_adoptions_create_only_one_origin(real_database):
    from aria_engine.durable_turns import DuplicateTurn, QueueReservation, TrackedTurn, track_turn
    from db.models import EngineChatMessage, EngineChatSession, EngineChatTurnOrigin, TicketQueueEntry
    from routers import ticket_queue

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        parent_id, entry_id = uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            db.add(EngineChatSession(id=parent_id, agent_id="aria", privacy_mode="private",
                                     owner_id="owner", sensitivity="personal", status="active"))
            db.add(TicketQueueEntry(
                id=entry_id, entry_kind="chat", queued_by="aria", queued_by_session=parent_id,
                state="queued", request_class="operator_chat", agent_id="creator",
                focus="research", move_to="chat", work_request_id=uuid.uuid4(), paths=[], attempts=0,
                work_payload={"task": "Synthetic task", "focus": "research", "tools": [], "model": None,
                              "session_id": None, "parent_owner": "owner", "parent_sensitivity": "personal"},
            ))
            await db.commit()
        engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                        default_max_tokens=1000), _db_factory=factory)
        async with factory() as db:
            claim = await ticket_queue._claim_chat_entry(db, entry_id, engine, None)
        child_id = uuid.UUID(claim["session_id"])
        reservation = QueueReservation(parent_session_id=parent_id, entry_id=entry_id,
                                       claim_key=claim["idempotency_key"],
                                       claim_generation=claim["claim_generation"],
                                       turn_id=claim["reserved_turn_id"])

        async def adopt():
            async with factory() as db:
                return await track_turn(
                    db, session_id=child_id, request_class="operator_chat", reservation=reservation,
                    user_message=EngineChatMessage(id=uuid.uuid4(), session_id=child_id, role="user",
                                                   content=claim["prompt"], client_message_id="same-input"),
                )
        results = await asyncio.gather(adopt(), adopt(), return_exceptions=True)
        assert sum(isinstance(result, TrackedTurn) for result in results) == 1
        assert sum(isinstance(result, DuplicateTurn) for result in results) == 1
        async with factory() as db:
            messages = (await db.execute(select(EngineChatMessage).where(
                EngineChatMessage.session_id == child_id))).scalars().all()
            origins = (await db.execute(select(EngineChatTurnOrigin).where(
                EngineChatTurnOrigin.session_id == child_id))).scalars().all()
            assert len(messages) == len(origins) == 1 and origins[0].user_message_id == messages[0].id
            assert (await db.get(TicketQueueEntry, entry_id)).reservation_adopted_at is not None
        await db_engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize("change", ["prompt", "model", "payload", "expired", "isolated"])
def test_actual_adoption_rejects_stale_or_untrusted_claim(real_database, change):
    from aria_engine.durable_turns import QueueReservation, track_turn
    from aria_engine.exceptions import SessionError
    from db.models import (EngineAgentState, EngineChatMessage, EngineChatSession,
                           EngineChatTurnOrigin, TicketQueueEntry)
    from routers import ticket_queue

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        parent_id, entry_id = uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            db.add(EngineChatSession(id=parent_id, agent_id="aria", privacy_mode="private",
                                     owner_id="owner", sensitivity="personal", status="active"))
            db.add(TicketQueueEntry(
                id=entry_id, entry_kind="chat", queued_by="aria", queued_by_session=parent_id,
                state="queued", request_class="operator_chat", agent_id="creator",
                focus="research", move_to="chat", work_request_id=uuid.uuid4(), paths=[], attempts=0,
                work_payload={"task": "Synthetic task", "focus": "research", "tools": [], "model": None,
                              "session_id": None, "parent_owner": "owner", "parent_sensitivity": "personal"},
            ))
            await db.commit()
        engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                        default_max_tokens=1000), _db_factory=factory)
        async with factory() as db:
            claim = await ticket_queue._claim_chat_entry(db, entry_id, engine, None)
        child_id = uuid.UUID(claim["session_id"])
        reservation = QueueReservation(parent_session_id=parent_id, entry_id=entry_id,
                                       claim_key=claim["idempotency_key"],
                                       claim_generation=claim["claim_generation"],
                                       turn_id=claim["reserved_turn_id"])
        async with factory() as db:
            if change == "model":
                (await db.get(EngineChatSession, child_id)).model = "changed"
            elif change == "payload":
                entry = await db.get(TicketQueueEntry, entry_id)
                entry.work_payload = {**entry.work_payload, "task": "changed"}
            elif change == "expired":
                await db.execute(update(TicketQueueEntry).where(TicketQueueEntry.id == entry_id)
                                 .values(lease_expires_at=text("now() - interval '1 minute'")))
            elif change == "isolated":
                db.add(EngineAgentState(agent_id="creator", model="test", metadata_json={"isolated": True}))
            await db.commit()
        input_id = uuid.uuid4()
        async with factory() as db:
            with pytest.raises(SessionError):
                await track_turn(
                    db, session_id=child_id, request_class="operator_chat", reservation=reservation,
                    user_message=EngineChatMessage(id=input_id, session_id=child_id, role="user",
                                                   content="untrusted" if change == "prompt" else claim["prompt"]),
                )
            await db.rollback()
        async with factory() as db:
            assert (await db.get(TicketQueueEntry, entry_id)).reservation_adopted_at is None
            assert await db.get(EngineChatMessage, input_id) is None
            assert await db.get(EngineChatTurnOrigin, (child_id, reservation.turn_id)) is None
        await db_engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize("change", ["model", "payload", "isolated"])
def test_actual_authorization_refuses_post_adoption_drift(real_database, change):
    from aria_engine.durable_turns import QueueReservation, authorize_turn_work, track_turn
    from aria_engine.exceptions import SessionError
    from db.models import EngineAgentState, EngineChatMessage, EngineChatSession, TicketQueueEntry
    from routers import ticket_queue

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        parent_id, entry_id = uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            db.add(EngineChatSession(id=parent_id, agent_id="aria", privacy_mode="private",
                                     owner_id="owner", sensitivity="personal", status="active"))
            db.add(TicketQueueEntry(
                id=entry_id, entry_kind="chat", queued_by="aria", queued_by_session=parent_id,
                state="queued", request_class="operator_chat", agent_id="creator",
                focus="research", move_to="chat", work_request_id=uuid.uuid4(), paths=[], attempts=0,
                work_payload={"task": "Synthetic task", "focus": "research", "tools": [], "model": None,
                              "session_id": None, "parent_owner": "owner", "parent_sensitivity": "personal"},
            ))
            await db.commit()
        engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                        default_max_tokens=1000), _db_factory=factory)
        async with factory() as db:
            claim = await ticket_queue._claim_chat_entry(db, entry_id, engine, None)
        child_id = uuid.UUID(claim["session_id"])
        reservation = QueueReservation(parent_session_id=parent_id, entry_id=entry_id,
                                       claim_key=claim["idempotency_key"],
                                       claim_generation=claim["claim_generation"],
                                       turn_id=claim["reserved_turn_id"])
        async with factory() as db:
            tracked = await track_turn(
                db, session_id=child_id, request_class="operator_chat", reservation=reservation,
                user_message=EngineChatMessage(id=uuid.uuid4(), session_id=child_id, role="user",
                                               content=claim["prompt"]),
            )
        await authorize_turn_work(factory, tracked)
        async with factory() as db:
            if change == "model":
                (await db.get(EngineChatSession, child_id)).model = "changed"
            elif change == "payload":
                entry = await db.get(TicketQueueEntry, entry_id)
                entry.work_payload = {**entry.work_payload, "task": "changed"}
            else:
                db.add(EngineAgentState(agent_id="creator", model="test", metadata_json={"isolated": True}))
            await db.commit()
        with pytest.raises(SessionError):
            await authorize_turn_work(factory, tracked)
        await db_engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize("operation", ["end_session", "delete_session", "archive_session"])
def test_actual_normal_lifecycle_unheld_and_missing(real_database, operation):
    from aria_engine.session_manager import NativeSessionManager
    from db.models import EngineChatSession

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        session_id = uuid.uuid4()
        async with factory() as db:
            db.add(EngineChatSession(id=session_id, agent_id="aria", privacy_mode="normal",
                                     owner_id="owner", sensitivity="personal", status="active"))
            await db.commit()
        manager = NativeSessionManager(db_engine)
        action = getattr(manager, operation)
        assert await asyncio.wait_for(action(str(uuid.uuid4())), timeout=5) is False
        assert await asyncio.wait_for(action(str(session_id)), timeout=5) is True
        if operation != "end_session":
            assert await asyncio.wait_for(action(str(session_id)), timeout=5) is False
        else:
            assert await asyncio.wait_for(action(str(session_id)), timeout=5) is True
        await db_engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize("operation", ["end_session", "delete_session", "archive_session"])
def test_ticket_start_refuses_new_session_removed_before_link(real_database, monkeypatch, operation):
    from aria_engine.chat_engine import ChatEngine
    from aria_engine.config import EngineConfig
    from aria_engine.session_manager import NativeSessionManager
    from db.models import EngineChatSession, TicketQueueEntry
    from routers import engine_chat, ticket_queue

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        ticket_id, entry_id = uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            await db.execute(text("INSERT INTO aria_data.tickets(id, state) VALUES (:id, 'ready')"),
                             {"id": ticket_id})
            db.add(TicketQueueEntry(
                id=entry_id, ticket_id=ticket_id, entry_kind="ticket", queued_by="aria",
                state="queued", request_class="operator_chat", agent_id="creator",
                focus="research", move_to="review", paths=[], attempts=0,
            ))
            await db.commit()
        config = EngineConfig(default_model="test", default_temperature=0.2, default_max_tokens=1000)
        engine = ChatEngine(config, SimpleNamespace(), SimpleNamespace(), factory)
        monkeypatch.setattr(engine_chat, "_get_engine", lambda: engine)
        monkeypatch.setattr(engine_chat, "_get_prompt_assembler", lambda: None)
        created, release = asyncio.Event(), asyncio.Event()
        original_create = engine_chat.create_session
        made = []

        async def pause_after_create(*args, **kwargs):
            result = await original_create(*args, **kwargs)
            made.append(uuid.UUID(str(result.id)))
            created.set()
            await release.wait()
            return result

        monkeypatch.setattr(engine_chat, "create_session", pause_after_create)

        async def start_and_link():
            async with factory() as db:
                entry = await db.get(TicketQueueEntry, entry_id, with_for_update=True)
                session_id = await ticket_queue._start_session(
                    db, None, SimpleNamespace(ticket_id="synthetic", title="Synthetic"), entry)
                entry.state, entry.session_id = "claimed", session_id
                await db.commit()

        claim = asyncio.create_task(start_and_link())
        try:
            done, _ = await asyncio.wait(
                (claim, asyncio.create_task(created.wait())), timeout=5, return_when=asyncio.FIRST_COMPLETED)
            if claim in done:
                await claim
                pytest.fail("ticket start ended before the creation pause")
            assert created.is_set()
            assert await getattr(NativeSessionManager(db_engine), operation)(str(made[0]))
        finally:
            release.set()
        with pytest.raises(RuntimeError, match="session"):
            await asyncio.wait_for(claim, timeout=5)
        async with factory() as db:
            entry = await db.get(TicketQueueEntry, entry_id)
            assert entry.state == "queued" and entry.session_id is None
            row = await db.get(EngineChatSession, made[0])
            assert (row is not None and row.status == "ended") if operation == "end_session" else row is None
        await db_engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize("operation", ["end_session", "delete_session", "archive_session"])
def test_ticket_hold_is_rechecked_after_concurrent_session_link(real_database, monkeypatch, operation):
    from aria_engine import session_manager
    from aria_engine.chat_engine import ChatEngine
    from aria_engine.config import EngineConfig
    from db.models import EngineChatSession, TicketQueueEntry
    from routers import engine_chat, ticket_queue

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        ticket_id, entry_id = uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            await db.execute(text("INSERT INTO aria_data.tickets(id, state) VALUES (:id, 'ready')"),
                             {"id": ticket_id})
            db.add(TicketQueueEntry(
                id=entry_id, ticket_id=ticket_id, entry_kind="ticket", queued_by="aria",
                state="queued", request_class="operator_chat", agent_id="creator",
                focus="research", move_to="review", paths=[], attempts=0,
            ))
            await db.commit()
        config = EngineConfig(default_model="test", default_temperature=0.2, default_max_tokens=1000)
        engine = ChatEngine(config, SimpleNamespace(), SimpleNamespace(), factory)
        monkeypatch.setattr(engine_chat, "_get_engine", lambda: engine)
        monkeypatch.setattr(engine_chat, "_get_prompt_assembler", lambda: None)
        linked, release, sleeping = asyncio.Event(), asyncio.Event(), asyncio.Event()
        child = []

        class ObservedAsyncio:
            @staticmethod
            async def sleep(delay):
                assert delay == 0.5
                sleeping.set()
                await asyncio.sleep(delay)

        monkeypatch.setattr(session_manager, "asyncio", ObservedAsyncio)

        async def start_and_link():
            async with factory() as db:
                entry = await db.get(TicketQueueEntry, entry_id, with_for_update=True)
                session_id = await ticket_queue._start_session(
                    db, None, SimpleNamespace(ticket_id="synthetic", title="Synthetic"), entry)
                entry.state, entry.session_id = "claimed", session_id
                await db.flush()
                child.append(session_id)
                linked.set()
                await release.wait()
                await db.commit()

        claim = asyncio.create_task(start_and_link())
        waiter = None
        try:
            await asyncio.wait_for(linked.wait(), timeout=5)
            waiter = asyncio.create_task(getattr(
                session_manager.NativeSessionManager(db_engine), operation)(str(child[0])))
            async with factory() as observer:
                async def wait_for_lock():
                    while not waiter.done():
                        await observer.execute(text("SELECT pg_stat_clear_snapshot()"))
                        if (await observer.execute(text(
                            "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() "
                            "AND wait_event_type='Lock' AND state='active'"
                        ))).scalar_one():
                            return True
                        await asyncio.sleep(0.02)
                    return False
                assert await asyncio.wait_for(wait_for_lock(), timeout=5)
            release.set()
            await asyncio.wait_for(claim, timeout=5)
            await asyncio.wait_for(sleeping.wait(), timeout=5)
            assert not waiter.done()
            async with factory() as db:
                session = (await db.execute(select(EngineChatSession).where(
                    EngineChatSession.id == child[0]).with_for_update(nowait=True))).scalar_one()
                assert session.status == "active"
                await db.execute(text("UPDATE aria_data.tickets SET state='done' WHERE id=:id"), {"id": ticket_id})
                await db.commit()
            assert await asyncio.wait_for(waiter, timeout=5)
        finally:
            release.set()
            for task in (claim, waiter):
                if task is not None and not task.done():
                    task.cancel()
                    try:
                        await task
                    except asyncio.CancelledError:
                        pass
            await db_engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize("operation", ["end_session", "delete_session", "archive_session"])
@pytest.mark.parametrize("hold", ["queued", "unknown", "active"])
@pytest.mark.parametrize("cancel", [False, True])
def test_actual_normal_lifecycle_waits_without_holding_locks(real_database, monkeypatch, operation, hold, cancel):
    from aria_engine import session_manager
    from db.models import (EngineChatMessage, EngineChatMessageArchive, EngineChatSession,
                           EngineChatSessionArchive, TicketQueueEntry)

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        parent_id, message_id, entry_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            db.add(EngineChatSession(id=parent_id, agent_id="aria", privacy_mode="normal",
                                     owner_id="owner", sensitivity="personal", status="active",
                                     active_turns={str(uuid.uuid4()): "running"} if hold == "active" else {}))
            db.add(EngineChatMessage(id=message_id, session_id=parent_id, role="user", content="synthetic message"))
            if hold != "active":
                db.add(TicketQueueEntry(
                    id=entry_id, entry_kind="chat", queued_by="aria", queued_by_session=parent_id,
                    state=hold, request_class="operator_chat", agent_id="creator",
                    focus="research", move_to="chat", work_request_id=uuid.uuid4(), paths=[], attempts=0,
                    work_payload={"task": "Synthetic task"},
                ))
            await db.commit()
        sleeping = asyncio.Event()

        class ObservedAsyncio:
            @staticmethod
            async def sleep(delay):
                assert delay == 0.5
                sleeping.set()
                await asyncio.sleep(delay)

        monkeypatch.setattr(session_manager, "asyncio", ObservedAsyncio)
        task = asyncio.create_task(getattr(session_manager.NativeSessionManager(db_engine), operation)(str(parent_id)))
        try:
            await asyncio.wait_for(sleeping.wait(), timeout=5)
            assert not task.done()
            async with factory() as db:
                parent = (await db.execute(select(EngineChatSession).where(
                    EngineChatSession.id == parent_id).with_for_update(nowait=True))).scalar_one()
                assert parent.status == "active"
                assert await db.get(EngineChatSessionArchive, parent_id) is None
                assert await db.get(EngineChatMessageArchive, message_id) is None
                await db.rollback()
            if cancel:
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
                async with factory() as db:
                    parent = (await db.execute(select(EngineChatSession).where(
                        EngineChatSession.id == parent_id).with_for_update(nowait=True))).scalar_one()
                    assert parent.status == "active"
                    assert await db.get(EngineChatMessage, message_id) is not None
                    assert await db.get(EngineChatSessionArchive, parent_id) is None
                    assert await db.get(EngineChatMessageArchive, message_id) is None
                    await db.rollback()
            else:
                async with factory() as db:
                    if hold == "active":
                        parent = await db.get(EngineChatSession, parent_id, with_for_update=True)
                        parent.active_turns = {}
                    else:
                        entry = await db.get(TicketQueueEntry, entry_id, with_for_update=True)
                        entry.state = "withdrawn" if hold == "queued" else "closed"
                        entry.ended_at = text("now()")
                    await db.commit()
                assert await asyncio.wait_for(task, timeout=5)
                async with factory() as db:
                    parent = await db.get(EngineChatSession, parent_id)
                    archive = await db.get(EngineChatSessionArchive, parent_id)
                    archived_message = await db.get(EngineChatMessageArchive, message_id)
                    if operation == "end_session":
                        assert parent.status == "ended" and archive is None and archived_message is None
                    else:
                        assert parent is None and archive is not None
                        assert archived_message.content == "synthetic message"
        finally:
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            await db_engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize("operation", ["end_session", "delete_session", "archive_session"])
def test_actual_lifecycle_cancellation_while_waiting_for_row_lock(real_database, operation):
    from aria_engine.session_manager import NativeSessionManager
    from db.models import EngineChatSession, EngineChatSessionArchive

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        session_id = uuid.uuid4()
        async with factory() as db:
            db.add(EngineChatSession(id=session_id, agent_id="aria", privacy_mode="normal",
                                     owner_id="owner", sensitivity="personal", status="active"))
            await db.commit()
        async with factory() as holder:
            await holder.execute(select(EngineChatSession).where(
                EngineChatSession.id == session_id).with_for_update())
            task = asyncio.create_task(getattr(
                NativeSessionManager(db_engine), operation)(str(session_id)))
            try:
                async with factory() as observer:
                    async def blocked():
                        while not task.done():
                            await observer.execute(text("SELECT pg_stat_clear_snapshot()"))
                            if (await observer.execute(text(
                                "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() "
                                "AND wait_event_type='Lock' AND state='active'"
                            ))).scalar_one():
                                return True
                            await asyncio.sleep(0.02)
                        return False
                    assert await asyncio.wait_for(blocked(), timeout=5)
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await asyncio.wait_for(task, timeout=5)
            finally:
                await holder.rollback()
        async with factory() as db:
            parent = (await db.execute(select(EngineChatSession).where(
                EngineChatSession.id == session_id).with_for_update(nowait=True))).scalar_one()
            assert parent.status == "active"
            assert await db.get(EngineChatSessionArchive, session_id) is None
            await db.rollback()
        await db_engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize("operation", ["end_session", "delete_session", "archive_session"])
def test_actual_wait_allows_real_adopted_turn_and_queue_completion(real_database, monkeypatch, operation):
    from aria_engine import session_manager
    from aria_engine.durable_turns import QueueReservation, complete_turn, track_turn
    from db.models import EngineChatMessage, EngineChatSession, TicketQueueEntry
    from routers import ticket_queue
    from schemas.requests import ExecutorResult

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        parent_id, entry_id = uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            db.add(EngineChatSession(id=parent_id, agent_id="aria", privacy_mode="normal",
                                     owner_id="owner", sensitivity="personal", status="active"))
            db.add(TicketQueueEntry(
                id=entry_id, entry_kind="chat", queued_by="aria", queued_by_session=parent_id,
                state="queued", request_class="operator_chat", agent_id="creator",
                focus="research", move_to="chat", work_request_id=uuid.uuid4(), paths=[], attempts=0,
                work_payload={"task": "Synthetic task", "focus": "research", "tools": [], "model": None,
                              "session_id": None, "parent_owner": "owner", "parent_sensitivity": "personal"},
            ))
            await db.commit()
        engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                        default_max_tokens=1000), _db_factory=factory)
        async with factory() as db:
            claim = await ticket_queue._claim_chat_entry(db, entry_id, engine, None)
        child_id = uuid.UUID(claim["session_id"])
        reservation = QueueReservation(parent_session_id=parent_id, entry_id=entry_id,
                                       claim_key=claim["idempotency_key"],
                                       claim_generation=claim["claim_generation"],
                                       turn_id=claim["reserved_turn_id"])
        async with factory() as db:
            tracked = await track_turn(db, session_id=child_id, request_class="operator_chat",
                                       reservation=reservation, user_message=EngineChatMessage(
                                           id=uuid.uuid4(), session_id=child_id, role="user",
                                           content=claim["prompt"]))
        sleeping = asyncio.Event()

        class ObservedAsyncio:
            @staticmethod
            async def sleep(delay):
                assert delay == 0.5
                sleeping.set()
                await asyncio.sleep(delay)

        monkeypatch.setattr(session_manager, "asyncio", ObservedAsyncio)
        task = asyncio.create_task(getattr(session_manager.NativeSessionManager(db_engine), operation)(str(parent_id)))
        try:
            await asyncio.wait_for(sleeping.wait(), timeout=5)
            assert not task.done()
            async with factory() as db:
                final = EngineChatMessage(id=uuid.uuid4(), session_id=child_id, role="assistant",
                                          content="Synthetic final",
                                          metadata_json={"turn_id": str(reservation.turn_id),
                                                         "turn_phase": "final",
                                                         "turn_completion": {"finish_reason": "stop"}})
                await complete_turn(db, tracked, final)
            async with factory() as db:
                result = await ticket_queue._finish_chat_entry(db, entry_id, ExecutorResult(
                    idempotency_key=claim["idempotency_key"], status="done", content="Synthetic final"))
                assert result["state"] == "closed"
            assert await asyncio.wait_for(task, timeout=5)
        finally:
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            await db_engine.dispose()

    asyncio.run(scenario())


def test_actual_private_erase_retries_when_claim_adds_child_during_discovery(real_database, monkeypatch):
    from aria_engine.exceptions import SessionError
    from aria_engine.session_manager import NativeSessionManager
    from db.models import EngineChatSession, TicketQueueEntry
    from routers import ticket_queue

    attachments = ROOT / ".aria-pg-fixture/attachment-root"
    attachments.mkdir(exist_ok=True)
    monkeypatch.setenv("ARIA_MEMORIES_PATH", str(attachments))

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        parent = uuid.UUID("ffffffff-ffff-4fff-8fff-ffffffffffff")
        child = uuid.UUID("00000000-0000-4000-8000-000000000001")
        first_id, new_id = uuid.uuid4(), uuid.uuid4()
        payload = {"task": "Synthetic task", "focus": "research", "tools": [], "model": None,
                   "session_id": None, "parent_owner": "owner", "parent_sensitivity": "personal"}
        async with factory() as db:
            db.add_all([
                EngineChatSession(id=parent, agent_id="aria", privacy_mode="private",
                                  owner_id="owner", sensitivity="personal", status="active"),
                EngineChatSession(id=child, agent_id="creator", privacy_mode="private",
                                  owner_id="owner", sensitivity="internal", status="active",
                                  metadata_json={"started_by_session": str(parent)}),
                TicketQueueEntry(id=first_id, entry_kind="chat", queued_by="aria", queued_by_session=parent,
                                 session_id=child, state="queued", request_class="operator_chat",
                                 agent_id="creator", focus="research", move_to="chat",
                                 work_request_id=uuid.uuid4(), paths=[], attempts=0, work_payload=dict(payload)),
                TicketQueueEntry(id=new_id, entry_kind="chat", queued_by="aria", queued_by_session=parent,
                                 state="queued", request_class="operator_chat", agent_id="creator",
                                 focus="research", move_to="chat", work_request_id=uuid.uuid4(),
                                 paths=[], attempts=0, work_payload=dict(payload)),
            ])
            await db.commit()
        engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                        default_max_tokens=1000), _db_factory=factory)
        manager = NativeSessionManager(db_engine)
        async with factory() as holder:
            await holder.execute(select(EngineChatSession).where(EngineChatSession.id == child).with_for_update())
            end_task = asyncio.create_task(manager.end_session(str(parent)))
            try:
                async with factory() as observer:
                    async def wait_for_lock():
                        while not end_task.done():
                            await observer.execute(text("SELECT pg_stat_clear_snapshot()"))
                            if (await observer.execute(text(
                                "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() "
                                "AND wait_event_type='Lock' AND state='active'"
                            ))).scalar_one():
                                return True
                            await asyncio.sleep(0.02)
                        return False
                    assert await asyncio.wait_for(wait_for_lock(), timeout=5)
                async with factory() as claimant:
                    claim = await ticket_queue._claim_chat_entry(claimant, new_id, engine, None)
                    assert claim is not None
            finally:
                await holder.rollback()
            with pytest.raises(SessionError, match="retry"):
                await asyncio.wait_for(end_task, timeout=5)
        async with factory() as db:
            assert (await db.get(EngineChatSession, parent)).status == "active"
            assert (await db.get(EngineChatSession, child)).status == "active"
        assert await manager.end_session(str(parent))
        async with factory() as db:
            assert await db.get(EngineChatSession, uuid.UUID(claim["session_id"])) is None
            assert await db.get(TicketQueueEntry, new_id) is None
        await db_engine.dispose()

    asyncio.run(scenario())


def test_actual_stream_fake_provider_cannot_emit_after_private_erase(real_database, monkeypatch):
    import json
    import socket

    from starlette.websockets import WebSocketState
    from aria_engine.config import EngineConfig
    from aria_engine.exceptions import SessionError
    from aria_engine.llm_gateway import StreamChunk
    from aria_engine.session_manager import NativeSessionManager
    from aria_engine.streaming import StreamManager
    from db.models import EngineChatMessage, EngineChatSession, EngineChatTurnOrigin

    attachments = ROOT / ".aria-pg-fixture/attachment-root"
    attachments.mkdir(exist_ok=True)
    monkeypatch.setenv("ARIA_MEMORIES_PATH", str(attachments))
    monkeypatch.setattr(socket.socket, "connect", lambda *_args, **_kwargs: (_ for _ in ()).throw(
        RuntimeError("network denied")))

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        session_id = uuid.uuid4()
        async with factory() as db:
            db.add(EngineChatSession(id=session_id, agent_id="aria", privacy_mode="private",
                                     title="Private session", owner_id="owner", sensitivity="personal",
                                     model="test", status="active"))
            await db.commit()
        entered, release = asyncio.Event(), asyncio.Event()

        class FakeProvider:
            def estimate_tokens_for_messages(self, **_kwargs):
                return 1

            async def stream(self, **_kwargs):
                async with factory() as probe:
                    await probe.execute(select(EngineChatSession).where(
                        EngineChatSession.id == session_id).with_for_update(nowait=True))
                    await probe.rollback()
                entered.set()
                await release.wait()
                yield StreamChunk(content="late private output", finish_reason="stop")

        class FakeSocket:
            client_state = WebSocketState.CONNECTED

            def __init__(self):
                self.events = []

            async def send_text(self, value):
                self.events.append(json.loads(value))

        websocket = FakeSocket()
        config = EngineConfig(default_model="test", default_temperature=0.2, default_max_tokens=1000)
        manager = StreamManager(config, FakeProvider(), SimpleNamespace(), factory)
        turn = asyncio.create_task(manager._handle_message(
            websocket, str(session_id), "hi", enable_tools=False, client_message_id="stream-synthetic",
        ))
        waiting = asyncio.create_task(entered.wait())
        try:
            done, _ = await asyncio.wait((turn, waiting), timeout=10, return_when=asyncio.FIRST_COMPLETED)
            if turn in done:
                await turn
                pytest.fail("stream ended before fake provider started")
            assert waiting in done
            assert await NativeSessionManager(db_engine).end_session(str(session_id))
        finally:
            release.set()
        with pytest.raises(SessionError):
            await asyncio.wait_for(turn, timeout=10)
        assert "late private output" not in json.dumps(websocket.events)
        async with factory() as db:
            assert (await db.execute(select(EngineChatMessage).where(
                EngineChatMessage.session_id == session_id))).scalars().all() == []
            assert (await db.execute(select(EngineChatTurnOrigin).where(
                EngineChatTurnOrigin.session_id == session_id))).scalars().all() == []
        await db_engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize("erase_on_error", [False, True])
def test_actual_stream_error_persists_partial_without_completing(real_database, monkeypatch, erase_on_error):
    import json
    import socket

    from starlette.websockets import WebSocketState
    from aria_engine.config import EngineConfig
    from aria_engine.exceptions import LLMError, SessionError
    from aria_engine.llm_gateway import StreamChunk
    from aria_engine.session_manager import NativeSessionManager
    from aria_engine.streaming import StreamManager
    from db.models import (EngineChatMessage, EngineChatSession, EngineChatTurnCompletion,
                           EngineChatTurnOrigin)

    monkeypatch.setattr(socket.socket, "connect", lambda *_args, **_kwargs: (_ for _ in ()).throw(
        RuntimeError("network denied")))
    attachments = ROOT / ".aria-pg-fixture/attachment-root"
    attachments.mkdir(exist_ok=True)
    monkeypatch.setenv("ARIA_MEMORIES_PATH", str(attachments))

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        session_id = uuid.uuid4()
        async with factory() as db:
            db.add(EngineChatSession(id=session_id, agent_id="aria", privacy_mode="private",
                                     title="Private session", owner_id="owner", sensitivity="personal",
                                     model="test", status="active"))
            await db.commit()

        class FakeProvider:
            def estimate_tokens_for_messages(self, **_kwargs):
                return 1

            async def stream(self, **_kwargs):
                yield StreamChunk(thinking="Synthetic partial")
                raise LLMError("synthetic provider failure")

        class FakeSocket:
            client_state = WebSocketState.CONNECTED

            def __init__(self):
                self.events = []

            async def send_text(self, value):
                event = json.loads(value)
                self.events.append(event)
                if erase_on_error and event.get("type") == "error":
                    assert await NativeSessionManager(db_engine).end_session(str(session_id))

        websocket = FakeSocket()
        config = EngineConfig(default_model="test", default_temperature=0.2, default_max_tokens=1000)
        manager = StreamManager(config, FakeProvider(), SimpleNamespace(), factory)
        turn = manager._handle_message(websocket, str(session_id), "hi", enable_tools=False,
                                       client_message_id="stream-error-synthetic")
        if erase_on_error:
            with pytest.raises(SessionError):
                await turn
        else:
            await turn
        assert any(event.get("type") == "error" for event in websocket.events)
        async with factory() as db:
            session = await db.get(EngineChatSession, session_id)
            if erase_on_error:
                assert session.status == "ended" and session.active_turns == {}
                assert (await db.execute(select(EngineChatTurnOrigin).where(
                    EngineChatTurnOrigin.session_id == session_id))).scalars().all() == []
                assert (await db.execute(select(EngineChatMessage).where(
                    EngineChatMessage.session_id == session_id))).scalars().all() == []
            else:
                assert session.active_turns == {}
                origin = (await db.execute(select(EngineChatTurnOrigin).where(
                    EngineChatTurnOrigin.session_id == session_id))).scalar_one()
                completion = await db.get(EngineChatTurnCompletion, (session_id, origin.turn_id))
                rows = (await db.execute(select(EngineChatMessage).where(
                    EngineChatMessage.session_id == session_id, EngineChatMessage.role == "assistant"
                ))).scalars().all()
                messages = [row for row in rows if row.id != completion.assistant_message_id]
                assert len(messages) == 1 and len(rows) == 2  # what was shown, and that it was interrupted
                assert messages[0].thinking == "Synthetic partial"
                assert messages[0].metadata_json["turn_phase"] == "partial"
                assert messages[0].tool_results is None
        await db_engine.dispose()

    asyncio.run(scenario())


def test_an_interrupted_direct_turn_frees_its_chat(real_database):
    """A provider failure, then a process that was stopped: the chat takes the next message both times."""
    from aria_engine import durable_turns
    from aria_engine.session_manager import NativeSessionManager
    from aria_engine.turns_in_progress import turn_running
    from db.models import EngineChatMessage, EngineChatSession, EngineChatTurnCompletion

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        sid = uuid.uuid4()
        async with factory() as db:
            db.add(EngineChatSession(id=sid, agent_id="aria", privacy_mode="normal", owner_id="owner",
                                     sensitivity="personal", status="active"))
            await db.commit()

        async def start(content):
            async with factory() as db:
                return await durable_turns.track_turn(
                    db, session_id=sid, request_class="operator_chat",
                    user_message=EngineChatMessage(id=uuid.uuid4(), session_id=sid, role="user", content=content))

        class Engine:
            _db_factory = staticmethod(factory)

            @durable_turns.reset_identity_after_turn
            async def turn(self):
                await start("first")
                raise TimeoutError("the provider did not answer")

        with pytest.raises(TimeoutError):
            await Engine().turn()
        stopped = await start("second")  # accepted: the failed turn holds nothing

        with turn_running(str(sid).upper()):
            assert await durable_turns.settle_abandoned_turns(factory) == 0  # this process still runs it
        assert await durable_turns.settle_abandoned_turns(factory, quiet_seconds=60) == 0
        assert await durable_turns.settle_abandoned_turns(factory) == 1
        assert await durable_turns.settle_turn(factory, sid, stopped.turn_id) is False  # once
        with pytest.raises(Exception, match="ended, withdrawn, or fenced"):  # a late answer is not stored
            async with factory() as db:
                await durable_turns.complete_turn(db, stopped, EngineChatMessage(
                    id=uuid.uuid4(), session_id=sid, role="assistant", content="late",
                    metadata_json={"turn_id": str(stopped.turn_id), "turn_phase": "final"}))
        await start("third")
        assert await durable_turns.settle_abandoned_turns(factory) == 1

        async with factory() as db:
            answers = (await db.execute(select(EngineChatMessage).where(
                EngineChatMessage.session_id == sid, EngineChatMessage.role == "assistant"))).scalars().all()
            assert [row.content for row in answers] == [durable_turns.INTERRUPTED_ANSWER] * 3
            assert {row.metadata_json["turn_resolution"] for row in answers} == {"interrupted"}
            assert len((await db.execute(select(EngineChatTurnCompletion))).scalars().all()) == 3
            assert (await db.get(EngineChatSession, sid)).active_turns == {}
        assert await NativeSessionManager(db_engine).end_session(str(sid))
        await db_engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize("adopted", [True, False])
def test_an_interrupted_specialist_turn_is_reported_as_failed_and_frees_both_chats(real_database, adopted):
    from aria_engine.durable_turns import QueueReservation, settle_abandoned_turns, settle_turn, track_turn
    from aria_engine.session_manager import NativeSessionManager
    from db.models import EngineChatMessage, EngineChatSession, TicketQueueEntry
    from routers import ticket_queue
    from schemas.requests import ExecutorResult

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        parent_id, entry_id = uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            db.add(EngineChatSession(id=parent_id, agent_id="aria", privacy_mode="normal",
                                     owner_id="owner", sensitivity="personal", status="active"))
            db.add(TicketQueueEntry(
                id=entry_id, entry_kind="chat", queued_by="aria", queued_by_session=parent_id,
                state="queued", request_class="operator_chat", agent_id="creator",
                focus="research", move_to="chat", work_request_id=uuid.uuid4(), paths=[], attempts=0,
                work_payload={"task": "Synthetic task", "focus": "research", "tools": [], "model": None,
                              "session_id": None, "parent_owner": "owner", "parent_sensitivity": "personal"},
            ))
            await db.commit()
        engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                        default_max_tokens=1000), _db_factory=factory)
        async with factory() as db:
            claim = await ticket_queue._claim_chat_entry(db, entry_id, engine, None)
        child_id = uuid.UUID(claim["session_id"])
        if adopted:
            async with factory() as db:
                await track_turn(db, session_id=child_id, request_class="operator_chat",
                                 reservation=QueueReservation(
                                     parent_session_id=parent_id, entry_id=entry_id,
                                     claim_key=claim["idempotency_key"], claim_generation=claim["claim_generation"],
                                     turn_id=claim["reserved_turn_id"]),
                                 user_message=EngineChatMessage(id=uuid.uuid4(), session_id=child_id,
                                                                role="user", content=claim["prompt"]))
        assert await settle_abandoned_turns(factory) == 0  # a valid lease: the worker may still be at it
        assert await settle_turn(factory, child_id, claim["reserved_turn_id"])
        async with factory() as db:
            entry = await db.get(TicketQueueEntry, entry_id)
            assert entry.state == ("closed" if adopted else "not_started") and entry.ended_at is not None
            assert entry.work_result["status"] == "failed" and entry.work_result["error"]
            assert (await db.get(EngineChatSession, child_id)).active_turns == {}
        if adopted:
            async with factory() as db:  # the worker's own late report changes nothing
                again = await ticket_queue._finish_chat_entry(db, entry_id, ExecutorResult(
                    idempotency_key=claim["idempotency_key"], status="unknown", error="uncertain"))
                assert again["repeated"] and again["result"]["status"] == "failed"
        assert await NativeSessionManager(db_engine).end_session(str(parent_id))
        await db_engine.dispose()

    asyncio.run(scenario())


def test_a_busy_chat_answers_busy_instead_of_waiting_for_ever(real_database, monkeypatch):
    from aria_engine import session_manager
    from aria_engine.exceptions import SessionBusy
    from db.models import EngineChatSession

    monkeypatch.setattr(session_manager, "LIFECYCLE_WAIT_SECONDS", 0.1)

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        sid = uuid.uuid4()
        async with factory() as db:
            db.add(EngineChatSession(id=sid, agent_id="aria", privacy_mode="normal", owner_id="owner",
                                     sensitivity="personal", status="active",
                                     active_turns={str(uuid.uuid4()): "running"}))
            await db.commit()
        manager = session_manager.NativeSessionManager(db_engine)
        for change in (manager.end_session, manager.delete_session, manager.archive_session):
            with pytest.raises(SessionBusy):
                await asyncio.wait_for(change(str(sid)), timeout=5)
        async with factory() as db:
            assert (await db.get(EngineChatSession, sid)).status == "active"
        await db_engine.dispose()

    asyncio.run(scenario())


def test_waiting_work_that_can_never_start_ends_with_its_reason(real_database):
    from db.models import EngineChatSession, TicketQueueEntry
    from routers import ticket_queue

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        parent_id, entry_id = uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            db.add(EngineChatSession(id=parent_id, agent_id="aria", privacy_mode="normal",
                                     owner_id="owner", sensitivity="internal", status="active"))
            db.add(TicketQueueEntry(
                id=entry_id, entry_kind="chat", queued_by="aria", queued_by_session=parent_id,
                state="queued", request_class="operator_chat", agent_id="creator",
                focus="research", move_to="chat", work_request_id=uuid.uuid4(), paths=[], attempts=0,
                work_payload={"task": "Synthetic task", "focus": "research", "tools": [], "model": None,
                              "session_id": None, "parent_owner": "owner", "parent_sensitivity": "personal"},
            ))
            await db.commit()
        engine = SimpleNamespace(config=SimpleNamespace(default_model="test", default_temperature=0.2,
                                                        default_max_tokens=1000), _db_factory=factory)
        async with factory() as db:
            assert await ticket_queue._claim_chat_entry(db, entry_id, engine, None) is None
        async with factory() as db:
            entry = await db.get(TicketQueueEntry, entry_id)
            assert entry.state == "not_started" and "class" in entry.reason and entry.ended_at is not None
            assert entry.work_result["error"] == entry.reason
        await db_engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize("follow_up", [None, "queued", "withdrawn"])
def test_ending_a_private_chat_deletes_a_helper_its_turn_opened_directly(real_database, private_files, follow_up):
    """spawn_focused_agent leaves no queue entry; a follow-up that was only queued, or cancelled, no binding."""
    from aria_engine.session_manager import NativeSessionManager
    from db.models import EngineChatMessage, EngineChatSession, TicketQueueEntry

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        parent, helper, other = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            for sid, agent, starter in ((parent, "aria", None), (helper, "creator", parent), (other, "creator", None)):
                db.add(EngineChatSession(
                    id=sid, agent_id=agent, privacy_mode="private", owner_id="owner", status="active",
                    sensitivity="internal" if starter else "personal",
                    metadata_json={"started_by_session": str(starter), "task": "synthetic secret"} if starter else {}))
                db.add(EngineChatMessage(id=uuid.uuid4(), session_id=sid, role="user", content="synthetic secret"))
            if follow_up:
                db.add(TicketQueueEntry(
                    id=uuid.uuid4(), entry_kind="chat", queued_by="aria", queued_by_session=parent, session_id=helper,
                    state=follow_up, request_class="operator_chat", agent_id="creator", focus="research",
                    move_to="chat", work_request_id=uuid.uuid4(), paths=[], attempts=0,
                    work_payload={"task": "synthetic secret", "parent_owner": "owner", "parent_sensitivity": "personal"}))
            await db.commit()
        assert await NativeSessionManager(db_engine).end_session(str(parent))
        async with factory() as db:
            assert await db.get(EngineChatSession, helper) is None
            assert (await db.get(EngineChatSession, other)).status == "active"
            left = (await db.execute(select(EngineChatMessage.session_id))).scalars().all()
            assert left == [other]
            assert (await db.execute(select(TicketQueueEntry))).scalars().all() == []
        await db_engine.dispose()

    asyncio.run(scenario())


def test_an_idle_helper_does_not_keep_other_idle_private_chats(real_database, private_files):
    from aria_engine.session_manager import NativeSessionManager
    from db.models import EngineChatMessage, EngineChatSession

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        in_use, helper, forgotten = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            for sid, starter, age in ((in_use, None, "0"), (helper, in_use, "9 hours"), (forgotten, None, "9 hours")):
                db.add(EngineChatSession(
                    id=sid, agent_id="aria", privacy_mode="private", owner_id="owner", sensitivity="personal",
                    status="active", updated_at=text(f"now() - interval '{age}'"),
                    metadata_json={"started_by_session": str(starter)} if starter else {}))
                db.add(EngineChatMessage(id=uuid.uuid4(), session_id=sid, role="user", content="synthetic"))
            await db.commit()
        assert await NativeSessionManager(db_engine).end_idle_private_sessions(6) == {"sessions": 1, "messages": 1}
        async with factory() as db:
            states = {sid: (await db.get(EngineChatSession, sid)).status for sid in (in_use, helper, forgotten)}
            assert states == {in_use: "active", helper: "active", forgotten: "ended"}
        await db_engine.dispose()

    asyncio.run(scenario())


@pytest.fixture
def private_files(monkeypatch, tmp_path):
    monkeypatch.setenv("ARIA_MEMORIES_PATH", str(tmp_path))


def test_a_second_message_waits_for_the_first_answer(real_database):
    from aria_engine.durable_turns import track_turn
    from aria_engine.exceptions import SessionBusy
    from db.models import EngineChatMessage, EngineChatSession

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        sid = uuid.uuid4()
        async with factory() as db:
            db.add(EngineChatSession(id=sid, agent_id="aria", privacy_mode="normal", owner_id="owner",
                                     sensitivity="personal", status="active"))
            await db.commit()

        async def start(content):
            async with factory() as db:
                return await track_turn(db, session_id=sid, request_class="operator_chat", user_message=EngineChatMessage(
                    id=uuid.uuid4(), session_id=sid, role="user", content=content))

        await start("first")
        with pytest.raises(SessionBusy, match="already active"):
            await start("second")
        async with factory() as db:  # a marker that is lost does not let a second answer begin either
            (await db.get(EngineChatSession, sid)).active_turns = {}
            await db.commit()
        with pytest.raises(SessionBusy, match="unfinished"):
            await start("second")
        async with factory() as db:
            assert [row.content for row in (await db.execute(select(EngineChatMessage))).scalars()] == ["first"]
        await db_engine.dispose()

    asyncio.run(scenario())


def test_memory_v2_reads_no_private_chat_and_nothing_one_handed_on(real_database):
    from aria_engine import memory_v2
    from db.models import EngineChatMessage, EngineChatSession, TicketQueueEntry

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        kept, private, helper = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            await db.execute(text("CREATE TABLE aria_data.session_messages (id uuid, content text, role text)"))
            await db.execute(text("CREATE TABLE aria_data.sentiment_events (message_id uuid, sentiment_label text, created_at timestamptz)"))
            for sid, mode, kind, word in ((kept, "normal", "interactive", "KEPTWORD"), (private, "private", "interactive", "SECRETONE"),
                                          (helper, "normal", "scoped", "SECRETTWO")):
                db.add(EngineChatSession(id=sid, agent_id="aria", privacy_mode=mode, session_type=kind, owner_id="owner",
                                         sensitivity="personal", status="active"))
                db.add(EngineChatMessage(id=uuid.uuid4(), session_id=sid, role="user",
                                         created_at=text("now() - interval '1 minute'"),
                                         content=f"Which harbour did we choose for the {word} trip next summer?"))
                db.add(EngineChatMessage(id=uuid.uuid4(), session_id=sid, role="assistant",
                                         content=f"You chose the northern harbour for the {word} trip, and the berth was reserved."))
            entry = TicketQueueEntry(
                id=uuid.uuid4(), entry_kind="chat", queued_by="aria", queued_by_session=private, session_id=helper,
                state="queued", request_class="operator_chat", agent_id="aria", focus="research", move_to="chat",
                work_request_id=uuid.uuid4(), paths=[], attempts=0, work_payload={"task": "x"})
            db.add(entry)
            await db.commit()
            await db.execute(update(TicketQueueEntry).values(  # the claim leaves the binding, by the real trigger
                state="claimed", claim_generation=uuid.uuid4(), reserved_turn_id=uuid.uuid4(), claim_key=uuid.uuid4(),
                claim_context={}))
            await db.commit()
        async with factory() as db:
            said = " ".join(snippet.text for snippet in await memory_v2._conversations(db))
        assert "KEPTWORD" in said and "SECRETONE" not in said and "SECRETTWO" not in said
        await db_engine.dispose()

    asyncio.run(scenario())


def test_the_logs_never_name_a_private_chat(real_database):
    import request_log
    from aria_engine import recall_policy
    from db.models import EngineChatSession, RecallLog, RequestLog

    async def scenario():
        db_engine = create_async_engine(real_database)
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        sessions = {}
        async with factory() as db:
            for mode in ("normal", "private"):
                sessions[mode] = EngineChatSession(id=uuid.uuid4(), agent_id="aria", privacy_mode=mode, owner_id="owner",
                                                   sensitivity="personal", status="active")
                db.add(sessions[mode])
            await db.commit()
        rows = [{"session_id": str(row.id), "agent_id": "aria", "method": "GET", "route": "/x", "status": 200}
                for row in sessions.values()]
        async with factory() as db:
            await request_log._forget_private_callers(db, rows)
            for row in sessions.values():
                await recall_policy.log_recall(db, row, kind="recall", outcome="hit", query_from="message", query_chars=1, items=[])
            await db.commit()
            assert [row["session_id"] for row in rows] == [str(sessions["normal"].id), None]
            assert (await db.execute(select(RecallLog.session_id))).scalars().all() == [sessions["normal"].id]
        await db_engine.dispose()

    asyncio.run(scenario())


@pytest.fixture
def empty_database(monkeypatch):
    """A database a new installation starts with: nothing in it."""
    socket = os.environ.get("ARIA_PROVENANCE_TEST_SOCKET", "")
    if not socket or Path(socket).resolve() != ROOT / ".aria-pg-fixture/socket":
        pytest.skip("disposable PostgreSQL socket not configured")
    url = URL.create("postgresql+psycopg", username="aria_fixture_admin", database="aria_provenance_fixture",
                     query={"host": socket, "port": "56479"})
    sync = create_engine(url)
    try:
        yield url
    finally:
        with sync.begin() as conn:
            for schema in ("aria_data", "aria_engine", "litellm"):
                conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        sync.dispose()


def test_a_new_installation_can_hand_on_work_and_erase_a_private_chat(empty_database, monkeypatch, private_files):
    from aria_engine.session_manager import NativeSessionManager
    from background_delegation import _PROVENANCE_TRIGGERS
    from db import session as db_session
    from db.models import EngineChatMessage, EngineChatSession

    async def scenario():
        db_engine = create_async_engine(empty_database)
        monkeypatch.setattr(db_session, "async_engine", db_engine)
        await db_session.ensure_schema()
        assert db_session.schema_report()["failed"] == []
        factory = async_sessionmaker(db_engine, expire_on_commit=False)
        sid = uuid.uuid4()
        async with factory() as db:
            assert (await db.execute(_PROVENANCE_TRIGGERS)).scalar_one() == 5
            db.add(EngineChatSession(id=sid, agent_id="aria", privacy_mode="private", owner_id="owner",
                                     sensitivity="personal", status="active"))
            db.add(EngineChatMessage(id=uuid.uuid4(), session_id=sid, role="user", content="synthetic"))
            await db.commit()
        assert await NativeSessionManager(db_engine).end_session(str(sid))
        async with factory() as db:
            assert (await db.execute(select(EngineChatMessage))).scalars().all() == []
        await db_session.ensure_schema()  # the next start finds them and does nothing
        assert db_session.schema_report()["steps"] == 0 and db_session.schema_report()["failed"] == []
        await db_engine.dispose()

    asyncio.run(scenario())


def test_run_now_is_handed_from_the_api_to_the_engine_once(empty_database):
    from aria_engine.scheduler import EngineScheduler
    from db.models import EngineCronJob

    async def scenario():
        db_engine = create_async_engine(empty_database)
        async with db_engine.begin() as conn:
            await conn.execute(text("CREATE SCHEMA aria_engine"))
            await conn.run_sync(EngineCronJob.__table__.create)
            await conn.execute(EngineCronJob.__table__.insert().values(
                id="job", name="Job", schedule="0 0 3 * * *", agent_id="aria", enabled=False, payload="x",
                payload_type="skill", metadata={"icon": "i"}))
        asked, started = EngineScheduler.__new__(EngineScheduler), []
        asked._db_engine, asked._running, asked._session_factory = (
            db_engine, False, async_sessionmaker(db_engine, expire_on_commit=False))
        assert await asked.trigger_job("job") is True and await asked.trigger_job("unknown") is False
        engine = EngineScheduler.__new__(EngineScheduler)
        engine._db_engine, engine._running, engine._active_executions = db_engine, True, {}
        engine._session_factory = asked._session_factory

        async def execute(**job):
            started.append((job["job_id"], job["manual"]))

        engine._execute_job = execute
        await engine._run_requested()
        await engine._run_requested()
        await asyncio.sleep(0)
        assert started == [("job", True)]
        async with db_engine.connect() as conn:
            assert (await conn.execute(select(EngineCronJob.__table__.c.metadata))).scalar_one() == {"icon": "i"}
        await db_engine.dispose()

    asyncio.run(scenario())
