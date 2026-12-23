"""Order in aria_memories/: the folder of a ticket, the archive and its undo, the clean-up, the one-time migration.

The files are real, below a temporary root. No database: what it knows is given, and the statements that
ask for it are compiled for PostgreSQL and answered by the table they read.
"""
import asyncio
import importlib.util
import json
import os
import re
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import yaml
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from aria_models import workspace_files as files

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)


def _file(root, path, text="x", days=0):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    when = (NOW - timedelta(days=days)).timestamp()
    os.utime(target, (when, when))
    return target


def _tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.fixture
def root(tmp_path):
    storage = tmp_path / "mem"
    storage.mkdir()
    return storage


@pytest.fixture
def client(root, monkeypatch):
    import ticket_folders
    from routers import artifacts

    async def folder_of(ticket_id, request, storage):
        titles = {"goal-1a2b3c4d": "The next vote, explained: \u00e9t\u00e9 / ../../etc"}
        if ticket_id not in titles:
            raise HTTPException(404, "No ticket or goal")
        return files.ticket_folder(ticket_id, titles[ticket_id], files.ticket_folders(storage))

    async def marked(path):
        return path == "research/marked.md"

    monkeypatch.setattr(artifacts, "ARIA_MEMORIES_PATH", root)
    monkeypatch.setattr(artifacts, "_index_later", lambda *a, **k: None)
    monkeypatch.setattr(artifacts, "_marked_keep", marked)
    monkeypatch.setattr(ticket_folders, "folder_of", folder_of)
    app = FastAPI()
    app.include_router(artifacts.router)
    return TestClient(app)


# ── One folder per ticket ────────────────────────────────────────────────────

def test_a_ticket_id_puts_the_file_into_the_folder_of_the_ticket_and_needs_no_category(client, root):
    written = client.post("/artifacts", json={"ticket_id": "goal-1a2b3c4d", "filename": "result.md", "content": "# R"}).json()
    folder = "tickets/goal-1a2b3c4d-the-next-vote-explained-ete-etc"
    assert (written["path"], written["category"]) == (f"{folder}/result.md", "tickets")
    # A category beside it, a subfolder, or the returned path given again: the same folder.
    for body, path in (({"category": "logs", "subfolder": "notes", "filename": "a.md"}, f"{folder}/notes/a.md"),
                       ({"filename": f"{folder}/b.md"}, f"{folder}/b.md")):
        assert client.post("/artifacts", json={"ticket_id": "goal-1a2b3c4d", "content": "x", **body}).json()["path"] == path
    before = _tree(root)
    for bad in ({"filename": "../../x.md"}, {"filename": "x.md", "subfolder": "../logs"}, {"filename": "/etc/x.md"}):
        assert client.post("/artifacts", json={"ticket_id": "goal-1a2b3c4d", "content": "x", **bad}).status_code == 400
    assert client.post("/artifacts", json={"ticket_id": "goal-none", "filename": "x.md", "content": "x"}).status_code == 404
    assert _tree(root) == before
    assert client.post("/artifacts", json={"category": "research", "filename": "n.md", "content": "x"}).json()["path"] == "research/n.md"


@pytest.mark.parametrize("ticket_id", ["../../etc/passwd", "a/b", "..", "x\x00y", "%2e%2e", "\u00fc", " ", "a" * 100])
def test_an_unsafe_ticket_id_gives_a_plain_folder_name_of_its_own(ticket_id):
    name = files.ticket_folder_name(ticket_id, "../" + "long title " * 20)
    assert re.fullmatch(r"[A-Za-z0-9_-]{1,120}", name)
    assert files.ticket_prefix(ticket_id) != files.ticket_prefix(ticket_id + "!")


def test_a_ticket_keeps_its_folder_when_its_title_changes_and_never_takes_another_ones():
    there = ["goal-1-2-other", "goal-1-old-title"]
    assert files.ticket_folder("goal-1", "New title", there, ["goal-1", "goal-1-2"]) == "goal-1-old-title"
    assert files.ticket_folder("goal-1", "New title", there[:1], ["goal-1-2"]) == "goal-1-new-title"
    assert files.ticket_folder("goal-1-2", "x", there) == "goal-1-2-other"


# ── Archive and undo ─────────────────────────────────────────────────────────

def test_archive_moves_a_file_the_old_path_says_where_and_undo_brings_it_back(client, root):
    _file(root, "work/notes/a.md", "what I tried")
    _file(root, "other/a.md", "same name elsewhere")
    named = {"category": "work", "filename": "notes/a.md"}
    done = client.post("/artifacts/archive", json={**named, "reason": "in knowledge/a.md"}).json()
    assert re.fullmatch(r"archive/\d{4}-\d{2}/work/notes/a\.md", done["path"]) and not (root / "work/notes").exists()

    old = client.get("/artifacts/work/notes/a.md").json()
    assert (old["content"], old["path"], old["resolved_from"]) == ("what I tried", done["path"], "work/notes/a.md")
    assert old["moved"]["to"] == done["path"] and old["moved"]["reason"] == "in knowledge/a.md"

    assert client.post("/artifacts/archive", json={**named, "undo": True}).json()["path"] == "work/notes/a.md"
    back = client.get("/artifacts/work/notes/a.md").json()
    assert back["content"] == "what I tried" and "moved" not in back
    assert client.post("/artifacts/archive", json={**named, "undo": True}).status_code == 404
    # Written again after it was archived: the undo overwrites nothing, and a second archive gets its own place.
    first = client.post("/artifacts/archive", json=named).json()["path"]
    _file(root, "work/notes/a.md", "new")
    assert client.post("/artifacts/archive", json={**named, "undo": True}).status_code == 409
    second = client.post("/artifacts/archive", json=named).json()["path"]
    assert first != second and (root / first).read_text() == "what I tried" and (root / second).read_text() == "new"


@pytest.mark.parametrize("path, status", [
    ("memory/HEARTBEAT.md", 403), ("archive/moves.jsonl", 403), ("archive/2026-01/x.md", 400), ("research/marked.md", 409),
    ("letters/to-a-friend.md", 409), ("memory/diary_2026-02-22.md", 409), ("memory/identity_aria_v1.md", 409),
    ("rpg/characters/a.yaml", 409), ("tickets/goal-1/result.md", 409), ("memory/context.json", 409),
    ("deep/patterns/patterns_1.json", 409), ("research/none.md", 404), ("research/link.md", 404),
])
def test_what_is_not_a_working_file_is_not_archived(client, root, path, status):
    if "none" not in path and "link" not in path:
        _file(root, path)
    (root / "research").mkdir(exist_ok=True)
    (root / "research/link.md").symlink_to(_file(root, "knowledge/real.md"))
    before = _tree(root)
    category, _, name = path.partition("/")
    assert client.post("/artifacts/archive", json={"category": category, "filename": name}).status_code == status
    assert _tree(root) == before


def test_the_operators_name_protects_a_file_and_only_the_server_writes_the_record(client, monkeypatch):
    monkeypatch.setenv("ARIA_OPERATOR_NAME", "Robin")
    files._kept_globs.cache_clear()
    try:
        assert files.is_kept("research/for_robin_2026.md") and not files.is_kept("research/for_nobody.md")
    finally:
        files._kept_globs.cache_clear()
    forged = {"category": "archive", "filename": "moves.jsonl", "content": "{}", "mode": "append"}
    assert client.post("/artifacts", json=forged).status_code == 403


# ── The clean-up ─────────────────────────────────────────────────────────────

def _run(root, monkeypatch, act, texts=(), keep=(), **more):
    import workspace_retention
    from routers import artifacts

    async def known(db, storage):
        return {"tickets": [{"text": text} for text in texts], "keep": list(keep),
                "experiments": [{"open": True, "text": "see summary_0101.json"}, {"open": False, "text": "beat_000003.json"}]}

    async def lock(db, name):
        return True

    import cleanup_commands
    for name in list(sys.modules):
        if name == "db.models" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.setattr(workspace_retention, "delete", MagicMock())
    monkeypatch.setattr(artifacts, "ARIA_MEMORIES_PATH", root)
    monkeypatch.setattr(workspace_retention, "known", known)
    monkeypatch.setattr(cleanup_commands, "_lock", lock)
    return asyncio.run(workspace_retention.run(lambda: _Db({}), act, now=NOW, **more))


class _Db:
    """A session that answers each SELECT by the first table its columns name."""

    def __init__(self, tables):
        self.tables = tables

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def commit(self):
        pass

    async def execute(self, statement):
        answer = MagicMock()
        if self.tables:
            sql = str(statement.compile(dialect=postgresql.dialect()))
            rows = self.tables.get(re.search(r"FROM aria_data\.(\w+)", sql)[1], [])
            answer.all.return_value = answer.scalars.return_value.all.return_value = rows
        return answer


def test_the_clean_up_removes_old_machine_files_and_nothing_that_is_named_marked_or_protected(root, monkeypatch, tmp_path):
    old = ["logs/work_cycle_2026-12-01_0100.json", "logs/EXP-1/work_cycle_2026-12-01_0200.json", "surface/beat_000003.json",
           "medium/2026-12-01/summary_0900.json", "knowledge/consolidations/consolidation_20261201_0100.json"]
    kept = ["logs/work_cycle_2026-12-01_0300.json", "logs/work_cycle_2026-12-01_0400.json",  # a ticket; a mark
            "medium/2026-12-02/summary_0101.json",                                          # an open experiment
            "logs/work_cycle_audit_2026-12-01.json", "logs/security_scan_2026-12-01.json", "knowledge/what_i_know.md",
            "memory/diary_2026-02-22.md", "letters/work_cycle_2026-01-01_0000.json", "rpg/a.yaml", "HEARTBEAT.md"]
    for path in (*old, *kept):
        _file(root, path, days=30)
    _file(root, "logs/work_cycle_2026-12-20_0100.json", days=2)
    outside = _file(tmp_path, "outside/work_cycle_2026-12-01_0100.json", days=30)
    (root / "logs/linked").symlink_to(outside.parent)
    (root / "logs/work_cycle_2026-11-01_0000.json").symlink_to(outside)
    named = {"texts": ["evidence: aria_memories/logs/work_cycle_2026-12-01_0300.json."],
             "keep": ["logs/work_cycle_2026-12-01_0400.json"]}

    before = _tree(root)
    plan = _run(root, monkeypatch, act=False, **named)
    assert sorted(file["path"] for file in plan["files"]) == sorted(old) and plan["named"] == 3
    assert _tree(root) == before and "removed" not in plan
    assert _run(root, monkeypatch, act=True, batch=2, **named)["left_for_later"] == 3   # bounded
    _run(root, monkeypatch, act=True, **named)
    left = _tree(root)
    assert not set(old) & set(left) and {*kept, "logs/work_cycle_2026-12-20_0100.json"} <= set(left)
    assert outside.exists() and not (root / "medium/2026-12-01").exists() and (root / "surface").is_dir()


def test_an_archived_working_file_goes_after_its_period_and_a_moved_or_unrecorded_one_never(root, monkeypatch, client):
    for path in ("work/a.md", "work/named.md", "research/plan.md"):
        _file(root, path)
    long_ago = NOW - timedelta(days=100)
    gone = files.to_archive(root, "work/a.md", "memory", None, long_ago)["to"]
    named = files.to_archive(root, "work/named.md", "memory", None, long_ago)["to"]
    files.record_moves(root, [
        {"from": "plans/x.md", "to": "archive/2026-09/plans/x.md", "at": long_ago.isoformat(), "kind": files.MOVED},
        # A record that was tampered with cannot reach a file outside archive/.
        {"from": "y", "to": "research/plan.md", "at": long_ago.isoformat(), "kind": files.WORKING},
        {"from": "z", "to": "archive/../research/plan.md", "at": long_ago.isoformat(), "kind": files.WORKING}])
    for path in ("archive/2026-09/plans/x.md", "archive/old/unrecorded.md"):
        _file(root, path, days=400)
    done = _run(root, monkeypatch, act=True, texts=["the notes are in work/named.md"])
    assert [file["path"] for file in done["files"]] == [gone]
    assert {named, "archive/2026-09/plans/x.md", "archive/old/unrecorded.md", "research/plan.md"} <= set(_tree(root))
    missing = client.get("/artifacts/work/a.md")
    assert missing.status_code == 404 and gone in missing.json()["detail"] and "removed on 2026-12-22" in missing.json()["detail"]


def test_what_the_database_knows_is_read_with_statements_it_accepts(root, monkeypatch):
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    import workspace_retention

    one, _ = uuid.uuid4(), _file(root, "experiments/experiments.jsonl",
                                 '{"id": "exp_1", "status": "running"}\n{"id": "exp_1", "status": "completed"}\n')
    state = asyncio.run(workspace_retention.known(_Db({
        "ticket_criteria": [(one, "see logs/a.json")], "ticket_queue": [(one, ["plans/b.md"], None)],
        "ticket_checks": [(one, {"path": "research/new.md"}, NOW, "deliverable")],
        "ticket_events": [(one, {"path": "research/old.md"}, NOW - timedelta(days=1))],
        "tickets": [(one, "goal-1", "T", None, {}, "done", NOW)],
        "goals": [("goal-1", "T", None, "completed"), ("goal-2", "Alone", "uses logs/c.json", "active")],
        "artifact_index": [("research/k.md",)]}), root))
    first, second = state["tickets"]
    assert (first["open"], first["done"], first["paths"]) == (False, True, ["research/old.md", "research/new.md"])
    assert (second["ticket_id"], second["open"]) == ("goal-2", True) and state["keep"] == ["research/k.md"]
    assert {"logs/a.json", "plans/b.md", "logs/c.json"} <= workspace_retention.names(state)
    assert [(row["id"], row["open"]) for row in state["experiments"]] == [("exp_1", False)]


# ── The jobs and the texts of a delegated turn ───────────────────────────────

def test_notes_tidy_and_the_delegates_need_no_tool_that_the_gate_refuses():
    from aria_engine.tool_registry import ToolRegistry
    from aria_skills.agent_manager import AgentManagerSkill

    registry = ToolRegistry()
    registry.discover_from_manifests(ROOT / "aria_skills")
    jobs = {job["name"]: job["text"] for job in yaml.safe_load((ROOT / "aria_mind/cron_jobs.yaml").read_text())["jobs"]}
    named = set(re.findall(r"\b[a-z_]+__[a-z_]+\b", jobs["notes_tidy"]))
    assert "api_client__archive_artifact" in named and named <= set(registry._tools)
    assert [tool for tool in named if registry._is_high_impact(tool)[0]] == []
    assert registry._is_high_impact("api_client__delete_artifact")[0]        # the real delete keeps its gate
    assert "ticket_id=<goal_id>" in jobs["work_cycle"] and "result.md" in jobs["work_cycle"]
    assert "ticket_id" in AgentManagerSkill.DELEGATE_RULES and "result.md" in AgentManagerSkill.DELEGATE_RULES


# ── The migration of the files that are there ────────────────────────────────

@pytest.fixture
def tidy():
    spec = importlib.util.spec_from_file_location("tidy_workspace", ROOT / "scripts/tidy_workspace.py")
    module = importlib.util.module_from_spec(spec)
    path = list(sys.path)
    spec.loader.exec_module(module)
    sys.path[:] = path
    return module


def test_the_migration_reports_first_then_moves_and_its_undo_restores_every_file(tidy, root):
    ticket = {"text": "", "paths": [], "completed_at": None, "open": False, "done": True}
    state = {"tickets": [
        {**ticket, "ticket_id": "goal-aaaaaaaa", "title": "EXP-006: voters"},
        {**ticket, "ticket_id": "goal-bbbbbbbb", "title": "EXP-007", "open": True, "done": False, "text": "read plans/for_later.md"},
        {**ticket, "ticket_id": "goal-cccccccc", "title": "A vote", "completed_at": NOW.isoformat(), "paths": ["research/vote.md"]},
    ], "experiments": [], "keep": ["work/marked.md"]}
    expected = {
        "logs/work_cycle_2026-10-01_0000.json": "remove", "work/exp_006_try.py": "archive", "work/EXP-006_final_report.md": "archive",
        "work/exp007_try.py": "stay", "plans/for_later.md": "stay", "work/marked.md": "stay", "memory/diary_1.md": "stay",
        "knowledge/EXP-006_learned.md": "stay", "deep/patterns/patterns_1.json": "stay", "research/vote.md": "result",
        "work/new_idea.md": "move", "work/old_idea.md": "archive", "specs/a.md": "move", "README.md": "stay",
    }
    for path in expected:
        _file(root, path, path, days=60 if "old" in path or "2026-10" in path else 1)
    _file(root, "sandbox/.gitkeep", "")
    before = _tree(root)
    plan = tidy.decisions(root, state, NOW)
    assert {file["path"]: file["action"] for file in plan} == expected
    where = {file["path"]: (file["to"], file["kind"]) for file in plan if file["to"]}
    assert where["work/exp_006_try.py"] == ("archive/2026-12/work/exp_006_try.py", files.WORKING)
    assert {where[path][1] for path in ("work/EXP-006_final_report.md", "work/old_idea.md")} == {files.MOVED}   # kept for good
    assert where["research/vote.md"][0] == "tickets/goal-cccccccc-a-vote/result.md"
    assert "4 " in tidy.report(root, plan, 3) and _tree(root) == before

    store = tidy.apply(root, plan, NOW)
    assert not (root / "sandbox").exists() and not (root / "specs").exists() and (root / "work").is_dir()
    assert files.moved_to(root, "specs/a.md")["to"] == "knowledge/specs/a.md"
    readme = (root / "README.md").read_text()
    assert readme.count("\n") <= 30
    assert tidy.apply(root, tidy.decisions(root, state, NOW), NOW + timedelta(seconds=1)) is None      # a second run

    assert tidy.undo(root, store, act=False)["in_the_way"] == [] and (root / "knowledge/specs/a.md").exists()
    assert tidy.undo(root, store, act=True)["lost"] == []
    after = _tree(root)
    after.pop((store / "manifest.json").relative_to(root).as_posix())
    assert after == before


def test_every_folder_the_new_readme_names_is_one_a_write_may_use(tidy):
    from aria_models import workspace

    folders = {name.split("/")[0] for name in re.findall(r"^\| `([a-z]+)/`", tidy.README, re.M)}
    assert len(folders) == 9 and folders - {"rpg"} <= set(workspace.categories())  # rpg: its own skills write there
