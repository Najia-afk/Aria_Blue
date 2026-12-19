"""S-237: one index of her workspace files, a mark "keep" or "scratch", and an archive after a notice.

The index rows are held in memory: every statement is compiled for PostgreSQL and answered from
them. The files are real, in a temporary storage root. Nothing is ever deleted.
"""
import asyncio
import hashlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

NOW = datetime.now(timezone.utc)


class _IndexDb:
    """aria_data.artifact_index as a dict by path. Calling it stands where AsyncSessionLocal stands."""

    def __init__(self):
        self.rows, self.commits, self.lock_free, self.read_at = {}, 0, True, NOW

    def __call__(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def commit(self):
        self.commits += 1

    async def execute(self, statement, params=None):
        compiled = statement.compile(dialect=postgresql.dialect())
        sql, bound = " ".join(str(compiled).split()), compiled.params
        answer = MagicMock()
        if "pg_try_advisory_xact_lock" in sql:
            answer.scalar.return_value = self.lock_free
        elif sql.startswith("INSERT"):
            assert "mark" not in sql.split("DO UPDATE SET")[1] and "last_read_at" not in sql
            for row in params:
                self.rows[row["path"]] = {"mark": None, "last_read_at": None, **self.rows.get(row["path"], {}), **row}
        elif sql.startswith("DELETE"):
            for path in bound["path_1"]:
                del self.rows[path]
        else:
            at = bound.get("path_1")
            scope = [path for path in sorted(self.rows) if at is None or path == at or path.startswith(f"{at}/")]
            if sql.startswith("UPDATE"):
                for path in scope:
                    self.rows[path].update({"mark": bound["mark"]} if "SET mark=" in sql else {"last_read_at": self.read_at})
            elif "size_bytes" in sql:
                answer.all.return_value = [(p, self.rows[p]["size_bytes"], self.rows[p]["modified_at"]) for p in scope]
            else:
                answer.all.return_value = [
                    (p, self.rows[p]["mark"], self.rows[p]["last_read_at"]) for p in scope
                    if self.rows[p]["mark"] or self.rows[p]["last_read_at"]
                ]
        return answer


@pytest.fixture
def index(monkeypatch, tmp_path):
    # Other unit tests leave a MagicMock in place of the `db` package; these tests need the real models.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import db.models as models

    import artifact_index
    import cleanup_commands
    from routers import artifacts

    monkeypatch.setattr(artifacts, "ARIA_MEMORIES_PATH", tmp_path)
    monkeypatch.setattr(artifact_index, "ArtifactIndex", models.ArtifactIndex)
    monkeypatch.setattr(cleanup_commands, "ArtifactIndex", models.ArtifactIndex)
    return artifact_index


def _file(root, path, days_old=0, text="x"):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    when = (NOW - timedelta(days=days_old)).timestamp()
    os.utime(target, (when, when))
    return target


def _files(root):
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


def test_reconcile_makes_the_rows_equal_the_files_and_keeps_her_marks(index, tmp_path, monkeypatch):
    db, hashed = _IndexDb(), []
    monkeypatch.setattr(index, "_sha256", lambda path, real=index._sha256: hashed.append(path.name) or real(path))
    _file(tmp_path, "logs/exp/a.json", text="{}"), _file(tmp_path, "research/notes.md", text="first")
    _file(tmp_path, "research/.gitkeep"), _file(tmp_path, "HEARTBEAT.md", text="rules")

    assert asyncio.run(index.reconcile(db)) == {"files": 3, "added": 3, "changed": 0, "removed": 0}
    row = db.rows["research/notes.md"]
    assert (row["category"], row["size_bytes"], row["sha256"]) == ("research", 5, hashlib.sha256(b"first").hexdigest())
    assert row["modified_at"].tzinfo and db.rows["HEARTBEAT.md"]["category"] == "" and sorted(hashed) == [
        "HEARTBEAT.md", "a.json", "notes.md"]

    assert asyncio.run(index.set_mark(db, "research", "keep")) == {"path": "research", "mark": "keep", "files": 1}
    _file(tmp_path, "research/notes.md", text="second, longer")
    (tmp_path / "logs" / "exp" / "a.json").unlink()
    del hashed[:]

    assert asyncio.run(index.reconcile(db)) == {"files": 2, "added": 0, "changed": 1, "removed": 1}
    assert hashed == ["notes.md"] and sorted(db.rows) == ["HEARTBEAT.md", "research/notes.md"]
    assert db.rows["research/notes.md"]["mark"] == "keep" and db.rows["research/notes.md"]["size_bytes"] == 14
    assert db.rows["HEARTBEAT.md"]["mark"] is None


def test_mark_names_a_file_or_a_folder_that_is_there_and_one_of_two_marks(index, tmp_path):
    db = _IndexDb()
    _file(tmp_path, "logs/exp/a.json"), _file(tmp_path, "logs/exp/b.json"), _file(tmp_path, "logs/expanded/c.json")

    assert asyncio.run(index.set_mark(db, "logs/exp", "scratch"))["files"] == 2
    assert asyncio.run(index.set_mark(db, "logs/exp/a.json", "keep"))["files"] == 1
    assert {path: row["mark"] for path, row in db.rows.items()} == {"logs/exp/a.json": "keep", "logs/exp/b.json": "scratch"}
    with pytest.raises(LookupError):
        asyncio.run(index.set_mark(db, "logs/none", "keep"))
    with pytest.raises(ValueError):
        asyncio.run(index.set_mark(db, "logs/exp", "delete"))


def test_artifact_routes_tell_the_index_after_they_answer_and_never_fail_on_it(index, tmp_path, monkeypatch):
    from routers import artifacts

    told = []

    async def note(path, read=False):
        told.append((path, read))
        raise RuntimeError("the index is away")

    app = FastAPI()
    app.include_router(artifacts.router)
    client = TestClient(app, raise_server_exceptions=False)
    monkeypatch.setattr(index, "note", note)

    wrote = client.post("/artifacts", json={"category": "plans", "filename": "next.md", "content": "a plan"})
    assert wrote.status_code == 200 and client.get("/artifacts/plans/next.md").json()["content"] == "a plan"
    assert client.delete("/artifacts/plans/next.md").json()["success"] is True
    assert told == [("plans/next.md", False), ("plans/next.md", True), ("plans/next.md", False)]

    def away():
        raise ConnectionError("no database")

    monkeypatch.undo()
    monkeypatch.setattr("db.session.AsyncSessionLocal", away)
    assert asyncio.run(index.note("plans/next.md", read=True)) is None


@pytest.fixture
def workspace(index, tmp_path):
    """Sixty-day-old folders: what may move, and every reason a folder stays."""
    db = _IndexDb()
    for path in ("logs/old/a.json", "logs/old/deep/b.json", "logs/fresh/a.json", "logs/kept/a.json",
                 "logs/kept/b.json", "logs/read/a.json", "logs/loose.json", "logs/held/a.json", "logs/held/.gitkeep",
                 "research/old/a.md", "plans/draft/a.md", "archive/2020-01/logs/x/a.json"):
        _file(tmp_path, path, days_old=60)
    _file(tmp_path, "logs/fresh/b.json", days_old=1)
    asyncio.run(index.reconcile(db))
    asyncio.run(index.set_mark(db, "logs/kept/a.json", "keep"))
    asyncio.run(index.set_mark(db, "plans/draft", "scratch"))
    db.rows["logs/read/a.json"]["last_read_at"] = NOW - timedelta(days=2)
    return db


def test_archive_moves_only_untouched_scratch_folders_and_only_after_their_notice(index, workspace, tmp_path, capsys):
    import cleanup_commands as cc

    before = _files(tmp_path)
    notices = tmp_path / "archive" / "notices"

    assert cc.main(["archive-artifacts"], sessions=workspace) == 0
    said = capsys.readouterr().out
    assert "DRY RUN" in said and "a run with --yes announces" in said and "2 folders, 3 files" in said
    assert _files(tmp_path) == before and workspace.commits == 0

    first = asyncio.run(cc.archive_artifacts(workspace, True, now=NOW))
    assert [f["path"] for f in first["announce"]] == ["logs/old", "plans/draft"] and first["move"] == []
    told = [json.loads(line) for file in notices.glob("notice-*.jsonl") for line in file.read_text().splitlines()]
    assert [(line["path"], line["files"]) for line in told] == [("logs/old", 2), ("plans/draft", 1)]
    assert told[0]["to_keep_it"] == "api_client__mark_artifact(path='logs/old', mark='keep')" and told[0]["moves_on_or_after"]
    assert [p for p in _files(tmp_path) if not p.startswith("archive/notices/")] == before

    soon = asyncio.run(cc.archive_artifacts(workspace, True, now=NOW + timedelta(days=1)))
    assert [f["path"] for f in soon["waiting"]] == ["logs/old", "plans/draft"] and soon["move"] == soon["announce"] == []

    _file(tmp_path, "plans/draft/a.md", days_old=-2)  # she writes it two days after the notice
    later = NOW + timedelta(days=cc.ARTIFACT_ARCHIVE_NOTICE_DAYS + 1)
    done = asyncio.run(cc.archive_artifacts(workspace, True, now=later))
    month = f"archive/{later:%Y-%m}"
    assert [(f["path"], f["to"]) for f in done["move"]] == [("logs/old", f"{month}/logs/old")]
    assert not (tmp_path / "logs" / "old").exists() and (tmp_path / month / "logs/old/deep/b.json").read_text() == "x"
    moved = {p.replace(f"{month}/", "") if p.startswith(month) else p for p in _files(tmp_path)}
    assert {p for p in moved if not p.startswith("archive/notices/")} == set(before)
    record = [json.loads(line) for file in notices.glob("moved-*.jsonl") for line in file.read_text().splitlines()]
    assert [(line["from"], line["to"], line["files"]) for line in record] == [("logs/old", f"{month}/logs/old", 2)]
    assert f"{month}/logs/old/a.json" in workspace.rows and "logs/old/a.json" not in workspace.rows

    again = asyncio.run(cc.archive_artifacts(workspace, True, now=NOW + timedelta(days=45)))
    # Written after its notice, the draft gets a new one; by now the read and the fresh folder are idle too.
    assert [f["path"] for f in again["announce"]] == ["logs/fresh", "logs/read", "plans/draft"] and again["move"] == []
    assert (tmp_path / "plans" / "draft" / "a.md").exists()


def test_archive_stops_while_another_run_holds_the_lock(index, workspace, tmp_path):
    import cleanup_commands as cc

    before, workspace.lock_free = _files(tmp_path), False
    assert cc.main(["archive-artifacts", "--yes"], sessions=workspace) == 1
    assert _files(tmp_path) == before
