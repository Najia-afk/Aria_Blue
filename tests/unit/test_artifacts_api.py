"""E12-S104 / E12-S119: artifact API contract (/artifacts read, list, write, delete).

Everything runs against a temporary directory on a minimal FastAPI app that
mounts only the artifacts router: no database, no live API, no containers and
nothing written under the real aria_memories/.
"""
from __future__ import annotations

import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from routers import artifacts


@pytest.fixture
def root(tmp_path, monkeypatch):
    """Storage root inside tmp_path, with a sibling file that must stay unreachable."""
    storage = tmp_path / "mem"
    storage.mkdir()
    (tmp_path / "secret.txt").write_text("outside")
    monkeypatch.setattr(artifacts, "ARIA_MEMORIES_PATH", storage)
    return storage


@pytest.fixture
def client(root):
    app = FastAPI()
    app.include_router(artifacts.router)
    return TestClient(app)


def _seed_logs(root):
    logs = root / "logs"
    (logs / "archive").mkdir(parents=True)
    old = logs / "archive" / "work_cycle_2026-01-01_0000.json"
    new = logs / "work_cycle_2026-12-13_0900.json"
    old.write_text("{}")
    new.write_text("{}")
    os.utime(old, (1_700_000_000, 1_700_000_000))
    os.utime(new, (1_800_000_000, 1_800_000_000))


# ---------------------------------------------------------------------------
# S-104 — listing order and read resolution
# ---------------------------------------------------------------------------

def test_list_newest_first_returns_latest_within_limit(client, root):
    _seed_logs(root)
    newest = client.get("/artifacts", params={"category": "logs", "limit": 1, "sort": "newest"}).json()
    by_name = client.get("/artifacts", params={"category": "logs", "limit": 1}).json()
    assert newest["files"][0]["filename"] == "work_cycle_2026-12-13_0900.json"
    assert newest["total"] == 2 and newest["count"] == 1
    assert by_name["files"][0]["filename"] == "archive/work_cycle_2026-01-01_0000.json"


def test_listed_filename_round_trips_through_read(client, root):
    _seed_logs(root)
    listed = client.get("/artifacts", params={"category": "logs"}).json()["files"]
    reads = [client.get(f"/artifacts/logs/{f['filename']}") for f in listed]
    assert [r.status_code for r in reads] == [200, 200]
    assert all("resolved_from" not in r.json() for r in reads)


def test_read_rescues_unique_basename_and_root_prefix_and_says_so(client, root):
    _seed_logs(root)
    by_name = client.get("/artifacts/logs/work_cycle_2026-01-01_0000.json")
    prefixed = client.get("/artifacts/logs/aria_memories/logs/work_cycle_2026-12-13_0900.json")
    assert by_name.status_code == 200
    assert by_name.json()["path"] == "logs/archive/work_cycle_2026-01-01_0000.json"
    assert by_name.json()["resolved_from"] == "logs/work_cycle_2026-01-01_0000.json"
    assert prefixed.status_code == 200
    assert prefixed.json()["path"] == "logs/work_cycle_2026-12-13_0900.json"


def test_read_ambiguous_basename_stays_404_with_options(client, root):
    for sub in ("a", "b"):
        (root / "logs" / sub).mkdir(parents=True)
        (root / "logs" / sub / "dup.json").write_text("{}")
    resp = client.get("/artifacts/logs/dup.json")
    assert resp.status_code == 404
    assert "a/dup.json" in resp.json()["detail"] and "b/dup.json" in resp.json()["detail"]


# ---------------------------------------------------------------------------
# S-104 R1–R3 — nothing outside the storage root can be read or listed
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("url", [
    "/artifacts/logs/%2e%2e/%2e%2e/secret.txt",        # encoded dot segments
    "/artifacts/logs/%252e%252e/%252e%252e/secret.txt",  # double-encoded
    "/artifacts/logs/sub/%2e%2e/%2e%2e/%2e%2e/secret.txt",
    "/artifacts/%2e%2e/secret.txt",                    # traversal in the category
    "/artifacts/logs//etc/hosts",                      # absolute filename
])
def test_read_refuses_traversal_and_absolute_paths(client, root, url):
    (root / "logs" / "sub").mkdir(parents=True)
    resp = client.get(url)
    assert resp.status_code == 400
    assert "outside" not in resp.text


def test_read_refuses_symlinks_that_leave_the_root(client, root, tmp_path):
    logs = root / "logs"
    logs.mkdir()
    (logs / "link.txt").symlink_to(tmp_path / "secret.txt")
    (logs / "linkdir").symlink_to(tmp_path, target_is_directory=True)
    (logs / "inside.txt").write_text("in")
    (logs / "alias.txt").symlink_to(logs / "inside.txt")

    assert client.get("/artifacts/logs/link.txt").status_code == 404
    assert client.get("/artifacts/logs/linkdir/secret.txt").status_code == 404
    # The basename rescue must not find the outside file through the linked directory.
    assert client.get("/artifacts/logs/secret.txt").status_code == 404
    # A symlink that stays inside the root is still an ordinary artifact.
    assert client.get("/artifacts/logs/alias.txt").json()["content"] == "in"


@pytest.mark.parametrize("pattern", ["../../*", "../*", "%2e%2e/*", "/etc/*", "sub/../../../*"])
def test_list_refuses_patterns_that_leave_the_root(client, root, pattern):
    (root / "logs" / "sub").mkdir(parents=True)
    resp = client.get("/artifacts", params={"category": "logs", "pattern": pattern})
    assert resp.status_code == 400
    assert "secret.txt" not in resp.text


def test_list_refuses_category_outside_root_and_skips_outside_symlinks(client, root, tmp_path):
    logs = root / "logs"
    logs.mkdir()
    (logs / "real.txt").write_text("in")
    (logs / "link.txt").symlink_to(tmp_path / "secret.txt")
    (logs / "linkdir").symlink_to(tmp_path, target_is_directory=True)
    (root / "plans").symlink_to(tmp_path, target_is_directory=True)

    assert client.get("/artifacts", params={"category": "../"}).status_code == 400
    assert client.get("/artifacts", params={"category": "plans"}).status_code == 400
    for pattern in ("*", "linkdir/*", "**/*"):
        listing = client.get("/artifacts", params={"category": "logs", "pattern": pattern}).json()
        assert [f["filename"] for f in listing["files"]] in (["real.txt"], [])
        assert listing["total"] == len(listing["files"])
    overview = client.get("/artifacts").json()["categories"]
    assert {c["name"]: c["file_count"] for c in overview} == {"logs": 1, "plans": 0}


# ---------------------------------------------------------------------------
# S-119 — one canonical path per file on write
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("subfolder, filename, normalized", [
    ("EXP-038", "report.md", False),
    (None, "EXP-038/report.md", False),
    ("EXP-038", "EXP-038/report.md", True),            # the logs/EXP-038/EXP-038 tree
    (None, "logs/EXP-038/report.md", True),            # the logs/logs tree
    ("logs/EXP-038", "report.md", True),
    ("EXP-038", "logs/EXP-038/report.md", True),
    (None, "aria_memories/logs/EXP-038/report.md", True),
    ("aria_memories/logs/EXP-038", "EXP-038/report.md", True),
])
def test_write_lands_every_spelling_at_one_canonical_path(client, root, subfolder, filename, normalized):
    body = {"content": "x", "filename": filename, "category": "logs"}
    if subfolder:
        body["subfolder"] = subfolder
    resp = client.post("/artifacts", json=body)
    assert resp.status_code == 200
    data = resp.json()
    assert data["path"] == "logs/EXP-038/report.md"
    assert data["filename"] == "EXP-038/report.md"
    assert [p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()] == [
        "logs/EXP-038/report.md"
    ]
    # The returned filename is the value the read route takes, with no rescue needed.
    read = client.get(f"/artifacts/logs/{data['filename']}").json()
    assert read["content"] == "x" and "resolved_from" not in read
    # The caller is told when the file is not where a plain join would have put it.
    assert ("normalized_from" in data) is normalized


def test_write_collapses_partial_overlap_but_keeps_an_explicit_repeat(client, root):
    partial = client.post("/artifacts", json={
        "content": "x", "category": "logs",
        "subfolder": "status/EXP-025c", "filename": "EXP-025c/note.md",
    }).json()
    explicit = client.post("/artifacts", json={
        "content": "x", "category": "work", "filename": "proj/proj/__init__.py",
    }).json()
    assert partial["path"] == "logs/status/EXP-025c/note.md"
    assert explicit["path"] == "work/proj/proj/__init__.py"
    assert "normalized_from" not in explicit


@pytest.mark.parametrize("filename", ["", "/", "sub/", "logs/"])
def test_write_requires_a_file_name(client, root, filename):
    resp = client.post("/artifacts", json={"content": "x", "filename": filename, "category": "logs"})
    assert resp.status_code == 400
    assert not any(p.is_file() for p in root.rglob("*"))


# ---------------------------------------------------------------------------
# S-119 — operator-controlled files are read-only through the API
# ---------------------------------------------------------------------------

@pytest.fixture
def contract(root):
    (root / "memory").mkdir()
    path = root / "memory" / "HEARTBEAT.md"
    path.write_text("operator rules")
    (root / "HEARTBEAT.md").write_text("root rules")
    return path


@pytest.mark.parametrize("body", [
    {"filename": "HEARTBEAT.md"},                                  # category defaults to memory
    {"filename": "HEARTBEAT.md", "category": "memory"},
    {"filename": "memory/HEARTBEAT.md", "category": "memory"},
    {"filename": "HEARTBEAT.md", "category": "memory", "subfolder": "memory"},
    {"filename": "aria_memories/memory/HEARTBEAT.md", "category": "memory"},
    {"filename": "heartbeat.md", "category": "memory"},            # case-insensitive volume
    {"filename": "alias.md", "category": "memory"},                # hard link to the contract
    {"filename": "link.md", "category": "plans"},                  # symlink to the contract
])
def test_write_to_protected_file_is_refused_with_a_next_step(client, root, contract, body):
    os.link(contract, root / "memory" / "alias.md")
    (root / "plans").mkdir()
    (root / "plans" / "link.md").symlink_to(contract)

    resp = client.post("/artifacts", json={"content": "my own rules", **body})
    assert resp.status_code == 403
    detail = resp.json()["detail"]
    assert "operator-controlled" in detail and "proposal" in detail
    assert contract.read_text() == "operator rules"
    # Reading stays allowed.
    assert client.get("/artifacts/memory/HEARTBEAT.md").json()["content"] == "operator rules"


def test_protected_file_cannot_be_created_or_deleted(client, root, contract):
    for url in ("/artifacts/memory/HEARTBEAT.md", "/artifacts/memory/heartbeat.md"):
        resp = client.delete(url)
        assert resp.status_code == 403 and "operator-controlled" in resp.json()["detail"]
    # Root-level copy (the read fallback): not deletable by naming it as the category.
    assert client.delete("/artifacts/HEARTBEAT.md/").status_code in (400, 403)
    assert client.delete("/artifacts/%2e/HEARTBEAT.md").status_code == 400
    assert contract.exists() and (root / "HEARTBEAT.md").exists()

    contract.unlink()
    created = client.post("/artifacts", json={"content": "new rules", "filename": "HEARTBEAT.md"})
    assert created.status_code == 403 and not contract.exists()

    # Other files in the same category are unaffected.
    assert client.post("/artifacts", json={"content": "x", "filename": "diary.md"}).status_code == 200
    assert client.delete("/artifacts/memory/diary.md").status_code == 200


# ---------------------------------------------------------------------------
# S-119 — write and delete stay inside the storage root
# ---------------------------------------------------------------------------

def test_write_refuses_paths_that_leave_the_root(client, root, tmp_path):
    outside = tmp_path / "mem-outside"  # shares the root's name as a string prefix
    outside.mkdir()
    (root / "logs").mkdir()
    (root / "logs" / "linkdir").symlink_to(outside, target_is_directory=True)
    (root / "logs" / "link.txt").symlink_to(tmp_path / "secret.txt")
    (root / "plans").symlink_to(outside, target_is_directory=True)

    attempts = [
        {"filename": "../../secret.txt", "category": "logs"},
        {"filename": "x.md", "category": "logs", "subfolder": "../.."},
        {"filename": "/etc/x.md", "category": "logs"},
        {"filename": "linkdir/new/x.md", "category": "logs"},
        {"filename": "link.txt", "category": "logs"},
        {"filename": "x.md", "category": "plans"},
    ]
    for body in attempts:
        resp = client.post("/artifacts", json={"content": "overwritten", **body})
        assert resp.status_code == 400, body
    assert (tmp_path / "secret.txt").read_text() == "outside"
    assert list(outside.iterdir()) == []


def test_delete_refuses_paths_that_leave_the_root(client, root, tmp_path):
    (root / "logs").mkdir()
    (root / "logs" / "linkdir").symlink_to(tmp_path, target_is_directory=True)
    (root / "logs" / "link.txt").symlink_to(tmp_path / "secret.txt")
    (root / "README.md").write_text("root file")

    for url in (
        "/artifacts/logs/%2e%2e/%2e%2e/secret.txt",
        "/artifacts/logs/linkdir/secret.txt",
        "/artifacts/logs/link.txt",
        "/artifacts/logs//etc/hosts",
        "/artifacts/README.md/",
    ):
        assert client.delete(url).status_code == 400, url
    assert (tmp_path / "secret.txt").read_text() == "outside"
    assert (root / "README.md").exists() and (root / "logs" / "link.txt").is_symlink()
