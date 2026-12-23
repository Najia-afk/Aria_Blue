"""A roundtable's turns are kept, and read from wherever they are now: working tables or archive. No database.

The statements of the router and of the ghost purge are compiled on the real models and answered from
rows held in memory, by the table each statement reads.
"""
import asyncio
import json
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sqlalchemy")

from sqlalchemy.dialects import postgresql  # noqa: E402

LIVE, ARCHIVE = "chat_messages", "chat_messages_archive"
LONG = "x" * 150
MODULES = ("routers.engine_roundtable", "aria_engine.session_manager")


@pytest.fixture
def real_models(monkeypatch):
    """tests/unit/conftest.py puts a stub in place of `db`; here the modules are loaded on the real models."""
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    absent = [name for name in MODULES if name not in sys.modules]
    for name in MODULES:
        monkeypatch.delitem(sys.modules, name, raising=False)
    yield
    for name in absent:
        sys.modules.pop(name, None)


@pytest.fixture
def roundtable(real_models):
    import routers.engine_roundtable as module

    return module


def message(role, content, **metadata):
    return SimpleNamespace(role=role, content=content, metadata_json=metadata)


def tool_answer(**data):
    """A tool message as the engine stores it: the JSON of the skill's result."""
    return message("tool", json.dumps({"success": True, "data": data}))


class Answer:
    def __init__(self, rows):
        self.rows = rows

    def scalars(self):
        return SimpleNamespace(all=lambda: list(self.rows))

    def scalar_one_or_none(self):
        """What the delegate statement selects: the longest assistant text of the session."""
        texts = sorted((m.content for m in self.rows if m.role == "assistant" and len(m.content) > 100), key=len)
        return texts[-1] if texts else None


class Stores:
    """`rows` maps (table, session id) to the messages that table holds for the session."""

    def __init__(self, rows):
        self.rows, self.read = rows, []

    async def execute(self, statement):
        wanted = {str(value) for value in statement.compile(dialect=postgresql.dialect()).params.values()}
        table = statement.get_final_froms()[0].name
        self.read.append(table)
        return Answer([m for (name, session_id), messages in self.rows.items()
                       if name == table and session_id in wanted for m in messages])


def detail(roundtable, stores, parent_messages, archived=True):
    parent = SimpleNamespace(id=uuid4(), title="Roundtable Architecture Review", created_at=None)
    return asyncio.run(roundtable._build_cron_roundtable_detail(stores, parent, parent_messages, archived))


def test_a_delegate_still_in_the_working_table_is_read_for_an_archived_parent(roundtable):
    delegate = str(uuid4())
    stores = Stores({(LIVE, delegate): [message("assistant", LONG)]})

    answer = detail(roundtable, stores, [tool_answer(session_id=delegate, focus="devops")])

    assert answer["participants"] == ["devops"] and [turn["content"] for turn in answer["turns"]] == [LONG]
    assert stores.read == [ARCHIVE, LIVE]


def test_the_turns_of_a_roundtable_a_job_started_are_read_from_its_archived_session(roundtable):
    run = str(uuid4())
    stores = Stores({(ARCHIVE, run): [message("round-1", "first", agent_id="devops"),
                                      message("round-2", "second", agent_id="analyst"),
                                      message("synthesis", "agreed", agent_id="aria")]})

    answer = detail(roundtable, stores, [tool_answer(session_id=run, participants=["analyst", "devops"], rounds=2, turn_count=2)])

    assert [(t["agent_id"], t["round"], t["content"]) for t in answer["turns"]] == [("devops", 1, "first"), ("analyst", 2, "second")]
    assert (answer["participants"], answer["rounds"], answer["turn_count"]) == (["analyst", "devops"], 2, 2)


def test_swarm_cache_cold_reads_archived_outcomes_from_archive_tables(roundtable, monkeypatch):
    session_id = str(uuid4())
    row = SimpleNamespace(id=session_id, title="Swarm: archived", created_at=None,
                          metadata_json={"participants": ["agent"]})
    messages = [
        message("swarm-1", "vote", agent_id="agent", vote="disagree", confidence=0.0, duration_ms=0),
        message("consensus", "result", consensus_score=0.0, converged=False, iterations=1, total_duration_ms=0),
    ]
    reads = []

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def execute(self, statement):
            table = statement.get_final_froms()[0].name
            reads.append(table)
            if table == "chat_sessions":
                return SimpleNamespace(scalar_one_or_none=lambda: None)
            if table == "chat_sessions_archive":
                return SimpleNamespace(scalar_one_or_none=lambda: row)
            assert table == ARCHIVE
            return Answer(messages)

    monkeypatch.setattr(roundtable, "_db_session", Session)
    monkeypatch.setattr(roundtable, "_swarm_completed", {})
    data = asyncio.run(roundtable.get_swarm(session_id))

    assert reads == ["chat_sessions", "chat_sessions_archive", ARCHIVE]
    assert data["outcome_available"] is True
    assert (data["consensus_score"], data["converged"], data["total_duration_ms"]) == (0.0, False, 0)
    assert data["votes"][0]["outcome_available"] is True
    assert (data["votes"][0]["vote"], data["votes"][0]["confidence"], data["votes"][0]["duration_ms"]) == (
        "disagree", 0.0, 0
    )


def test_a_roundtable_whose_session_is_gone_keeps_the_figures_its_job_recorded_and_no_turn(roundtable):
    recorded = tool_answer(session_id=str(uuid4()), participants=["analyst", "devops", "memory"], rounds=2, turn_count=6)

    unreadable = detail(roundtable, Stores({}), [tool_answer(session_id="not-a-session-id", turn_count="?")])
    answer = detail(roundtable, Stores({}), [recorded])

    assert (unreadable["turns"], unreadable["turn_count"], unreadable["participants"]) == ([], 0, [])
    assert answer["turns"] == [] and (answer["turn_count"], answer["rounds"]) == (6, 2)
    assert answer["participants"] == ["analyst", "devops", "memory"]


def test_a_job_that_got_no_roundtable_says_so_and_names_the_reason(roundtable):
    refusal = message("tool", json.dumps({"success": False, "data": None, "error": "Roundtable failed: no response"}))

    failed = detail(roundtable, Stores({}), [refusal, message("assistant", LONG)])
    retried = detail(roundtable, Stores({}), [refusal, tool_answer(session_id=str(uuid4()), rounds=2, turn_count=6)])

    assert (failed["kind"], failed["held"], failed["failure"]) == ("job", False, "Roundtable failed: no response")
    assert (retried["held"], retried["failure"], retried["discussion_id"]) == (True, None, None)


class Counts:
    def __init__(self, by_table):
        self.by_table, self.sql = by_table, []

    async def execute(self, statement):
        self.sql.append(str(statement.compile(dialect=postgresql.dialect())))
        return SimpleNamespace(scalar=lambda table=ARCHIVE if ARCHIVE in self.sql[-1] else LIVE: self.by_table[table])


def test_the_total_of_turns_counts_the_round_and_swarm_messages_of_both_stores(roundtable):
    counts = Counts({LIVE: 4, ARCHIVE: 9})

    assert asyncio.run(roundtable._count_stored_turns(counts, ("roundtable", "swarm"))) == 13
    assert len(counts.sql) == 2 and all(" JOIN " in sql and sql.count(" LIKE ") == 2 for sql in counts.sql)


def test_a_total_that_cannot_be_counted_is_absent_not_zero(roundtable):
    class Broken:
        async def execute(self, statement):
            raise RuntimeError("no database")

    assert asyncio.run(roundtable._count_stored_turns(Broken(), ("roundtable",))) is None
    assert roundtable.PaginatedRoundtables(items=[], total=0, page=1, page_size=50).total_turns is None


def test_the_ghost_purge_archives_a_session_that_holds_messages_and_deletes_only_empty_ones(real_models):
    """A roundtable stores its turns without counting them: its counter is 0 and its turns are rows."""
    from aria_engine.session_manager import NativeSessionManager

    statements, archived = [], []

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        def begin(self):
            return self

        async def scalar(self, statement):
            assert "SHOW transaction_isolation" in str(statement)
            return "read committed"

        async def execute(self, statement):
            sql = str(statement.compile(dialect=postgresql.dialect()))
            statements.append(sql)
            if "FOR UPDATE SKIP LOCKED" in sql:
                rows = [("roundtable-1",), ("ghost-1",), ("ghost-2",)]
            elif sql.startswith("SELECT") and "ticket_queue" in sql:
                rows = [("roundtable-1",), ("ghost-1",), ("ghost-2",)]
            elif sql.startswith("SELECT") and "EXISTS (SELECT" in sql:
                rows = [("roundtable-1",)]
            elif sql.startswith("DELETE FROM aria_engine.chat_sessions"):
                rows = [("ghost-1",), ("ghost-2",)]
            else:
                rows = []
            return SimpleNamespace(all=lambda: rows)

    async def archive(session_id):
        archived.append(session_id)
        return True

    manager = NativeSessionManager.__new__(NativeSessionManager)
    manager._async_session = Session
    manager.archive_session = archive

    assert asyncio.run(manager.delete_ghost_sessions(older_than_minutes=60)) == 2
    assert archived == ["roundtable-1"]
    lock, hold_recheck, holding_messages, empty, orphan_cleanup = statements
    assert lock.startswith("SELECT") and "FOR UPDATE SKIP LOCKED" in lock and "privacy_mode" in lock
    assert hold_recheck.startswith("SELECT") and "ticket_queue" in hold_recheck
    assert holding_messages.startswith("SELECT") and "EXISTS (SELECT" in holding_messages
    assert empty.startswith("DELETE FROM aria_engine.chat_sessions") and "NOT (EXISTS (SELECT" in empty
    assert "aria_engine.chat_messages.session_id = aria_engine.chat_sessions.id" in empty
    assert "privacy_mode" in empty
    assert orphan_cleanup.startswith("DELETE FROM aria_engine.external_actor_tasks")
    assert "chat_sessions_archive.id = aria_engine.external_actor_tasks.session_id" in orphan_cleanup


def test_orphan_actor_cleanup_is_bounded_and_requires_both_session_stores_absent(real_models):
    from aria_engine.session_manager import NativeSessionManager

    statements = []

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        def begin(self):
            return self

        async def execute(self, statement):
            compiled = statement.compile(
                dialect=postgresql.dialect(),
                compile_kwargs={"render_postcompile": True},
            )
            statements.append((str(compiled), compiled.params))
            return SimpleNamespace(all=lambda: [("deleted-task",)])

    manager = NativeSessionManager.__new__(NativeSessionManager)
    manager._async_session = Session

    assert asyncio.run(manager.purge_orphaned_actor_tasks(batch_size=37)) == 1
    sql, params = statements[0]
    assert sql.startswith("DELETE FROM aria_engine.external_actor_tasks")
    assert "NOT (EXISTS (SELECT" in sql
    assert "aria_engine.chat_sessions.id = aria_engine.external_actor_tasks.session_id" in sql
    assert "aria_engine.chat_sessions_archive.id = aria_engine.external_actor_tasks.session_id" in sql
    assert 37 in params.values()


@pytest.mark.parametrize("older_than_minutes", [15, 60, 0])
def test_no_purge_takes_a_session_whose_turn_is_running(real_models, monkeypatch, older_than_minutes):
    """A first turn has stored no message yet: the session is neither deleted as empty nor archived."""
    from aria_engine import turns_in_progress
    from aria_engine.session_manager import NativeSessionManager

    at_work, statements = uuid4(), []

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        def begin(self):
            return self

        async def scalar(self, statement):
            assert "SHOW transaction_isolation" in str(statement)
            return "read committed"

        async def execute(self, statement):
            statements.append(statement.compile(dialect=postgresql.dialect(), compile_kwargs={"render_postcompile": True}))
            return SimpleNamespace(all=lambda: [])

    monkeypatch.setitem(turns_in_progress._running, str(at_work), 1)
    monkeypatch.setitem(turns_in_progress._running, "not-a-stored-session", 1)
    manager = NativeSessionManager.__new__(NativeSessionManager)
    manager._async_session = Session

    assert asyncio.run(manager.delete_ghost_sessions(older_than_minutes=older_than_minutes)) == 0
    assert str(statements[0]).startswith("SELECT")
    assert "FOR UPDATE SKIP LOCKED" in str(statements[0])
    assert "aria_engine.chat_sessions.id NOT IN (" in str(statements[0])
    assert at_work in statements[0].params.values()
    assert sum(str(statement).startswith("DELETE FROM aria_engine.chat_sessions") for statement in statements) == 0
