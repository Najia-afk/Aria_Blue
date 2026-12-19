"""S-192: GET /files/memories answers one page of the files when a limit is given. No file system."""
import asyncio

import pytest

pytest.importorskip("fastapi")

from routers import admin  # noqa: E402

TREE = [
    {"path": "memory", "type": "dir"},
    {"path": "memory/context.json", "type": "file", "size": 10, "mtime": 300.0},
    {"path": "memory/Notes.md", "type": "file", "size": 20, "mtime": 100.0},
    {"path": "research", "type": "dir"},
    {"path": "research/notes.md", "type": "file", "size": 30, "mtime": 300.0},
    {"path": "top.md", "type": "file", "size": 40, "mtime": 200.0},
]


def _paths(page):
    return [file["path"] for file in page["items"]]


def test_a_page_holds_the_newest_files_and_what_the_list_controls_need():
    first = admin._page_of_files(TREE, limit=2, page=1)
    assert _paths(first) == ["memory/context.json", "research/notes.md"]          # newest first, then by path
    assert [file["collection"] for file in first["items"]] == ["memory", "research"]
    assert {name: first[name] for name in ("total", "page", "limit", "pages")} == {"total": 4, "page": 1, "limit": 2, "pages": 2}
    assert first["collections"] == ["memory", "research", "root"]
    assert _paths(admin._page_of_files(TREE, limit=2, page=2)) == ["top.md", "memory/Notes.md"]
    assert _paths(admin._page_of_files(TREE, limit=2, page=3)) == []


def test_search_and_collection_keep_files_before_the_page_is_cut():
    found = admin._page_of_files(TREE, limit=10, q=" NOTES ")
    assert _paths(found) == ["research/notes.md", "memory/Notes.md"] and found["total"] == 2
    one = admin._page_of_files(TREE, limit=10, q="notes", collection="memory")
    assert _paths(one) == ["memory/Notes.md"]
    assert one["collections"] == ["memory", "research", "root"]                   # the select keeps every collection
    assert _paths(admin._page_of_files(TREE, limit=10, collection="root")) == ["top.md"]


def test_without_a_limit_the_route_answers_the_whole_tree_as_before(monkeypatch):
    monkeypatch.setattr(admin, "_list_tree", lambda root: TREE)
    assert asyncio.run(admin.list_memories_files()) == TREE
    page = asyncio.run(admin.list_memories_files(limit=1, page=2))
    assert _paths(page) == ["research/notes.md"] and page["total"] == 4
    assert asyncio.run(admin.list_memories_files(limit=5000))["limit"] == admin._FILES_PAGE_MAX
