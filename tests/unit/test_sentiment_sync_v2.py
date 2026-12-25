"""Offline worker control-flow tests; these do not validate PostgreSQL semantics."""
import asyncio
import importlib
from pathlib import Path
import re
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy.dialects import postgresql


@pytest.fixture
def scorer(monkeypatch):
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.delitem(sys.modules, "sentiment_autoscorer", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    monkeypatch.delenv("SENTIMENT_ENGINE_SYNC_V2", raising=False)
    return importlib.import_module("sentiment_autoscorer")


class _Result:
    def __init__(self, rows=()):
        self.rows = list(rows)

    def one(self):
        return self.rows[0]

    def first(self):
        return self.rows[0] if self.rows else None

    def all(self):
        return self.rows


class _QueueDb:
    def __init__(self, items=(), *, ready=True, can_update=True, locked=()):
        self.items = list(items)
        self.ready = ready
        self.can_update = can_update
        self.locked = set(locked)
        self.inserted = {}
        self.deleted = []
        self.deferred = []
        self.commits = 0
        self.sentences = []

    async def execute(self, statement, params=None):
        sql = " ".join(str(statement.compile(dialect=postgresql.dialect())).split())
        self.sentences.append(sql)
        if "to_regclass(" in sql:
            return _Result([(self.ready, self.can_update)])
        if sql.startswith("SELECT message_id, session_id FROM aria_engine.sentiment_sync_queue"):
            return _Result([(m.id, m.session_id) for m in self.items[:params["limit"]]])
        if sql.startswith("UPDATE aria_engine.sentiment_sync_queue"):
            mid = params["message_id"]
            self.deferred.append(mid)
            self.items.sort(key=lambda m: m.id == mid)
            return _Result()
        if sql.startswith("DELETE FROM aria_engine.sentiment_sync_queue"):
            mid = params["message_id"]
            self.deleted.append(mid)
            self.items = [m for m in self.items if m.id != mid]
            return _Result()
        if "FROM aria_engine.chat_sessions " in sql:
            item = self._current()
            return _Result([] if item.id in self.locked else [
                ("interactive", {}, item.privacy, item.sensitivity)
            ])
        if "FROM aria_engine.chat_messages " in sql:
            return _Result([self._current()])
        raise AssertionError(f"unexpected fake SQL: {sql}")

    def _current(self):
        # Queue rows are processed in the recorded order; deleted/deferred rows leave its front.
        return self.items[0]

    async def scalar(self, statement, params=None):
        sql = " ".join(str(statement.compile(dialect=postgresql.dialect())).split())
        if sql.startswith("INSERT INTO aria_data.session_messages"):
            mid = params["message_id"]
            if mid in self.inserted:
                return None
            self.inserted[mid] = params
            return mid
        if "FROM aria_data.session_messages" in sql:
            return None
        if "FROM aria_engine.chat_sessions" in sql:
            return self._current().session_id
        raise AssertionError(f"unexpected fake scalar SQL: {sql}")

    async def commit(self):
        self.commits += 1


def _message(session_id, *, privacy="normal", sensitivity="personal"):
    return SimpleNamespace(
        id=uuid.uuid4(), session_id=session_id, privacy=privacy, sensitivity=sensitivity,
        agent_id="test", role="user", content="Repeated synthetic message text",
        model=None, tokens_input=None, tokens_output=None, created_at=None,
    )


@pytest.mark.parametrize("ready,can_update", [(False, True), (True, False)])
def test_missing_migration_or_queue_privilege_fails_before_queue_read(scorer, ready, can_update):
    db = _QueueDb(ready=ready, can_update=can_update)
    with pytest.raises(RuntimeError):
        asyncio.run(scorer._sync_engine_queue(db))
    assert len(db.sentences) == 1
    assert db.commits == 0
    assert scorer._ENGINE_SYNC_V2 == "0"


def test_distinct_repeated_text_burst_and_retry_use_source_identity(scorer):
    first, second = uuid.uuid4(), uuid.uuid4()
    messages = [_message(first), _message(first), _message(second)]
    messages += [_message(first) for _ in range(230)]
    db = _QueueDb(messages)
    while db.items:
        asyncio.run(scorer._sync_engine_queue(db))
    assert set(db.inserted) == {m.id for m in messages}
    assert len(db.inserted) == 233
    assert len(db.deleted) == 233
    assert db.commits >= 2
    db.items.append(messages[0])
    assert asyncio.run(scorer._sync_engine_queue(db)) == 0
    assert len(db.inserted) == 233


def test_contended_item_is_deferred_and_private_content_not_copied(scorer):
    blocked = _message(uuid.uuid4())
    private = _message(uuid.uuid4(), privacy="private")
    at_home = _message(uuid.uuid4(), sensitivity="home")
    normal = _message(uuid.uuid4())
    db = _QueueDb([blocked, private, at_home, normal], locked={blocked.id})
    assert asyncio.run(scorer._sync_engine_queue(db)) == 1
    assert db.deferred == [blocked.id]
    assert {private.id, at_home.id} <= set(db.deleted)
    assert set(db.inserted) == {normal.id}
    assert [item.id for item in db.items] == [blocked.id]


def test_preparation_source_keeps_legacy_constraint_and_installs_no_trigger():
    script = (Path(__file__).resolve().parents[2] / "scripts/sentiment_sync_v2.sql").read_text()
    sql = re.sub(r"--[^\n]*", "", script).lower()
    assert r"\if :{?prepare}" in sql
    assert "uq_session_message_ext_role_hash" in sql
    assert "unique (external_session_id, role, content_hash)" in sql
    assert not re.search(r"\b(drop|truncate|delete|update|insert)\b", sql)
    assert not re.search(r"\b(create|alter)\s+(?:or\s+replace\s+)?(?:constraint|trigger|function)\b", sql)


def test_cutover_source_satisfies_worker_readiness_contract():
    sql = (Path(__file__).resolve().parents[2] / "scripts/sentiment_sync_v2_cutover.sql").read_text().lower()
    worker = (Path(__file__).resolve().parents[2] / "src/api/sentiment_autoscorer.py").read_text().lower()

    for required in (
        "cutover=1",
        "legacy_scorer_drained=1",
        "lock table aria_engine.chat_messages in share row exclusive mode",
        "lock table aria_data.session_messages in access exclusive mode",
        "sentiment queue has an unexpected definition",
        "uq_session_message_legacy_hash",
        "uq_session_message_engine_source",
        "drop constraint if exists uq_session_message_ext_role_hash",
        "legacy_constraint is null",
        "execute 'create trigger enqueue_sentiment_message",
        "create trigger enqueue_sentiment_message",
        "after insert on aria_engine.chat_messages",
        "security definer",
        "revoke all on function aria_engine.enqueue_sentiment_message() from public",
        "commit;",
    ):
        assert required in sql

    assert "uq_session_message_ext_role_hash" in worker
    assert "enqueue_sentiment_message" in worker
    assert "uq_session_message_legacy_hash" in worker
    assert "uq_session_message_engine_source" in worker
    assert "indexrelid not in (" not in sql
