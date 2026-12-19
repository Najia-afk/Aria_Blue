"""PKG 14-V: GET /flow answers the architecture as nodes and edges, each edge with a count of the period.

The route is called over HTTP on a session that records what it is sent and answers from rows
held here: no database, no model, no agent pool. Reads only; limits are those of the catalog.
"""
from __future__ import annotations

import re
import sys
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from aria_models import workspace as workspace_catalog

FLOW = workspace_catalog.value("flow")
AGENTS = [
    {"agent_id": "aria", "display_name": "Aria", "focus_type": None, "isolated": False, "delegable": False},
    {"agent_id": "analyst", "display_name": "", "focus_type": "research", "isolated": False, "delegable": True},
    {"agent_id": "publisher", "display_name": "Publisher", "focus_type": "social", "isolated": True, "delegable": False},
]
# Grouped rows by what a statement reads: (values of the group..., count).
ROWS = {
    "aria_engine.runs": [("aria", "success", 4), ("aria", None, 1), ("ghost", "failed", 2)],
    "delegations": [("aria", "analyst", 2), (None, "analyst", 1)],
    "aria_data.skill_invocations": [("aria", "goals", 7), ("analyst", "tickets", 3), (None, "health", 1)],
    "aria_data.model_usage": [("operator_chat", "p1", 5), ("agent", "p1", 6), (None, "p2", 1)],
    "aria_engine.recall_log": [("semantic", "sent", 3), ("semantic", "nothing_found", 1),
                               ("semantic", "off_by_policy", 9), ("archive", "sent", 2)],
    "aria_data.social_posts": [("moltbook", 1)],
    "queued": [("aria", 2)],
    "results": [("analyst", 1)],
    "writes:aria_data.memories": [("aria_data.memories", 2), ("aria_data.thoughts", 5)],
    "writes:aria_data.tickets": [("aria_data.tickets", 1)],
    "writes:aria_engine.chat_sessions": [("aria_engine.chat_messages", 40)],
    "writes:aria_data.model_usage": [("aria_data.model_usage", 12)],
    "writes:aria_data.social_posts": [("aria_data.social_posts", 3)],
}


def _reads(sql: str) -> str:
    table = re.search(r"FROM (\S+)", sql).group(1)
    if "UNION ALL" in sql:
        return f"writes:{table}"
    if table == "aria_data.ticket_queue":
        return "results" if "result_event_id IS NOT NULL" in sql else "queued"
    return "delegations" if table == "aria_engine.chat_sessions" else table


class _Session:
    """Answers each SELECT from ROWS by what it reads, keeps what it was sent, and fails where told to."""

    def __init__(self):
        self.sent: list[tuple[str, dict]] = []
        self.broken: set[str] = set()
        self.rollbacks = 0

    async def execute(self, stmt):
        compiled = stmt.compile(dialect=postgresql.dialect())
        sql = str(compiled)
        self.sent.append((sql, dict(compiled.params)))
        if _reads(sql) in self.broken:
            raise RuntimeError("relation does not exist")
        result = MagicMock()
        result.all.return_value = ROWS[_reads(sql)]
        return result

    async def rollback(self):
        self.rollbacks += 1


@pytest.fixture
def api(monkeypatch):
    # Other unit tests leave a MagicMock in place of the `db` package; the route needs the real models.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.delitem(sys.modules, "routers.flow", raising=False)
    import routers.flow as flow
    from deps import get_db

    session, listed = _Session(), {"agents": AGENTS}

    async def _db():
        yield session

    app = FastAPI()
    app.include_router(flow.router)
    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[flow.agent_list] = lambda: listed["agents"]
    return TestClient(app), session, listed, flow


def _edges(body, kind=None):
    return {(edge["source"], edge["target"], edge["kind"]): edge for edge in body["edges"] if kind in (None, edge["kind"])}


def test_the_nodes_are_the_layers_in_order_the_listed_agents_and_the_store_groups_of_the_code(api):
    client, _, _, flow = api
    body = client.get("/flow").json()
    assert [layer["key"] for layer in body["layers"]] == [
        "operator", "engine", "agents", "skills", "api_client", "api", "orm", "database", "models"]
    assert [layer.get("outside", False) for layer in body["layers"]] == [False] * 8 + [True]
    by_layer = {}
    for node in body["nodes"]:
        by_layer.setdefault(node["layer"], []).append(node["id"])
    # The agents are those of the agent list, and one node for an id the list does not hold (a run of "ghost").
    assert by_layer["agents"] == ["agent:aria", "agent:analyst", "agent:publisher", "agent:other"]
    assert [node["id"] for node in body["nodes"] if node.get("isolated")] == ["agent:publisher"]
    assert by_layer["database"] == [f"store:{key}" for key, _, _ in flow.STORE_GROUPS]
    assert by_layer["models"] == ["embedding", "gateway", "provider"]
    memory = next(node for node in body["nodes"] if node["id"] == "store:memory")
    assert "aria_data.semantic_memories" in memory["tables"] and memory["sub"] == f"{len(memory['tables'])} tables"
    ids = {node["id"] for node in body["nodes"]}
    assert all(edge["source"] in ids and edge["target"] in ids for edge in body["edges"])
    assert len({edge["id"] for edge in body["edges"]}) == len(body["edges"])
    assert {edge["kind"] for edge in body["edges"]} <= {kind["key"] for kind in body["kinds"]}


def test_every_edge_carries_the_count_of_its_rows_and_says_what_it_counts(api):
    client, _, _, _ = api
    body = client.get("/flow").json()
    edges = _edges(body)
    count = lambda *key: edges[key]["count"]  # noqa: E731
    # Scheduled runs by agent; an agent without a run has an edge with 0, an unlisted id is not dropped.
    assert [count("engine", f"agent:{name}", "schedule") for name in ("aria", "analyst", "publisher", "other")] == [5, 0, 0, 2]
    assert edges["engine", "agent:aria", "schedule"]["parts"] == [{"label": "success", "count": 4}, {"label": "none", "count": 1}]
    assert count("agent:aria", "agent:analyst", "delegation") == 2 and count("agent:other", "agent:analyst", "delegation") == 1
    assert count("agent:aria", "skills", "tool") == 7 and count("agent:publisher", "skills", "tool") == 0
    assert count("skills", "api_client", "tool") == count("api_client", "api", "tool") == 11
    # Provider requests by class and by provider; the operator's chat is its class.
    assert count("operator", "engine", "chat") == 5 and count("engine", "gateway", "model") == 12
    assert edges["gateway", "provider", "model"]["parts"] == [{"label": "p1", "count": 11}, {"label": "p2", "count": 1}]
    # A recall that was off by policy searched nothing and is not counted.
    assert count("engine", "embedding", "embedding") == count("engine", "store:memory", "recall") == 4
    assert count("engine", "store:sessions", "recall") == 2
    assert [count("orm", f"store:{key}", "write") for key in ("memory", "tickets_goals", "sessions", "usage", "social")] == [7, 1, 40, 12, 3]
    assert count("api", "orm", "write") == 63 and count("api", "store:social", "post") == 1
    assert count("agent:aria", "store:tickets_goals", "ticket") == 2 and count("agent:analyst", "store:tickets_goals", "result") == 1
    assert all(edge["what"] and (edge["count"] is None or isinstance(edge["count"], int)) for edge in body["edges"])
    assert body["unavailable"] == []


def test_the_route_only_reads_and_the_period_is_bounded_by_the_catalog(api):
    client, session, _, _ = api
    before = datetime.now(timezone.utc)
    body = client.get("/flow", params={"minutes": 10 ** 7}).json()
    assert body["period"]["minutes"] == FLOW["max_minutes"] and body["periods"] == FLOW["periods"]
    assert body["refresh_seconds"] == FLOW["refresh_seconds"]
    assert 8 <= len(session.sent) <= 16 and all(sql.lstrip().startswith("SELECT") for sql, _ in session.sent)
    oldest = before - timedelta(minutes=FLOW["max_minutes"], seconds=5)
    times = [value for _, params in session.sent for value in params.values() if isinstance(value, datetime)]
    assert len(times) >= len(session.sent) and all(value >= oldest for value in times)
    assert client.get("/flow").json()["period"]["minutes"] == FLOW["default_minutes"]
    assert client.get("/flow", params={"minutes": 0}).status_code == 422
    assert client.post("/flow").status_code == 405


def test_a_source_that_cannot_be_read_gives_null_and_the_rest_of_the_answer_stands(api):
    client, session, listed, _ = api
    session.broken = {"aria_data.skill_invocations", "writes:aria_data.tickets", "delegations"}
    listed["agents"] = None
    body = client.get("/flow").json()
    edges = _edges(body)
    assert body["unavailable"] == ["the agent list", "delegations", "tool calls", "rows written: Tickets and goals"]
    assert session.rollbacks == 3
    # Without the list every agent is one node, and its counts are still those of the rows.
    assert [node["id"] for node in body["nodes"] if node["layer"] == "agents"] == ["agent:other"]
    assert edges["engine", "agent:other", "schedule"]["count"] == 7
    assert [edge["count"] for edge in _edges(body, "tool").values()] == [None, None, None]
    assert edges["orm", "store:tickets_goals", "write"]["count"] is None and edges["api", "orm", "write"]["count"] is None
    assert edges["orm", "store:memory", "write"]["count"] == 7 and _edges(body, "delegation") == {}
