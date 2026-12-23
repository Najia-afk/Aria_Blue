"""Soul and identity: GET /identity-flow and GET /identity-flow/node/{id} answer how what she is becomes a session,
with sizes, counts and times, and nothing of what a file, a profile, a notice or a job says.

The routes are called over HTTP on a session that keeps what it is sent and answers from the rows held here: no
database, no model, no scheduler. The mind files are those of the repository; what the catalog says is compared with the code.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from aria_models import workspace as workspace_catalog
from tests.unit.test_soul_and_swarm_pages import ROOT, dashboard  # noqa: F401

MAP = workspace_catalog.value("identity_flow")
BOXES = {box["id"]: box for box in MAP["boxes"]}
NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
AGO = lambda **time: NOW - timedelta(**time)  # noqa: E731
CORE = ["IDENTITY.md", "SOUL.md"]
AGENTS = [
    ("analyst", "Analyst", "aria", "data", ["knowledge_graph"], [*CORE, "TOOLS.md", "MEMORY.md"], None, None, AGO(days=2)),
    ("aria", "Aria", None, "orchestrator", ["goals", "health"], [*CORE, "SKILLS.md", "TOOLS.md", "AGENTS.md"], None, 1200, AGO(days=1)),
    ("publisher", "Publisher", "aria", "social", ["moltbook", "x"], CORE, True, 400, AGO(days=9)),
    ("sleeper", "Sleeper", "aria", None, [], CORE, False, None, AGO(days=30)),
]
ROWS = {
    "agents": AGENTS,
    "profiles": [("data", "Data Architect", 300, AGO(days=40)), ("empty", "Empty", 0, AGO(days=40)), ("orchestrator", "Orchestrator", 320, AGO(days=41)),
                 ("social", "Social Architect", 280, AGO(days=42))],
    "jobs": [("morning_letter", "Morning letter", "aria", True, 1829, AGO(hours=6)), ("social_publish", "Social Publish", "publisher", True, 3032, AGO(hours=17)),
             ("work_cycle", "Work Cycle", "aria", True, 7910, AGO(minutes=10)), ("quiet", None, "analyst", False, 90, None)],
    "runs": [("work_cycle", "aria", 40), ("morning_letter", "aria", 1), ("social_publish", "publisher", 1), ("nightly_tests", "devops", 1)],
    "sessions": [("aria", "cron", 41), ("aria", "interactive", 3), ("analyst", "scoped", 6), ("publisher", "cron", 1), ("aria", "roundtable", 2), ("aria", "cron", 9)],
    "recalls": [("aria", "cron", "semantic", "sent", 30), ("aria", "cron", "semantic", "nothing_found", 20), ("aria", "cron", "archive", "off_by_policy", 50),
                ("aria", "interactive", "semantic", "sent", 12), ("aria", "interactive", "archive", "sent", 2), ("analyst", "scoped", "semantic", "sent", 7),
                ("publisher", "cron", "semantic", "isolated_agent", 1)],
    "directions": [("direction", 3, AGO(days=1)), ("own", 2, AGO(hours=3))],
    "goals": [(4, AGO(hours=2))],
    "briefing": [(41,)],
    "summaries": [(2,)],
    "notes": [(3, 5400, AGO(days=12))],
    "refused": [(2, 5, 0, 1, 0, 3, 0, 0, 1, 0)],
    "recording": [(AGO(days=6),)],
    "written": [("aria", "POST", "/artifacts", [], 5), ("aria", "PATCH", "/goals/{goal_id}", ["aria_data.goals", "aria_data.tickets"], 8),
                ("analyst", "POST", "/memories/semantic", ["aria_data.semantic_memories"], 2), ("publisher", "PATCH", "/social/{post_id}", ["aria_data.social_posts"], 1),
                ("aria", "POST", "/experiments", ["aria_data.experiment_runs"], 4)],
    "rows": [(7, AGO(hours=1))],
}


def _reads(sql: str) -> str:
    table = re.search(r"FROM (\S+)", sql).group(1)
    return {
        "aria_engine.agent_state": "agents", "aria_engine.focus_profiles": "profiles", "aria_engine.cron_jobs": "jobs", "aria_engine.runs": "runs",
        "aria_engine.chat_sessions": "sessions" if "UNION ALL" in sql else "summaries", "aria_engine.recall_log": "recalls", "aria_data.security_events": "refused",
        "aria_engine.request_log": "recording" if "min(" in sql else "written" if "GROUP BY" in sql else "briefing",
        "aria_data.directions": "directions" if "GROUP BY" in sql else "rows", "aria_data.goals": "goals" if ".status IN" in sql else "rows",
        "aria_data.artifact_index": "notes" if "LIKE" in sql else "rows",
    }.get(table, "rows")


class _Session:
    """Answers each SELECT from ROWS by what it reads, keeps what it was sent, and fails where told to."""

    def __init__(self):
        self.sent: list[str] = []
        self.rows, self.broken = dict(ROWS), set()

    async def execute(self, stmt, *_):
        sql, result = str(stmt.compile(dialect=postgresql.dialect())), MagicMock()
        if "set_config" in sql:
            return result
        self.sent.append(sql)
        if _reads(sql) in self.broken:
            raise RuntimeError("relation does not exist")
        result.all.return_value = self.rows[_reads(sql)]
        return result

    async def rollback(self):
        pass


@pytest.fixture
def api(monkeypatch, tmp_path):
    # Other unit tests leave a MagicMock in place of the `db` package; the routes need the real models.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    import routers

    for name in ("flow", "memory_flow", "identity_flow", "security", "working_memory"):
        monkeypatch.delitem(sys.modules, f"routers.{name}", raising=False)
        if hasattr(routers, name):  # put back with the module: other tests patch it by either name
            monkeypatch.setattr(routers, name, getattr(routers, name))
    monkeypatch.setenv("ARIA_OPERATOR_NOTICE_PATH", str(tmp_path / "NOTICE.md"))
    monkeypatch.delenv("ARIA_INSTANCE_PATH", raising=False)
    import routers.identity_flow as module
    from deps import get_db

    session = _Session()

    async def _db():
        yield session

    app = FastAPI()
    app.include_router(module.router)
    app.dependency_overrides[get_db] = _db
    return TestClient(app), session, module


def _answer(client):
    body = client.get("/identity-flow").json()
    return body, {(edge["source"], edge["target"]): edge for edge in body["edges"]}, {node["id"]: node for node in body["nodes"]}


def _panel(client, node_id):
    answer = client.get(f"/identity-flow/node/{node_id}")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    return body, {figure["label"]: figure["value"] for figure in body["figures"]}, {group["key"]: group["rows"] for group in body["groups"]}


def test_the_answer_has_the_shape_of_the_other_two_and_every_box_has_a_panel(api):
    body, _, nodes = _answer(api[0])
    memory = workspace_catalog.value("memory_flow")
    assert [layer["key"] for layer in body["layers"]] == ["who", "how", "added", "session", "agents", "back", "rules"]
    assert len(nodes) == len(body["nodes"]) and {node["layer"] for node in body["nodes"]} == {layer["key"] for layer in body["layers"]}
    assert all(edge["source"] in nodes and edge["target"] in nodes and edge["what"] for edge in body["edges"])
    assert len({edge["id"] for edge in body["edges"]}) == len(body["edges"])
    assert {edge["kind"] for edge in body["edges"]} == {kind["key"] for kind in body["kinds"]}
    # What the page can do is stated as the memory diagram states it, with the same words where they mean the same.
    assert body["trace"]["by"] == "lines" and body["panel_follows"] is True and body["refresh_seconds"] == memory["refresh_seconds"] > MAP["cache_seconds"]
    assert {basis["key"]: basis["what"] for basis in body["trace"]["bases"]} == {key: basis["what"] for key, basis in memory["trace"]["bases"].items()}
    roles = {node["role"] for node in body["nodes"]}
    assert {*body["idle"]["hidden"], *body["idle"]["muted"]} == roles - {"turn"} and not {"self", "guide", "guard"} & set(body["idle"]["hidden"])
    for node_id in nodes:
        assert _panel(api[0], node_id)[0]["what"], node_id
    assert api[0].get("/identity-flow/node/file:NOPE.md").status_code == 404


def test_who_gets_a_file_is_what_the_row_of_the_agent_lists_and_sessions_are_counted_by_agent(api):
    client, _, module = api
    _, edges, nodes = _answer(client)
    count = lambda *ends: edges[ends]["count"]  # noqa: E731
    # 53 sessions of hers, live and archived; a roundtable gets the instructions of an agent, not its files.
    assert count("start", "agent:aria") == 53 and count("start", "agent:analyst") == 6 and count("start", "agent:sleeper") == 0
    assert count("file:SOUL.md", "start") == 60 and count("file:AGENTS.md", "start") == 53 and count("file:MEMORY.md", "start") == 6
    assert count("instructions", "start") == 54 and [node for node in nodes if node == "file:SECURITY.md"] == []
    assert nodes["file:SOUL.md"]["layer"] == "who" and nodes["file:TOOLS.md"]["layer"] == "how"
    # Each turn leaves one row about semantic memory: also one that was isolated, or that found nothing.
    assert (count("turn", "agent:aria"), count("turn", "agent:analyst"), count("turn", "agent:publisher")) == (62, 7, 1)
    assert count("recall", "turn") == 51 and count("briefing", "turn") == 41 and count("contract", "turn") == 42 and count("summary", "turn") == 2
    assert count("focus", "turn") == 70
    _, figures, groups = _panel(client, "file:SOUL.md")
    soul = (ROOT / "aria_mind/SOUL.md").read_text(encoding="utf-8")
    assert figures["Characters"] == len(module._assembler()._load_soul_file("SOUL.md")) and abs(figures["Characters"] - len(soul)) < 200
    assert figures["Tokens, about"] == round(figures["Characters"] / 4) and figures["Version"] == "the product's" and figures["Last change of the file"]
    assert {row["node"]: row["count"] for row in groups["holders"]} == {"agent:aria": 53, "agent:analyst": 6, "agent:publisher": 1, "agent:sleeper": 0}


def test_the_isolated_publisher_gets_its_files_its_task_and_its_tools_and_nothing_of_the_rest(api):
    client, _, module = api
    _, edges, nodes = _answer(client)
    start, turn = (set(edges[box, "agent:publisher"]["carries"]) for box in ("start", "turn"))
    assert start == {"file:IDENTITY.md", "file:SOUL.md", "profile", "instructions"}
    assert turn == {"focus", "focus:social", "skills", "contract", "job:social_publish", "summary"}
    everyone = {*edges["start", "agent:aria"]["carries"], *edges["turn", "agent:aria"]["carries"]}
    assert set(module.WITHHELD) <= everyone and not set(module.WITHHELD) & (start | turn)
    assert nodes["agent:publisher"]["isolated"] is True and nodes["agent:publisher"]["parent"] == "agent:aria"
    _, figures, groups = _panel(client, "agent:publisher")
    assert [row["node"] for row in groups["withheld"]] == list(module.WITHHELD)
    assert figures["Turns"] == 1 and figures["Skills"] == 2 and figures["Focus"] == "Social Architect"
    assert "withheld" not in _panel(client, "agent:aria")[2]
    # The code says the same: what it withholds from an isolated agent.
    source = {name: (ROOT / name).read_text(encoding="utf-8") for name in (
        "aria_engine/prompts.py", "aria_engine/directions.py", "aria_engine/memory_cache.py", "aria_engine/scheduler.py", "aria_engine/operator_notice.py")}
    assert "goals = []  # goal titles are private state" in source["aria_engine/prompts.py"]
    assert all(re.search(r"_agent_is_isolated|is_agent_isolated|_marks_isolated", source[name]) for name in source if name != "aria_engine/prompts.py")


def test_what_is_under_the_focus_the_jobs_and_the_library_has_its_size_and_its_share(api):
    client, _, _ = api
    focus, figures, _ = _panel(client, "focus")
    assert {child["id"]: (child["label"], child["count"]) for child in focus["children"]} == {
        "focus:data": ("Data Architect", 7), "focus:orchestrator": ("Orchestrator", 62), "focus:social": ("Social Architect", 1)}
    assert figures == {"Profiles that add a text": 3, "Agents with one": 3}
    jobs, figures, _ = _panel(client, "contract")
    assert {child["id"]: child["count"] for child in jobs["children"]} == {"job:morning_letter": 1, "job:social_publish": 1, "job:work_cycle": 40, "job:quiet": 0}
    assert jobs["idle"] == 1 and figures["Runs of the period"] == 42 and {child["id"]: child["sub"] for child in jobs["children"]}["job:work_cycle"] == "2.0k"
    assert next(child["label"] for child in jobs["children"] if child["id"] == "job:quiet") == "Quiet"
    assert sum(edge["count"] for edge in jobs["edges"]) == 42 and {edge["source_box"] for edge in jobs["edges"]} == {"contract"}
    # A file no agent lists is in no prompt: it stands under what she reads on demand, never as idle.
    library, _, _ = _panel(client, "library")
    children = {child["id"]: child for child in library["children"]}
    assert {"file:ORCHESTRATION.md", "file:HEARTBEAT.md", "file:CHANGES.md"} <= set(children) and "file:SOUL.md" not in children
    assert library["idle"] == 0 and children["file:HEARTBEAT.md"]["count"] is None and children["file:HEARTBEAT.md"]["label"] == "Heartbeat"


def test_what_comes_back_is_counted_by_the_agent_and_a_table_without_words_has_its_own_name(api):
    client, session, module = api
    _, edges, nodes = _answer(client)
    made = {ends: edge["count"] for ends, edge in edges.items() if edge["kind"] == "made"}
    assert made["agent:aria", "result:files"] == 5 and made["agent:aria", "result:goals"] == 8 and made["agent:analyst", "result:memories"] == 2
    assert made["agent:publisher", "result:posts"] == 1 and made["agent:aria", "result:other"] == 4 and made["agent:aria", "result:lessons"] == 0
    assert [row["label"] for row in _panel(client, "result:other")[2]["tables"]] == ["aria_data.experiment_runs"]
    _, figures, groups = _panel(client, "result:goals")
    assert figures["Rows of the period, whoever wrote them"] == 21 and figures["Requests of tools that wrote here"] == 8 and groups["agents"][0]["node"] == "agent:aria"
    # Without such a table there is no such box.
    session.rows["written"] = ROWS["written"][:2]
    module._kept.clear()
    assert "result:other" not in _answer(client)[2]


def test_a_hard_rule_is_counted_once_and_one_the_catalog_does_not_name_is_drawn_in_the_words_of_the_code(api):
    client, _, module = api
    _, edges, nodes = _answer(client)
    from aria_engine import guard_events

    refused = dict(zip(guard_events.GUARDS, ROWS["refused"][0], strict=True))
    held = [rule for rule in module.rules() if rule.get("guard")]
    assert held and all(edges[rule["id"], module._held_by(module._kept[MAP["default_minutes"]][1], rule)[0]]["count"] == refused[rule["guard"]] for rule in held)
    assert edges["rule:isolated", "agent:publisher"]["count"] == refused["isolated_session"] and ("rule:isolated", "agent:aria") not in edges
    assert all(edges["rule:files", f"file:{name}"]["basis"] == "declared" for name in ("SOUL.md", "IDENTITY.md"))
    assert edges["rule:classes", "recall"]["basis"] == "declared" and edges["rule:classes", "result:memories"]["count"] == refused["memory_scope"]
    assert [rule["id"] for rule in module.rules({**guard_events.GUARDS, "new_guard": "New guard: what it refuses"})[len(MAP["rules"]):]] == ["rule:new_guard"]
    assert module.rules() == MAP["rules"] and not any(f"rule:{key}" in nodes for key in MAP["not_hers"])
    assert _panel(client, "rule:consent")[1]["Refused in the period"] == refused["consent_gate"] and _panel(client, "rule:files")[1]["Refused in the period"] == "not stored"


def test_the_hard_rules_are_true_of_the_code(api):
    # Every container of the stack holds the folder of her mind read-only, and a proposal that names her soul is refused.
    compose = yaml.safe_load((ROOT / "stacks/brain/docker-compose.yml").read_text(encoding="utf-8"))
    mounts = [volume for service in compose["services"].values() for volume in service.get("volumes") or () if "aria_mind" in str(volume)]
    assert mounts and all(str(volume).endswith(":ro") for volume in mounts)
    from routers import proposals
    assert {"aria_mind/SOUL.md", "soul/"} <= set(proposals._FORBIDDEN_PATHS)
    assert "memory/HEARTBEAT.md" in workspace_catalog.value("artifacts", "protected")
    assert all("outbound_leak_reason(" in (ROOT / f"aria_skills/{skill}/__init__.py").read_text(encoding="utf-8") for skill in ("moltbook", "x"))


def test_an_empty_part_gives_nothing_and_what_cannot_be_read_is_never_zero(api):
    client, session, module = api
    # There is no notice here: nothing was given, so the box is idle.
    _, edges, _ = _answer(client)
    assert edges["notice", "start"]["count"] == 0 and edges["goals", "start"]["basis"] == "declared" and edges["directions", "turn"]["basis"] == "declared"
    session.rows.update(goals=[(0, None)], directions=[])
    module._kept.clear()
    _, edges, _ = _answer(client)
    assert edges["goals", "start"]["count"] == 0 == edges["directions", "turn"]["count"] and "basis" not in edges["goals", "start"]
    session.broken = {"sessions", "recalls", "refused", "written", "goals", "jobs", "directions"}
    module._kept.clear()
    body, edges, nodes = _answer(client)
    for ends in (("file:SOUL.md", "start"), ("start", "agent:aria"), ("turn", "agent:aria"), ("recall", "turn"), ("contract", "turn"), ("rule:consent", "skills"), ("agent:aria", "result:goals")):
        assert edges[ends]["count"] is None and "basis" not in edges[ends], ends
    assert {"sessions", "the recall log", "refusals of the guards", "the request log"} <= set(body["unavailable"])
    for node_id in nodes:
        assert _panel(client, node_id)[0]["id"] == node_id
    # Without the table the agents are those AGENTS.md declares, without a size of their own text.
    session.broken = {"agents"}
    module._kept.clear()
    _, edges, nodes = _answer(client)
    assert "agent:aria" in nodes and "agent:publisher" in nodes and nodes["agent:aria"]["sub"] == "not available" and edges["instructions", "start"]["count"] is None


def test_a_notice_is_measured_and_never_shown_and_a_file_of_the_instance_is_not_named(api, tmp_path, monkeypatch):
    client, session, module = api
    (tmp_path / "NOTICE.md").write_text("Please water the ferns on Friday.", encoding="utf-8")
    (tmp_path / "mind").mkdir()
    (tmp_path / "mind/GRANDMOTHER.md").write_text("A family story.", encoding="utf-8")
    (tmp_path / "mind/SOUL.md").write_text("Another soul.", encoding="utf-8")
    monkeypatch.setenv("ARIA_INSTANCE_PATH", str(tmp_path))
    module._assembler.cache_clear()
    session.rows["agents"] = [(*AGENTS[1][:5], ["SOUL.md", "GRANDMOTHER.md", "../secret.md"], *AGENTS[1][6:])]
    body, edges, nodes = _answer(client)
    # 50 scheduled sessions of hers got the notice.
    assert edges["notice", "start"]["count"] == 50
    own = next(node for node in body["nodes"] if node["label"].startswith("A file of this instance"))
    assert own["layer"] == "how" and _panel(client, own["id"])[1]["Characters"] == 15 and _panel(client, "file:SOUL.md")[1]["Version"] == "this instance's own"
    assert _panel(client, "notice")[1]["Characters sent"] == 33
    said = json.dumps([body, *(client.get(f"/identity-flow/node/{node_id}").json() for node_id in nodes)])
    assert not re.search(r"ferns|GRANDMOTHER|family story|Another soul|secret\.md", said)


def test_no_text_is_selected_and_private_sessions_are_left_out(api):
    client, session, _ = api
    _answer(client)
    selected = " ".join(names for sql in session.sent for names in re.findall(r"SELECT (.*?)\s+FROM", sql, re.S))
    # Of a text only its length leaves the database.
    assert set(re.findall(r"(\S+)\([\w.]*\.(?:system_prompt|system_prompt_addon|payload)\)", selected)) == {"length"}
    assert not re.search(r"(?<!length\()\b\w+\.\w+\.(content|summary|value|title|description|system_prompt|system_prompt_addon|payload|path|last_error|input_preview)\b", selected)
    [sessions] = [sql for sql in session.sent if _reads(sql) == "sessions"]
    [summaries] = [sql for sql in session.sent if _reads(sql) == "summaries"]
    assert "chat_sessions.privacy_mode !=" in sessions.split("UNION ALL")[0] and "privacy_mode !=" in summaries
    # One reading answers both routes.
    read = len(session.sent)
    client.get("/identity-flow")
    _panel(client, "agent:aria")
    assert len(session.sent) == read <= 32 and all(sql.lstrip().startswith("SELECT") for sql in session.sent)


def test_every_name_of_the_catalog_exists(api, dashboard):  # noqa: F811
    from aria_engine import guard_events
    from db.models import Memory

    module = api[2]
    links = {one["link"]["href"] for one in [*MAP["boxes"], *MAP["rules"]] if one.get("link")} | {MAP["file_link"]["href"]}
    assert {href: dashboard.client.get(href).status_code for href in links} == dict.fromkeys(links, 200)
    assert all((ROOT / "aria_mind" / name).is_file() for name in [*MAP["files"], *MAP["who_files"]])
    assert all((ROOT / path).exists() for path in BOXES["seeds"]["paths"]) and (ROOT / "scripts/seed_identity_memory.sh").is_file()
    assert {rule["guard"] for rule in MAP["rules"] if rule.get("guard")} | set(MAP["not_hers"]) == set(guard_events.GUARDS)
    kept = workspace_catalog.value("artifacts", "kept")
    assert set(BOXES["notes"]["patterns"]) <= set(kept)
    assert {name for box in MAP["boxes"] for name in box.get("tables", ())} <= set(Memory.metadata.tables)
    routers = "\n".join(path.read_text(encoding="utf-8") for path in (ROOT / "src/api/routers").glob("*.py"))
    routes = [("get", BOXES["briefing"]["route"]), *((method.lower(), path) for method, path in module._WRITE_ROUTES)]
    assert all(re.search(rf'@\w*router\.{method}\(\s*"{re.escape(path)}"', routers) for method, path in routes)
    ends = {end for line in MAP["lines"] for end in (line["from"], line["to"])} | {end for rule in MAP["rules"] for end in rule["holds"]}
    assert ends <= {*BOXES, *(f"file:{name}" for name in MAP["files"]), "@isolated"}
    style = (ROOT / "src/web/templates/_flow.html").read_text(encoding="utf-8")
    assert all(f".flow-colour-{kind['colour']} " in style for kind in MAP["kinds"])
    source = (ROOT / "aria_engine/roundtable.py").read_text(encoding="utf-8") + (ROOT / "aria_engine/swarm.py").read_text(encoding="utf-8")
    assert all(f'session_type="{name}"' in source for name in MAP["without_files"]) and "PromptAssembler" not in source
    # The agents AGENTS.md declares: each file one of them lists has words, and is there.
    from agents_sync import _parse_agents_md
    declared = _parse_agents_md((ROOT / "aria_mind/AGENTS.md").read_text(encoding="utf-8"))
    assert {name for agent in declared for name in agent["mind_files"]} <= set(MAP["files"])
    assert [agent["agent_id"] for agent in declared if agent["isolated"]] == ["publisher"]
    assert Path(module._assembler().config.soul_path).parent == ROOT / "aria_mind"
