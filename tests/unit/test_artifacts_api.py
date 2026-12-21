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


def test_chat_attachments_are_not_artifacts_even_through_symlink_aliases(client, root):
    protected = root / ".chat_attachments" / "session" / "file"
    protected.mkdir(parents=True)
    (protected / "original").write_text("private attachment")
    (root / "logs").mkdir()
    (root / "logs" / "alias.txt").symlink_to(protected / "original")
    (root / "logs" / "aliasdir").symlink_to(protected, target_is_directory=True)
    for path in ("alias.txt", "aliasdir/original", "original"):
        assert client.get(f"/artifacts/logs/{path}").status_code == 404
    assert client.get("/artifacts", params={"category": "logs"}).json()["files"] == []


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
# S-281 — a long file is read in parts
# ---------------------------------------------------------------------------

def _long(root):
    (root / "logs").mkdir(exist_ok=True)
    (root / "logs" / "long.md").write_text("0123456789" * 10)


def test_read_without_range_is_what_it_was(client, root):
    _long(root)
    resp = client.get("/artifacts/logs/long.md")
    assert resp.status_code == 200
    assert set(resp.json()) == {"success", "content", "filename", "category", "path", "size", "modified"}
    assert resp.json()["content"] == "0123456789" * 10


@pytest.mark.parametrize("query, expected", [
    ({"offset": 95, "limit": 3}, ("567", 100, 95, 3, 98)),
    ({"offset": 98}, ("89", 100, 98, 2, None)),
    ({"limit": 4}, ("0123", 100, 0, 4, 4)),
    ({"offset": 500}, ("", 100, 100, 0, None)),        # past the end: nothing, and where the end is
    ({"offset": -1}, 422),
    ({"limit": 0}, 422),
])
def test_read_range_returns_the_part_and_where_to_go_on(client, root, query, expected):
    _long(root)
    resp = client.get("/artifacts/logs/long.md", params=query)
    if expected == 422:
        assert resp.status_code == 422
        return
    data = resp.json()
    assert (
        data["content"], data["total_chars"], data["offset"], data["returned_chars"], data["next_offset"]
    ) == expected


def test_range_read_resolves_and_refuses_exactly_like_a_plain_read(client, root, tmp_path):
    _seed_logs(root)
    (root / "logs" / "link.txt").symlink_to(tmp_path / "secret.txt")
    (root / "logs" / "linkdir").symlink_to(tmp_path, target_is_directory=True)
    (root / "logs" / "blob.bin").write_bytes(b"\xff\xfe\x00")
    (root / "HEARTBEAT.md").write_text("root rules")
    for url in (
        "/artifacts/memory/HEARTBEAT.md",                                      # root-level fallback
        "/artifacts/logs/work_cycle_2026-01-01_0000.json",                     # unique basename
        "/artifacts/logs/aria_memories/logs/work_cycle_2026-12-13_0900.json",  # storage-root prefix
        "/artifacts/logs/missing.json",
        "/artifacts/logs/archive",                                             # a directory
        "/artifacts/logs/blob.bin",                                            # not UTF-8 text
        "/artifacts/logs/%2e%2e/%2e%2e/secret.txt",
        "/artifacts/logs/%252e%252e/%252e%252e/secret.txt",
        "/artifacts/%2e%2e/secret.txt",
        "/artifacts/logs//etc/hosts",
        "/artifacts/logs/link.txt",
        "/artifacts/logs/linkdir/secret.txt",
        "/artifacts/logs/secret.txt",
    ):
        plain, part = client.get(url), client.get(url, params={"offset": 1, "limit": 3})
        assert part.status_code == plain.status_code, url
        if plain.status_code == 200:
            whole, data = plain.json(), part.json()
            assert data["content"] == whole["content"][1:4], url
            assert (data["path"], data.get("resolved_from")) == (whole["path"], whole.get("resolved_from"))
        else:
            assert part.json() == plain.json(), url  # the same refusal, word for word
        assert "outside" not in part.text, url


@pytest.fixture
def api_client(root):
    """The api_client skill wired to the artifact routes in-process (no network)."""
    import httpx

    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig

    app = FastAPI()
    app.include_router(artifacts.router, prefix="/api")
    skill = AriaAPIClient(SkillConfig(name="api_client", config={"max_retries": 1}))
    skill._client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://aria-api/api")
    return skill


@pytest.mark.asyncio
async def test_tool_reads_a_long_file_to_its_end_by_following_next_offset(api_client, root):
    text = "ligne é — 🙂 fin\n" * 6  # offsets count characters; the file is longer in bytes
    (root / "logs").mkdir()
    (root / "logs" / "long.md").write_text(text, encoding="utf-8")

    async def read(**range_):
        return (await api_client.read_artifact(category="logs", filename="long.md", **range_)).data

    parts, offset = [], 0
    while offset is not None and len(parts) <= len(text):
        part = await read(offset=offset, limit=7)
        assert (part["offset"], part["total_chars"]) == (offset, len(text))
        assert part["returned_chars"] == len(part["content"])
        parts.append(part["content"])
        offset = part["next_offset"]

    whole = await read()
    assert "".join(parts) == whole["content"] == text
    assert len(parts) == -(-len(text) // 7) and whole["size"] > len(text)


@pytest.mark.asyncio
@pytest.mark.parametrize("refused_range", [{"offset": -1}, {"limit": 0}])
async def test_tool_says_what_a_range_is_when_the_route_refuses_one(api_client, root, refused_range):
    _long(root)
    refused = await api_client.read_artifact(category="logs", filename="long.md", **refused_range)
    assert not refused.success
    assert "offset must be 0 or more and limit 1 or more" in refused.error and "Omit both" in refused.error
    # The two bounds the sentence names are the ones the route accepts.
    smallest = await api_client.read_artifact(category="logs", filename="long.md", offset=0, limit=1)
    assert smallest.success and smallest.data["content"] == "0"


# ---------------------------------------------------------------------------
# S-233 — a read by lines, answered like /source/file
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("query, expected", [
    ({"start_line": 3, "max_lines": 2}, ("line 3\nline 4", 3, 4, True, 5)),
    ({"start_line": 9}, ("line 9\nline 10", 9, 10, False, None)),
    ({"tail": 2}, ("line 9\nline 10", 9, 10, False, None)),
    ({"max_lines": 1}, ("line 1", 1, 1, True, 2)),
    ({"start_line": 11}, ("", 0, 0, False, None)),
    ({"start_line": 0}, 422),
    ({"start_line": 2, "offset": 3}, 400),
])
def test_read_by_lines_returns_the_lines_and_where_to_go_on(client, root, query, expected):
    (root / "logs").mkdir()
    (root / "logs" / "ten.md").write_text("".join(f"line {n}\n" for n in range(1, 11)))
    resp = client.get("/artifacts/logs/ten.md", params=query)
    if isinstance(expected, int):
        assert resp.status_code == expected
        return
    data = resp.json()
    assert (data["content"], data["start_line"], data["end_line"], data["truncated"], data["next_start_line"]) == expected
    assert data["total_lines"] == 10 and data["returned_lines"] == len(data["content"].splitlines())
    assert "total_chars" not in data and data["size"] == (root / "logs" / "ten.md").stat().st_size


@pytest.mark.asyncio
async def test_tool_reads_by_lines_and_is_told_when_two_kinds_of_range_are_mixed(api_client, root, monkeypatch):
    (root / "logs").mkdir()
    (root / "logs" / "ten.md").write_text("".join(f"line {n}\n" for n in range(1, 11)))
    monkeypatch.setitem(artifacts._READ, "max_lines", 4)

    capped = await api_client.read_artifact(category="logs", filename="ten.md", start_line=2, max_lines=50)
    assert capped.data["content"].splitlines() == ["line 2", "line 3", "line 4", "line 5"]
    assert capped.data["next_start_line"] == 6
    last = await api_client.read_artifact(category="logs", filename="ten.md", tail=1)
    assert last.data["content"] == "line 10"
    mixed = await api_client.read_artifact(category="logs", filename="ten.md", tail=1, limit=5)
    assert not mixed.success and "in characters (offset, limit) or in lines" in mixed.error


# ---------------------------------------------------------------------------
# S-234 — a write answers with a receipt of the file on disk
# ---------------------------------------------------------------------------

def _post(client, content, filename="note.md", **more):
    return client.post("/artifacts", json={"content": content, "filename": filename, "category": "logs", **more})


def test_write_answers_with_size_in_bytes_hash_and_first_lines(client, root, monkeypatch):
    import hashlib

    monkeypatch.setitem(artifacts._RECEIPT, "head_lines", 2)
    text = "café\nsecond\nthird\n"
    first = _post(client, text).json()
    on_disk = (root / "logs" / "note.md").read_bytes()
    assert first["size"] == len(on_disk) == len(text) + 1  # bytes, as read and list report it
    assert first["size"] == client.get("/artifacts/logs/note.md").json()["size"]
    assert (first["lines"], first["head"], first["sha256"]) == (3, "café\nsecond", hashlib.sha256(on_disk).hexdigest())
    assert (first["replaced"], first["appended"]) == (False, False) and "tail" not in first
    again = _post(client, "other\n").json()
    assert (again["replaced"], again["lines"], again["head"]) == (True, 1, "other") and again["sha256"] != first["sha256"]


def test_write_modes_append_create_and_replace(client, root):
    target = root / "logs" / "note.md"
    assert _post(client, "one\n", mode="append").json()["appended"] is False  # nothing to append to: created
    added = _post(client, "two\n", mode="append").json()
    assert target.read_text() == "one\ntwo\n"
    assert (added["appended"], added["replaced"], added["lines"], added["size"]) == (True, False, 2, 8)
    assert added["head"] == "one\ntwo" and added["tail"] == "one\ntwo"

    kept = _post(client, "three\n", mode="create")
    assert kept.status_code == 409 and "mode='append'" in kept.json()["detail"] and target.read_text() == "one\ntwo\n"
    assert _post(client, "new\n", "fresh.md", mode="create").json()["replaced"] is False
    assert _post(client, "three\n", mode="replace").json()["replaced"] is True and target.read_text() == "three\n"

    unknown = _post(client, "x", mode="prepend")
    assert unknown.status_code == 400 and "create, replace, append" in unknown.json()["detail"]
    assert _post(client, "[1]", "data.json").status_code == 200
    broken = _post(client, "[2]", "data.json", mode="append")
    assert broken.status_code == 400 and "nothing was written" in broken.json()["detail"]
    assert (root / "logs" / "data.json").read_text() == "[1]"


@pytest.mark.asyncio
async def test_tool_passes_the_mode_and_returns_the_receipt(api_client, root):
    await api_client.write_artifact(content="a\n", filename="t.md", category="logs")
    added = await api_client.write_artifact(content="b\n", filename="t.md", category="logs", mode="append")
    assert added.success and (added.data["appended"], added.data["lines"], added.data["tail"]) == (True, 2, "a\nb")
    refused = await api_client.write_artifact(content="c", filename="t.md", category="logs", mode="create")
    assert not refused.success and "(409)" in refused.error and "nothing was written" in refused.error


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
