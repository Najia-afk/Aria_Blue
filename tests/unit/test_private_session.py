"""S-176: a private session is flagged when it is created, left out of archive, sentiment and
seeding, and loses its messages when it ends; the fact and the time of the session stay.

Real routes on a minimal FastAPI app, the real session manager and chat engine, their statements
compiled for PostgreSQL; a recording stand-in for the database. No database.
"""
from __future__ import annotations

import asyncio
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

ROOT = Path(__file__).resolve().parents[2]
SID = uuid.UUID("11111111-0000-4000-8000-000000000176")
PRIVATE_IDS = "SELECT aria_engine.chat_sessions.id FROM aria_engine.chat_sessions WHERE aria_engine.chat_sessions.privacy_mode = "
KEPT_ONLY = "aria_engine.chat_sessions.privacy_mode != "


class _Db:
    """Records every statement as PostgreSQL text with its values; answers a read by a marker in its text."""

    def __init__(self, answers=None, deleted=0):
        self.sql, self.values, self.answers, self.deleted = [], [], answers or {}, deleted

    async def execute(self, statement, params=None):
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = " ".join(str(compiled).split())
        self.sql.append(sql)
        self.values.append(dict(compiled.params))
        rows = next((rows for marker, rows in self.answers.items() if marker in sql), [])
        return SimpleNamespace(
            all=lambda: rows, first=lambda: rows[0] if rows else None, scalar=lambda: 0,
            scalars=lambda: SimpleNamespace(all=lambda: rows),
            scalar_one_or_none=lambda: rows[0] if rows else None, rowcount=self.deleted,
        )

    def begin(self):
        return self

    async def commit(self):
        pass

    async def refresh(self, row):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def said(self, start):
        return [sql for sql in self.sql if sql.startswith(start)]


@pytest.fixture
def private_session(monkeypatch):
    for name in list(sys.modules):  # other unit tests leave a MagicMock in place of the `db` package
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    for name in ("aria_engine.session_manager", "sentiment_autoscorer"):  # they keep the models of their import
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import db.models  # noqa: F401
    from aria_engine import private_session as module

    return module


def _manager(db, monkeypatch):
    from aria_engine.session_manager import NativeSessionManager

    manager = NativeSessionManager.__new__(NativeSessionManager)
    manager._async_session = lambda: db

    async def tables_are_there():
        return None

    monkeypatch.setattr(manager, "_ensure_archive_tables", tables_are_there)
    return manager


def test_the_end_of_a_private_session_deletes_its_messages_and_keeps_fact_and_time(private_session):
    from db.models import EngineChatSession

    db = _Db({PRIVATE_IDS: [(SID,)]}, deleted=7)
    assert asyncio.run(private_session.forget_messages(db, EngineChatSession.id == SID)) == (1, 7)

    find, remove_actor_content, remove, keep = db.sql
    assert find.startswith(PRIVATE_IDS) and find.endswith("FOR UPDATE")
    assert remove_actor_content.startswith(
        "DELETE FROM aria_engine.external_actor_tasks WHERE aria_engine.external_actor_tasks.session_id IN"
    )
    assert remove.startswith("DELETE FROM aria_engine.chat_messages WHERE aria_engine.chat_messages.session_id IN")
    assert keep.startswith("UPDATE aria_engine.chat_sessions SET ")
    assert "ended_at=coalesce(aria_engine.chat_sessions.ended_at, now())" in keep
    kept = db.values[3]
    assert (kept["status"], kept["title"], kept["system_prompt"]) == ("ended", private_session.TITLE, None)
    assert kept["metadata"] == {"ended": True, "messages_deleted": True}
    assert not any("archive" in sql for sql in db.sql)


def test_a_session_that_is_kept_loses_nothing_at_its_end(private_session, monkeypatch):
    from db.models import EngineChatSession

    db = _Db()
    assert asyncio.run(private_session.forget_messages(db, EngineChatSession.id == SID)) == (0, 0)
    assert len(db.sql) == 1 and not db.said("DELETE")

    db = _Db({"RETURNING": [(SID,)]})
    assert asyncio.run(_manager(db, monkeypatch).end_session(str(SID))) is True
    assert not db.said("DELETE")


def test_both_ways_to_end_a_private_session_delete_its_messages(private_session, monkeypatch):
    from aria_engine.chat_engine import ChatEngine

    db = _Db({"RETURNING": [(SID,)], PRIVATE_IDS: [(SID,)]}, deleted=3)
    assert asyncio.run(_manager(db, monkeypatch).end_session(str(SID))) is True
    assert len(db.said("DELETE FROM aria_engine.chat_messages")) == 1

    row = SimpleNamespace(
        id=SID, agent_id="aria", session_type="interactive", privacy_mode="private", title=private_session.TITLE,
        model="m", system_prompt="p", temperature=0.7, max_tokens=1, context_window=1, status="active",
        message_count=4, total_tokens=9, total_cost=0, created_at=None, updated_at=None, ended_at=None, metadata_json={},
    )
    db = _Db({"SELECT aria_engine.chat_sessions.id, ": [row], PRIVATE_IDS: [(SID,)]}, deleted=4)
    engine = ChatEngine.__new__(ChatEngine)
    engine._db_factory = lambda: db
    ended = asyncio.run(engine.end_session(SID))
    assert ended["messages_deleted"] == 4 and ended["status"] == "ended" and ended["message_count"] == 4
    assert len(db.said("DELETE FROM aria_engine.chat_messages")) == 1
    assert private_session.is_over(row) and not private_session.is_over(SimpleNamespace(status="ended"))


def test_archive_prune_and_ghost_clean_up_leave_a_private_session_out(private_session, monkeypatch):
    db = _Db()
    manager = _manager(db, monkeypatch)
    asyncio.run(manager.prune_old_sessions(days=30, dry_run=True))
    asyncio.run(manager.prune_sessions_by_type("cron", days=1, dry_run=True))
    assert asyncio.run(manager.archive_session(str(SID))) is False
    asyncio.run(manager.delete_ghost_sessions(0))

    reads = db.said("SELECT")
    assert len(reads) == 4 and all(KEPT_ONLY in sql for sql in reads)
    assert not db.said("INSERT")


def test_removing_a_normal_session_archives_its_messages_first(private_session, monkeypatch):
    db = _Db({KEPT_ONLY: [(SID,)]})
    assert asyncio.run(_manager(db, monkeypatch).delete_session(str(SID))) is True
    assert all(sql.endswith("FOR UPDATE") for sql in db.said("SELECT"))
    assert len(db.said("INSERT INTO aria_engine.chat_sessions_archive")) == 1
    assert len(db.said("INSERT INTO aria_engine.chat_messages_archive")) == 1
    assert db.sql.index(db.said("INSERT INTO aria_engine.chat_messages_archive")[0]) < db.sql.index(
        db.said("DELETE FROM aria_engine.chat_messages")[0]
    )


def test_removing_a_private_session_never_archives_it(private_session, monkeypatch):
    db = _Db({"aria_engine.chat_sessions.privacy_mode = ": [(SID,)]})
    assert asyncio.run(_manager(db, monkeypatch).delete_session(str(SID))) is True
    assert not db.said("INSERT")
    assert len(db.said("DELETE FROM aria_engine.external_actor_tasks")) == 1
    assert len(db.said("DELETE FROM aria_engine.chat_messages")) == 1
    assert len(db.said("UPDATE aria_engine.chat_sessions SET")) == 1
    assert db.sql.index(db.said("UPDATE aria_engine.chat_sessions SET")[0]) < db.sql.index(
        db.said("DELETE FROM aria_engine.chat_sessions WHERE")[0]
    )


def test_removing_a_missing_session_does_not_delete_anything(private_session, monkeypatch):
    db = _Db()
    assert asyncio.run(_manager(db, monkeypatch).delete_session(str(SID))) is False
    assert not db.said("DELETE")


def test_a_private_session_nobody_ended_is_ended_after_the_idle_hours(private_session, monkeypatch):
    db = _Db({PRIVATE_IDS: [(SID,)]}, deleted=2)
    manager = _manager(db, monkeypatch)
    assert asyncio.run(manager.end_idle_private_sessions(6)) == {"sessions": 1, "messages": 2}
    assert "aria_engine.chat_sessions.updated_at < now() - make_interval(" in db.sql[0]
    assert "aria_engine.chat_sessions.status != " in db.sql[0] and "EXISTS (SELECT" in db.sql[0]

    db = _Db()
    assert asyncio.run(_manager(db, monkeypatch).end_idle_private_sessions(0)) == {"sessions": 0, "messages": 0}
    assert db.sql == []


def test_the_sentiment_sync_reads_no_message_of_a_private_session(private_session):
    import sentiment_autoscorer

    db = _Db()
    assert asyncio.run(sentiment_autoscorer._sync_engine_messages(db)) == 0
    read = next(sql for sql in db.sql if "FROM aria_engine.chat_messages" in sql)
    assert "aria_engine.chat_messages.session_id NOT IN (" + PRIVATE_IDS in read.replace("(NOT IN", "NOT IN")


def test_a_security_event_of_a_private_session_stores_no_text(private_session):
    from aria_engine.session_protection import SessionProtection

    def stored_preview(private):
        db = _Db({PRIVATE_IDS: [(SID,)]} if private else {})
        guard = SessionProtection.__new__(SessionProtection)
        guard._db = db
        asyncio.run(guard._log_security_event("prompt_injection", "p", "what was said", str(SID), "aria"))
        return next(v for sql, v in zip(db.sql, db.values) if sql.startswith("INSERT"))["input_preview"]

    assert stored_preview(private=True) == ""
    assert stored_preview(private=False) == "what was said"


class _Engine:
    def __init__(self):
        self.opened = []

    async def create_session(self, **fields):
        self.opened.append(fields)
        return {"id": str(SID), "agent_id": fields["agent_id"], "model": fields["model"], "status": "active",
                "session_type": fields["session_type"], "privacy_mode": fields.get("privacy_mode")}

    async def end_session(self, session_id):
        return {"id": session_id, "messages_deleted": 4}


@pytest.fixture
def api(private_session, monkeypatch):
    import deps
    from routers import engine_chat

    async def with_class(metadata, session_type):
        from aria_engine.allowance import CLASS_KEY
        return {**(metadata or {}), CLASS_KEY: "operator"}

    async def not_looked_at(request, **_names):
        return None

    monkeypatch.setattr(deps, "metadata_with_request_class", with_class)
    monkeypatch.setattr(deps, "refuse_isolated_session_on_a_turn", not_looked_at)
    engine = _Engine()
    app = FastAPI()
    app.include_router(engine_chat.router)
    app.dependency_overrides[engine_chat._get_engine] = lambda: engine
    app.dependency_overrides[engine_chat._get_prompt_assembler] = lambda: None
    return SimpleNamespace(http=TestClient(app), engine=engine, terms=private_session)


def test_a_private_session_is_flagged_at_creation_and_she_is_told_it_is_not_kept(api):
    answer = api.http.post("/engine/chat/sessions", json={"agent_id": "aria", "private": True})

    assert answer.status_code == 201
    assert answer.json()["privacy_mode"] == "private" and answer.json()["remains"] == list(api.terms.REMAINS)
    opened = api.engine.opened[0]
    assert opened["privacy_mode"] == "private" and opened["system_prompt"] == api.terms.NOTICE
    assert "not kept" in api.terms.NOTICE and "deleted" in api.terms.NOTICE

    kept = api.http.post("/engine/chat/sessions", json={"agent_id": "aria"})
    assert kept.json()["remains"] is None and kept.json()["privacy_mode"] == "normal"
    assert "privacy_mode" not in api.engine.opened[1] and api.engine.opened[1]["system_prompt"] is None


def test_a_private_session_is_the_owners_own_chat_and_is_not_opened_from_a_turn(api):
    from aria_skills.turn_identity import AGENT_HEADER

    on_a_turn = api.http.post("/engine/chat/sessions", json={"private": True}, headers={AGENT_HEADER: "aria"})
    scheduled = api.http.post("/engine/chat/sessions", json={"private": True, "session_type": "cron"})

    assert (on_a_turn.status_code, on_a_turn.json()["detail"]) == (403, api.terms.NOT_ON_A_TURN)
    assert (scheduled.status_code, scheduled.json()["detail"]) == (422, api.terms.ONLY_INTERACTIVE)
    assert api.engine.opened == []


def test_the_end_answer_and_the_page_say_what_remains(api):
    ended = api.http.delete(f"/engine/chat/sessions/{SID}").json()
    terms = api.http.get("/engine/chat/private-session").json()

    assert ended["messages_deleted"] == 4 and ended["remains"] == list(api.terms.REMAINS)
    assert terms["remains"] == list(api.terms.REMAINS) and terms["idle_hours"] >= 0
    said = " ".join(api.terms.REMAINS)
    assert all(word in said for word in ("Log", "backup", "provider"))
    page = (ROOT / "src" / "web" / "templates" / "engine_chat.html").read_text(encoding="utf-8")
    assert 'id="privateNext"' in page and "/api/engine/chat/private-session" in page
    assert "const requestedPrivate = document.getElementById('privateNext')?.checked" in page
    assert "private: requestedPrivate" in page
