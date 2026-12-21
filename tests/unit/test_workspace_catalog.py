"""S-232: categories, roots and limits of the workspace are written once, in the catalog.

No database, no live API: the routers run on a minimal FastAPI app over a temporary directory.
"""
from __future__ import annotations

import copy
import os
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aria_models import workspace as catalog
from routers import artifacts, source
from routers import workspace as workspace_router

REPO = Path(__file__).resolve().parents[2]


def test_every_reader_takes_its_lists_and_limits_from_the_catalog():
    from aria_mind.memory import MemoryManager

    loaded = catalog.load_workspace()
    names = set(loaded["artifacts"]["categories"])
    assert artifacts.ALLOWED_CATEGORIES == MemoryManager.ALLOWED_CATEGORIES == names
    assert artifacts.PROTECTED_ARTIFACTS == set(loaded["artifacts"]["protected"])
    assert list(source.SOURCE_ROOTS) == loaded["source"]["roots"]
    read = loaded["source"]["read"]
    assert (source.DEFAULT_MAX_LINES, source.MAX_LINES_CAP, source.MAX_FILE_BYTES) == (
        read["default_lines"], read["max_lines"], read["max_file_bytes"],
    )


@pytest.mark.parametrize("rel", [
    "src/api/routers/artifacts.py", "src/api/routers/source.py", "aria_mind/memory.py",
    "aria_skills/api_client/__init__.py", "aria_skills/api_client/skill.json",
])
def test_no_reader_types_a_category_list_or_a_root_list(rel):
    text = (REPO / rel).read_text(encoding="utf-8")
    assert "income_ops" not in text and "aria_agents" not in text


@pytest.mark.parametrize("dotted, bad, named", [
    ("artifacts.listing.tool.sort", "oldest", "artifacts.listing.tool.sort"),
    ("source.roots", ["aria_skills", "../stacks"], "source.roots"),
    ("source.roots", ["/etc"], "source.roots"),
    ("artifacts.protected", [], "artifacts.protected"),
    ("source.read.max_lines", 0, "source.read.max_lines"),
    ("retention.memories.working_memory_prune_interval_seconds", -1, "working_memory_prune_interval_seconds"),
    ("retention.memories.working_memory_prune_interval_seconds", True, "working_memory_prune_interval_seconds"),
    ("retention.memories.working_memory_prune_interval_seconds", "0", "working_memory_prune_interval_seconds"),
    ("retention.memories.working_memory_prune_interval_seconds", 0.5, "working_memory_prune_interval_seconds"),
    ("artifacts.categories", {"Logs": {"lifetime": "forever"}}, "category 'Logs'"),
    ("artifacts.categories", {"logs": {"lifetime": "soon"}}, "artifacts.categories.logs.lifetime"),
])
def test_a_wrong_catalog_entry_is_refused_with_its_key(dotted, bad, named):
    broken = copy.deepcopy(catalog.load_workspace())
    *parents, last = dotted.split(".")
    node = broken
    for key in parents:
        node = node[key]
    node[last] = bad
    with pytest.raises(ValueError) as refused:
        catalog.check_workspace(broken)
    assert named in str(refused.value)


def test_working_memory_automatic_cleanup_can_be_disabled():
    policy = copy.deepcopy(catalog.load_workspace())
    policy["retention"]["memories"]["working_memory_prune_interval_seconds"] = 0
    assert catalog.check_workspace(policy) == policy


def test_config_route_serves_the_catalog_the_write_route_obeys(tmp_path, monkeypatch):
    monkeypatch.setattr(artifacts, "ARIA_MEMORIES_PATH", tmp_path)
    app = FastAPI()
    app.include_router(workspace_router.router)
    app.include_router(artifacts.router)
    client = TestClient(app)

    served = client.get("/workspace/config").json()
    assert served == catalog.load_workspace()
    refused = client.post("/artifacts", json={"content": "x", "filename": "a.md", "category": "nowhere"})
    assert refused.status_code == 400
    assert all(name in refused.json()["detail"] for name in served["artifacts"]["categories"])


@pytest.mark.asyncio
async def test_her_listing_defaults_are_the_catalogs(tmp_path, monkeypatch):
    import httpx

    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig

    monkeypatch.setattr(artifacts, "ARIA_MEMORIES_PATH", tmp_path)
    (tmp_path / "logs").mkdir()
    for name, stamp in (("a_old.md", 1_700_000_000), ("b_new.md", 1_800_000_000)):
        (tmp_path / "logs" / name).write_text("x")
        os.utime(tmp_path / "logs" / name, (stamp, stamp))
    app = FastAPI()
    app.include_router(artifacts.router, prefix="/api")
    skill = AriaAPIClient(SkillConfig(name="api_client", config={"max_retries": 1}))
    skill._client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://aria-api/api")

    # the route's own default is by name; her tool's is newest first, both from the catalog
    assert TestClient(app).get("/api/artifacts", params={"category": "logs"}).json()["files"][0]["name"] == "a_old.md"
    listed = await skill.list_artifacts(category="logs")
    assert [f["name"] for f in listed.data["files"]] == ["b_new.md", "a_old.md"]
    monkeypatch.setitem(catalog.load_workspace()["artifacts"]["listing"]["tool"], "limit", 1)
    listed = await skill.list_artifacts(category="logs")
    assert [f["name"] for f in listed.data["files"]] == ["b_new.md"] and listed.data["total"] == 2
