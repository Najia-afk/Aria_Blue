"""The RPG page: the story ends where the rest of Aria's knowledge begins, and a played session can be read again."""
import asyncio
import importlib
import sys
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

pytest.importorskip("fastapi")


@pytest.fixture
def real_models(monkeypatch):
    """tests/unit/conftest.py puts a stub in place of `db`; here the modules are loaded on the real models."""
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    absent = [name for name in ("routers.rpg",) if name not in sys.modules]
    for name in ("routers.rpg",):
        monkeypatch.delitem(sys.modules, name, raising=False)
    yield
    for name in absent:
        sys.modules.pop(name, None)


@pytest.fixture
def rpg(real_models, monkeypatch, tmp_path):
    rpg = importlib.import_module("routers.rpg")
    monkeypatch.setattr(rpg, "_RPG_DIR", tmp_path)
    return rpg


class Graph:
    """Answers the route's three kinds of statement from lists of nodes and links."""

    def __init__(self, nodes, links):
        self.nodes, self.links = nodes, links

    async def execute(self, statement):
        bound = {str(value) for value in statement.compile().params.values()}
        sql = str(statement)
        if "knowledge_relations" in sql:
            side = "from_entity" if "WHERE aria_data.knowledge_relations.from_entity" in sql else "to_entity"
            rows = [link for link in self.links if str(getattr(link, side)) in bound]
        elif "WHERE lower(" in sql or "ILIKE" in sql.upper():
            rows = [node for node in self.nodes if node.name in bound]
        else:
            rows = [node for node in self.nodes if str(node.id) in bound]
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: rows, first=lambda: rows[0] if rows else None))


def test_the_graph_of_a_campaign_stops_at_the_agent_who_plays_in_it(rpg):
    node = lambda name, kind: SimpleNamespace(id=uuid.uuid4(), name=name, type=kind, properties={})
    campaign, hero, aria, skill = node("Absalom", "campaign"), node("Thorin", "character"), node("Aria", "agent"), node("browser", "skill")
    link = lambda a, b: SimpleNamespace(from_entity=a.id, to_entity=b.id, relation_type="x")
    graph = Graph([campaign, hero, aria, skill], [link(hero, campaign), link(aria, campaign), link(aria, skill)])
    drawn = asyncio.run(rpg.get_campaign_kg("Absalom", max_depth=3, db=graph))
    assert {n["label"] for n in drawn.nodes} == {"Absalom", "Thorin"}
    assert len(drawn.edges) == 1


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_a_party_member_is_read_from_its_character_file(rpg, tmp_path):
    _write(tmp_path / "characters/thorin.yaml", "player: Claude\ncharacter: {name: Thorin Ashveil, class: Fighter, level: 1}\n")
    assert rpg._party(["thorin.yaml", "../../secret", {"name": "Sera"}]) == [
        {"name": "Thorin Ashveil", "player": "Claude", "class": "Fighter", "level": 1},
        {"name": "secret", "player": None}, {"name": "Sera"}]


def test_a_filed_session_is_read_with_the_chats_it_names_then_its_events(rpg, tmp_path):
    chat = uuid.uuid4()
    _write(tmp_path / "campaigns/absalom/sessions/session_001.yaml",
           f"session: 1\ntitle: The Drowning Stone\nchats: ['{chat}']\nevents: [{{event: The aboleth sleeps.}}]\n")
    assert rpg._list_sessions_for_campaign("absalom") == [
        {"file": "session_001.yaml", "session_id": "absalom:session_001", "number": 1, "title": "Session 1: The Drowning Stone"}]

    class Chats:
        async def execute(self, statement):
            assert [chat] in statement.compile().params.values()
            said = [SimpleNamespace(role="user", content="I open the door.", created_at=datetime(2026, 2, 22, tzinfo=timezone.utc))]
            rows = said if "archive" in str(statement) else []
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: rows))

    answer = asyncio.run(rpg.get_session_transcript("absalom:session_001", limit=50, db=Chats()))
    assert [m["content"] for m in answer["messages"]] == ["I open the door.", "The aboleth sleeps."]


@pytest.mark.parametrize("wanted", ["session-0", "../campaign:x", "absalom:nothing"])
def test_an_unknown_session_is_not_found(rpg, wanted):
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as refused:
        asyncio.run(rpg.get_session_transcript(wanted, limit=50, db=None))
    assert refused.value.status_code == 404


def test_a_campaign_that_has_a_file_and_a_node_is_listed_once(rpg, tmp_path):
    _write(tmp_path / "campaigns/goblin_warrens/campaign.yaml", "id: goblin_warrens\ntitle: The Goblin Warrens of Ashveil\n")
    node = SimpleNamespace(name="The Goblin Warrens of Ashveil", type="campaign", properties={"campaign_id": "goblin_warrens"}, updated_at=None)

    class Nodes:
        async def execute(self, statement):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [node]))

    assert [c.id for c in asyncio.run(rpg.list_campaigns(db=Nodes()))] == ["goblin_warrens"]
