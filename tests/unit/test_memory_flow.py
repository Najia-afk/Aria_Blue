"""How memory works: GET /memory-flow and GET /memory-flow/node/{id} answer the diagram of the catalog with
the counts of the stored rows, and nothing of what a row says.

The routes are called over HTTP on a session that keeps what it is sent and answers from the rows held
here: no database, no model, no scheduler. The declarations are compared with the code they speak of.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from aria_models import workspace as workspace_catalog
from tests.unit.test_soul_and_swarm_pages import ROOT, dashboard  # noqa: F401

MAP = workspace_catalog.value("memory_flow")
BOXES = {box["id"]: box for box in MAP["boxes"]}
NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
AGO = lambda **time: NOW - timedelta(**time)  # noqa: E731
SECRET = "a name nobody may read here"
# The answered rows by what a statement reads: its table, and what tells two statements of one table apart.
ROWS = {
    "semantic": [("ticket", "memory_v2", "internal", 900, 12, AGO(hours=2)), ("ticket", "memory_v2", "personal", 40, 1, AGO(hours=9)),
                 ("conversation", "memory_v2", "personal", 310, 4, AGO(hours=3)), ("delegation", "memory_v2", "personal", 220, 6, AGO(hours=1)),
                 ("day", "memory_v2", "internal", 95, 1, AGO(hours=12)), ("lesson", "memory_v2", "internal", 24, 0, AGO(days=9)),
                 ("souvenir", "memory_v2", "internal", 640, 0, AGO(days=20)), ("decision", "memory_v2", "internal", 130, 2, AGO(hours=6)),
                 ("episodic", "conversation_summary", "internal", 3, 3, AGO(hours=4)),
                 (SECRET, "agent", "internal", 7, 2, AGO(hours=5)),
                 ("dream_journal", "agent", "internal", 5, 0, AGO(days=3)), ("family_matters", "agent", "personal", 2, 0, AGO(days=3))],
    "kv": [("internal", 180, 3, AGO(hours=2)), ("public", 2, 0, AGO(days=11))],
    "working": [(64, 21, AGO(minutes=20), 38)],
    "entities": [(True, 140, 1, AGO(hours=3)), (False, 60, 2, AGO(hours=8))],
    "relations": [(True, 410, 6, AGO(hours=3)), (False, 75, 0, AGO(days=4))],
    "lessons": [(True, 12, 0, AGO(days=8)), (False, 31, 2, AGO(hours=7))],
    "notes": [(1240, 18, AGO(minutes=50))],
    "directions": [(9, 2, AGO(hours=2))],
    "tickets": [(860, 14, AGO(minutes=35))],
    "news": [(26, 4, AGO(hours=5))],
    "sessions": [("interactive", 6, AGO(minutes=12)), ("scoped", 48, AGO(minutes=30)), ("cron", 90, AGO(minutes=8)), ("scoped", 5, AGO(hours=20))],
    "posts": [(3, AGO(hours=6))],
    "archived": [(1830,)], "archive_newest": [(AGO(minutes=40),)],
    "thoughts": [(33,)], "thoughts_newest": [(AGO(hours=1),)],
    "activities": [(412,)], "activities_newest": [(AGO(minutes=4),)],
    "daily": [({"aria_engine.chat_messages_archive": 245000, "aria_data.thoughts": 5400, "aria_data.activity_log": 61000,
                "aria_engine.recall_log": 5200}, AGO(hours=11))],
    "calls": [(1500, 9)], "failed_runs": [(2,)],
    "jobs": [
        ("maintenance_cycle", "Maintenance Cycle", "12h", True, AGO(hours=6), "success", "prompt", "session_manager__prune_sessions({})"),
        ("memory_bridge", "Memory Bridge", "0 0 */3 * * *", True, AGO(hours=3), "success", "prompt", "1. api_client__seed_memories({\"limit\": 100})."),
        ("nightly_tests", "Nightly Tests", "0 0 3 * * *", True, AGO(hours=9), "success", "skill", "pytest_runner.run_tests_isolated {}"),
        ("notes_tidy", "Notes Tidy", "0 0 6 * * 6", True, AGO(days=3), "success", "prompt", "api_client__read_artifact then api_client__delete_artifact"),
        ("quiet_reader", "Quiet Reader", "0 0 6 * * *", True, None, None, "prompt", "knowledge_graph__query({}) and nothing else"),
        ("souvenir_ingest", "Souvenir Ingest", "0 40 */3 * * *", False, None, None, "skill", "api_client.ingest_souvenirs {\"max_files\": 40}"),
        ("tea_time", "Tea Time", "0 0 16 * * *", True, AGO(hours=1), "success", "prompt", f"Outputs = set_memory(tea). {SECRET}"),
        ("world_watch", "World Watch", "CRON_TZ=Europe/Zurich 0 30 7 * * *", True, AGO(hours=4), "failed", "prompt", "api_client__write_artifact({})")],
    "runs": [("memory_bridge", "success", 7), ("memory_bridge", "failed", 1), ("world_watch", "failed", 1), ("tea_time", "success", 1),
             ("maintenance_cycle", None, 2)],
    "recalls": [("interactive", "semantic", "sent", 11), ("interactive", "archive", "nothing_found", 11), ("interactive", "archive", "sent", 1),
                ("cron", "semantic", "sent", 70), ("cron", "semantic", "nothing_found", 20), ("cron", "archive", "off_by_policy", 90),
                ("scoped", "semantic", "sent", 30), ("roundtable", "semantic", "sent", 2)],
    "recall_newest": [(AGO(minutes=8),)],
    "queries": [(5,)],
    "recording": [(AGO(days=6),)],
    "reads": [("tool", "aria", "/memories/search", ["aria_data.semantic_memories"], 9),
              ("tool", "analyst", "/memories/search", ["aria_data.semantic_memories"], 4),
              ("dashboard", None, "/memory-search", ["aria_data.memories", "aria_data.semantic_memories", "aria_data.thoughts"], 3),
              ("tool", "aria", "/memory-search", ["aria_data.memories"], 6),
              ("scheduler", None, "/working-memory/context", ["aria_data.working_memory"], 88),
              ("dashboard", None, "/memories", ["aria_data.memories"], 25), ("other", None, "/memories/{key}", ["aria_data.memories"], 1),
              ("tool", "aria", "/knowledge-graph/kg-search", ["aria_data.knowledge_entities"], 5),
              ("tool", "analyst", "/artifacts/{category}/{filename:path}", [], 12)],
}
_OF_TABLE = {
    "aria_data.semantic_memories": "semantic", "aria_data.memories": "kv", "aria_data.working_memory": "working",
    "aria_data.knowledge_entities": "entities", "aria_data.knowledge_relations": "relations", "aria_data.lessons_learned": "lessons",
    "aria_data.artifact_index": "notes", "aria_data.directions": "directions", "aria_data.tickets": "tickets", "aria_data.website_sources": "news",
    "aria_engine.chat_sessions": "sessions", "aria_data.data_health_daily": "daily", "aria_data.skill_invocations": "calls",
    "aria_engine.cron_jobs": "jobs", "aria_data.social_posts": "posts", "aria_data.knowledge_query_log": "queries",
}


def _reads(sql: str) -> str:
    table = re.search(r"FROM (\S+)", sql).group(1)
    newest = sql.startswith("SELECT max(")
    return _OF_TABLE.get(table) or {
        "aria_engine.chat_messages_archive": "archive_newest" if newest else "archived",
        "aria_data.thoughts": "thoughts_newest" if newest else "thoughts",
        "aria_data.activity_log": "activities_newest" if newest else "activities",
        "aria_engine.recall_log": "recall_newest" if newest else "recalls",
        "aria_engine.runs": "runs" if "GROUP BY" in sql else "failed_runs",
        "aria_engine.request_log": "recording" if "min(" in sql else "reads",
    }[table]


class _Session:
    """Answers each SELECT from ROWS by what it reads, keeps what it was sent, and fails where told to."""

    def __init__(self):
        self.sent: list[tuple[str, dict]] = []
        self.rows, self.broken = dict(ROWS), set()

    async def execute(self, stmt, *_):
        compiled = stmt.compile(dialect=postgresql.dialect())
        sql, result = str(compiled), MagicMock()
        if "set_config" in sql:
            return result
        self.sent.append((sql, dict(compiled.params)))
        if _reads(sql) in self.broken:
            raise RuntimeError("relation does not exist")
        result.all.return_value = self.rows[_reads(sql)]
        return result

    async def rollback(self):
        pass


@pytest.fixture
def api(monkeypatch):
    # Other unit tests leave a MagicMock in place of the `db` package; the routes need the real models.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    import routers

    for name in ("flow", "memory_flow", "working_memory"):
        monkeypatch.delitem(sys.modules, f"routers.{name}", raising=False)
        if hasattr(routers, name):  # put back with the module: other tests patch it by either name
            monkeypatch.setattr(routers, name, getattr(routers, name))
    import routers.memory_flow as module
    from deps import get_db

    session = _Session()

    async def _db():
        yield session

    app = FastAPI()
    app.include_router(module.router)
    app.dependency_overrides[get_db] = _db
    return TestClient(app), session, module


def _edges(body):
    return {(edge["source"], edge["target"], edge["kind"]): edge for edge in body["edges"]}


def _panel(client, node_id):
    answer = client.get(f"/memory-flow/node/{node_id}")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    return body, {figure["label"]: figure["value"] for figure in body["figures"]}


def test_the_answer_has_the_shape_of_the_architectures_and_every_line_joins_two_boxes(api):
    client, _, _ = api
    body = client.get("/memory-flow").json()
    assert [layer["key"] for layer in body["layers"]] == ["sources", "processing", "stores", "reading", "users", "jobs"]
    assert all(re.fullmatch(r"[A-Z][^\n]+\.", layer["what"]) for layer in body["layers"])
    ids = [node["id"] for node in body["nodes"]]
    assert len(set(ids)) == len(ids) == len(MAP["boxes"]) + 7
    assert {node["layer"] for node in body["nodes"]} == {layer["key"] for layer in body["layers"]}
    assert all(edge["source"] in ids and edge["target"] in ids and edge["what"] for edge in body["edges"])
    assert len({edge["id"] for edge in body["edges"]}) == len(body["edges"])
    assert {edge["kind"] for edge in body["edges"]} == {kind["key"] for kind in body["kinds"]}
    # No box stands alone, and each has a panel with words and no brace left in them.
    joined = {end for edge in body["edges"] for end in (edge["source"], edge["target"])}
    assert joined == set(ids)
    for node_id in ids:
        panel, _ = _panel(client, node_id)
        assert panel["what"] and "{" not in panel["what"] + (panel["kept"] or ""), node_id
        assert panel["kept"] or not node_id.startswith("store:"), node_id


def test_each_measured_line_carries_its_rows_and_a_declared_one_no_figure(api):
    client, _, _ = api
    edges = _edges(client.get("/memory-flow").json())
    count = lambda *key: edges[key]["count"]  # noqa: E731
    assert count("chats", "rules", "new") == 6 and count("delegated", "rules", "new") == 53
    assert count("records", "lesson_count", "new") == 11 and count("tickets", "refresh", "new") == 14
    # Each semantic memory of the period is on exactly one line: by who wrote it.
    written = {box: count(box, "store:semantic", "write") for box in ("refresh", "ingest", "compression", "rules")}
    assert written == {"refresh": 24, "ingest": 0, "compression": 5, "rules": 2}
    assert sum(written.values()) == sum(row[4] for row in ROWS["semantic"])
    assert count("social", "refresh", "new") == 3
    assert (count("own", "store:graph", "write"), count("graph_count", "store:graph", "write")) == (2, 7)
    assert (count("own", "store:lessons", "write"), count("lesson_count", "store:lessons", "write")) == (2, 0)
    assert count("archiving", "store:archive", "write") == 1830 and count("own", "store:working", "write") == 21
    # A recall that was switched off asked no store, and it is in the log. A roundtable is work of specialists.
    assert count("store:semantic", "recall", "recall") == 133 and count("store:archive", "recall", "recall") == 12
    assert count("recall", "recall_log", "recall") == 235
    assert [count("recall", who, "recall") for who in ("chat", "jobs", "specialists")] == [12, 70, 32]
    # Requests by the tables they read and by who asked; one that names no agent is on no line of a user.
    assert count("store:kv", "search_all", "read") == 9 and count("store:semantic", "search_all", "read") == 3
    assert count("search_meaning", "herself", "use") == 9 and count("search_meaning", "specialists", "use") == 4
    assert count("briefing", "jobs", "use") == 88 and count("store:kv", "direct", "read") == 26 and count("direct", "pages", "use") == 25
    assert count("store:notes", "read_files", "read") == 12
    assert count("job:memory_bridge", "refresh", "run") == 8 and count("job:notes_tidy", "store:notes", "run") == 0
    declared = [edge for edge in edges.values() if edge.get("basis") == "declared"]
    assert declared and all(edge["count"] is None for edge in declared)
    assert {(line["from"], line["to"], line["kind"]) for line in MAP["lines"] if "count" not in line} == {
        (edge["source"], edge["target"], edge["kind"]) for edge in declared}


def test_a_store_says_its_rows_its_newest_one_how_long_it_is_kept_and_where_its_page_is(api):
    client, session, module = api
    body, figures = _panel(client, "store:working")
    assert figures == {"Rows": 64, "Written in the period": 21, "Newest": AGO(minutes=20).isoformat(), "Still valid": 38}
    assert "clean-up is switched off" in body["kept"] and body["link"]["href"] == "/working-memory"
    # The large table is not counted for the page: its rows are those of the daily count, with the time of that count.
    body, figures = _panel(client, "store:archive")
    assert figures["Rows, counted once a day"] == 245000 and figures["Counted"] == AGO(hours=11).isoformat()
    assert figures["Archived in the period"] == 1830 and figures["Newest"] == AGO(minutes=40).isoformat()
    _, figures = _panel(client, "store:graph")
    assert (figures["Things"], figures["Links"]) == (200, 485)
    _, figures = _panel(client, "store:kv")
    assert figures["Rows"] == 182 and figures["Newest"] == AGO(hours=2).isoformat()
    body, figures = _panel(client, "store:semantic")
    assert figures["Rows"] == sum(row[3] for row in ROWS["semantic"])
    assert [child["id"] for child in body["children"]][:3] == ["kind:ticket", "kind:souvenir", "kind:conversation"]
    assert {(edge["source"], edge["target"]): edge["count"] for edge in body["edges"]}["refresh", "kind:ticket"] == 13
    _, figures = _panel(client, "job:world_watch")
    assert figures == {"Schedule": "daily 07:30 Zurich", "State": "on", "Last run": AGO(hours=4).isoformat(), "Last outcome": "failed", "Runs of the period": 1}
    _, figures = _panel(client, "job:souvenir_ingest")
    assert (figures["State"], figures["Last run"], figures["Runs of the period"]) == ("off", module.NONE_YET, 0)
    assert client.get("/memory-flow/node/store:other").status_code == 404


def test_what_cannot_be_read_is_not_available_and_never_zero(api):
    client, session, _ = api
    session.broken = {"semantic", "archived", "daily", "reads", "runs", "jobs"}
    body = client.get("/memory-flow").json()
    edges = _edges(body)
    # Not available is never idle: a job says so itself, a box by its lines.
    assert {node["moved"] for node in body["nodes"] if node["role"] == "job"} == {None}
    assert set(body["unavailable"]) == {"semantic memory", "messages archived", "the daily row counts", "the request log", "job runs", "scheduled jobs"}
    for key in (("refresh", "store:semantic", "write"), ("archiving", "store:archive", "write"), ("store:kv", "direct", "read"),
                ("direct", "pages", "use")):
        assert edges[key]["count"] is None and "basis" not in edges[key], key
    assert edges["own", "store:working", "write"]["count"] == 21
    assert next(node for node in body["nodes"] if node["id"] == "job:memory_bridge")["sub"] == "not available"
    for node_id, labels in {"store:semantic": ("Rows", "Newest"), "store:archive": ("Rows, counted once a day", "Counted", "Archived in the period"),
                            "job:memory_bridge": ("State", "Runs of the period"), "direct": ("Requests of the period",)}.items():
        _, figures = _panel(client, node_id)
        assert [figures[label] for label in labels] == [None] * len(labels), node_id


def test_an_empty_store_has_no_newest_row_and_reads_are_declared_until_requests_are_recorded(api):
    client, session, module = api
    session.rows.update(working=[(0, 0, None, 0)], recording=[(None,)], reads=[])
    _, figures = _panel(client, "store:working")
    assert figures == {"Rows": 0, "Written in the period": 0, "Newest": module.NONE_YET, "Still valid": 0}
    body = client.get("/memory-flow").json()
    assert {edge["basis"] for edge in body["edges"] if edge["kind"] == "read"} == {"declared"}
    assert body["recording"] == {"since": None, "words": MAP["recording"]["not_yet"]}


def test_nothing_a_row_says_is_selected_or_answered_and_private_chats_are_left_out(api):
    client, session, _ = api
    answers = [client.get("/memory-flow").text, *(client.get(f"/memory-flow/node/{node_id}").text for node_id in [
        *BOXES, *(f"job:{job[0]}" for job in ROWS["jobs"] if job[0] != "nightly_tests")])]
    assert not any(SECRET in answer or "analyst" in answer or "family" in answer or "max_files" in answer for answer in answers)
    # The name and the text of a job are read, the text for the tools it names only: it is in no answer (above).
    selected = " ".join(sql.split(" FROM ")[0] for sql, _ in session.sent if _reads(sql) != "jobs")
    assert not re.search(r"\.(content|summary|value|key|title|name|error_pattern|resolution|description|path|url|items|session_id|payload|last_error)\b", selected)
    [sessions] = [sql for sql, _ in session.sent if _reads(sql) == "sessions"]
    assert "chat_sessions.privacy_mode !=" in sessions.split("UNION ALL")[0]


def test_one_reading_answers_both_routes_and_a_large_table_is_only_read_by_its_time(api):
    client, session, module = api
    client.get("/memory-flow")
    read = len(session.sent)
    assert all(sql.lstrip().startswith("SELECT") for sql, _ in session.sent) and read <= 32
    _panel(client, "store:semantic")
    client.get("/memory-flow")
    assert len(session.sent) == read
    for sql, _ in session.sent:
        if re.search(r"FROM aria_(engine\.(chat_messages_archive|request_log|recall_log|runs)|data\.(activity_log|thoughts|skill_invocations|knowledge_query_log|social_posts))", sql):
            assert re.search(r"(archived_at|created_at|started_at|posted_at|\.at) >=", sql) or re.match(r"SELECT (max|min)\(", sql), sql
    # Another period is another reading, within the catalog's maximum.
    assert client.get("/memory-flow", params={"minutes": 10 ** 7}).json()["period"]["minutes"] == MAP["max_minutes"]
    assert len(session.sent) == 2 * read and client.get("/memory-flow", params={"minutes": 0}).status_code == 422
    # A reading that misses a figure is not kept.
    module._kept.clear()
    session.broken = {"kv"}
    assert client.get("/memory-flow").json()["unavailable"]
    session.broken = set()
    assert client.get("/memory-flow").json()["unavailable"] == []


@pytest.mark.parametrize("schedule, words", [
    ("12h", "every 12 h"), ("15m", "every 15 min"), ("0 0 */3 * * *", "every 3 h"), ("0 30 7 * * *", "daily 07:30"),
    ("CRON_TZ=Europe/Zurich 0 15 6 * * *", "daily 06:15 Zurich"), ("0 0 5 * * 0", "Sun 05:00"), ("0 0 5 * * 7", "Sun 05:00"), ("0 0 0,6,12,18 * * *", "every 6 h"), ("0 0 1,2 * * *", "0 0 1,2 * * *"), (None, "")])
def test_a_plain_schedule_is_said_in_words_and_any_other_as_it_is_written(api, schedule, words):
    assert api[2].schedule_words(schedule) == words


def test_every_link_opens_a_page_every_job_is_in_the_job_file_and_every_route_and_table_is_the_apis(api, dashboard):  # noqa: F811
    from db.models import Memory

    links = {box["link"]["href"] for box in MAP["boxes"] if box.get("link")} | {MAP["job_link"]["href"]}
    assert {href: dashboard.client.get(href).status_code for href in links} == dict.fromkeys(links, 200)
    assert all(BOXES[box_id].get("link") for box_id in BOXES if BOXES[box_id]["layer"] == "stores")
    jobs = {job["name"] for job in yaml.safe_load((ROOT / "aria_mind/cron_jobs.yaml").read_text(encoding="utf-8"))["jobs"]}
    assert {job["name"] for job in MAP["jobs"]} <= jobs
    # The box a rule of the catalog names a tool or a route for: both exist.
    module = api[2]
    known = set(module._reached())
    assert {tool for box in MAP["boxes"] for tool in box.get("tools", ())} <= known
    from routers import flow
    served = set(flow.declared()["routes"])
    assert {module.declared_map.route_key(*route.split(" ", 1)) for box in MAP["boxes"] for route in box.get("written_by", ())} <= served
    routes = {route for path in (ROOT / "src/api/routers").glob("*.py")
              for route in re.findall(r'@\w*router\.get\(\s*"([^"]+)"', path.read_text(encoding="utf-8"))}
    asked = [route for box in MAP["boxes"] for route in box.get("routes", ())]
    assert set(asked) <= routes and len(set(asked)) == len(asked)
    tables = {name for box in MAP["boxes"] for names in [*box.get("reads", {}).values(), box.get("tables", ())] for name in names}
    assert tables <= set(Memory.metadata.tables)
    # The colour tokens of the lines are those of the drawing.
    style = (ROOT / "src/web/templates/_flow.html").read_text(encoding="utf-8")
    assert all(f".flow-colour-{kind['colour']} " in style for kind in MAP["kinds"])


def test_the_writers_and_kinds_the_catalog_names_are_those_of_the_code():
    source = "\n".join((ROOT / path).read_text(encoding="utf-8") for path in (
        "aria_engine/memory_v2.py", "aria_skills/memory_compression/__init__.py", "aria_skills/conversation_summary/__init__.py",
        "src/api/routers/memories.py", "src/api/routers/analysis.py"))
    assert all(f'"{writer}"' in source for writer in MAP["summary_writers"])
    snippets = {kind["key"] for kind in MAP["kinds_of_memory"] if not kind["key"].startswith("compressed_")}
    assert all(f'"{kind}"' in source for kind in snippets) and 'f"compressed_{cm.tier}"' in source
    assert json.dumps(MAP)  # the catalog is served as it is by GET /workspace/config


# ── The same rules as the architecture, and what is new appears by itself ────────────────────────

def test_the_answer_states_its_abilities_and_the_idle_rule_names_roles_that_exist(api):
    client, _, _ = api
    body = client.get("/memory-flow").json()
    roles = {node["role"] for node in body["nodes"]}
    assert body["idle"] == {"hidden": ["source", "process", "reader", "job"], "muted": ["store", "user"]}
    assert {*body["idle"]["hidden"], *body["idle"]["muted"]} == roles
    assert body["trace"]["by"] == "lines" and [basis["key"] for basis in body["trace"]["bases"]] == ["measured", "declared"]
    assert body["refresh_seconds"] == workspace_catalog.value("flow")["refresh_seconds"] > MAP["cache_seconds"]
    # A box whose lines are all declared says what moved in it where it is counted; else it says nothing.
    nodes = {node["id"]: node for node in body["nodes"]}
    assert nodes["activities"]["moved"] == 412 and nodes["news"]["moved"] == 4
    lines = {}
    for edge in body["edges"]:
        for end in (edge["source"], edge["target"]):
            lines.setdefault(end, set()).add(edge.get("basis"))
    assert {node_id for node_id, bases in lines.items() if bases == {"declared"} and "moved" not in nodes[node_id]} == {"files", "chat_summary", "embedding", "cache"}


def test_a_kind_without_a_label_has_its_own_name_unless_only_the_owner_may_read_it(api):
    client, session, module = api
    body, _ = _panel(client, "store:semantic")
    children = {child["id"]: child for child in body["children"]}
    assert children["kind:dream_journal"]["label"] == "Dream journal"
    # A phrase and a word that only personal memories carry stay together under other kinds.
    assert children["kind:other"]["sub"] == "9"
    # A child shows its rows and counts those of the period: at 0 it is idle.
    assert (children["kind:dream_journal"]["sub"], children["kind:dream_journal"]["count"]) == ("5", 0)
    assert body["idle"] == sum(1 for child in body["children"] if child["count"] == 0) == 3 and body["limit"] == len(children)
    session.rows["semantic"] = [(f"kind_{index:02d}", "agent", "internal", 50 - index, 1, AGO(hours=1)) for index in range(30)]
    module._kept.clear()
    body, _ = _panel(client, "store:semantic")
    assert len(body["children"]) == MAP["own_names"]["kinds"] + 1 and body["children"][0]["label"] in ("Kind 00", "Other kinds")


def test_a_job_is_drawn_for_the_tools_its_text_names_and_a_new_one_under_its_own_name(api):
    client, _, module = api
    body = client.get("/memory-flow").json()
    jobs = {node["id"]: node for node in body["nodes"] if node["role"] == "job"}
    assert "job:nightly_tests" not in jobs and jobs["job:tea_time"]["label"] == "Tea Time" and jobs["job:memory_bridge"]["label"] == "Memory bridge"
    runs = {}
    for edge in body["edges"]:
        if edge["kind"] == "run":
            runs.setdefault(edge["source"], {})[edge["target"]] = (edge["count"], edge.get("stops"))
    assert runs == {
        "job:memory_bridge": {"refresh": (8, None), "graph_count": (8, None)}, "job:souvenir_ingest": {"ingest": (0, None)},
        "job:world_watch": {"store:notes": (1, None)}, "job:notes_tidy": {"store:notes": (0, None)}, "job:maintenance_cycle": {"archiving": (2, None)},
        "job:tea_time": {"store:kv": (1, None)},
        # A job that writes nothing: where it reads, and a trace ends there.
        "job:quiet_reader": {"direct": (0, True), "search_graph": (0, True)}}
    panel, _ = _panel(client, "job:notes_tidy")
    assert {group["key"]: [row["node"] for row in group["rows"]] for group in panel["groups"]} == {"writes": ["store:notes"], "reads": ["read_files"]}
    # The job file as it is: each job that is known to work on memory is found by its text.
    file = yaml.safe_load((ROOT / "aria_mind/cron_jobs.yaml").read_text(encoding="utf-8"))["jobs"]
    found = {job["name"]: set(job["writes"]) for job in module._jobs_of([
        (job["name"], job["name"], "", True, None, None, job.get("payload_type", "prompt"), job["text"]) for job in file])}
    assert set(module._WORDS) - {"session_cleanup", "maintenance_cycle"} <= set(found)  # the server archives by itself
    assert found["memory_bridge"]
    assert found["social_review"] == {"store:notes", "store:graph", "store:lessons", "store:kv"}
    assert found["memory_consolidation"] == {"compression", "store:notes"} and found["world_check"] == found["morning_letter"] == {"store:notes"}


def test_a_table_that_holds_memory_and_is_not_described_is_a_store_of_its_own(api):
    module = api[2]
    # A described store that is counted by its table alone goes the same way.
    assert list(module.NEW_STORES) == ["store:directions"] and module.NEW_STORES["store:directions"][0] is BOXES["store:directions"]
    edges = _edges(api[0].get("/memory-flow").json())
    assert edges["own", "store:directions", "write"]["count"] == 2 and edges["store:directions", "jobs", "use"]["basis"] == "declared"
    groups = (("memory", "Memory", (("aria_data.memories", None), ("aria_data.dreams", "column"))), ("other", "Other", (("aria_data.memory_palace", None), ("aria_data.weather", None))))
    found = module.new_stores(groups)
    assert module._moved(SimpleNamespace(activities=None, news=None, jobs=[], new={"store:directions": [(9, 0, None)]}))["store:directions"] == 0
    assert {key: (box["label"], table, moment) for key, (box, table, moment) in found.items()} == {
        "store:dreams": ("Dreams", "aria_data.dreams", "column"), "store:memory_palace": ("Memory palace", "aria_data.memory_palace", None)}


def test_a_line_names_the_sources_it_carries(api):
    edges = _edges(api[0].get("/memory-flow").json())
    assert edges["chats", "rules", "new"]["carries"] == ["chats"] and edges["rules", "refresh", "new"]["carries"] == ["chats", "delegated"]
    assert edges["rules", "store:kv", "write"]["carries"] == ["own"] and "carries" not in edges["store:kv", "direct", "read"]
    inner = {(edge["source"], edge["target"]): edge.get("carries") for edge in _panel(api[0], "store:semantic")[0]["edges"]}
    assert inner["refresh", "kind:ticket"] == ["tickets", "thoughts"] and inner["rules", "kind:other"] == ["own"]
