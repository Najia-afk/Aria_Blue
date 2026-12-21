"""S-233: one search over her artifacts and the source she may read (/workspace/search).

Everything runs against temporary directories on a minimal FastAPI app: no database, no live
API, no containers and nothing read from the real aria_memories/ or the real source.
"""
from __future__ import annotations

import os

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from routers import artifacts, source
from routers import workspace as workspace_router

OUTSIDE = "OUTSIDE-ROOT-NEEDLE-MUST-NEVER-LEAK"
DENIED = "DENIED-FILE-NEEDLE-MUST-NEVER-LEAK"


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def app(tmp_path, monkeypatch):
    """A storage root and a fake checkout, each with files the search must never name."""
    outside = tmp_path / "outside.txt"
    outside.write_text(f"needle {OUTSIDE}\n")
    memories = tmp_path / "mem"
    _write(memories / "logs" / "note.md", "first\nsecond\nthe Needle is here\nfourth\nfifth\nsixth\n")
    _write(memories / "research" / "deep" / "only_here.md", "workspace_only_name appears\n")
    _write(memories / "HEARTBEAT.md", "needle at the root\n")
    os.symlink(outside, memories / "logs" / "link.md")
    os.symlink(tmp_path, memories / "logs" / "linked_dir")
    repo = tmp_path / "repo"
    _write(repo / "aria_skills" / "focus" / "__init__.py", "import os\n\ndef needle_in_code():\n    return 1\n")
    _write(repo / "aria_skills" / "focus" / "token.py", "KEY = 'sk-" + "a" * 30 + "'  # needle\n")
    _write(repo / "aria_mind" / "operator" / "notice.md", f"needle {DENIED}\n")
    _write(repo / "aria_skills" / ".env", f"needle {DENIED}\n")
    _write(repo / "aria_skills" / "my_secret.txt", f"needle {DENIED}\n")
    _write(repo / "stacks" / "compose.yml", f"needle {DENIED}\n")
    os.symlink(outside, repo / "aria_skills" / "link.py")
    monkeypatch.setattr(artifacts, "ARIA_MEMORIES_PATH", memories)
    monkeypatch.setenv("ARIA_SOURCE_REPO_ROOT", str(repo))
    application = FastAPI()
    for router in (artifacts.router, source.router, workspace_router.router):
        application.include_router(router, prefix="/api")
    return application


@pytest.fixture
def client(app):
    return TestClient(app)


def _search(client, **params):
    return client.get("/api/workspace/search", params=params)


def test_a_known_line_is_found_in_an_artifact_and_in_a_source_file_with_what_reads_on(client):
    body = _search(client, q="needle").json()
    by_path = {match["path"]: match for match in body["matches"]}

    note = by_path["logs/note.md"]
    assert (note["scope"], note["category"], note["filename"], note["line"]) == ("memories", "logs", "note.md", 3)
    assert note["context"] == "1\tfirst\n2\tsecond\n3\tthe Needle is here\n4\tfourth\n5\tfifth"
    code = by_path["aria_skills/focus/__init__.py"]
    assert (code["scope"], code["line"]) == ("source", 3) and "3\tdef needle_in_code():" in code["context"]
    assert body["totals"] == {"memories": 1, "source": 2} and body["total"] == body["count"] == 3
    assert body["truncated"] is False and body["timed_out"] is False

    # a match is what the two read tools take, unchanged
    read = client.get(
        f"/api/artifacts/{note['category']}/{note['filename']}", params={"start_line": note["line"], "max_lines": 2}
    ).json()
    assert read["content"] == "the Needle is here\nfourth" and read["next_start_line"] == 5
    read = client.get("/api/source/file", params={"path": code["path"], "start_line": code["line"], "max_lines": 1})
    assert read.json()["content"] == "3\tdef needle_in_code():"


def test_search_does_not_index_session_attachments_or_symlink_aliases(client):
    root = artifacts.ARIA_MEMORIES_PATH
    hidden = root / ".chat_attachments" / "session" / "file" / "metadata.json"
    _write(hidden, "private-attachment-search-needle")
    (root / "logs" / "attachment-alias").symlink_to(hidden)
    body = _search(client, q="private-attachment-search-needle", scope="memories").json()
    assert body["matches"] == []


@pytest.mark.parametrize("params", [
    {"q": "needle"}, {"q": "needle", "scope": "source"}, {"q": "needle", "scope": "memories"},
    {"q": "*", "where": "name"}, {"q": "MUST-NEVER-LEAK"}, {"q": "needle", "path": "aria_skills"},
])
def test_search_names_and_reads_nothing_the_read_routes_refuse(client, params):
    response = _search(client, **params)
    assert response.status_code == 200
    assert OUTSIDE not in response.text and DENIED not in response.text
    paths = [match["path"] for match in response.json()["matches"]]
    assert not [p for p in paths if "link" in p or "operator" in p or "secret" in p or ".env" in p or "stacks" in p]
    assert "sk-aaaa" not in response.text  # a token-shaped value is replaced, as in /source/file


@pytest.mark.parametrize("path", ["aria_mind/operator", "aria_skills/.env", "aria_skills/my_secret.txt"])
def test_a_denied_source_path_is_refused_as_the_read_route_refuses_it(client, path):
    refused = _search(client, q="needle", path=path)
    assert refused.status_code == 403 and "source read policy" in refused.json()["detail"]
    assert refused.json() == client.get("/api/source/file", params={"path": path}).json()


def test_an_answer_for_the_wrong_place_says_where_the_name_is(client):
    wrong = _search(client, q="workspace_only_name", scope="source").json()
    assert [m["path"] for m in wrong["matches"]] == ["research/deep/only_here.md"]
    assert wrong["matches"][0]["scope"] == "memories" and wrong["totals"] == {"source": 0, "memories": 1}
    assert "Nothing in your source code matches" in wrong["note"] and "your workspace (aria_memories)" in wrong["note"]

    reverse = _search(client, q="needle_in_code", scope="memories").json()
    assert reverse["matches"][0]["path"] == "aria_skills/focus/__init__.py" and "note" in reverse

    by_path = _search(client, q="needle", scope="source", path="aria_memories/logs").json()
    assert [m["path"] for m in by_path["matches"]] == ["logs/note.md"] and "the search ran there" in by_path["note"]
    assert "note" not in _search(client, q="no_such_text_anywhere", scope="source").json()


def test_names_are_found_by_glob_or_by_part_of_the_path(client):
    by_glob = _search(client, q="only_*.md", where="name").json()
    assert [(m["scope"], m["path"]) for m in by_glob["matches"]] == [("memories", "research/deep/only_here.md")]
    assert "line" not in by_glob["matches"][0] and by_glob["matches"][0]["filename"] == "deep/only_here.md"
    by_part = _search(client, q="focus/", where="name", scope="source").json()
    assert sorted(m["path"] for m in by_part["matches"]) == [
        "aria_skills/focus/__init__.py", "aria_skills/focus/token.py",
    ]


def test_caps_come_from_the_catalog_and_the_answer_says_what_was_cut(client, app, monkeypatch, tmp_path):
    for index in range(30):
        _write(tmp_path / "mem" / "work" / f"file_{index:02}.md", "needle one\nneedle two\nneedle three\nneedle four\n")
    cap = workspace_router._SEARCH
    monkeypatch.setitem(cap, "max_chars", 100_000)
    body = _search(client, q="needle one", scope="memories", limit=500).json()
    assert body["count"] == body["limit"]["matches"] == cap["max_limit"] and body["total"] == 30
    assert body["truncated"] is True

    one_file = _search(client, q="needle", path="work/file_00.md").json()
    assert one_file["total"] == 4 and one_file["count"] == cap["matches_per_file"] and one_file["truncated"] is True

    monkeypatch.setitem(cap, "max_chars", 600)
    small = _search(client, q="needle", scope="memories", limit=20).json()
    assert 1 <= small["count"] < 20 and len(str(small["matches"])) < 1200 and small["truncated"] is True

    monkeypatch.setitem(cap, "seconds", 1e-9)
    late = _search(client, q="needle").json()
    assert late["timed_out"] is True and late["truncated"] is True and late["matches"] == []


@pytest.mark.parametrize("params", [{"q": " "}, {"q": "x" * 500}, {"q": "a", "scope": "all"}, {"q": "a", "where": "regex"}])
def test_a_wrong_argument_is_refused_with_the_values_that_are_accepted(client, params):
    refused = _search(client, **params)
    assert refused.status_code == 400
    assert "no regular expression" in refused.json()["detail"] or "both, memories, source" in refused.json()["detail"]


@pytest.mark.asyncio
async def test_the_tool_searches_and_passes_the_refusal_on(app):
    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig

    skill = AriaAPIClient(SkillConfig(name="api_client", config={"max_retries": 1}))
    skill._client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://aria-api/api")

    found = await skill.workspace_search(query="needle_in_code", regex=True)
    assert found.success and found.data["matches"][0]["path"] == "aria_skills/focus/__init__.py"
    assert found.data["ignored_arguments"] == ["regex"]
    refused = await skill.workspace_search(query="needle", scope="everywhere")
    assert not refused.success and "scope is one of both, memories, source" in refused.error
