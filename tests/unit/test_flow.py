"""PKG 14-V: GET /flow answers the architecture as nodes and edges, each edge with a count of the period.
PKG 14-Z: GET /flow/node/{id} answers the inside of one node, from the same rows and the API's registries.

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
    {"agent_id": "aria", "display_name": "Aria", "focus_type": None, "isolated": False, "delegable": False,
     "parent_agent_id": None, "skills": ["goals", "tickets"], "model": "m-1", "status": "busy",
     "current_session_id": "s-1", "last_active_at": "2026-12-19T10:00:00+00:00"},
    {"agent_id": "analyst", "display_name": "", "focus_type": "research", "isolated": False, "delegable": True,
     "parent_agent_id": "aria", "skills": ["tickets"]},
    {"agent_id": "publisher", "display_name": "Publisher", "focus_type": "social", "isolated": True, "delegable": False,
     "parent_agent_id": "aria"},
]
REGISTRY = [{"name": "goals", "layer": "L2", "tools": ["a", "b"]}, {"name": "tickets", "layer": "L2", "tools": ["t"]},
            {"name": "idle", "layer": "L3", "tools": None}]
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
    # The newest moment of an agent: of its sessions, live and archived, and of its tool calls.
    if "max(" in sql:
        return "newest sessions" if "chat_sessions" in sql else "newest calls"
    if "UNION ALL" in sql:
        return f"writes:{table}"
    if table == "aria_data.ticket_queue":
        return "results" if "result_event_id IS NOT NULL" in sql else "queued"
    if table == "aria_engine.chat_sessions":
        return "sessions" if "session_type" in sql else "delegations"
    # The reads of a node (14-Z): tool calls with their success, the usage with its tokens, the runs without an end.
    if table == "aria_data.skill_invocations" and ".success" in sql:
        return "calls"
    if table == "aria_data.model_usage" and "sum(" in sql:
        return "usage"
    return "open runs" if table == "aria_engine.runs" and "ended_at IS NULL" in sql else table


class _Session:
    """Answers each SELECT from ROWS by what it reads, keeps what it was sent, and fails where told to."""

    def __init__(self):
        self.sent: list[tuple[str, dict]] = []
        self.rows = dict(ROWS)
        self.broken: set[str] = set()
        self.rollbacks = 0

    async def execute(self, stmt):
        compiled = stmt.compile(dialect=postgresql.dialect())
        sql = str(compiled)
        self.sent.append((sql, dict(compiled.params)))
        if _reads(sql) in self.broken:
            raise RuntimeError("relation does not exist")
        result = MagicMock()
        result.all.return_value = self.rows.get(_reads(sql), [])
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


# ── PKG 14-Z: parents on the nodes, and the inside of each kind of node ──────────────────────────

def _node(client, node_id, **params):
    answer = client.get(f"/flow/node/{node_id}", params=params)
    assert answer.status_code == 200, answer.text
    body = answer.json()
    return body, {figure["label"]: figure["value"] for figure in body["figures"]}, {group["key"]: group["rows"] for group in body["groups"]}


def test_the_flow_gives_each_agent_its_parent_and_counts_the_rows_that_name_no_agent(api):
    client, session, _, flow = api
    body = client.get("/flow").json()
    nodes = {node["id"]: node for node in body["nodes"]}
    assert [nodes[f"agent:{name}"]["parent"] for name in ("aria", "analyst", "publisher")] == [None, "agent:aria", "agent:aria"]
    assert [node["id"] for node in body["nodes"] if node["opens"]] == [
        "engine", "agent:aria", "skills", "api", *(f"store:{key}" for key, _, _ in flow.STORE_GROUPS), "gateway", "provider"]
    # Two runs of an unlisted id, a delegation whose starter is archived, a tool call without an agent.
    other = nodes["agent:other"]
    assert (other["label"], other["count"], other["sub"], other["parent"]) == ("No agent recorded", 4, "4 rows of the period", None)
    assert all(kind["heading"] and kind["what"] for kind in body["kinds"])
    # The node is drawn only when such a row exists.
    session.rows.update({"aria_engine.runs": [("aria", "success", 4)], "delegations": [("aria", "analyst", 2)],
                         "aria_data.skill_invocations": [("aria", "goals", 7)]})
    assert "agent:other" not in {node["id"] for node in client.get("/flow").json()["nodes"]}


def test_an_agent_opens_on_its_sub_agents_its_skills_its_delegations_and_its_sessions(api):
    client, session, _, _ = api
    session.rows.update({"calls": [("goals", True, 6), ("goals", False, 1), ("health", True, 2)],
                         "sessions": [("cron", 3), ("interactive", 1)],
                         "newest calls": [(datetime(2026, 12, 19, 11, 47, tzinfo=timezone.utc),)]})
    body, figures, groups = _node(client, "agent:aria", minutes=60)
    assert figures == {"Model": "m-1", "State": "busy", "Last activity": "2026-12-19T11:47:00+00:00", "Sub-agents": 2,
                       "Sessions of the period": 4, "Tool calls of the period": 9, "Failed tool calls": 1}
    assert [(row["label"], row["node"]) for row in groups["sub_agents"]] == [("analyst", "agent:analyst"), ("Publisher", "agent:publisher")]
    assert groups["delegated_to"] == [{"label": "analyst", "node": "agent:analyst", "count": 2}] and groups["delegated_by"] == []
    assert [(row["label"], row["count"], row["failures"]) for row in groups["skills"]] == [("goals", 7, 1), ("tickets", 0, 0), ("health", 2, 0)]
    assert groups["skills"][2]["sub"] == "called, not in its list" and groups["skills"][0]["node"] == "skill:goals"
    assert groups["sessions"] == [{"label": "cron", "count": 3}, {"label": "interactive", "count": 1}]
    assert (body["kind"], body["label"], body["children"], body["link"]) == ("agent", "Aria", [], FLOW["links"]["agent"])
    assert body["period"]["minutes"] == 60 and body["unavailable"] == []
    # Who delegated to an agent: the starter's agent, and a starter that is archived is said so.
    _, _, groups = _node(client, "agent:analyst")
    assert groups["delegated_by"] == [{"label": "Aria", "count": 2, "node": "agent:aria"}, {"label": "an archived session", "count": 1}]
    # The rows that name no listed agent are read as such, and say what they are.
    body, _, groups = _node(client, "agent:other")
    assert body["label"] == "No agent recorded" and {row["label"] for row in groups["ids"]} >= {"none"}
    assert "agent_id IS NULL OR" in session.sent[-1][0] and "NOT IN" in session.sent[-1][0]


def test_the_last_activity_of_an_agent_is_the_newest_moment_stored_and_not_the_figure_of_the_pool(api):
    client, session, _, _ = api
    older, newer = datetime(2026, 12, 19, 11, 0, tzinfo=timezone.utc), datetime(2026, 12, 19, 11, 47, tzinfo=timezone.utc)
    # The pool says 10:00 (AGENTS); a live session and a tool call are newer, the archive holds none.
    session.rows.update({"newest sessions": [(older,), (None,)], "newest calls": [(newer,)]})
    body, figures, _ = _node(client, "agent:aria")
    assert figures["Last activity"] == newer.isoformat() and body["unavailable"] == []
    sessions, calls = [sql for sql, _ in session.sent if "max(" in sql]
    assert "UNION ALL" in sessions and sessions.count(".agent_id = ") == 2 and "archive" in sessions
    assert "FROM aria_data.skill_invocations" in calls and ".agent_id = " in calls
    time = next(one for one in body["figures"] if one["label"] == "Last activity")
    assert time["time"] is True
    # A moment stored without a zone is UTC; nothing stored of the agent: "never", which is no time.
    session.rows["newest sessions"] = [(datetime(2026, 12, 19, 12, 0),), (None,)]
    assert _node(client, "agent:aria")[1]["Last activity"] == "2026-12-19T12:00:00+00:00"
    session.rows.update({"newest sessions": [(None,), (None,)], "newest calls": [(None,)]})
    body, figures, _ = _node(client, "agent:aria")
    assert figures["Last activity"] == "never" and next(one for one in body["figures"] if one["label"] == "Last activity")["time"] is False
    # One source that fails leaves the other; "not available" (null) only when both fail.
    session.rows["newest calls"] = [(newer,)]
    session.broken = {"newest sessions"}
    body, figures, _ = _node(client, "agent:aria")
    assert figures["Last activity"] == newer.isoformat() and body["unavailable"] == ["the agent's sessions"]
    session.broken = {"newest sessions", "newest calls"}
    body, figures, _ = _node(client, "agent:aria")
    assert figures["Last activity"] is None and body["unavailable"] == ["the agent's sessions", "the agent's tool calls"]


def test_the_layer_of_the_api_client_is_not_named_as_the_skill_is(api):
    client, _, _, _ = api
    body = client.get("/flow").json()
    node = next(node for node in body["nodes"] if node["id"] == "api_client")
    assert (node["label"], node["sub"]) == ("API client", "how every skill reaches the API")
    assert next(layer["label"] for layer in body["layers"] if layer["key"] == "api_client") == "API client"


def test_skills_opens_on_the_skills_of_the_registry_with_their_calls_and_a_skill_on_its_tools(api, monkeypatch):
    client, session, _, flow = api
    monkeypatch.setattr(flow, "skill_registry", lambda: REGISTRY)
    session.rows["calls"] = [("aria", "goals", True, 6), ("aria", "goals", False, 1), ("analyst", "tickets", True, 3), (None, "health", True, 1)]
    body, figures, groups = _node(client, "skills")
    assert figures == {"Skills": 3, "Called in the period": 3, "Tool calls of the period": 11, "Failed tool calls": 1}
    assert [(row["label"], row["count"], row["failures"]) for row in groups["skills"]] == [
        ("goals", 7, 1), ("tickets", 3, 0), ("health", 1, 0), ("idle", 0, 0)]
    goals, tickets = groups["skills"][:2]
    assert (goals["layer"], goals["tools"], goals["agents"], goals["sub"]) == ("L2", 2, ["Aria"], "L2 · 2 tools · held by 1")
    assert tickets["agents"] == ["Aria", "analyst"] and groups["skills"][3]["tools"] is None
    # Drawn under the node: the skills that were called, busiest first, and the line of each agent that called one.
    assert [(child["id"], child["read"]) for child in body["children"]] == [("skill:goals", True), ("skill:tickets", True), ("skill:health", True)]
    assert {(edge["source"], edge["target"]): edge["count"] for edge in body["edges"]} == {
        ("agent:aria", "skill:goals"): 7, ("agent:analyst", "skill:tickets"): 3, ("agent:other", "skill:health"): 1}
    assert body["more_children"] == 0 and body["link"] == FLOW["links"]["skills"]
    # The skills of the registry that no row of the period names are counted by the read: "idle".
    assert body["not_called"] == 1
    monkeypatch.setitem(flow._FLOW, "children", 2)
    body, _, _ = _node(client, "skills")
    assert len(body["children"]) == 2 and body["more_children"] == 1 and len(body["edges"]) == 2
    # One skill: the tools of its manifest and those its rows name, with calls and failures.
    session.rows["calls"] = [("a", True, 4), ("a", False, 2), ("zz", True, 1)]
    body, figures, groups = _node(client, "skill:goals")
    assert figures == {"Layer": "L2", "Tools": 2, "Tool calls of the period": 7, "Failed tool calls": 2}
    assert [(row["label"], row["count"], row["failures"], row.get("sub")) for row in groups["tools"]] == [
        ("a", 6, 2, None), ("zz", 1, 0, "called, not in its manifest"), ("b", 0, 0, None)]
    assert groups["agents"] == [{"label": "Aria"}] and body["kind"] == "skill"
    # Under a pressed skill: its tools that were called, busiest first, each with its failures; the rest is counted.
    assert [(child["id"], child["label"], child["count"], child["failures"]) for child in body["children"]] == [
        ("tool:goals:a", "a", 6, 2), ("tool:goals:zz", "zz", 1, 0)] and body["more_children"] == 0
    monkeypatch.setitem(flow._FLOW, "children", 1)
    body, _, _ = _node(client, "skill:goals")
    assert [child["label"] for child in body["children"]] == ["a"] and body["more_children"] == 1
    session.rows["calls"] = []
    assert client.get("/flow/node/skill:nothing").status_code == 404


def test_engine_models_api_and_a_store_group_open_on_what_is_stored(api, monkeypatch):
    client, session, _, flow = api
    ran = datetime.now(timezone.utc) - timedelta(minutes=5)
    session.rows.update({
        "aria_engine.cron_jobs": [("j2", "Never", "analyst", False, None, None), ("j1", "Morning", "aria", True, ran, "success")],
        "open runs": [("aria", "cron", 1)],
        "usage": [("m-1", "p1", 100, 20, 5), ("m-2", "p1", 10, 2, 1), ("m-1", "p2", 1, 1, 1)],
        "pg_stat_user_tables": [("aria_data", "memories", 120), ("aria_data", "thoughts", 40), ("aria_data", "elsewhere", 9)],
    })
    body, figures, groups = _node(client, "engine")
    assert figures == {"Scheduled jobs": 2, "Enabled": 1, "Sessions running now": 1, "Runs open now": 1}
    assert groups["jobs"] == [{"label": "Morning", "sub": "Aria · enabled · success", "time": ran.isoformat()},
                              {"label": "Never", "sub": "analyst · disabled · never run", "time": None}]
    assert groups["running"] == [{"label": "Aria", "node": "agent:aria", "sub": "busy"}]
    assert groups["runs"] == [{"label": "Aria · cron", "count": 1}]
    assert [child["id"] for child in body["children"]] == ["job:j1", "job:j2"] and body["edges"] == []
    # The models are named as the catalog names them, else as their usage rows do; no name is typed in the code.
    monkeypatch.setattr(flow, "model_names", lambda: {"m-1": "Model One"})
    body, figures, groups = _node(client, "gateway")
    assert figures == {"Models used": 2, "Provider requests": 7, "Tokens in": 111, "Tokens out": 23, "Models of the catalog": 1}
    assert [(row["label"], row["key"], row["count"], row["tokens_in"], row["tokens_out"]) for row in groups["models"]] == [
        ("Model One", "m-1", 6, 101, 21), ("m-2", "m-2", 1, 10, 2)]
    assert [(edge["source"], edge["target"], edge["count"]) for edge in body["edges"]] == [("engine", "model:m-1", 6), ("engine", "model:m-2", 1)]
    body, figures, groups = _node(client, "provider")
    assert [(row["label"], row["count"]) for row in groups["providers"]] == [("p1", 6), ("p2", 1)] and figures["Providers used"] == 2
    assert [edge["source"] for edge in body["edges"]] == ["gateway", "gateway"] and body["link"] == FLOW["links"]["models"]
    # The routers are those of the application that answers.
    body, figures, groups = _node(client, "api")
    assert groups["routers"] == [{"label": "flow", "count": 2}] and figures == {"Routers": 1, "Routes": 2}
    # A store group: the estimate of the database's statistics and the rows written, table by table.
    body, figures, groups = _node(client, "store:memory")
    assert figures == {"Tables": 7, "Rows, estimated": 160, "Rows written in the period": 7}
    assert groups["tables"][0] == {"label": "aria_data.memories", "count": 2, "sub": "about 120 rows", "estimate": 120}
    assert [child["id"] for child in body["children"][:2]] == ["table:aria_data.thoughts", "table:aria_data.memories"]
    assert {edge["target"]: edge["count"] for edge in body["edges"]} == {"table:aria_data.thoughts": 5, "table:aria_data.memories": 2}
    assert all(edge["source"] == "orm" and edge["kind"] == "write" for edge in body["edges"])
    assert any("FROM pg_stat_user_tables" in sql and "schemaname IN" in sql for sql, _ in session.sent)
    assert body["link"] == FLOW["links"]["store:memory"]
    # A node without an inside answers its words; the ORM, the tables its models map.
    body, figures, _ = _node(client, "orm")
    assert figures["Tables the models map"] >= 20 and body["children"] == [] and body["link"] is None
    assert _node(client, "operator")[0]["kind"] == "operator"
    assert all(sql.lstrip().startswith("SELECT") for sql, _ in session.sent)


def test_an_unknown_node_is_not_found_and_a_source_that_fails_gives_null(api, monkeypatch):
    client, session, listed, flow = api
    for unknown in ("nothing", "agent:ghost", "store:nothing", "table:aria_data.memories"):
        assert client.get(f"/flow/node/{unknown}").status_code == 404
    assert client.post("/flow/node/skills").status_code == 405 and client.get("/flow/node/skills", params={"minutes": 0}).status_code == 422
    assert _node(client, "engine", minutes=10 ** 7)[0]["period"]["minutes"] == FLOW["max_minutes"]
    session.broken = {"calls", "pg_stat_user_tables", "usage", "aria_engine.cron_jobs"}
    monkeypatch.setattr(flow, "skill_registry", lambda: None)
    monkeypatch.setattr(flow, "model_names", lambda: None)
    listed["agents"] = None
    body, figures, groups = _node(client, "skills")
    assert body["unavailable"] == ["the agent list", "the skill registry", "tool calls"]
    assert set(figures.values()) == {None} and groups["skills"] is None and body["children"] == []
    body, figures, groups = _node(client, "store:memory")
    assert body["unavailable"] == ["the agent list", "row estimates"] and figures["Rows, estimated"] is None
    assert figures["Rows written in the period"] == 7 and groups["tables"][0]["sub"] == "estimate not available"
    body, figures, groups = _node(client, "gateway")
    assert body["unavailable"] == ["the agent list", "the model catalog", "provider requests"]
    assert groups["models"] is None and figures["Provider requests"] is None and body["edges"] == []
    body, figures, groups = _node(client, "engine")
    assert figures["Scheduled jobs"] is None and figures["Sessions running now"] is None and groups["jobs"] is None
    assert session.rollbacks == 4
    # Without the agent list an agent is not a node; the one node of all agents still answers.
    assert client.get("/flow/node/agent:aria").status_code == 404 and _node(client, "agent:other")[0]["label"] == "Agents"
