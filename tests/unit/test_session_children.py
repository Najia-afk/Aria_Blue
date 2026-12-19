"""14-X: GET /engine/sessions/children answers which sessions the given sessions started, working
and archived, so that the lists can fold them under their parent. It reads only. No database."""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sqlalchemy")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import Column, DateTime, String  # noqa: E402
from sqlalchemy.dialects import postgresql  # noqa: E402
from sqlalchemy.orm import declarative_base  # noqa: E402

from aria_engine import session_manager  # noqa: E402

PARENT, OTHER = str(uuid.uuid4()), str(uuid.uuid4())
START = datetime(2026, 12, 19, 4, 0, tzinfo=timezone.utc)
Base = declarative_base()


class Working(Base):
    """The columns the read names, on a table of this test: some runs replace the ORM of the API."""
    __tablename__ = "sessions_at_work"
    id = Column(String, primary_key=True)
    created_at = Column(DateTime(timezone=True))
    metadata_json = Column("metadata", postgresql.JSONB)


class Archived(Base):
    __tablename__ = "sessions_archived"
    id = Column(String, primary_key=True)
    created_at = Column(DateTime(timezone=True))
    metadata_json = Column("metadata", postgresql.JSONB)


def _children(monkeypatch, query):
    """GET /engine/sessions/children on a manager that can do nothing but read the children."""
    import routers.engine_sessions as engine_sessions

    calls = []

    class Manager:
        async def list_sessions_started_by(self, parent_ids, metadata_key):
            calls.append((parent_ids, metadata_key))
            return {"children": [{"session_id": "c-1", "parent_session_id": parent_ids[0]}], "truncated": False}

    async def manager():
        return Manager()

    monkeypatch.setattr(engine_sessions, "_get_manager", manager)
    app = FastAPI()
    app.include_router(engine_sessions.router)
    return TestClient(app).get(f"/engine/sessions/children{query}"), calls


def test_the_read_asks_the_manager_for_the_children_of_the_sessions_named(monkeypatch):
    answer, calls = _children(monkeypatch, f"?parent={PARENT.upper()}&parent={OTHER}")
    # Not taken for the id of a session by the route /{session_id}; the ids are sent as the store writes them.
    assert answer.status_code == 200 and answer.json()["children"][0]["parent_session_id"] == PARENT
    assert calls == [([PARENT, OTHER], "started_by_session")]


@pytest.mark.parametrize("query", ["", "?parent=not-an-id", "?" + "&".join(f"parent={uuid.uuid4()}" for _ in range(101))])
def test_the_read_refuses_what_is_no_list_of_session_ids_and_asks_nothing(monkeypatch, query):
    answer, calls = _children(monkeypatch, query)
    assert answer.status_code == 400 and calls == []


def _row(parent, minutes, **fields):
    made = dict(id=uuid.uuid4(), agent_id="researcher", session_type="subagent", title="Sources read", model=None,
                status="ended", message_count=4, created_at=START + timedelta(minutes=minutes), updated_at=None,
                metadata_json={"started_by_session": parent})
    made.update(fields)
    return SimpleNamespace(**made)


class _Reads:
    """A database session that answers SELECTs and has no other verb."""

    def __init__(self, rows):
        self.rows, self.statements = rows, []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *error):
        return False

    async def execute(self, statement):
        assert statement.is_select
        self.statements.append(statement)
        rows = self.rows[statement.column_descriptions[0]["entity"]]
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: rows[:statement._limit]))


def _started_by(monkeypatch, live, archived, **arguments):
    monkeypatch.setattr(session_manager, "EngineChatSession", Working)
    monkeypatch.setattr(session_manager, "EngineChatSessionArchive", Archived)
    reads = _Reads({Working: live, Archived: archived})
    manager = object.__new__(session_manager.NativeSessionManager)
    manager._async_session = lambda: reads
    return asyncio.run(manager.list_sessions_started_by([PARENT, OTHER], "started_by_session", **arguments)), reads


def test_the_children_are_read_from_the_working_and_the_archive_table_and_nothing_is_written(monkeypatch):
    live = [_row(PARENT, 5, status=None), _row(OTHER, 1, session_type="cron", metadata_json={
        "started_by_session": OTHER, "job_name": "work_cycle"})]
    archived = [_row(PARENT, 3, archived_at=START + timedelta(days=1))]
    answer, reads = _started_by(monkeypatch, live, archived)

    assert [(c["parent_session_id"], c["archived"], c["status"]) for c in answer["children"]] == [
        (OTHER, False, "ended"), (PARENT, True, "archived"), (PARENT, False, "active")]   # oldest first
    assert [c["job_name"] for c in answer["children"]] == ["work_cycle", None, None]
    assert answer["children"][1]["archived_at"] and answer["children"][2]["message_count"] == 4
    assert answer["truncated"] is False

    tables = [Working.__tablename__, Archived.__tablename__]
    written = [str(s.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})) for s in reads.statements]
    assert len(written) == 2 and all(table in sql for table, sql in zip(tables, written))
    assert all("started_by_session" in sql and PARENT in sql and OTHER in sql and " IN (" in sql for sql in written)


def test_a_read_that_holds_more_rows_than_its_limit_says_so(monkeypatch):
    live = [_row(PARENT, minute) for minute in range(4)]
    answer, _ = _started_by(monkeypatch, live, [], limit=2)
    assert len(answer["children"]) == 2 and answer["truncated"] is True
