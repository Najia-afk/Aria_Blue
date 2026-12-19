"""S-228: she can read the history of a file of her workspace: what changed, when, by which agent.

The artifact routes run on a temporary workspace with the real git program: every write and
delete is committed by the API with the calling agent as author, into a directory outside the
workspace. No database, no live API, nothing pushed.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import workspace_history
from aria_skills.api_client import AriaAPIClient
from aria_skills.base import SkillConfig
from aria_skills.turn_identity import AGENT_HEADER
from routers import artifacts, history

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed here")


@pytest.fixture
def root(tmp_path, monkeypatch):
    storage = tmp_path / "mem"
    storage.mkdir()
    monkeypatch.setattr(artifacts, "ARIA_MEMORIES_PATH", storage)
    monkeypatch.delenv("ARIA_WORKSPACE_GIT_DIR", raising=False)
    return storage


@pytest.fixture
def client(root):
    app = FastAPI()
    app.include_router(artifacts.router)
    app.include_router(history.router)
    return TestClient(app)


def _write(client, agent, content, mode=None, filename="sprint/S-1.md", category="plans"):
    body = {"category": category, "filename": filename, "content": content, "mode": mode}
    return client.post("/artifacts", json=body, headers={AGENT_HEADER: agent}).json()


def _history(client, **params):
    return client.get("/workspace/history", params={"category": "plans", "filename": "sprint/S-1.md", **params}).json()


def test_each_write_is_a_commit_by_the_calling_agent_and_the_history_names_it(client, root):
    first = _write(client, "aria", "first line\n")
    second = _write(client, "analyst", "second line\n", mode="append")
    assert first["commit"] and second["commit"] and first["commit"] != second["commit"]

    body = _history(client)
    assert body["path"] == "plans/sprint/S-1.md" and body["kept"] is True and body["count"] == 2
    newest, oldest = body["entries"]
    assert (newest["commit"], newest["agent"], newest["action"]) == (second["commit"], "analyst", "append")
    assert (oldest["agent"], oldest["action"], oldest["lines_added"], oldest["lines_removed"]) == ("aria", "create", 1, 0)
    assert newest["when"] and newest["agent_proven"] is False  # the name was sent, not signed

    diff = _history(client, commit=second["commit"])
    assert "+second line" in diff["diff"] and "+first line" not in diff["diff"] and diff["diff_truncated"] is False
    assert client.get("/workspace/history", params={
        "category": "plans", "filename": "sprint/S-1.md", "commit": "0000000"}).status_code == 404
    assert _history(client, limit=1)["count"] == 1


def test_a_change_made_outside_the_api_is_recorded_as_found_before_the_next_write(client, root):
    (root / "plans" / "sprint").mkdir(parents=True)
    (root / "plans" / "sprint" / "S-1.md").write_text("written by something else\n")
    _write(client, "aria", "replaced\n")
    replaced, found = _history(client)["entries"]
    assert (replaced["agent"], replaced["action"]) == ("aria", "replace")
    assert (found["agent"], found["action"], found["agent_proven"]) == (workspace_history.SERVER, "found", True)


def test_a_deleted_file_keeps_its_history(client, root):
    _write(client, "aria", "short lived\n")
    gone = client.delete("/artifacts/plans/sprint/S-1.md", headers={AGENT_HEADER: "devops"}).json()
    assert gone["success"] and gone["commit"] and not (root / "plans/sprint/S-1.md").exists()
    newest = _history(client)["entries"][0]
    assert (newest["agent"], newest["action"], newest["lines_removed"]) == ("devops", "delete", 1)


def test_the_git_directory_is_outside_the_workspace_runs_no_hook_and_has_no_remote(client, root):
    directory = workspace_history.git_dir(root)
    _write(client, "aria", "one\n")
    hook = directory / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    assert _write(client, "aria", "two\n")["commit"]  # a hook would have refused this commit
    assert directory == root.parent / "mem.git" and not list(root.rglob(".git"))
    remotes = subprocess.run(["git", f"--git-dir={directory}", "remote"], capture_output=True, text=True)
    assert remotes.stdout.strip() == ""
    # Only what lives forever is recorded, and nothing below a '.git' name.
    assert "commit" not in _write(client, "aria", "now\n", category="surface", filename="now.md")
    assert "commit" not in _write(client, "aria", "x\n", filename=".git/config")
    short_lived = client.get("/workspace/history", params={"category": "surface", "filename": "now.md"}).json()
    assert short_lived["kept"] is False and "lifetime is 'forever'" in short_lived["note"]


def test_without_git_the_write_is_done_and_the_history_says_why(client, root, monkeypatch):
    monkeypatch.setattr(workspace_history.shutil, "which", lambda name: None)
    written = _write(client, "aria", "kept on disk\n")
    assert written["success"] and "commit" not in written
    assert (root / "plans/sprint/S-1.md").read_text() == "kept on disk\n"
    body = _history(client)
    assert body["kept"] is False and body["entries"] == [] and "git is not installed" in body["note"]


@pytest.mark.asyncio
async def test_her_tool_reads_the_route_and_is_registered():
    client = AriaAPIClient(SkillConfig(name="api_client", config={}))
    answer = MagicMock()
    answer.json.return_value = {"entries": []}
    client._request_with_retry = AsyncMock(return_value=answer)
    assert (await client.artifact_history("plans", "sprint/S-1.md", commit="abc1234")).success
    call = client._request_with_retry.call_args
    assert call.args == ("GET", "/workspace/history")
    assert call.kwargs["params"] == {"category": "plans", "filename": "sprint/S-1.md", "commit": "abc1234"}
    tools = {t["name"]: t for t in json.loads((ROOT / "aria_skills/api_client/skill.json").read_text())["tools"]}
    assert tools["artifact_history"]["parameters"]["required"] == ["category", "filename"]
