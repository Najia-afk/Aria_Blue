"""Package 16-D: the operator clean-up commands are dry runs unless told, and export before they delete.

The commands run against rows held in memory: every statement they send is compiled for
PostgreSQL and answered from those rows, so a test sees what would be written, deleted and kept.
"""
import json
import re
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from sqlalchemy.dialects import postgresql

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
LABEL = "Action: goal_work | Skill: heartbeat"


def _answer(rows=(), scalar=None):
    result = MagicMock()
    result.scalars.return_value.all.return_value = list(rows)
    result.all.return_value = list(rows)
    result.scalar.return_value = scalar
    return result


class _Store:
    """The tables a command reads and its lock. ``session`` stands where AsyncSessionLocal stands."""

    def __init__(self, cc, root):
        self.cc, self.root = cc, root
        self.tables = {"semantic_memories": [], "rate_limit_windows": []}
        self.lock_free, self.commits, self.statements = True, 0, []
        self.unfound, self.wrong_pairs = set(), []
        self.deleted_before_written = []  # ids a DELETE named that no export file held yet

    def session(self):
        return _Session(self)

    def written(self) -> list[dict]:
        files = sorted((self.root / "exports").rglob("*.jsonl")) if (self.root / "exports").is_dir() else []
        return [json.loads(line) for file in files for line in file.read_text().splitlines()]

    def without_content(self, row, patterns=None) -> bool:
        return any(re.search(pattern, row.content) for pattern in patterns or self.cc.CONTENT_FREE.values())

    def copies(self) -> list[tuple]:
        groups: dict = {}
        for row in sorted(self.tables["semantic_memories"], key=lambda row: row.created_at):
            if not self.without_content(row):
                same = (row.source, row.content, row.owner_id, row.sensitivity,
                        json.dumps(self.cc.caller_metadata(row), sort_keys=True))
                groups.setdefault(same, []).append(row)
        return [(row.id, group[0].id) for group in groups.values() for row in group[1:]] + self.wrong_pairs


class _Session:
    def __init__(self, store):
        self.store = store

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def commit(self):
        self.store.commits += 1

    async def execute(self, statement, params=None):
        store = self.store
        compiled = statement.compile(dialect=postgresql.dialect())
        sql, bound = " ".join(str(compiled).split()), compiled.params
        store.statements.append(sql)
        if "pg_try_advisory_xact_lock" in sql:
            return _answer(scalar=store.lock_free)
        rows = store.tables["semantic_memories" if "semantic_memories" in sql else "rate_limit_windows"]
        ids = next((set(v) for v in bound.values() if isinstance(v, (list, tuple, set, frozenset))), None)
        limit = next((v for k, v in bound.items() if k.startswith("param_") and type(v) is int), None)
        if sql.startswith("DELETE"):
            store.deleted_before_written += sorted(str(i) for i in ids - {uuid.UUID(line["id"]) for line in store.written()})
            gone = [row for row in rows if row.id in ids and row.id not in store.unfound]
            rows[:] = [row for row in rows if row not in gone]
            return _answer(rows=[row.id for row in gone])
        if "row_number()" in sql:
            pairs = store.copies()
            if sql.startswith("SELECT count("):
                return _answer(scalar=len({kept for _, kept in pairs}) if "DISTINCT" in sql else len(pairs))
            return _answer(rows=pairs[:limit])
        patterns = [v for v in bound.values() if isinstance(v, str) and v in store.cc.CONTENT_FREE.values()]
        before = next((v for v in bound.values() if isinstance(v, datetime)), None)
        if ids is not None:
            rows = [row for row in rows if row.id in ids]
        if patterns:
            rows = [row for row in rows if store.without_content(row, patterns)]
        if before:
            rows = [row for row in rows if row.updated_at < before]
        if sql.startswith("SELECT count("):
            return _answer(scalar=len(rows))
        assert "FOR UPDATE SKIP LOCKED" in sql, f"rows are read for a delete without a lock: {sql}"
        return _answer(rows=rows[:limit])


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
def store(models, monkeypatch, tmp_path):
    import cleanup_commands as cc
    from routers import artifacts

    monkeypatch.setattr(artifacts, "ARIA_MEMORIES_PATH", tmp_path)
    monkeypatch.setattr(cc, "SemanticMemory", models.SemanticMemory)
    monkeypatch.setattr(cc, "EngineRateLimitWindow", models.EngineRateLimitWindow)
    return _Store(cc, tmp_path)


@pytest.fixture
def memory(models, store):
    """memory(text, …) adds one semantic row, each a minute younger than the one before."""
    def add(content, source="thoughts", metadata=None, **server):
        rows = store.tables["semantic_memories"]
        row = models.SemanticMemory(
            id=uuid.uuid4(), content=content, summary=content[:20], category="general", source=source,
            embedding=[0.25, -0.5, 1.0], importance=0.5, access_count=2, accessed_at=None,
            metadata_json={**(metadata or {}), "original_length": len(content), **server},
            created_at=NOW - timedelta(days=30) + timedelta(minutes=len(rows)),
        )
        rows.append(row)
        return row
    return add


def _run(store, *argv):
    return store.cc.main(list(argv), sessions=store.session)


def test_without_yes_a_command_counts_and_changes_nothing(store, memory, capsys):
    memory("the same thought"), memory("the same thought"), memory(LABEL, source="activities")

    assert _run(store, "semantic-duplicates") == 0 and _run(store, "semantic-duplicates", "--dry-run") == 0

    said = capsys.readouterr().out
    assert "DRY RUN" in said and "without content: 1 (empty 0, activity_label 1, tool_call_text 0)" in said
    assert "copies of an older row (same owner, class, source, text and caller metadata): 1 in 1 groups" in said
    assert "a run with --yes writes 2 rows to aria_memories/exports/semantic/duplicates-" in said
    assert len(store.tables["semantic_memories"]) == 3 and store.written() == [] and store.commits == 0
    assert not any(s.startswith(("DELETE", "UPDATE")) or "advisory" in s for s in store.statements)


def test_yes_writes_each_removed_row_whole_then_deletes_exactly_those(store, memory, capsys):
    kept = memory("the same thought", metadata={"thought_id": 7})
    copies = [memory("the same thought", metadata={"thought_id": 7}, embedding_model="another") for _ in range(2)]
    other_metadata = memory("the same thought", metadata={"thought_id": 8})
    other_source = memory("the same thought", source="souvenirs", metadata={"thought_id": 7})
    noise = [memory(LABEL, source="activities"), memory(LABEL, source="activities"),
             memory("[work_cycle] <tool_call>\n{\"name\": \"x\"}"), memory("  \n")]

    assert _run(store, "semantic-duplicates", "--yes", "--batch", "1") == 0

    assert store.tables["semantic_memories"] == [kept, other_metadata, other_source]
    lines = store.written()
    assert sorted(line["id"] for line in lines) == sorted(str(row.id) for row in copies + noise)
    assert store.deleted_before_written == []
    copy = next(line for line in lines if line["id"] == str(copies[0].id))
    assert copy["reason"] == "duplicate" and copy["kept_id"] == str(kept.id) and copy["exported_at"]
    assert copy["embedding"] == [0.25, -0.5, 1.0] and copy["content"] == "the same thought"
    assert copy["metadata"]["thought_id"] == 7 and copy["source"] == "thoughts" and copy["access_count"] == 2
    assert {line["reason"] for line in lines if line["id"] in {str(row.id) for row in noise}} == {"content_free"}
    assert kept.metadata_json == {"thought_id": 7, "original_length": 16, "merged_copies": 2}
    assert "merged_copies" not in other_metadata.metadata_json
    assert "then deleted: 6 rows (4 without content, 2 copies)" in capsys.readouterr().out

    memory("the same thought", metadata={"thought_id": 7})
    assert _run(store, "semantic-duplicates", "--yes") == 0
    assert kept.metadata_json["merged_copies"] == 3 and len(store.written()) == 7


def test_delete_that_is_not_the_export_is_not_committed(store, memory, capsys):
    memory("the same thought")
    store.unfound.add(memory("the same thought").id)

    assert _run(store, "semantic-duplicates", "--yes") == 1

    assert store.commits == 0 and "not committed" in capsys.readouterr().out


def test_nothing_is_deleted_when_the_file_cannot_be_written(store, memory, tmp_path):
    memory("the same thought"), memory("the same thought")
    (tmp_path / "exports").write_text("a file where the folder would be")

    assert _run(store, "semantic-duplicates", "--yes") == 1

    assert len(store.tables["semantic_memories"]) == 2 and store.commits == 0
    assert not any(s.startswith("DELETE") for s in store.statements)


def test_second_run_stops_while_the_first_holds_the_lock(store, memory, capsys):
    memory("the same thought"), memory("the same thought")
    store.lock_free = False

    assert _run(store, "semantic-duplicates", "--yes") == 1

    assert len(store.tables["semantic_memories"]) == 2 and store.written() == []
    assert "holds the lock" in capsys.readouterr().out


def test_pair_that_is_not_one_memory_when_locked_stays(store, memory):
    first, changed = memory("a thought", metadata={"goal": "a"}), memory("a thought", metadata={"goal": "b"})
    store.wrong_pairs.append((changed.id, first.id))

    assert _run(store, "semantic-duplicates", "--yes") == 0

    assert store.tables["semantic_memories"] == [first, changed] and store.written() == []
    assert "merged_copies" not in first.metadata_json


def test_different_owners_or_classes_are_not_semantic_duplicates(store, memory):
    first, other_class, other_owner = (memory("a thought") for _ in range(3))
    first.owner_id = other_class.owner_id = "one"
    first.sensitivity = other_owner.sensitivity = "internal"
    other_class.sensitivity = "personal"
    other_owner.owner_id = "two"

    assert store.copies() == []
    assert not store.cc.same_memory(first, other_class)
    assert not store.cc.same_memory(first, other_owner)


def test_copies_are_one_source_one_text_one_caller_metadata_and_the_oldest_is_kept(store):
    sql = " ".join(str(store.cc.duplicates_statement().compile(dialect=postgresql.dialect())).split())
    table = "aria_data.semantic_memories"
    group = (f"OVER (PARTITION BY {table}.source, md5({table}.content), "
             f"{table}.owner_id, {table}.sensitivity, coalesce({table}.metadata, ")
    assert sql.count(group) == 2 and sql.count(f" AS TEXT[]) ORDER BY {table}.created_at, {table}.id)") == 2
    assert "first_value(" in sql and "WHERE NOT (" in sql and "WHERE ranked.nth > " in sql
    # The route's embedding fields and migration-owned fields are excluded from caller metadata.
    route = (ROOT / "src" / "api" / "routers" / "memories.py").read_text(encoding="utf-8")
    added = route.split("metadata_json={**(metadata or {}),", 1)[1].split("},", 1)[0]
    from aria_engine.embeddings import embedding_metadata

    assert "**embedding_metadata()" in added
    route_keys = set(re.findall(r'"(\w+)":', added)) | set(embedding_metadata())
    assert route_keys == {
        "original_length", "is_fallback_embedding", "embedding_model",
        "embedding_space", "embedding_dimensions",
    }
    assert route_keys | {store.cc.MERGED_KEY} <= set(store.cc.SERVER_METADATA_KEYS)
    assert {"embedding_input_hash", "embedding_reembedded_at", "embedding_reembed_audit"} <= \
        set(store.cc.SERVER_METADATA_KEYS)


def test_a_text_without_content_is_nothing_a_bare_label_or_a_printed_tool_call(store):
    from aria_engine.seed_text import activity_record, is_tool_call_text

    def classes(text):
        return [name for name, pattern in store.cc.CONTENT_FREE.items() if re.search(pattern, text)]

    said = activity_record("goal_work", "heartbeat", {"args_preview": "goal 12"})
    assert said.startswith(LABEL) and classes(said) == [] and classes(LABEL) == ["activity_label"]
    assert classes("Action: cron_execution") == ["activity_label"] and classes("") == ["empty"]
    assert classes("Action: I reviewed the plan and chose the second option") == []
    printed = "[work_cycle] <function=api_client__get_goals>"
    assert is_tool_call_text(printed) and classes(printed) == ["tool_call_text"]
    assert classes("The answer mentions <tool_call> in passing") == []


@pytest.fixture
def window(models, store):
    def add(key, age: timedelta):
        written = datetime.now(timezone.utc) - age
        row = models.EngineRateLimitWindow(
            id=uuid.uuid4(), window_key=key, window_type="session", events=[written.isoformat()], updated_at=written,
        )
        store.tables["rate_limit_windows"].append(row)
        return row
    return add


def test_stale_rate_limit_windows_are_exported_then_removed_and_a_live_one_stays(store, window, capsys):
    from aria_engine.session_protection import WINDOW_SECONDS

    stale = [window(f"session-{n}", timedelta(seconds=WINDOW_SECONDS + 60 + n)) for n in range(3)]
    live = window("session-live", timedelta(seconds=WINDOW_SECONDS - 60))

    assert _run(store, "rate-limit-windows") == 0
    assert "stale (last written more than 60 minutes ago, so every event has passed): 3" in capsys.readouterr().out
    assert len(store.tables["rate_limit_windows"]) == 4 and store.written() == [] and store.commits == 0

    assert _run(store, "rate-limit-windows", "--yes", "--batch", "2") == 0
    assert store.tables["rate_limit_windows"] == [live] and store.deleted_before_written == []
    lines = store.written()
    assert sorted(line["id"] for line in lines) == sorted(str(row.id) for row in stale)
    assert all(line["reason"] == "stale" and line["events"] and line["window_key"] for line in lines)
    assert list((store.root / "exports" / "rate_limit").glob("stale-*.jsonl")) and store.commits == 2
    assert "then deleted: 3 rows" in capsys.readouterr().out
