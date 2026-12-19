"""E13-S158: working memory forgets without losing a row; a checkpoint keeps its values.

The routes run against rows held in memory. Every statement they send is compiled for PostgreSQL
and answered from those rows, so a test sees what would be exported, deleted and returned.
"""
import asyncio
import json
import logging
import re
import sys
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
WM = "aria_data.working_memory"
LAST_WRITE = f"coalesce({WM}.updated_at, {WM}.created_at) + make_interval("
LIVE = f"{WM}.ttl_hours IS NULL OR {LAST_WRITE}"
# Stamps of checkpoints made before copies were kept; any checkpoint a test makes now has a later id.
OLD_STAMP, NEWEST_STAMP = "ckpt-20200101T080000-aaaaaa", "ckpt-20200102T090000-bbbbbb"


def _answer(rows=(), scalar=None):
    result = MagicMock()
    result.scalars.return_value.all.return_value = list(rows)
    result.scalar.return_value = scalar
    result.scalar_one_or_none.return_value = rows[0] if rows else None
    return result


class _Store:
    """The two tables and the clean-up lock. ``session`` stands where AsyncSessionLocal stands."""

    def __init__(self, rows=(), copies=()):
        self.rows, self.copies = list(rows), list(copies)
        self.lock_holder, self.statements, self.commits = None, [], 0
        self.seen_at_delete = []  # the export files, as they were when each DELETE arrived
        self.unfound = set()  # ids that a DELETE does not find

    def session(self):
        return _Session(self)

    @staticmethod
    def due(row):
        return row.ttl_hours is not None and (row.updated_at or row.created_at) + timedelta(hours=row.ttl_hours) <= NOW

    def matching(self, sql, bound):
        rows = self.rows
        if f"NOT ({LIVE}" in sql:
            rows = [row for row in rows if self.due(row)]
        elif LIVE in sql:
            rows = [row for row in rows if not self.due(row)]
        if f"{WM}.checkpoint_id IS DISTINCT FROM" in sql:
            rows = [row for row in rows if row.checkpoint_id != bound["checkpoint_id_1"]]
        for column in ("checkpoint_id", "category", "source", "key", "id"):
            if f"{WM}.{column} = " in sql:
                rows = [row for row in rows if getattr(row, column) == bound[f"{column}_1"]]
        return rows


class _Session:
    def __init__(self, store):
        self.store = store

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        self._end()
        return False

    def _end(self):  # a transaction lock goes with its transaction
        if self.store.lock_holder is self:
            self.store.lock_holder = None

    def add(self, row):
        self.store.copies.append(row)

    async def commit(self):
        self.store.commits += 1
        self._end()

    async def execute(self, statement, params=None):
        await asyncio.sleep(0)  # a round trip: another task may run meanwhile
        store = self.store
        compiled = statement.compile(dialect=postgresql.dialect())
        sql, bound = " ".join(str(compiled).split()), compiled.params
        store.statements.append(sql)
        if "pg_try_advisory_xact_lock(hashtext(" in sql:
            assert bound == {"hashtext_1": "aria.working_memory.cleanup"}
            if store.lock_holder is None:
                store.lock_holder = self
            return _answer(scalar=store.lock_holder is self)
        if sql.startswith(f"SELECT max({WM}.checkpoint_id)"):
            return _answer(scalar=max((row.checkpoint_id for row in store.rows if row.checkpoint_id), default=None))
        if sql.startswith(f"SELECT max({WM}_checkpoints.id)"):
            return _answer(scalar=max((copy.id for copy in store.copies), default=None))
        if sql.startswith("DELETE FROM "):
            assert sql.endswith(".id") and " RETURNING " in sql and " IN (" in sql  # by id, and nothing else
            store.seen_at_delete.append({path.name: path.read_text() for path in store.exports.glob("*.jsonl")})
            table = store.copies if sql.startswith(f"DELETE FROM {WM}_checkpoints") else store.rows
            gone = [row for row in table if row.id in bound["id_1"] and row.id not in store.unfound]
            table[:] = [row for row in table if row not in gone]
            return _answer(rows=[row.id for row in gone])
        if f"FROM {WM}_checkpoints" in sql:
            newest_first = sorted(store.copies, key=lambda copy: copy.id, reverse=True)
            kept = bound["param_1"]
            return _answer(rows=newest_first[kept:] if " NOT IN (SELECT " in sql else newest_first[:kept])
        found = store.matching(sql, bound)
        return _answer(rows=found, scalar=len(found) if sql.startswith("SELECT count(") else None)


@pytest.fixture
def models(monkeypatch):
    # Other unit tests leave a MagicMock in place of the `db` package; these tests need the real models.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import db.models as real

    return real


@pytest.fixture
def wm(models, monkeypatch):
    from routers import working_memory

    monkeypatch.setattr(working_memory, "WorkingMemory", models.WorkingMemory)
    monkeypatch.setattr(working_memory, "WorkingMemoryCheckpoint", models.WorkingMemoryCheckpoint)
    return working_memory


@pytest.fixture
def table(models, wm, monkeypatch, tmp_path):
    """Build the rows of a test: table(key, ttl=…, written=…) adds one; table.store holds them."""
    from routers import artifacts

    monkeypatch.setattr(artifacts, "ARIA_MEMORIES_PATH", tmp_path)
    store = _Store()
    store.exports = tmp_path / "exports" / "working_memory"
    monkeypatch.setattr(wm, "AsyncSessionLocal", store.session)

    def add(key, ttl=None, written=NOW - timedelta(hours=1), checkpoint=None, category="note"):
        row = models.WorkingMemory(
            id=uuid.uuid4(), category=category, key=key, value=f"value of {key}", importance=0.5,
            ttl_hours=ttl, source="a test", checkpoint_id=checkpoint, created_at=NOW - timedelta(days=30),
            updated_at=written, accessed_at=None, access_count=3,
        )
        store.rows.append(row)
        return row

    add.store = store
    return add


def _lines(store, reason):
    files = list(store.exports.glob(f"{reason}-*.jsonl")) if store.exports.exists() else []
    assert len(files) <= 1
    return [json.loads(line) for line in files[0].read_text().splitlines()] if files else []


def _keys(store):
    return sorted(row.key for row in store.rows)


def test_ttl_counts_from_the_last_write(wm):
    live = " ".join(str(wm._not_expired_clause().compile(dialect=postgresql.dialect())).split())

    assert live.startswith(LIVE) and live.endswith(f"{WM}.ttl_hours) > now()")


@pytest.mark.asyncio
async def test_recall_hides_expired_rows_unless_asked(wm, table):
    table("kept"), table("rewritten", ttl=24), table("expired", ttl=24, written=NOW - timedelta(hours=25))

    live = await wm.list_working_memory(page=1, category=None, key=None, limit=25, db=table.store.session())
    every = await wm.list_working_memory(
        page=1, category=None, key=None, limit=25, include_expired=True, db=table.store.session())

    assert sorted(item["key"] for item in live["items"]) == ["kept", "rewritten"] and live["total"] == 2
    assert every["total"] == 3 and list(every) == list(live) == ["items", "total", "page", "limit", "pages"]


@pytest.mark.asyncio
async def test_cleanup_exports_each_due_row_whole_then_deletes_exactly_those(wm, table, models, caplog):
    caplog.set_level(logging.INFO, logger="aria.api.working_memory")
    table("no ttl"), table("rewritten an hour ago", ttl=24)  # created 30 days ago: the last write counts
    due = [table("due 1", ttl=24, written=NOW - timedelta(hours=25)), table("due 2", ttl=1, written=NOW - timedelta(hours=1))]
    expected = [row.to_dict() for row in due]
    store = table.store

    removed = await wm.purge_expired_working_memory()

    lines = _lines(store, "expired")
    assert removed == 2 == len(lines) and _keys(store) == ["no ttl", "rewritten an hour ago"] and store.commits == 1
    columns = {column.name for column in models.WorkingMemory.__table__.columns}
    assert all(set(line) == columns | {"exported_at", "reason"} and line["reason"] == "expired" for line in lines)
    assert [{key: line[key] for key in columns} for line in lines] == expected  # the full row, every column
    # The lock is the first statement, the rows are read under a row lock, and the file held both
    # lines when the only DELETE arrived.
    assert store.statements[0].startswith("SELECT pg_try_advisory_xact_lock(hashtext(")
    selected = [sql for sql in store.statements if sql.endswith("FOR UPDATE SKIP LOCKED")][0]
    assert f"WHERE NOT ({LIVE}" in selected and "IS DISTINCT FROM" not in selected  # no checkpoint to protect
    assert [sql.split(" WHERE ")[0] for sql in store.statements if sql.startswith("DELETE")] == [f"DELETE FROM {WM}"]
    (file_at_delete,) = store.seen_at_delete
    assert [len(text.splitlines()) for text in file_at_delete.values()] == [2]
    name = next(iter(file_at_delete))
    assert f"exported and deleted 2 rows past their TTL (exports/working_memory/{name})" in caplog.text


@pytest.mark.asyncio
async def test_nothing_is_deleted_when_the_export_cannot_be_written(wm, table, tmp_path):
    row = table("due", ttl=1, written=NOW - timedelta(hours=2))
    store = table.store
    (tmp_path / "exports").write_text("a file where the folder should be")

    with pytest.raises(OSError):
        await wm.purge_expired_working_memory()
    with pytest.raises(HTTPException) as refused:  # the route behind working_memory__forget
        await wm.delete_working_memory(str(row.id), db=store.session())

    assert refused.value.status_code == 500 and refused.value.detail.startswith("Nothing was deleted")
    assert _keys(store) == ["due"] and store.commits == 0
    assert not any(sql.startswith("DELETE") for sql in store.statements)


@pytest.mark.asyncio
async def test_export_that_would_leave_the_storage_root_deletes_nothing(wm, table, tmp_path):
    table("due", ttl=1, written=NOW - timedelta(hours=2))
    outside = tmp_path.parent / f"{tmp_path.name}-outside"
    outside.mkdir()
    (tmp_path / "exports").mkdir()
    (tmp_path / "exports" / "working_memory").symlink_to(outside, target_is_directory=True)

    with pytest.raises(OSError, match="outside the storage root"):
        await wm.purge_expired_working_memory()

    assert _keys(table.store) == ["due"] and table.store.commits == 0 and not list(outside.iterdir())


@pytest.mark.asyncio
async def test_only_one_cleanup_runs_at_a_time_and_the_other_says_it_skipped(wm, table, caplog):
    caplog.set_level(logging.INFO, logger="aria.api.working_memory")
    for number in range(5):
        table(f"due {number}", ttl=1, written=NOW - timedelta(hours=2))
    store = table.store

    results = await asyncio.gather(wm.purge_expired_working_memory(), wm.purge_expired_working_memory())

    assert sorted(results, key=str) == [5, None]  # one ran, one skipped
    assert len(_lines(store, "expired")) == 5 and store.commits == 1 and store.rows == []
    assert sum(sql.startswith("DELETE") for sql in store.statements) == 1
    assert "Working-memory clean-up skipped: another clean-up holds the lock" in caplog.text
    assert store.lock_holder is None  # released with the transaction: the next run gets it
    assert await wm.purge_expired_working_memory() == 0


@pytest.mark.asyncio
async def test_dashboard_cleanup_answers_409_while_another_cleanup_runs(wm, table):
    table("due", ttl=1, written=NOW - timedelta(hours=2))
    store = table.store
    store.lock_holder = object()  # another clean-up is in its transaction

    with pytest.raises(HTTPException) as busy:
        await wm.cleanup_working_memory(wm.CleanupRequest(), db=store.session())

    assert busy.value.status_code == 409 and "nothing was deleted" in busy.value.detail
    assert _keys(store) == ["due"] and store.commits == 0 and not store.exports.exists()


@pytest.mark.asyncio
async def test_delete_that_does_not_match_the_export_is_not_committed(wm, table):
    first, _ = table("due 1", ttl=1, written=NOW - timedelta(hours=2)), table("due 2", ttl=1, written=NOW - timedelta(hours=2))
    table.store.unfound.add(first.id)  # the database deletes one row of the two that were written

    with pytest.raises(RuntimeError, match="not the rows exported"):
        await wm.purge_expired_working_memory()

    assert table.store.commits == 0  # the session ends without a commit: the transaction is rolled back


@pytest.mark.asyncio
async def test_checkpoint_keeps_a_copy_and_restore_returns_its_values(wm, table):
    row, other = table("plan"), table("note", ttl=48)
    table("expired", ttl=1, written=NOW - timedelta(hours=2))
    store, written = table.store, row.updated_at

    made = await wm.create_checkpoint(db=store.session())
    row.value = "rewritten after the checkpoint"
    restored = await wm.get_latest_checkpoint(db=store.session())

    assert list(made) == ["checkpoint_id", "items_checkpointed", "created_at"] and made["items_checkpointed"] == 2
    assert row.updated_at == written and row.checkpoint_id == other.checkpoint_id == made["checkpoint_id"]
    assert list(restored) == ["checkpoint_id", "items", "count"] and restored["checkpoint_id"] == made["checkpoint_id"]
    assert restored["count"] == 2 and {item["key"]: item["value"] for item in restored["items"]} == {
        "plan": "value of plan", "note": "value of note",
    }
    assert all(item["checkpoint_id"] == made["checkpoint_id"] for item in restored["items"])


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["a stamp made before copies were kept", "a copy"])
async def test_restoring_the_newest_checkpoint_returns_as_many_rows_after_a_cleanup_as_before(wm, table, kind):
    store, long_ago = table.store, NOW - timedelta(days=3)
    table("old stamp, due", ttl=24, written=long_ago, checkpoint=OLD_STAMP)
    table("never stamped, due", ttl=24, written=long_ago)
    if kind == "a copy":
        for key in ("a", "b", "c"):
            table(key, ttl=24)
        await wm.create_checkpoint(db=store.session())
        for row in store.rows:  # three days pass: every row is past its TTL
            row.updated_at = long_ago
    else:
        table("a", checkpoint=NEWEST_STAMP), table("b", ttl=24, written=long_ago, checkpoint=NEWEST_STAMP)
        table("c", ttl=1, written=long_ago, checkpoint=NEWEST_STAMP)

    before = await wm.get_latest_checkpoint(db=store.session())
    removed = await wm.purge_expired_working_memory()
    after = await wm.get_latest_checkpoint(db=store.session())

    assert before["count"] == 3 and after == before
    assert removed == (5 if kind == "a copy" else 2) == len(_lines(store, "expired"))
    if kind != "a copy":  # its rows stay; only the others were due
        assert _keys(store) == ["a", "b", "c"]
        assert any(f"{WM}.checkpoint_id IS DISTINCT FROM" in sql and sql.endswith("SKIP LOCKED") for sql in store.statements)


@pytest.mark.asyncio
async def test_newer_checkpoint_with_a_copy_ends_the_protection_of_an_older_stamp(wm, table):
    store = table.store
    table("stamped then expired", ttl=24, written=NOW - timedelta(days=3), checkpoint=NEWEST_STAMP)
    table("live")

    made = await wm.create_checkpoint(db=store.session())  # of the one live row
    removed = await wm.purge_expired_working_memory()
    restored = await wm.get_latest_checkpoint(db=store.session())

    assert made["checkpoint_id"] > NEWEST_STAMP and removed == 1 and _keys(store) == ["live"]
    assert _lines(store, "expired")[0]["checkpoint_id"] == NEWEST_STAMP  # the line keeps what it belonged to
    assert (restored["checkpoint_id"], restored["count"]) == (made["checkpoint_id"], 1)


@pytest.mark.asyncio
async def test_checkpoint_copies_beyond_the_newest_kept_are_exported_then_removed(wm, table, models, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="aria.api.working_memory")
    monkeypatch.setattr(wm, "WORKING_MEMORY_CHECKPOINTS_KEPT", 3)
    store = table.store
    store.copies = [
        models.WorkingMemoryCheckpoint(id=f"ckpt-2026121{day}T080000-aaaaaa", created_at=NOW, rows=[{"key": f"day {day}"}])
        for day in range(1, 6)
    ]

    assert await wm.purge_expired_working_memory() == 0  # no row was due

    assert [copy.id[5:13] for copy in store.copies] == ["20261213", "20261214", "20261215"]
    lines = sorted(_lines(store, "checkpoint"), key=lambda line: line["id"])
    assert [(line["id"][5:13], line["rows"], line["reason"]) for line in lines] == [
        ("20261211", [{"key": "day 1"}], "checkpoint"), ("20261212", [{"key": "day 2"}], "checkpoint"),
    ]
    assert all(set(line) == {"id", "created_at", "rows", "exported_at", "reason"} for line in lines)
    assert [len(text.splitlines()) for text in store.seen_at_delete[0].values()] == [2]
    assert "exported and deleted 2 checkpoint copies beyond the newest 3" in caplog.text


@pytest.mark.asyncio
async def test_forget_and_the_dashboard_cleanup_export_before_they_delete(wm, table):
    store = table.store
    forgotten = table("to forget")
    table("test 1", category="test"), table("test 2", category="test"), table("kept")
    table("protected", ttl=1, written=NOW - timedelta(days=1), checkpoint=NEWEST_STAMP)
    table("due", ttl=1, written=NOW - timedelta(days=1))

    answer = await wm.delete_working_memory(str(forgotten.id), db=store.session())
    assert answer == {"deleted": True, "id": str(forgotten.id)}
    assert [line["key"] for line in _lines(store, "forgotten")] == ["to forget"]

    by_category = wm.CleanupRequest(category="test", delete_expired=False)
    assert await wm.cleanup_working_memory(by_category, db=store.session()) == {"matched": 2, "deleted": 2, "dry_run": False}
    assert sorted(line["key"] for line in _lines(store, "cleanup")) == ["test 1", "test 2"]

    dry = await wm.cleanup_working_memory(wm.CleanupRequest(dry_run=True), db=store.session())
    assert dry == {"matched": 1, "deleted": 0, "dry_run": True} and _lines(store, "expired") == []
    assert await wm.cleanup_working_memory(wm.CleanupRequest(), db=store.session()) == {"matched": 1, "deleted": 1, "dry_run": False}
    assert [line["key"] for line in _lines(store, "expired")] == ["due"]
    assert _keys(store) == ["kept", "protected"]  # the newest checkpoint is a stamp: its row stays
    # Each DELETE found its rows in a file first.
    assert [sum(len(text.splitlines()) for text in files.values()) for files in store.seen_at_delete] == [1, 3, 4]


def test_one_statement_deletes_rows_and_it_stands_after_the_export(wm):
    import inspect

    source = inspect.getsource(wm)
    helper = inspect.getsource(wm._export_then_delete)

    assert len(re.findall(r"(?<![.\w])delete\(", source)) == 1 and ".delete(item" not in source
    assert "await db.delete(" not in source and "delete(model).where(model.id.in_(written))" in helper
    assert helper.index("_append_lines(") < helper.index("delete(model)")
    writer = inspect.getsource(wm._append_lines)
    assert writer.index(".write(") < writer.index("handle.flush()") < writer.index("os.fsync(")


def test_torn_line_of_an_earlier_failure_does_not_join_the_next_export(wm, table, tmp_path):
    table.store.exports.mkdir(parents=True)
    (table.store.exports / "expired-2026-12-18.jsonl").write_text('{"id": "1"}\n{"id": "2", "cut sh')

    wm._append_lines("exports/working_memory/expired-2026-12-18.jsonl", ['{"id": "3"}\n'])

    lines = (table.store.exports / "expired-2026-12-18.jsonl").read_text().splitlines()
    assert lines == ['{"id": "1"}', '{"id": "2", "cut sh', '{"id": "3"}']


@pytest.mark.asyncio
async def test_first_cleanup_runs_one_period_after_the_start_and_a_failure_does_not_end_the_loop(wm, monkeypatch, caplog):
    events = []

    async def sleep(seconds):
        events.append(f"sleep {seconds}")
        if events.count(f"sleep {seconds}") == 3:
            raise asyncio.CancelledError  # the API stops

    async def purge():
        events.append("clean-up")
        if events.count("clean-up") == 1:
            raise RuntimeError("database is away\nDETAIL: a stored value")

    monkeypatch.setattr(wm.asyncio, "sleep", sleep)
    monkeypatch.setattr(wm, "purge_expired_working_memory", purge)

    await wm.working_memory_cleanup_loop(interval_seconds=3600)
    await wm.working_memory_cleanup_loop(interval_seconds=0)  # switched off: neither sleeps nor cleans

    assert events == ["sleep 3600", "clean-up", "sleep 3600", "clean-up", "sleep 3600"]
    assert "clean-up failed, the rows stay for the next run: RuntimeError: database is away" in caplog.text
    assert "a stored value" not in caplog.text and "switched off" in caplog.text


def test_settings_have_the_decided_defaults():
    import config

    assert config.WORKING_MEMORY_CLEANUP_INTERVAL_SECONDS == 3600 and config.WORKING_MEMORY_CHECKPOINTS_KEPT == 20
