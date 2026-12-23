from types import SimpleNamespace
from unittest.mock import AsyncMock

import graph_sync
import pytest


class Entity(SimpleNamespace):
    pass


class Relation(SimpleNamespace):
    pass


class FakeDB:
    def __init__(self):
        self.rows = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    def begin(self):
        return self

    def add(self, row):
        self.rows.append(row)


@pytest.mark.asyncio
async def test_dependency_resolution_is_two_pass_and_accepts_names(monkeypatch, caplog):
    skills = [
        {"_dir": "alpha", "name": "aria-alpha", "dependencies": ["omega", "missing"]},
        {"_dir": "omega", "name": "aria-omega", "dependencies": ["aria-alpha"]},
    ]
    db = FakeDB()
    monkeypatch.setattr(graph_sync, "_read_skill_jsons", lambda: skills)
    monkeypatch.setattr(graph_sync, "_personas_and_skills", AsyncMock(return_value=({}, {})))
    monkeypatch.setattr(graph_sync, "AsyncSessionLocal", lambda: db)
    monkeypatch.setattr(graph_sync, "_clear_skill_graph", AsyncMock(return_value=0))
    monkeypatch.setattr(graph_sync, "SkillGraphEntity", Entity)
    monkeypatch.setattr(graph_sync, "SkillGraphRelation", Relation)

    stats = await graph_sync.sync_skill_graph()

    names = {row.id: row.name for row in db.rows if isinstance(row, Entity)}
    edges = [
        (names[row.from_entity], names[row.to_entity])
        for row in db.rows
        if isinstance(row, Relation) and row.relation_type == "depends_on"
    ]
    assert sorted(edges) == [("aria-alpha", "aria-omega"), ("aria-omega", "aria-alpha")]
    assert stats["relations"] == 2
    assert "Unknown skill dependency missing for alpha" in caplog.text
