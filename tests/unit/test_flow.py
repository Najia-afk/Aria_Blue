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
    "aria_data.model_usage": [("final", "operator_chat", "p1", None, 5), ("final", "agent", "p1", None, 6), ("final", None, "p2", None, 1)],
    "aria_engine.recall_log": [("semantic", "sent", 3), ("semantic", "nothing_found", 1),
                               ("semantic", "off_by_policy", 9), ("archive", "sent", 2)],
    "aria_engine.chat_messages": [("operator", 4), ("editor", 2)],
    "aria_engine.chat_messages_archive": [("operator", 1), ("endpoint:telegram", 3)],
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
    table = re.search(r"FROM ([^(\s]\S*)", sql).group(1)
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
        "triggers", "turn", "agents", "skills", "api_client", "api", "orm", "database", "endpoints", "models"]
    assert [layer.get("outside", False) for layer in body["layers"]] == [False] * 9 + [True]
    by_layer = {}
    for node in body["nodes"]:
        by_layer.setdefault(node["layer"], []).append(node["id"])
    # The agents are those of the agent list, and one node for an id the list does not hold (a run of "ghost").
    assert by_layer["agents"] == ["agent:aria", "agent:analyst", "agent:publisher", "agent:other", "agent:none"]
    assert [node["id"] for node in body["nodes"] if node.get("isolated")] == ["agent:publisher"]
    assert by_layer["database"] == [f"store:{key}" for key, _, _ in flow.STORE_GROUPS]
    assert by_layer["models"] == ["gateway", "model_service", "provider", "models"]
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
    assert [count("chat_engine", f"agent:{name}", "schedule") for name in ("aria", "analyst", "publisher", "other")] == [5, 0, 0, 2]
    assert edges["chat_engine", "agent:aria", "schedule"]["parts"] == [{"label": "success", "count": 4}, {"label": "none", "count": 1}]
    assert count("agent:aria", "agent:analyst", "delegation") == 2 and count("agent:none", "agent:analyst", "delegation") == 1
    assert count("agent:aria", "skills", "tool") == 7 and count("agent:publisher", "skills", "tool") == 0
    assert count("skills", "api_client", "tool") == count("api_client", "guards", "tool") == count("guards", "api", "tool") == 11
    # What was written to her, live and archived, by the way it came in; each way has one line into the chat engine.
    assert [count(door, "chat_engine", "chat") for door in ("operator", "editor", "endpoint:telegram")] == [5, 2, 3]
    read = next(sql for sql, _ in api[1].sent if "FROM aria_engine.chat_messages JOIN" in sql)
    assert "participant_kind IS NULL" in read and "created_at >=" in read
    # Provider requests by class and by provider.
    assert count("chat_engine", "gateway", "model") == 12
    assert edges["provider", "models", "model"]["parts"] == [{"label": "p1", "count": 11}, {"label": "p2", "count": 1}]
    # 16-Z: every model call passes the model service, as the catalog of models routes it: no line goes round it.
    assert count("gateway", "model_service", "model") == count("model_service", "provider", "model") == 12 and ("gateway", "provider", "model") not in edges
    # Recall outcomes are counted; they do not prove an embedding request was made.
    embedding = edges["chat_engine", "model_service", "embedding"]
    assert embedding["basis"] == "declared" and embedding["count"] is None
    assert count("chat_engine", "store:memory", "recall") == 4
    assert "retrieval failure" in edges["chat_engine", "store:memory", "recall"]["what"]
    assert count("chat_engine", "store:sessions", "recall") == 2
    assert [count("orm", f"store:{key}", "write") for key in ("memory", "tickets_goals", "sessions", "usage", "social")] == [7, 1, 40, 12, 3]
    assert count("api", "orm", "write") == 63 and count("skills", "endpoint:moltbook", "post") == 1
    assert count("agent:aria", "store:tickets_goals", "ticket") == 2 and count("agent:analyst", "store:tickets_goals", "result") == 1
    assert all(edge["what"] and (edge["count"] is None or isinstance(edge["count"], int)) for edge in body["edges"])
    assert body["unavailable"] == []


def test_missing_recall_log_is_not_reported_as_zero_embedding_requests(api):
    client, session, _, _ = api
    session.broken.add("aria_engine.recall_log")
    body = client.get("/flow").json()
    edges = _edges(body)
    assert "recalls" in body["unavailable"]
    assert edges["chat_engine", "store:memory", "recall"]["count"] is None
    route = edges["chat_engine", "model_service", "embedding"]
    assert route["basis"] == "declared" and route["count"] is None


def test_the_route_only_reads_and_the_period_is_bounded_by_the_catalog(api):
    client, session, _, _ = api
    before = datetime.now(timezone.utc)
    body = client.get("/flow", params={"minutes": 10 ** 7}).json()
    assert body["period"]["minutes"] == FLOW["max_minutes"] and body["periods"] == FLOW["periods"]
    assert body["refresh_seconds"] == FLOW["refresh_seconds"]
    assert 8 <= len(session.sent) <= 18 and all(sql.lstrip().startswith("SELECT") for sql, _ in session.sent)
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
    assert edges["chat_engine", "agent:other", "schedule"]["count"] == 7
    assert [edge["count"] for edge in _edges(body, "tool").values()] == [None] * (4 + len(FLOW["endpoints"]))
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
        "engine", "agent:aria", "skills", "guards", "api", *(f"store:{key}" for key, _, _ in flow.STORE_GROUPS), "gateway", "provider", "models"]
    # Two runs of an unlisted id, a delegation whose starter is archived, a tool call without an agent.
    other = nodes["agent:other"]
    assert (other["label"], other["count"], other["sub"], other["parent"]) == ("Not in the agent list", 2, "1 id · 2 rows of the period", None)
    assert (nodes["agent:none"]["label"], nodes["agent:none"]["count"], nodes["agent:none"]["sub"]) == ("No agent recorded", 2, "2 rows of the period")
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
    assert body["label"] == "Not in the agent list" and groups["ids"] is not None
    assert "agent_id IS NOT NULL" in session.sent[-1][0] and "NOT IN" in session.sent[-1][0]
    body, _, groups = _node(client, "agent:none")
    assert body["label"] == "No agent recorded" and "ids" not in groups and "agent_id IS NULL" in session.sent[-1][0]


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
    # Drawn under the node: every skill, what moved first and the idle after it (16-T), and the line of each agent that called one.
    assert [(child["id"], child["read"], child["count"]) for child in body["children"]] == [
        ("skill:goals", True, 7), ("skill:tickets", True, 3), ("skill:health", True, 1), ("skill:idle", True, 0)]
    assert {(edge["source"], edge["target"]): edge["count"] for edge in body["edges"]} == {
        ("agent:aria", "skill:goals"): 7, ("agent:analyst", "skill:tickets"): 3, ("agent:none", "skill:health"): 1}
    assert body["more_children"] == 0 and body["link"] == FLOW["links"]["skills"]
    # One rule for what had no traffic (16-T): it is a child like the others, and the read counts the idle, drawn or not.
    assert body["idle"] == 1 and "not_called" not in body
    monkeypatch.setitem(flow._FLOW, "children", 2)
    body, _, _ = _node(client, "skills")
    assert len(body["children"]) == 2 and body["more_children"] == 2 and len(body["edges"]) == 2 and body["idle"] == 1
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
        "usage": [(None, "m-1", None, "p1", 100, 20, 5), (None, "m-2", None, "p1", 10, 2, 1), (None, "m-1", None, "p2", 1, 1, 1)],
        "pg_stat_user_tables": [("aria_data", "memories", 120), ("aria_data", "thoughts", 40), ("aria_data", "elsewhere", 9)],
    })
    body, figures, groups = _node(client, "engine")
    assert figures == {"Scheduled jobs": 2, "Enabled": 1, "Sessions running now": 1, "Runs open now": 1}
    assert groups["jobs"] == [{"label": "Morning", "sub": "Aria · enabled · success", "time": ran.isoformat()},
                              {"label": "Never", "sub": "analyst · disabled · never run", "time": None}]
    assert groups["running"] == [{"label": "Aria", "node": "agent:aria", "sub": "busy"}]
    assert groups["runs"] == [{"label": "Aria · cron", "count": 1}]
    assert [child["id"] for child in body["children"]] == ["job:j1", "job:j2"] and body["edges"] == []
    # A job without a run in the period is idle (16-T): its count is 0, and the read says how many are.
    assert [child["count"] for child in body["children"]] == [0, 0] and body["idle"] == 2
    session.rows["aria_engine.runs"] = [("j2", 4)]
    body, _, _ = _node(client, "engine")
    assert [(child["id"], child["count"]) for child in body["children"]] == [("job:j2", 4), ("job:j1", 0)] and body["idle"] == 1
    # The models are named as the catalog names them, else as their usage rows do; no name is typed in the code.
    monkeypatch.setattr(flow, "model_names", lambda: {"m-1": "Model One"})
    monkeypatch.setattr(flow, "model_serving", lambda: ({"m-1": "p-one"}, []))
    body, figures, groups = _node(client, "models")
    assert figures == {"Models used": 2, "Model calls": 7, "Tokens in": 111, "Tokens out": 23, "Models of the catalog": 1}
    assert [(row["label"], row["key"], row["count"], row["tokens_in"], row["tokens_out"]) for row in groups["models"]] == [
        ("Model One", "m-1", 6, 101, 21), ("m-2", "m-2", 1, 10, 2)]
    assert [(edge["source"], edge["target"], edge["count"]) for edge in body["edges"]] == [("provider:p-one", "model:m-1", 6), ("provider:p1", "model:m-2", 1)]
    body, figures, groups = _node(client, "provider")
    assert [(row["label"], row["count"]) for row in groups["providers"]] == [("p-one", 6), ("p1", 1)] and figures["Providers used"] == 2
    assert [edge["source"] for edge in body["edges"] if edge["target"].startswith("provider:")] == ["model_service", "model_service"] and body["link"] == FLOW["links"]["models"]
    # The routers are those of the application that answers.
    body, figures, groups = _node(client, "api")
    assert groups["routers"] == [{"label": "flow", "count": 3}] and figures == {"Routers": 1, "Routes": 3}
    # A store group: the estimate of the database's statistics and the rows written, table by table.
    body, figures, groups = _node(client, "store:memory")
    # 16-T: the tables of a group are those the catalog's rule puts in it, of all the ORM maps.
    held = next(len(tables) for key, _, tables in flow.STORE_GROUPS if key == "memory")
    assert figures == {"Tables": held, "Rows, estimated": 160, "Rows written in the period": 7}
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


def test_a_table_that_is_not_counted_is_a_dash_with_its_reason_and_idle_and_a_router_has_no_count(api):
    client, _, _, flow = api
    body, _, groups = _node(client, "store:memory")
    held = next(tables for key, _, tables in flow.STORE_GROUPS if key == "memory")
    uncounted = [name for name, created in held if created is None]
    # 16-U: "not counted" is never a phrase down a column: a dash, and why as its title; such a table is idle.
    assert uncounted and [row["label"] for row in groups["tables"] if row.get("uncounted") == flow.NOT_COUNTED] == uncounted
    assert not [row for row in groups["tables"] if "not counted" in row["sub"]]
    dashes = [child for child in body["children"] if child.get("counted") is False]
    assert all((child["sub"], child["title"], child["count"]) == ("—", flow.NOT_COUNTED, None) for child in dashes)
    assert not [child for child in body["children"] if "not counted" in child["sub"]]
    assert body["idle"] == len(held) - 2 and body["limit"] == FLOW["children"]
    routers = client.get("/flow/node/api").json()
    assert routers["idle"] == 0 and all(child["no_count"] and child["count"] is None for child in routers["children"])


def test_every_way_in_starts_a_turn_in_the_chat_engine_and_the_api_is_entered_through_security_and_guards(api):
    client, session, _, flow = api
    body = client.get("/flow").json()
    by_layer = {}
    for node in body["nodes"]:
        by_layer.setdefault(node["layer"], []).append(node["id"])
    assert by_layer["triggers"] == ["operator", "editor", "engine"] and by_layer["turn"] == ["chat_engine"] and by_layer["api"] == ["guards", "api"]
    edges = _edges(body)
    # 16-U: no way in points at an agent: each starts a turn, which runs in the chat engine of the API.
    assert not [key for key in edges if key[0] in ("operator", "editor", "engine") and key[1].startswith("agent:")]
    assert edges["operator", "chat_engine", "chat"]["count"] == 5 and edges["engine", "chat_engine", "schedule"]["count"] == 7
    assert edges["engine", "store:sessions", "write"]["count"] == 7
    # What the code declares and nothing counts says so: no count, no parts.
    stated = {key: edge for key, edge in edges.items() if edge.get("basis") == "declared"}
    assert set(stated) == {("operator", "api", "dashboard"), ("engine", "skills", "job"),
                           ("chat_engine", "model_service", "embedding"), ("model_service", "provider", "embedding"),
                           *((f"endpoint:{end['key']}", "guards", "webhook") for end in FLOW["endpoints"] if end.get("receives"))}
    assert all(edge["count"] is None and edge["parts"] == [] and edge["what"] for edge in stated.values())
    # A tool call is a request and its answer, in the layers and in a trace, which enters the API through the guards.
    assert [kind["key"] for kind in body["kinds"] if kind["both"]] == ["chat", "tool", "request"] and body["legend"] == FLOW["legend"]
    steps = {kind["key"]: kind for kind in FLOW["trace"]["kinds"]}
    assert steps["request"]["through"] == ["api_client", "guards"] and {key for key, kind in steps.items() if kind.get("both")} == {"chat", "tool", "request", "leaves"}
    assert not steps["read"].get("both") and steps["read"]["back"] is True and steps["schedule"]["through"] == "chat_engine"
    # The box of the guards: the refusals of the period by guard, with the reading of GET /security-events/guards.
    from aria_engine import guard_events

    session.rows["aria_data.security_events"] = [(3,)]
    node, figures, groups = _node(client, "guards")
    stored = list(guard_events.GUARDS)
    assert stored and set(flow.declared_code.GUARDS) <= set(stored)
    assert {row["label"]: row["count"] for row in groups["guards"] if row["label"] in stored} == dict.fromkeys(stored, 3)
    # The security middleware counts in memory: it is named, with a dash and why, never with a 0.
    assert [row["label"] for row in groups["guards"] if row.get("uncounted") == flow.NOT_STORED] == [one["label"] for one in FLOW["entrance"]]
    assert figures["Guards"] == len(stored) + len(FLOW["entrance"]) and figures["Refusals of the period"] == 3 * len(stored)
    assert node["what"] == flow._box("guards")["what"] and node["edges"] == [] and node["kind"] == "guards"
    read = [sql for sql, _ in session.sent if "security_events" in sql]
    assert len(read) >= len(stored) and all(sql.lstrip().startswith("SELECT") and "created_at >=" in sql for sql in read)
    # A guard that refused nothing is idle; a reading that fails is said, not counted as none.
    session.rows["aria_data.security_events"] = [(0,)]
    quiet = client.get("/flow/node/guards").json()
    assert quiet["idle"] == len(quiet["children"]) + quiet["more_children"]
    session.broken.add("aria_data.security_events")
    node, figures, _ = _node(client, "guards")
    assert figures["Refusals of the period"] is None and "refusals of the guards" in node["unavailable"]


def test_the_models_row_is_her_gateway_the_providers_and_the_models_and_an_embedding_enters_at_the_service(api, monkeypatch):
    import yaml
    from aria_engine import telemetry

    client, session, _, flow = api
    # The provider of a model is its provider_label, read through the loader: `provider` is the same library for all.
    catalog, real = yaml.safe_load((REPO / "aria_models/models.yaml").read_text(encoding="utf-8"))["models"], flow.model_serving()
    if real and real[0]:
        assert all(real[0][key] == catalog[key]["provider_label"] != catalog[key]["provider"] for key in real[0])
        assert set(real[1]) == {key for key, entry in catalog.items() if entry.get("type") == "embedding"} and real[1]
    body = client.get("/flow").json()
    assert [node["id"] for node in body["nodes"] if node["layer"] == "models"] == ["gateway", "model_service", "provider", "models"]
    edges = _edges(body)
    # A chat request: the turn, her gateway, the provider, the model, measured. It does not pass the service.
    way = (("chat_engine", "gateway", "model"), ("gateway", "model_service", "model"), ("model_service", "provider", "model"),
           ("provider", "models", "model"))
    assert [edges[key]["count"] for key in way] == [12, 12, 12, 12] and ("gateway", "provider", "model") not in edges
    # The embedding route is declared; recall rows cannot count outbound requests.
    query = edges["chat_engine", "model_service", "embedding"]
    assert query["basis"] == "declared" and query["count"] is None and "not a count" in query["what"]
    onward = edges["model_service", "provider", "embedding"]
    assert onward["basis"] == "declared" and onward["count"] is None and "not in the usage rows" in onward["what"]
    # Her gateway opens on what kept a call back, by the kind of usage row the catalog names, and on the requests by class.
    kinds = [gate["kind"] for gate in FLOW["gateway"]["refusals"]]
    assert set(kinds) <= telemetry.OTHER_USAGE_KINDS and not set(kinds) & telemetry.PROVIDER_REQUEST_KINDS
    kept, sent = kinds[0], sorted(telemetry.PROVIDER_REQUEST_KINDS)[:2]
    session.rows["aria_data.model_usage"] = [(sent[0], "agent", "p", None, 6), (sent[1], "operator_chat", "p", None, 3), (kept, "agent", None, None, 2), (FLOW["gateway"]["beside"][0]["kind"], None, "p", None, 9)]
    node, figures, groups = _node(client, "gateway")
    assert figures == {"Model rows of the period": 11, "Requests counted against her allowance": 9, "Kept back or refused": 2, "Kind not recorded": 0}
    assert {row["key"]: row["count"] for row in groups["guards"] if "uncounted" not in row} == {kind: 2 if kind == kept else 0 for kind in kinds}
    assert [row["key"] for row in groups["guards"] if row.get("uncounted") == flow.NOT_RECORDED] == [gate["key"] for gate in FLOW["gateway"]["unstored"]]
    assert {row["label"]: row["count"] for row in groups["classes"]} == {"agent": 8, "operator_chat": 3}
    assert node["idle"] == len(node["children"]) - 1 and node["what"] == flow._box("gateway")["what"]
    # The providers: by the provider the catalog gives the model, else the one the row names; one without a request at 0.
    monkeypatch.setattr(flow, "model_names", lambda: {"m-1": "Model One", "e-1": "Embedder"})
    monkeypatch.setattr(flow, "model_serving", lambda: ({"m-1": "runtime-a", "e-1": "runtime-b"}, ["e-1"]))
    session.rows["usage"] = [(None, "m-1", None, "library", 100, 20, 5), (None, "m-9", None, "elsewhere", 1, 1, 1)]
    _, _, groups = _node(client, "provider")
    assert [(row["label"], row["count"]) for row in groups["providers"]] == [("runtime-a", 5), ("elsewhere", 1), ("runtime-b", 0)]
    # The models: each with its provider; the embedding model stands with its runtime, without a figure and why.
    node, _, groups = _node(client, "models")
    rows = {row["key"]: row for row in groups["models"]}
    assert rows["m-1"]["sub"].endswith("runtime-a") and rows["m-9"]["sub"].endswith("elsewhere")
    assert rows["e-1"]["uncounted"] == flow.NOT_IN_USAGE and rows["e-1"]["sub"] == "runtime-b" and rows["e-1"]["label"] == "Embedder"
    child = next(child for child in node["children"] if child["id"] == "model:e-1")
    assert (child["sub"], child["counted"], child["count"]) == ("—", False, None) and child["title"].startswith("runtime-b")
    # A line from each provider to each of its models, with the rows of the two together; the box stands for a closed provider.
    assert [(edge["source"], edge["target"], edge["count"], edge["source_box"]) for edge in node["edges"]] == [
        ("provider:runtime-a", "model:m-1", 5, "provider"), ("provider:elsewhere", "model:m-9", 1, "provider")]
    assert child["groups"][0]["key"] == "providers" and [row["label"] for row in child["groups"][0]["rows"]] == ["runtime-b"]
    # Open, the providers take what enters on each of them (her gateway; the model service for a kind that goes beside
    # it) and send on to the models; a provider's panel lists its models, and the figures add up.
    session.rows["usage"] = [(None, "m-1", None, "library", 100, 20, 5), (None, "m-2", None, "runtime-a", 10, 2, 2), (FLOW["gateway"]["beside"][0]["kind"], "m-8", None, "runtime-a", 9, 0, 4)]
    node, _, _ = _node(client, "provider")
    assert [(edge["source"], edge["target"], edge["count"]) for edge in node["edges"]] == [
        ("model_service", "provider:runtime-a", 11), ("provider:runtime-a", "models", 11)]
    held = next(child for child in node["children"] if child["id"] == "provider:runtime-a")
    assert [(row["label"], row["count"]) for row in held["groups"][0]["rows"]] == [("Model One", 5), ("m-8", 4), ("m-2", 2)]
    assert sum(row["count"] for row in held["groups"][0]["rows"]) == held["count"] == 11
    assert (held["sub"], held["title"]) == ("11", "runtime-a: 11 model rows of the period")


def test_the_endpoints_outside_are_the_catalogs_with_the_calls_of_their_skills_and_the_posts_of_their_platforms(api):
    client, session, _, flow = api
    ends = FLOW["endpoints"]
    assert ends and all(end["label"] and end["sub"] and end["icon"] and end["skills"] and end["what"] for end in ends)
    # Every skill a rule names exists.
    assert all((REPO / "aria_skills" / skill / "skill.json").is_file() for end in ends for skill in end["skills"])
    first, posting = ends[0], next(end for end in ends if end.get("platforms"))
    session.rows["aria_data.skill_invocations"] = [("aria", first["skills"][0], 4), ("aria", "goals", 7)]
    session.rows["aria_data.social_posts"] = [(posting["platforms"][0], 2)]
    body = client.get("/flow").json()
    nodes = [node for node in body["nodes"] if node["role"] == "endpoint"]
    assert [(node["id"], node["label"], node["sub"], node["icon"], node["layer"], node["opens"]) for node in nodes] == [
        (f"endpoint:{end['key']}", end["label"], end["sub"], end["icon"], FLOW["endpoints_layer"], False) for end in ends]
    # They are a layer of their own, the last one, after the database.
    assert [(layer["key"], layer.get("outside", False)) for layer in body["layers"]][-2] == (FLOW["endpoints_layer"], False)
    edges = _edges(body)
    # The calls leave from Skills, not from the API: the count of the endpoint's skills; an endpoint without one is at 0.
    assert [edges["skills", f"endpoint:{end['key']}", "tool"]["count"] for end in ends] == [4] + [0] * (len(ends) - 1)
    assert edges["skills", f"endpoint:{first['key']}", "tool"]["parts"] == [{"label": first["skills"][0], "count": 4}]
    assert not [key for key in edges if key[0] == "api" and key[1].startswith("endpoint:")]
    # A post sent ends on the endpoint of its platform, and on nothing else.
    assert edges["skills", f"endpoint:{posting['key']}", "post"]["count"] == 2
    assert not [key for key in edges if key[2] == "post" and not key[1].startswith("endpoint:")]
    # An endpoint that also sends to the API: declared, into security and guards.
    receiving = [end for end in ends if end.get("receives")]
    assert receiving and all(edges[f"endpoint:{end['key']}", "guards", "webhook"]["basis"] == "declared" for end in receiving)
    # Its panel: the calls of the period by tool, with their failures; a tool leads to its trace.
    skill = first["skills"][0]
    session.rows["calls"] = [(skill, "t-one", True, 3), (skill, "t-one", False, 1), (skill, "t-two", True, 2)]
    node, figures, groups = _node(client, f"endpoint:{first['key']}")
    assert figures == {"Tool calls of the period": 6, "Failed tool calls": 1} and node["what"] == first["what"] and node["children"] == []
    called = {row["label"]: (row["count"], row["failures"], row["sub"], row["trace"]) for row in groups["tools"] if row["count"]}
    assert called == {"t-one": (4, 1, skill, f"tool:{skill}:t-one"), "t-two": (2, 0, skill, f"tool:{skill}:t-two")}
    assert [row["label"] for row in groups["skills"]] == first["skills"] and client.get("/flow/node/endpoint:nothing").status_code == 404
    read = next(sql for sql, _ in session.sent if "skill_invocations" in sql and "tool_name" in sql)
    assert read.lstrip().startswith("SELECT") and "created_at >=" in read and "skill_name IN" in read
    # No key, label, skill or platform of an endpoint is typed in the route or in the script.
    named = {word for end in ends for word in (end["key"], end["label"], *end["skills"], *end.get("platforms", []))}
    route = ast.parse(Path(flow.__file__).read_text(encoding="utf-8"))
    assert not {node.value for node in ast.walk(route) if isinstance(node, ast.Constant) and isinstance(node.value, str)} & named
    script = (REPO / "src/web/static/js/flow.js").read_text(encoding="utf-8")
    assert not (set(re.findall(r"['\"`]([A-Za-z0-9_.:-]+)['\"`]", script)) & named) - {"x"}


def test_an_endpoint_is_traced_back_to_the_tools_that_reach_it_and_to_the_agents_and_jobs_that_called_them(traced, monkeypatch):
    from collections import Counter

    import routers.flow as flow

    client = traced if hasattr(traced, "get") else next(part for part in traced if hasattr(part, "get"))
    monkeypatch.setitem(flow._FLOW, "endpoints", [{"key": "outside", "label": "Outside", "sub": "a place", "icon": "#", "skills": ["goals"], "what": "x"}])
    body = client.get("/flow/trace", params={"from": "endpoint:outside"}).json()
    assert body["from"] == {"id": "endpoint:outside", "kind": "endpoint", "label": "Outside"}
    steps, called = body["steps"], Counter()
    for step in steps:
        if step["kind"] == "tool" and step["basis"] == "measured":
            called[step["target"]] += step["count"]
    leaving = [step for step in steps if step["kind"] == "leaves"]
    # Each tool of the endpoint's skills goes on to it: measured with the calls of the tool, else declared without a count.
    assert leaving and called and {step["target"] for step in leaving} == {"endpoint:outside"}
    assert {step["source"]: step["count"] for step in leaving if step["basis"] == "measured"} == dict(called)
    assert all("count" not in step for step in steps if step["basis"] == "declared")
    assert any(step["kind"] == "schedule" for step in steps) and "endpoint" in [group["key"] for group in body["groups"] if group["rows"]]
    # It is in the filter's list, an agent's trace goes on to it, and an unknown one is not found.
    assert {"id": "endpoint:outside", "kind": "endpoint", "label": "Outside", "sub": "a place"} in client.get("/flow/trace").json()["items"]
    assert [step for step in client.get("/flow/trace", params={"from": "agent:aria"}).json()["steps"] if step["kind"] == "leaves"]
    assert client.get("/flow/trace", params={"from": "endpoint:nothing"}).status_code == 404


def _recording(monkeypatch, flow, callers=()):
    """The request log records since `began`; its requests by caller are `callers`."""
    began = datetime(2026, 12, 19, 8, 0, tzinfo=timezone.utc)

    async def since(db):
        return began

    async def by_caller(db, since, until):
        return [{"caller": caller, "method": method, "route": route, "requests": requests, "failures": failures, "ms_avg": 1.0}
                for caller, method, route, requests, failures in callers]

    monkeypatch.setattr(flow.request_flow, "recording_since", since)
    monkeypatch.setattr(flow.request_flow, "measured_callers", by_caller)
    return began.isoformat()


def test_what_the_request_log_measured_is_on_the_lines_and_on_the_routers_and_the_log_does_not_show_itself(api, monkeypatch):
    import request_log
    from aria_skills import request_origin

    client, session, _, flow = api
    kinds, own = FLOW["measured"]["callers"], request_log.own_table()
    # The kinds of caller the catalog names are those the log stores.
    assert set(kinds.values()) <= {value for module in (request_log, request_origin) for value in vars(module).values() if isinstance(value, str)}
    # Before the log holds a row: the page is told so and every line is what it was.
    body = client.get("/flow").json()
    edges = _edges(body)
    assert body["recording"] == {"since": None, "words": FLOW["measured"]["not_yet"]}
    assert edges["operator", "api", "dashboard"]["basis"] == "declared" and ("skills", "api_client", "tool") in edges
    assert not _edges(body, "touched") and not _edges(body, "request") and FLOW["legend"][-1] in body["legend"]
    began = _recording(monkeypatch, flow, [
        (kinds["tool"], "GET", "/flow", 9, 2), (kinds["dashboard"], "GET", "/flow/node/{node_id}", 5, 0),
        (kinds["scheduler"], "POST", f"{request_log.settings()['chat_routes'][0]}/sessions", 4, 0), (kinds["scheduler"], "GET", "/elsewhere", 1, 1),
        (kinds["operator_chat"], "POST", "/elsewhere", 3, 0)])
    # (skill, tool, agent, method, route, tables read, tables written, requests, failures, ms): the log's groups.
    session.rows["aria_engine.request_log"] = [
        ("goals", "a", "aria", "GET", "/flow", ["aria_data.memories", own], [], 6, 1, 60),
        ("tickets", "t", "aria", "POST", "/flow", [], ["aria_data.memories", "aria_data.tickets"], 3, 1, 30),
        (None, None, None, "GET", "/flow/node/{node_id}", ["aria_data.tickets"], [own], 5, 0, 10)]
    body = client.get("/flow").json()
    edges = _edges(body)
    assert body["recording"] == {"since": began, "words": FLOW["measured"]["since"]} and body["unavailable"] == []
    # From the skills into the API: the requests of tools, by skill; the tool calls no longer stand for them.
    for pair in (("skills", "api_client"), ("api_client", "guards"), ("guards", "api")):
        assert (edges[(*pair, "request")]["count"], edges[(*pair, "request")]["parts"]) == (
            9, [{"label": "goals", "count": 6}, {"label": "tickets", "count": 3}]) and (*pair, "tool") not in edges
    # The dashboard's line is measured: its count, no basis; the triggers keep their figure and name the second one.
    assert edges["operator", "api", "dashboard"]["count"] == 5 and "basis" not in edges["operator", "api", "dashboard"]
    runs, chat = edges["engine", "chat_engine", "schedule"], edges["operator", "chat_engine", "chat"]
    assert (runs["count"], runs["measured"]["count"], chat["count"], chat["measured"]["count"]) == (7, 4, 5, 3)
    assert runs["measured"]["label"] in runs["what"].replace("requests", "Requests", 1) or "second figure" in runs["what"]
    # Beside the rows written: the requests that read or wrote a table of a group; the log's own table is never one.
    assert edges["api", "orm", "touched"]["count"] == 14 and edges["orm", "store:memory", "write"]["count"] == 7
    assert (edges["orm", "store:memory", "touched"]["count"], edges["orm", "store:memory", "touched"]["parts"]) == (
        9, [{"label": "read", "count": 6}, {"label": "write", "count": 3}])
    assert (edges["orm", "store:tickets_goals", "touched"]["count"], edges["orm", "store:tickets_goals", "touched"]["parts"]) == (
        8, [{"label": "read", "count": 5}, {"label": "write", "count": 3}])
    assert {key[1] for key in _edges(body, "touched")} == {"orm", "store:memory", "store:tickets_goals"}
    assert all(sql.lstrip().startswith("SELECT") for sql, _ in session.sent)
    # An open API box: each router with its requests and failures of the period; a router can be idle now.
    node, figures, groups = _node(client, "api")
    assert figures == {"Routers": 1, "Routes": 3, "Requests of the period": 22, "Failed requests": 3, "Requests on no route of a router": 8}
    assert groups["routers"] == [{"label": "flow", "count": 14, "failures": 2, "sub": "3 routes"}]
    assert [(child["id"], child["count"], child["failures"], child["sub"], "no_count" in child) for child in node["children"]] == [
        ("router:flow", 14, 2, "14 · 2 failed", False)] and node["idle"] == 0
    assert node["children"][0]["title"] == "14 requests, 2 of them refused or failed"
    _recording(monkeypatch, flow, [])
    assert client.get("/flow/node/api").json()["idle"] == 1
    # A log that cannot be read is said, and the lines are what they were.
    session.broken.add("aria_engine.request_log")
    body = client.get("/flow").json()
    assert "the request log" in body["unavailable"] and ("skills", "api_client", "tool") in _edges(body) and not _edges(body, "touched")


def test_a_step_the_request_log_holds_rows_for_is_measured_and_one_before_the_recording_began_stays_declared(traced, monkeypatch):
    import request_log

    client, session, _, flow = traced
    by_key = lambda body: {(step["kind"], step["source"], step["target"]): step for step in body["steps"]}  # noqa: E731
    half = ("request", "read", "write")
    # Before the recording began: the answer says so and that half is declared, without a count.
    body = client.get("/flow/trace", params={"from": "skill:goals"}).json()
    assert body["recording_since"] is None and {step["basis"] for step in body["steps"] if step["kind"] in half} == {"declared"}
    began = _recording(monkeypatch, flow)
    session.rows["other"] = [
        ("goals", "a", "aria", "POST", "/goals", ["aria_data.goals", request_log.own_table()], ["aria_data.goals", "aria_data.tickets"], 4, 1, 40),
        (None, None, None, "GET", "/goals", ["aria_data.goals"], [], 2, 0, 5)]
    body = client.get("/flow/trace", params={"from": "skill:goals"}).json()
    steps = by_key(body)
    assert body["recording_since"] == began
    # The tool's requests on its route: measured, with their count and failures; the declared step is gone.
    asked = steps["request", "tool:goals:a", "route:POST /goals"]
    assert (asked["basis"], asked["count"], asked["failures"], asked["failures_by"]) == ("measured", 4, 1, "in the request log")
    assert asked["guards"] == ["signed_identity"] and len([step for step in body["steps"] if step["id"] == asked["id"]]) == 1
    # Read or write is the row's, not the code's: the code read a write only, the requests read the table too.
    for access in ("read", "write"):
        assert (steps[access, "route:POST /goals", "table:aria_data.goals"]["basis"], steps[access, "route:POST /goals", "table:aria_data.goals"]["count"]) == ("measured", 4)
    assert steps["write", "route:POST /goals", "table:aria_data.tickets"]["count"] == 4
    # A route's requests of another caller measure its tables; the tool that sent none stays declared.
    assert steps["read", "route:GET /goals", "table:aria_data.goals"]["count"] == 2
    assert steps["request", "tool:goals:b", "route:GET /goals"]["basis"] == "declared"
    assert all("count" not in step for step in body["steps"] if step["basis"] == "declared")
    assert all(isinstance(step["count"], int) for step in body["steps"] if step["basis"] == "measured")
    nodes = {node["id"]: node for node in body["nodes"]}
    assert nodes["route:POST /goals"]["basis"] == "measured" and not [node for node in nodes if "request_log" in node]
    # A trace that began at a table keeps to it; the log's own table is nothing to trace and is not listed.
    body = client.get("/flow/trace", params={"from": "table:aria_data.goals"}).json()
    assert "table:aria_data.tickets" not in {node["id"] for node in body["nodes"]}
    assert by_key(body)["write", "route:POST /goals", "table:aria_data.goals"]["basis"] == "measured"
    assert client.get("/flow/trace", params={"from": f"table:{request_log.own_table()}"}).status_code == 404
    assert not [item for item in client.get("/flow/trace").json()["items"] if "request_log" in item["id"]]


def test_every_model_row_of_the_period_is_on_a_model_line_and_an_id_the_agent_list_does_not_hold_says_what_it_is(api, monkeypatch):
    client, session, _, flow = api
    gates = FLOW["gateway"]
    beside, kept = gates["beside"][0], next(gate["kind"] for gate in gates["refusals"] if gate.get("sent") is False)
    counted, recorded = sorted(flow.PROVIDER_REQUEST_KINDS)[:2], "2026-12-19T01:23:00+00:00"
    # (kind, class, provider, rows): with a kind and a class; with neither (older rows); a kind that has no class and goes
    # beside her gateway; a call her gateway kept back.
    rows = [(counted[0], "agent", "p1", "m-direct", 5), (counted[1], "operator_chat", "p1", None, 2), (None, None, "p2", None, 40),
            (None, None, None, None, 3), (beside["kind"], None, "runtime", None, 7), (kept, "agent", None, None, 4)]
    # With the catalog of models as it is, every entry is routed through the model service.
    assert flow.model_routes() and all(flow.model_routes().values()) and FLOW["gateway"]["service_routes"]
    session.rows["aria_data.model_usage"] = rows

    async def since_when(source, since):
        return recorded

    monkeypatch.setattr(flow, "kind_recorded_since", since_when)
    edges = _edges(client.get("/flow").json())
    into, sent, behind = edges["chat_engine", "gateway", "model"], edges["gateway", "model_service", "model"], edges["provider", "models", "model"]
    aside, onward = edges[beside["from"], "model_service", "model"], edges["model_service", "provider", "model"]
    # Nothing is dropped: the rows that entered her gateway and those that go beside it are all the rows.
    assert into["count"] + aside["count"] == sum(row[-1] for row in rows) == 61
    # The parts: by class where one is stored, the rows without a kind named as such; and since when the kind is recorded.
    assert into["parts"] == [{"label": "kind not recorded", "count": 43}, {"label": "agent", "count": 9}, {"label": "operator_chat", "count": 2}]
    assert recorded in into["what"] and "kind not recorded" in into["what"]
    # What her gateway kept back reached no provider; the scorer's calls travel API, model service, provider, by their kind.
    # No model line skips the service: her gateway hands on what she did not keep back, the scorer enters at the service,
    # and the service sends all of it on, its parts named.
    assert (sent["count"], aside["count"], onward["count"], behind["count"]) == (50, 7, 57, 57) and ("gateway", "provider", "model") not in edges
    assert aside["parts"] == [{"label": "runtime", "count": 7}] and beside["kind"] in aside["what"]
    assert onward["parts"] == [{"label": "kind not recorded", "count": 43}, {"label": beside["kind"], "count": 7},
                               {"label": "agent", "count": 5}, {"label": "operator_chat", "count": 2}]
    # An entry the catalog routes otherwise: its calls go from her gateway straight to its provider, and only they.
    monkeypatch.setattr(flow, "model_routes", lambda: {"m-direct": False})
    routed = _edges(client.get("/flow").json())
    assert (routed["gateway", "provider", "model"]["count"], routed["gateway", "model_service", "model"]["count"],
            routed["model_service", "provider", "model"]["count"], routed["provider", "models", "model"]["count"]) == (5, 45, 52, 57)
    assert routed["gateway", "provider", "model"]["parts"] == [{"label": "p1", "count": 5}]
    monkeypatch.undo()
    monkeypatch.setattr(flow, "kind_recorded_since", since_when)
    read = next(sql for sql, _ in session.sent if "GROUP BY aria_data.model_usage.call_kind" in sql)
    assert "NOT LIKE" in read and "call_kind IN" not in read and "created_at >=" in read and read.lstrip().startswith("SELECT")
    # Her gateway's box: the rows that entered it; the requests against her allowance are named and are a part, not the total.
    _, figures, groups = _node(client, "gateway")
    assert figures == {"Model rows of the period": 54, "Requests counted against her allowance": 7, "Kept back or refused": 4,
                       "Kind not recorded": 43, "Kind recorded since": recorded}
    assert {row["label"]: row["count"] for row in groups["classes"]} == {"kind not recorded": 43, "agent": 9, "operator_chat": 2}
    assert [(row["label"], row["count"]) for row in groups["beside"]] == [(beside["kind"], 7)]
    # An id the agent list does not hold (an agent made at run time) is not "no agent": each has its box and says what it is.
    session.rows["aria_data.skill_invocations"] = [("aria", "goals", 7), ("made-at-run-time", "tickets", 15), (None, "health", 1)]
    body = client.get("/flow").json()
    nodes, edges = {node["id"]: node for node in body["nodes"]}, _edges(body)
    assert (nodes["agent:other"]["label"], nodes["agent:other"]["sub"]) == ("Not in the agent list", "2 ids · 17 rows of the period")
    assert (nodes["agent:none"]["label"], nodes["agent:none"]["sub"]) == ("No agent recorded", "2 rows of the period")
    assert edges["agent:other", "skills", "tool"]["count"] == 15 and edges["agent:none", "skills", "tool"]["count"] == 1
    node, figures, groups = _node(client, "agent:other")
    assert {"label": "made-at-run-time", "count": 15} in groups["ids"] and node["label"] == "Not in the agent list"


def test_a_trace_that_has_runs_ends_with_their_model_calls_and_says_what_has_no_run(traced, monkeypatch):
    client, session, _, flow = traced
    gates = FLOW["gateway"]
    kept, beside = next(gate["kind"] for gate in gates["refusals"] if gate.get("sent") is False), gates["beside"][0]
    sent = sorted(flow.PROVIDER_REQUEST_KINDS)[:2]
    # A job with two runs; the model rows of its runs, of two models: (kind, provider, model, rows, failed, tokens in, out).
    session.rows["runs"] = [("job-1", "aria", S1, "cron", T0, T0 + timedelta(minutes=5), 2)]
    session.rows["other"] = [(sent[0], "library", "m-1", "real/one:free", 6, 1, 600, 60), (sent[1], "library", "m-2", None, 3, 0, 300, 30),
                             (kept, None, "m-1", None, 2, 2, 0, 0), (beside["kind"], "library", "m-9", None, 4, 0, 40, 4)]

    async def no_run(source, since, until=None):
        return 5

    monkeypatch.setattr(flow, "untied_model_rows", no_run)
    monkeypatch.setattr(flow, "model_names", lambda: {"m-1": "Model One"})
    monkeypatch.setattr(flow, "model_serving", lambda: ({"m-1": "runtime-a"}, []))
    body = client.get("/flow/trace", params={"from": "job:job-1"}).json()
    steps = {(step["source"], step["target"]): step for step in body["steps"] if step["kind"] == "model"}
    assert all(step["basis"] == "measured" for step in steps.values())
    # The turn, her gateway, the provider, the model; what she kept back stops at her gateway.
    into = steps["chat_engine", "gateway"]
    assert (into["count"], into["failures"], into["failures_by"], into["guards"]) == (11, 3, "of the model rows", ["allowance"])
    assert [(key, step["count"]) for key, step in sorted(steps.items()) if key[0] == "gateway"] == [(("gateway", "model_service"), 9)]
    assert steps["model_service", "provider:runtime-a"]["count"] == 6 and steps["model_service", "provider:library"]["count"] == 3 + 4
    assert steps["provider:runtime-a", "model:real/one:free"]["count"] == 6 and steps["provider:library", "model:m-2"]["count"] == 3
    # A kind that goes beside her gateway starts where the catalog says and passes the model service.
    assert steps[beside["from"], "model_service"]["count"] == 4
    assert steps["provider:library", "model:m-9"]["count"] == 4 and ("gateway", "model:m-9") not in steps
    nodes = {node["id"]: node for node in body["nodes"]}
    # The model of a step is the model that answered; the alias it was asked through is not a model and is no label.
    answered = nodes["model:real/one:free"]
    assert (answered["label"], answered["sub"], answered["count"], answered["tokens_in"], answered["tokens_out"], answered["at"]) == (
        "real/one:free", "runtime-a", 6, 600, 60, ["model:real/one:free", "models"])
    assert "model:m-1" not in nodes and not {"m-1", "Model One"} & {node["label"] for node in nodes.values()}
    assert nodes["provider:runtime-a"]["at"] == ["provider:runtime-a", "provider"] and nodes["gateway"]["count"] == 11
    # The panel's group, after the tools: the models with their provider, measured.
    groups = [group for group in body["groups"] if group["rows"]]
    assert [group["key"] for group in groups][:4] == ["job", "agent", "tool", "model"]
    models = next(group for group in groups if group["key"] == "model")
    assert models["bases"] == ["measured"] and [(row["label"], row["sub"], row["count"]) for row in models["rows"]] == [
        ("real/one:free", "runtime-a", 6), ("m-9", "library · model that answered not recorded", 4),
        ("m-2", "library · model that answered not recorded", 3)]
    # The rows are those of the runs of the job and of the sessions on its way, read by their run id; reads only.
    read = [sql for sql, _ in session.sent if "JOIN aria_engine.runs ON aria_engine.runs.id = aria_data.model_usage.run_id" in sql]
    assert len(read) == 1 and "job_id" in read[0] and "session_id IN" in read[0] and "created_at >=" in read[0] and read[0].lstrip().startswith("SELECT")
    # An entry the catalog routes otherwise goes from her gateway straight to its provider, in a trace too.
    monkeypatch.setattr(flow, "model_routes", lambda: {"m-2": False})
    direct = {(step["source"], step["target"]): step["count"] for step in client.get("/flow/trace", params={"from": "job:job-1"}).json()["steps"]
              if step["kind"] == "model"}
    assert (direct["gateway", "provider:library"], direct["gateway", "model_service"], direct["model_service", "provider:library"]) == (3, 6, 4)
    monkeypatch.setattr(flow, "model_routes", lambda: {})
    # What has no run is said in one line and drawn nowhere; no declared step has a count.
    assert body["model_rows"] == {"count": 5, "words": "5 model rows of the period have no run and cannot be tied to an item."}
    assert all("count" not in step for step in body["steps"] if step["basis"] == "declared")
    # A tool does not call a model: its trace has no model step, reads no model row and says nothing.
    body = client.get("/flow/trace", params={"from": "tool:goals:a"}).json()
    assert not [step for step in body["steps"] if step["kind"] == "model"] and body["model_rows"] is None
    assert not [group for group in body["groups"] if group["key"] == "model" and group["rows"]]
    assert len([sql for sql, _ in session.sent if "aria_data.model_usage.run_id" in sql]) == 2


def test_a_model_is_the_model_that_answered_and_an_alias_of_the_catalog_is_a_route_not_a_model(api, monkeypatch):
    client, session, _, flow = api
    aliases, since, last = {"route-a", "local-b"}, "2026-12-19T01:23:00+00:00", "2026-12-19T20:00:00+00:00"
    monkeypatch.setattr(flow, "model_names", lambda: {"route-a": "Free Router", "local-b": "Local Small"})
    monkeypatch.setattr(flow, "model_serving", lambda: ({"route-a": "hosted", "local-b": "runtime"}, []))

    async def since_when(source, period):
        return since, last

    monkeypatch.setattr(flow, "answer_recorded", since_when)
    # (kind, the entry asked through, the model that answered, provider, tokens in, tokens out, rows): with and without an answer.
    session.rows["usage"] = [(None, "route-a", None, "lib", 0, 0, 60), ("final", "route-a", "vendor/one:free", "lib", 100, 10, 14),
                             ("final", "route-a", "vendor/two:free", "lib", 50, 5, 9), (None, "local-b", None, "lib", 7, 1, 30)]
    node, figures, groups = _node(client, "models")
    # The children are the models that answered, most-used first; rows that name none stand under the entry's display name.
    assert [(child["id"], child["label"], child["sub"], child["count"]) for child in node["children"]] == [
        ("model:vendor/one:free", "one:free", "14", 14), ("model:vendor/two:free", "two:free", "9", 9),
        ("model:route-a", "Free Router", "60", 60), ("model:local-b", "Local Small", "30", 30)]
    assert node["children"][0]["title"] == "vendor/one:free: 14 model rows of the period" and groups["models"][0]["label"] == "vendor/one:free"
    unrecorded = node["children"][2]
    assert unrecorded["note"] == flow.ANSWER_NOT_RECORDED and flow.ANSWER_NOT_RECORDED in unrecorded["title"]
    # Recorded from the first to the last row that names one: not before, and not since the calls pass the model service.
    assert f"from {since} to {last}" in unrecorded["title"] and "not since the calls pass the model service" in unrecorded["title"]
    assert (figures["Model that answered recorded from"], figures["Model that answered recorded to"]) == (since, last) and figures["Model calls"] == 113
    assert groups["models"][2]["sub"].startswith(flow.ANSWER_NOT_RECORDED) and "unrecorded" not in groups["models"][0]
    # No child, row or line is named by an alias of the catalog.
    words = lambda text: set(re.split(r"[\s,·:→]+", str(text)))  # noqa: E731
    said = [child[key] for child in node["children"] for key in ("label", "sub", "title")] + [row[key] for row in groups["models"] for key in ("label", "sub")]
    assert not [text for text in said if words(text) & aliases]
    # The lines from a provider end on the models that answered, and the figures add up, recorded and not.
    assert [(edge["source"], edge["target"], edge["count"]) for edge in node["edges"]] == [
        ("provider:hosted", "model:route-a", 60), ("provider:hosted", "model:vendor/one:free", 14),
        ("provider:hosted", "model:vendor/two:free", 9), ("provider:runtime", "model:local-b", 30)]
    node, _, groups = _node(client, "provider")
    hosted = next(child for child in node["children"] if child["label"] == "hosted")
    assert hosted["count"] == 60 + 14 + 9 and [(row["label"], row["count"]) for row in hosted["groups"][0]["rows"]] == [
        ("Free Router", 60), ("vendor/one:free", 14), ("vendor/two:free", 9)]
    # The alias is the route: once in the provider's panel, by the entry's display name, with the models that answered.
    assert [(group["label"], [(row["label"], row["count"]) for row in group["rows"]]) for group in hosted["groups"][1:]] == [
        ("Free Router → the models that answered", [(flow.ANSWER_NOT_RECORDED, 60), ("vendor/one:free", 14), ("vendor/two:free", 9)])]
    assert not [row for row in groups["providers"] if (words(row["label"]) | words(row["sub"])) & aliases]
    # And in her gateway's panel.
    body = client.get("/flow/node/gateway").json()
    routes = {group["label"]: {row["label"]: row["count"] for row in group["rows"]} for group in body["groups"] if "→" in group["label"]}
    assert routes == {"Free Router → the models that answered": {flow.ANSWER_NOT_RECORDED: 60, "vendor/one:free": 14, "vendor/two:free": 9},
                      "Local Small → the models that answered": {flow.ANSWER_NOT_RECORDED: 30}}
    assert not [group["label"] for group in body["groups"] if words(group["label"]) & aliases]
    read = next(sql for sql, _ in session.sent if "response_model" in sql and "sum(" in sql)
    assert "GROUP BY" in read and "response_model" in read.split("GROUP BY")[1] and read.lstrip().startswith("SELECT")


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
    body, figures, groups = _node(client, "models")
    assert body["unavailable"] == ["the agent list", "the model catalog", "provider requests"]
    assert groups["models"] is None and figures["Model calls"] is None and body["edges"] == []
    body, figures, groups = _node(client, "engine")
    assert figures["Scheduled jobs"] is None and figures["Sessions running now"] is None and groups["jobs"] is None
    assert session.rollbacks == 4
    # Without the agent list an agent is not a node; the one node of all agents still answers.
    assert client.get("/flow/node/agent:aria").status_code == 404 and _node(client, "agent:other")[0]["label"] == "Agents"


# ── PKG 16-T: GET /flow/trace follows one item through every layer, both ways ────────────────────

import uuid  # noqa: E402

S1, S2 = uuid.UUID(int=1), uuid.UUID(int=2)
T0 = datetime(2026, 12, 19, 9, 0, tzinfo=timezone.utc)


def _tool_entry(skill, tool, routes=(), guards=()):
    return {"id": f"tool:{skill}:{tool}", "skill": skill, "tool": tool, "routes": [{"route": key, "via": via} for key, via in routes],
            "unserved": [], "unread": False, "guards": list(guards)}


def _route_entry(key, router, tables, guards=()):
    method, path = key.split(" ", 1)
    return {"id": f"route:{key}", "method": method, "path": path, "router": router, "function": "handler", "included_if": "",
            "tables": [{"table": table, "model": "M", "access": access, "how": how} for table, access, how in tables], "guards": list(guards)}


MAP = {
    "tools": {"tool:goals:a": _tool_entry("goals", "a", [("POST /goals", "direct")], ["consent_gate"]),
              "tool:goals:b": _tool_entry("goals", "b", [("GET /goals", "api_client.get_goals")]),
              "tool:tickets:t": _tool_entry("tickets", "t")},
    "routes": {"POST /goals": _route_entry("POST /goals", "goals", [("aria_data.goals", "write", "add")], ["signed_identity"]),
               "GET /goals": _route_entry("GET /goals", "goals", [("aria_data.goals", "read", "select")])},
    "route_tools": {"POST /goals": ["tool:goals:a"], "GET /goals": ["tool:goals:b"]},
    "table_routes": {"aria_data.goals": [{"route": "POST /goals", "access": "write", "how": "add"},
                                         {"route": "GET /goals", "access": "read", "how": "select"}]},
    "skills": {"goals": ["tool:goals:a", "tool:goals:b"], "tickets": ["tool:tickets:t"]},
    "tables": ["aria_data.goals"], "sizes": {}, "unavailable": [],
}
_IDS = iter(range(10_000))
_CALL = lambda *names: [{"id": f"c{next(_IDS)}", "type": "function", "function": {"name": name, "arguments": "{}"}} for name in names]  # noqa: E731
TRACE_ROWS = {
    "jobs": [("job-1", "Morning", "aria", True), ("job-2", "Evening", "analyst", True), ("job-3", "Off", "aria", False)],
    "runs": [("job-1", "aria", S1, "cron", T0, T0 + timedelta(minutes=5), 3)],
    "messages": [(S1, "aria", _CALL("goals__a", "goals__b")), (S1, "aria", _CALL("goals__a")), (S2, "analyst", _CALL("tickets__t")),
                 (S2, "analyst", None), (S2, "analyst", [{"function": "not a call"}])],
    "started": [(S2, "analyst", str(S1))],
    "starters": [(S2, "analyst", S1, "aria")],
}
# The column of a kind of rows that a list of ids in the statement selects by.
_KEYED = {"runs": 2, "messages": 0, "started": 2, "starters": 0, "kept": 0, "invocations": 0}


def _trace_reads(sql: str) -> str:
    if "FROM aria_engine.runs" in sql:
        return "runs"
    if "jsonb_typeof" in sql:
        return "messages"
    if "FROM aria_engine.cron_jobs" in sql:
        return "jobs"
    if "skill_invocations" in sql:
        return "invocations"
    if "DISTINCT" in sql:
        return "kept"
    if "privacy_mode" in sql:
        return "session"
    if "started_by_session" in sql or "metadata" in sql:
        return "delegations" if "GROUP BY" in sql else "starters" if " JOIN " in sql else "started"
    return "other"


class _TraceSession(_Session):
    async def execute(self, stmt):
        compiled = stmt.compile(dialect=postgresql.dialect())
        sql, params = str(compiled), dict(compiled.params)
        self.sent.append((sql, params))
        kind = _trace_reads(sql)
        if kind in self.broken:
            raise RuntimeError("relation does not exist")
        rows = self.rows.get(kind, [])
        ids = next((value for value in params.values() if isinstance(value, list)), None)
        if ids is not None and kind in _KEYED:
            rows = [row for row in rows if str(row[_KEYED[kind]]) in {str(value) for value in ids}]
        result = MagicMock()
        result.all.return_value = rows
        return result


@pytest.fixture
def traced(api):
    client, _, listed, flow = api
    from deps import get_db

    session = _TraceSession()
    session.rows = {kind: list(rows) for kind, rows in TRACE_ROWS.items()}
    mapped = {"map": MAP}

    async def _db():
        yield session

    client.app.dependency_overrides[get_db] = _db
    client.app.dependency_overrides[flow.declared] = lambda: mapped["map"]
    return client, session, mapped, flow


def _steps(body):
    return {(step["kind"], step["source"], step["target"]): step for step in body["steps"]}


def test_a_job_is_traced_to_its_agent_its_tools_its_delegations_and_on_to_routes_and_tables(traced):
    client, session, _, flow = traced
    body = client.get("/flow/trace", params={"from": "job:job-1"}).json()
    steps = _steps(body)

    assert body["from"] == {"id": "job:job-1", "kind": "job", "label": "Morning"}
    measured = {key: step["count"] for key, step in steps.items() if step["basis"] == "measured"}
    assert measured == {
        ("schedule", "job:job-1", "agent:aria"): 3, ("tool", "agent:aria", "tool:goals:a"): 2,
        ("tool", "agent:aria", "tool:goals:b"): 1, ("delegation", "agent:aria", "agent:analyst"): 1,
        ("tool", "agent:analyst", "tool:tickets:t"): 1}
    declared = {key for key, step in steps.items() if step["basis"] == "declared"}
    assert declared == {
        ("request", "tool:goals:a", "route:POST /goals"), ("request", "tool:goals:b", "route:GET /goals"),
        ("write", "route:POST /goals", "table:aria_data.goals"), ("read", "route:GET /goals", "table:aria_data.goals"),
        ("schedule", "job:job-2", "agent:analyst")}
    # Guards by name on the step they stand on; their words once.
    assert steps["tool", "agent:aria", "tool:goals:a"]["guards"] == ["consent_gate"]
    assert steps["request", "tool:goals:a", "route:POST /goals"]["guards"] == ["signed_identity"]
    assert steps["schedule", "job:job-1", "agent:aria"]["guards"] == ["allowance"] and set(body["guards"]) == {
        "allowance", "consent_gate", "signed_identity"}
    assert steps["request", "tool:goals:b", "route:GET /goals"]["via"] == "api_client.get_goals"
    # The path in the order of the layers; a node names the boxes of the drawing it stands in.
    assert [group["key"] for group in body["groups"]] == ["entry", "job", "agent", "tool", "model", "route", "table", "endpoint"]
    assert [(row["id"], row.get("count")) for row in body["groups"][3]["rows"]] == [
        ("tool:goals:a", 2), ("tool:goals:b", 1), ("tool:tickets:t", 1)]
    assert [group["bases"] for group in body["groups"] if group["key"] in ("job", "agent", "tool", "route", "table")] == [["measured", "declared"], ["measured"], ["measured"], ["declared"], ["declared"]]
    at = {node["id"]: node["at"] for node in body["nodes"]}
    assert at["tool:goals:a"] == ["skill:goals", "skills"] and at["route:POST /goals"] == ["router:goals", "api"]
    assert at["table:aria_data.goals"] == ["table:aria_data.goals", "store:tickets_goals"] and at["job:job-1"] == ["job:job-1", "engine"]
    # Reads only, each bound by the period or by ids the period gave, and by the catalog's limits.
    assert all(sql.lstrip().startswith("SELECT") for sql, _ in session.sent)
    limits = {FLOW["trace"][name] for name in ("runs", "sessions", "messages")}
    for sql, params in session.sent:
        if _trace_reads(sql) in ("runs", "messages", "started"):
            assert "LIMIT" in sql and limits & {value for value in params.values() if isinstance(value, int)}, sql
            assert any(isinstance(value, datetime) for value in params.values()), sql


@pytest.mark.parametrize("start", ["job:job-1", "agent:aria", "skill:goals", "tool:goals:a", "router:goals",
                                   "route:POST /goals", "table:aria_data.goals", "store:tickets_goals"])
def test_no_declared_step_or_row_of_any_trace_has_a_count_and_every_measured_one_has(traced, start):
    client, _, _, _ = traced
    response = client.get("/flow/trace", params={"from": start})
    body = response.json()

    assert response.status_code == 200 and body["steps"], start
    assert {step["basis"] for step in body["steps"]} <= {"measured", "declared"}
    assert [basis["key"] for basis in body["bases"]] == ["measured", "declared"]
    for one in [*body["steps"], *body["nodes"], *(row for group in body["groups"] for row in group["rows"])]:
        if one["basis"] == "declared":
            assert "count" not in one, one
        else:
            assert isinstance(one["count"], int) and one["count"] > 0, one
    assert {step["kind"] for step in body["steps"]} <= {kind["key"] for kind in body["kinds"]}


def test_a_table_is_traced_back_to_its_routes_tools_agents_and_jobs_the_measured_first(traced):
    client, _, _, _ = traced
    body = client.get("/flow/trace", params={"from": "table:aria_data.goals", "minutes": 1440}).json()
    steps = _steps(body)

    assert steps["write", "route:POST /goals", "table:aria_data.goals"]["how"] == "add"
    assert steps["read", "route:GET /goals", "table:aria_data.goals"]["basis"] == "declared"
    assert steps["request", "tool:goals:a", "route:POST /goals"]["basis"] == "declared"
    # Who reached it in the period, from the messages of the sessions and the runs that name them.
    assert steps["tool", "agent:aria", "tool:goals:a"]["count"] == 2 and steps["schedule", "job:job-1", "agent:aria"]["count"] == 3
    assert ("tool", "agent:analyst", "tool:tickets:t") not in steps and ("holds", "agent:aria", "tool:goals:a") not in steps
    assert body["period"]["minutes"] == 1440 and body["from"]["kind"] == "table"


def test_an_agent_that_only_holds_the_skill_is_a_declared_step_without_a_count(traced):
    client, session, _, _ = traced
    session.rows["messages"] = []
    steps = _steps(client.get("/flow/trace", params={"from": "tool:goals:a"}).json())

    assert steps["holds", "agent:aria", "tool:goals:a"]["basis"] == "declared" and "count" not in steps["holds", "agent:aria", "tool:goals:a"]
    assert steps["schedule", "job:job-1", "agent:aria"]["basis"] == "declared" and ("schedule", "job:job-3", "agent:aria") not in steps


def test_where_the_messages_of_a_session_are_gone_the_tool_calls_are_by_agent_and_time_and_say_so(traced):
    client, session, _, flow = traced
    session.rows.update({"messages": [], "started": [], "kept": [], "invocations": [("aria", "goals", "a", 5)]})
    body = client.get("/flow/trace", params={"from": "job:job-1"}).json()
    step = _steps(body)["tool", "agent:aria", "tool:goals:a"]

    assert step["count"] == 5 and step["basis"] == "measured" and step["by"] == flow.BY_AGENT == "by agent and time"
    assert "by agent and time" in step["what"]
    # A session that still has messages, without a tool call, is not read by agent and time.
    session.rows["kept"] = [(S1,)]
    assert ("tool", "agent:aria", "tool:goals:a") not in _steps(client.get("/flow/trace", params={"from": "job:job-1"}).json())


def test_a_source_that_is_missing_is_named_and_the_measured_part_still_answers(traced):
    client, session, mapped, _ = traced
    mapped["map"] = {**MAP, "tools": {}, "routes": {}, "route_tools": {}, "table_routes": {}, "skills": {}, "tables": [],
                     "unavailable": ["the routers", "the skills folder"]}
    session.broken.add("started")
    body = client.get("/flow/trace", params={"from": "job:job-1"}).json()

    assert body["unavailable"] == ["the routers", "the skills folder", "sessions started"]
    assert {step["basis"] for step in body["steps"]} == {"measured"} and _steps(body)["tool", "agent:aria", "tool:goals:a"]["count"] == 2


def test_without_from_the_trace_lists_what_can_be_traced_and_an_unknown_id_is_404(traced):
    client, _, _, _ = traced
    body = client.get("/flow/trace").json()
    ids = {item["id"] for item in body["items"]}

    assert {"job:job-1", "agent:aria", "skill:goals", "tool:goals:a", "router:goals", "route:POST /goals",
            "table:aria_data.goals", "store:memory"} <= ids and body["matches"] == FLOW["trace"]["matches"]
    assert all(set(item) == {"id", "kind", "label", "sub"} for item in body["items"])
    for unknown in ("table:aria_data.nope", "route:GET /nope", "router:nope", "store:nope", "skill:nope", "what:ever", "job:"):
        assert client.get("/flow/trace", params={"from": unknown}).status_code == 404, unknown


def test_the_declared_map_of_this_code_names_the_models_that_exist_and_the_tables_of_the_store_groups(api):
    _, _, _, flow = api
    import declared_map
    from db.models import Base

    real = {mapper.class_.__name__: mapper.local_table.fullname for mapper in Base.registry.mappers}
    mapped = flow.declared()
    assert declared_map.orm_models(declared_map.Path(flow.__file__).resolve().parents[1]) == real
    assert mapped["unavailable"] == [] and mapped["sizes"]["tools_with_a_route"] > 150 and mapped["sizes"]["routes_with_a_table"] > 200
    # 16-R: but the tables the catalog ignores (the request log), which the code maps and the diagram never shows.
    ignored = {name for name in real.values() if flow._ignored(name)}
    assert ignored and {name for _, _, tables in flow.STORE_GROUPS for name, _ in tables} == set(mapped["tables"]) - ignored == set(real.values()) - ignored
    # The gate is the engine's own: a tool it holds carries its name, a safe one does not.
    assert mapped["tools"]["tool:api_client:create_thought"]["guards"] == []
    assert any(tool["guards"] == ["consent_gate"] for tool in mapped["tools"].values())


def test_one_conversation_is_traced_from_its_own_rows_whatever_the_period(traced):
    client, session, _, flow = traced
    session.rows.update({"session": [("aria", T0, T0 + timedelta(minutes=9), False)], "invocations": [("goals", "a", 1), ("x", "y", 3)]})
    body = client.get("/flow/trace", params={"from": f"session:{S1}"}).json()
    steps = _steps(body)

    assert body["from"] == {"id": f"session:{S1}", "kind": "session", "label": "Conversation of Aria"} and body["period"] is None
    assert {key: step["count"] for key, step in steps.items() if step["basis"] == "measured"} == {
        ("schedule", "job:job-1", "agent:aria"): 3, ("tool", "agent:aria", "tool:goals:a"): 2, ("tool", "agent:aria", "tool:goals:b"): 1,
        ("delegation", "agent:aria", "agent:analyst"): 1, ("tool", "agent:analyst", "tool:tickets:t"): 1}
    # Failures are stored by agent, without a session: they say so; a tool with none carries no figure.
    assert (steps["tool", "agent:aria", "tool:goals:a"]["failures"], steps["tool", "agent:aria", "tool:goals:a"]["failures_by"]) == (1, flow.BY_AGENT)
    assert "failures" not in steps["tool", "agent:aria", "tool:goals:b"]
    assert ("write", "route:POST /goals", "table:aria_data.goals") in steps and "count" not in steps["write", "route:POST /goals", "table:aria_data.goals"]
    assert body["bases"][0]["label"] == "measured from the rows of this conversation"
    # Its messages and runs are read by its id, not by a period; a declared job of its agent is not added.
    for sql, _ in session.sent:
        if _trace_reads(sql) in ("messages", "runs", "started"):
            assert "created_at >=" not in sql and "started_at >=" not in sql and "LIMIT" in sql, sql
    assert not any(step["basis"] == "declared" and step["kind"] == "schedule" for step in body["steps"])


def test_the_trace_of_a_chat_begins_with_its_way_in_and_shows_the_model_that_thought(traced, monkeypatch):
    client, session, _, flow = traced
    session.rows.update({"session": [("aria", T0, T0 + timedelta(minutes=1), False)], "delegations": [("editor", 1)]})
    monkeypatch.setattr(flow, "model_names", lambda: {"m-1": "Model One"})
    monkeypatch.setattr(flow, "_run_models", lambda *_: "of the runs")
    monkeypatch.setattr(flow, "_model_answers", lambda _: "of the chat")
    read = flow._Source.rows

    async def rows(self, name, statement):
        if isinstance(statement, str):
            return [] if statement == "of the runs" else [(None, None, "m-1", None, 4, 0, 400, 40)]
        return await read(self, name, statement)

    monkeypatch.setattr(flow._Source, "rows", rows)
    body = client.get("/flow/trace", params={"from": f"session:{S1}"}).json()
    steps = _steps(body)
    assert steps["chat", "editor", "agent:aria"]["count"] == 2  # live and archived, one each in this stand-in
    assert steps["model", "chat_engine", "gateway"]["count"] == 4 and steps["model", "gateway", "model_service"]["count"] == 4
    assert body["groups"][0]["key"] == "entry" and body["groups"][0]["rows"][0]["id"] == "editor" and body["model_rows"] is None
    assert next(node for node in body["nodes"] if node["kind"] == "model")["label"] == "Model One"


def test_a_call_that_the_last_message_of_a_turn_repeats_is_counted_once(traced):
    client, session, _, _ = traced
    first, second = _CALL("goals__a"), _CALL("goals__b")
    session.rows.update({"session": [("aria", T0, T0 + timedelta(minutes=1), False)], "started": [],
                         "messages": [(S1, "aria", first), (S1, "aria", second), (S1, "aria", [*first, *second])]})
    steps = _steps(client.get("/flow/trace", params={"from": f"session:{S1}"}).json())
    assert steps["tool", "agent:aria", "tool:goals:a"]["count"] == steps["tool", "agent:aria", "tool:goals:b"]["count"] == 1


def test_a_tool_the_log_names_with_its_skill_is_the_same_tool(traced):
    _, _, _, flow = traced
    trace = flow._Trace(None, flow._Agents(AGENTS), MAP, None, {})
    trace.tool("tool:goals:b")
    trace.measure([("goals", "goals__b", "aria", "GET", "/goals", [], [], 2, 0, 5)])
    assert [step["source"] for step in trace.steps.values()] == ["tool:goals:b"] and trace.steps["request", "tool:goals:b", "route:GET /goals", "measured"]["count"] == 2


def test_a_private_or_unknown_session_is_404_and_none_of_its_messages_is_read(traced):
    client, session, _, _ = traced
    session.rows["session"] = [("aria", T0, T0, True)]
    assert client.get("/flow/trace", params={"from": f"session:{S1}"}).status_code == 404
    session.rows["session"] = []
    assert client.get("/flow/trace", params={"from": f"session:{S2}"}).status_code == 404
    assert client.get("/flow/trace", params={"from": "session:not-an-id"}).status_code == 404
    assert not any(_trace_reads(sql) in ("messages", "started", "invocations", "runs") for sql, _ in session.sent)
    assert f"session:{S1}" not in {item["id"] for item in client.get("/flow/trace").json()["items"]}


# ── PKG 16-T: what the diagram shows is the catalog's choice or a fact that is read, never a typed list ──

import ast  # noqa: E402
from pathlib import Path  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


def test_every_table_of_the_orm_is_in_exactly_one_store_group_or_ignored_and_a_new_one_falls_in_the_last(api):
    client, _, _, flow = api
    from db.models import Base, RequestLog
    from sqlalchemy import Column, DateTime, MetaData, Table

    names = [name for _, _, tables in flow.STORE_GROUPS for name, _ in tables]
    # 16-R: in exactly one group, or ignored by the catalog: the request log does not show itself.
    ignored = [name for name in Base.metadata.tables if flow._ignored(name)]
    assert ignored == [RequestLog.__table__.fullname] == FLOW["ignored"] and not set(ignored) & set(names)
    assert sorted(names) == sorted(set(Base.metadata.tables) - set(ignored)) and len(names) == len(set(names))
    assert [key for key, _, _ in flow.STORE_GROUPS] == [rule["key"] for rule in FLOW["stores"]]
    # A table nobody listed: no rule names it, the last group catches it and the diagram shows it, not counted.
    new = Table("something_new", MetaData(), Column("created_at", DateTime), schema="aria_data")
    groups = flow.store_groups({**Base.metadata.tables, new.fullname: new})
    last = FLOW["stores"][-1]["key"]
    assert [(key, column) for key, _, tables in groups for name, column in tables if name == new.fullname] == [(last, None)]
    nodes = {node["id"]: node for node in client.get("/flow").json()["nodes"]}
    other = nodes[f"store:{last}"]
    assert other["tables"] and other["sub"] == f"{len(other['tables'])} tables" and other["opens"] is True
    body, figures, groups = _node(client, f"store:{last}")
    assert figures["Tables"] == len(other["tables"]) and figures["Rows written in the period"] is None
    assert len(body["children"]) + body["more_children"] == len(other["tables"]) and body["idle"] == len(other["tables"])
    assert {(child["sub"], child["title"]) for child in body["children"]} == {("—", flow.NOT_COUNTED)} and {child["count"] for child in body["children"]} == {None}
    # Only a table the catalog counts is read for its rows of the period.
    counted = {name for rule in FLOW["stores"] for name in rule.get("tables", [])}
    assert {name for _, _, tables in flow.STORE_GROUPS for name, column in tables if column is not None} == counted


def test_every_skill_manifest_and_every_included_router_is_in_the_answer_of_its_box(api):
    client, _, _, flow = api
    import declared_map

    manifests = {path.parent.name for path in (REPO / "aria_skills").glob("[!_]*/skill.json")}
    body, figures, groups = _node(client, "skills")
    assert manifests and manifests <= {skill["name"] for skill in flow.skill_registry()} and manifests == set(flow.declared()["skills"])
    assert figures["Skills"] >= len(manifests) and len(groups["skills"]) + body["groups"][0]["more"] == figures["Skills"]
    assert len(body["children"]) + body["more_children"] == figures["Skills"]
    # The API box is read from the application: every router it includes, with the number of its routes.
    extra = flow.APIRouter()
    extra.add_api_route("/extra", lambda: {}, methods=["GET"])
    app = FastAPI()
    app.include_router(flow.router)
    app.include_router(extra, prefix="/more")
    inside = flow._api_inside(app)
    assert {child["id"] for child in inside["children"]} == {"router:flow", f"router:{__name__.rsplit('.', 1)[-1]}"}
    # And what a trace can start from holds every router main.py includes, read from the code.
    included, registering = declared_map._included(REPO / "src" / "api")
    listed = {item["id"] for item in flow._traceable(flow.declared(), flow._Agents([]), {})}
    assert {f"router:{module}" for module, _ in included if not included[(module, _)]} - {"router:engine_roundtable", "router:engine_chat"} <= listed | {
        f"router:{module}" for module, variable in included if not any(route["router"] == module for route in flow.declared()["routes"].values())}
    assert {f"router:{module}" for module, _ in registering} <= listed
    # A router included under a condition is listed only where the application serves it.
    assert "router:telegram" in listed and "router:telegram" not in {
        item["id"] for item in flow._traceable(flow._as_served(flow.declared(), app), flow._Agents([]), {})}


def test_every_kind_of_line_and_of_step_the_route_can_answer_has_a_label_and_a_colour_the_page_holds(api):
    client, _, _, flow = api
    tree = ast.parse(Path(flow.__file__).read_text(encoding="utf-8"))
    partial = (REPO / "src/web/templates/_flow.html").read_text(encoding="utf-8")
    tokens = set(re.findall(r"^    \.flow-colour-([a-z]+) \{", partial, re.M))
    kinds = {kind["key"]: kind for kind in FLOW["kinds"]}
    steps = {kind["key"]: kind for kind in FLOW["trace"]["kinds"]}
    for kind in [*kinds.values(), *steps.values()]:
        assert kind["label"] and kind["colour"] in tokens, kind
    assert all(kind["heading"] and kind["what"] for kind in kinds.values())
    # In the code: the kind of every line it makes and of every step it takes, read from its calls.
    strings = lambda node: {inner.value for inner in ast.walk(node) if isinstance(inner, ast.Constant) and isinstance(inner.value, str)}  # noqa: E731
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call) and len(node.args) > 2]
    literal = lambda call: {call.args[2].value} if isinstance(call.args[2], ast.Constant) else set()  # noqa: E731
    lines = {kind for call in calls if getattr(call.func, "id", "") == "_edge" for kind in literal(call)}
    taken = {kind for call in calls if getattr(call.func, "attr", "") == "step" for kind in literal(call)}
    assert lines and lines <= set(kinds) and taken and taken | {"read", "write"} == set(steps)
    families = {name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "_ticket_edges"
                for name in strings(node) if name in ("ticket", "result")}
    assert families <= set(kinds)
    # In the answers: every line has a kind of the catalog, and the page is told the colour of each.
    body = client.get("/flow").json()
    assert {edge["kind"] for edge in body["edges"]} <= set(kinds) == {kind["key"] for kind in body["kinds"]}
    assert all(kind["colour"] == kinds[kind["key"]]["colour"] for kind in body["kinds"])
    # The boxes, the layers and their order are the catalog's, and every fixed box has its icon.
    assert [layer["key"] for layer in body["layers"]] == [layer["key"] for layer in FLOW["layers"]]
    fixed = {node["id"]: node for node in body["nodes"] if node["role"] == node["id"]}
    assert list(fixed) == [box["id"] for box in sorted(FLOW["boxes"], key=lambda box: [layer["key"] for layer in FLOW["layers"]].index(box["layer"]))]
    assert all((fixed[box["id"]]["label"], fixed[box["id"]]["sub"], fixed[box["id"]]["icon"]) == (box["label"], box["sub"], box["icon"])
               for box in FLOW["boxes"]) and all(node["icon"] for node in body["nodes"])


def test_no_agent_skill_table_model_or_provider_name_is_typed_in_the_route_or_the_script(api):
    _, _, _, flow = api
    import yaml
    from db.models import Base

    models = yaml.safe_load((REPO / "aria_models/models.yaml").read_text(encoding="utf-8"))
    named = lambda held: set(held) if isinstance(held, dict) else {entry.get("id") or entry.get("name") for entry in held or [] if isinstance(entry, dict)}  # noqa: E731
    registries = {
        "skill": {path.parent.name for path in (REPO / "aria_skills").glob("*/skill.json")},
        "agent": set(re.findall(r"^## ([a-z][a-z_]+)(?: \(|$)", (REPO / "aria_mind/AGENTS.md").read_text(encoding="utf-8"), re.M)),
        "model": named(models.get("models")),
        "provider": named(models.get("providers")) | {entry.get("provider") for entry in (
            models["models"].values() if isinstance(models.get("models"), dict) else models.get("models") or []) if isinstance(entry, dict)},
    }
    assert all(names - {None} for names in registries.values()) and len(registries["skill"]) > 40 and len(registries["agent"]) > 5
    # The catalog's own words (a layer, a box, a kind, a store group) are not names of a registry.
    own = {entry[key] for section, key in (("layers", "key"), ("boxes", "id"), ("kinds", "key"), ("stores", "key")) for entry in FLOW[section]}
    own |= {entry["key"] for section in ("kinds", "path") for entry in FLOW["trace"][section]}
    typed = {name for names in registries.values() for name in names if name} - own
    tables = set(Base.metadata.tables)
    route = ast.parse(Path(flow.__file__).read_text(encoding="utf-8"))
    constants = {node.value for node in ast.walk(route) if isinstance(node, ast.Constant) and isinstance(node.value, str)}
    assert not constants & typed, sorted(constants & typed)
    assert not [(table, text[:60]) for text in constants for table in tables if table in text]
    script = (REPO / "src/web/static/js/flow.js").read_text(encoding="utf-8")
    quoted = set(re.findall(r"['\"`]([A-Za-z0-9_.:-]+)['\"`]", script))
    # Two skills are named as words of the browser are: the event a script listens to and an attribute of SVG.
    browser = {"focus", "x"}
    assert not (quoted & typed) - browser, sorted((quoted & typed) - browser)
    assert not [table for table in tables if table in script]
