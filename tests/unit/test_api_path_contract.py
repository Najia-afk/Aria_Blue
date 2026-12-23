"""S-250: every API path a skill or the client calls is served by a router.

Served: the method-and-path pairs of the application as src/api/main.py builds it, read from its
OpenAPI description in a child interpreter (the unit suite replaces ``db`` with a mock and importing
the application reconfigures logging, so it is not imported into this process). No server, no database.
Called: the paths passed to the client's request verbs in aria_skills/, read with ``ast`` by
src/api/declared_map.py (PKG 16-T: the API reads the same calls for its declared map).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import warnings
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
API = ROOT / "src" / "api"
if str(API) not in sys.path:
    sys.path.insert(0, str(API))

# The reading of the calls lives where the API reads it too (PKG 16-T): src/api/declared_map.py.
import declared_map  # noqa: E402
from declared_map import CLIENT, call_sites, same_path as _same_path  # noqa: E402

# Call sites that may still name a pair no router serves: (file, method, path) -> the ticket that
# removes the call. A site that is not listed here fails the build.
TOLERATED = {
    # _validate_model asks the API for a model list that no route serves, so every model id named
    # in a delegation is answered "Unknown or disabled model". S-236 rewrites it: the ids come from
    # the catalog and no API call is made. The file is S-236's while that ticket is open.
    ("aria_skills/agent_manager/__init__.py", "GET", "/models"): "S-236",
    # publish_post marks a draft as published with PUT; the route for an update is PATCH, and it
    # does not read the two fields the method sends. No manifest registers the method (one pipeline
    # names it) and the social skill never publishes: posts go out through the publisher, from a
    # writer's draft. The file is S-152's while that ticket is open.
    ("aria_skills/social/__init__.py", "PUT", "/social/{}"): "S-152",
}

# Functions that hand their caller's path to the API. Their callers are the call sites; the batch
# helpers have none in this repository.
PATH_IS_AN_ARGUMENT = {
    (CLIENT, name) for name in ("get", "post", "patch", "put", "delete", "batch_get", "batch_post",
                                 "call_endpoint")  # its paths: aria_models/api_access.yaml, tests/unit/test_api_access.py
}


# ── Served: what the application registers ───────────────────────────────────

_ROUTE_TABLE = """
import json, sys
try:
    import main
except ModuleNotFoundError as missing:
    print("@@" + json.dumps({"missing": missing.name}))
    sys.exit(0)
paths = main.app.openapi()["paths"]
print("@@" + json.dumps({"routes": [[method.upper(), path] for path, operations in paths.items() for method in operations]}))
"""


@pytest.fixture(scope="module")
def served() -> set[tuple[str, str]]:
    """Every (method, path) the application serves, as src/api/main.py registers its routers."""
    api = ROOT / "src" / "api"
    if not (api / "main.py").is_file():
        pytest.skip("src/api is not part of this tree: the route table cannot be built here")
    # The suite's dummy database URL and nothing else: no key, no token, no production address.
    environment = {
        "DATABASE_URL": os.environ["DATABASE_URL"],
        "PYTHONPATH": os.pathsep.join([str(ROOT), str(api)]),
        "PYTHONDONTWRITEBYTECODE": "1",
        "LITELLM_LOCAL_MODEL_COST_MAP": "True",
        **{name: os.environ[name] for name in ("PATH", "HOME", "TMPDIR", "LANG") if name in os.environ},
    }
    child = subprocess.run(
        [sys.executable, "-c", _ROUTE_TABLE], cwd=str(ROOT), env=environment,
        capture_output=True, text=True, timeout=180,
    )
    answer = next((line[2:] for line in child.stdout.splitlines() if line.startswith("@@")), None)
    assert child.returncode == 0 and answer, f"the application could not be imported:\n{child.stderr[-3000:]}"
    table = json.loads(answer)
    if "missing" in table:
        library = str(table["missing"]).split(".")[0]
        ours = any((folder / library).exists() or (folder / f"{library}.py").exists() for folder in (ROOT, api))
        assert not ours, f"the application could not import its own module {table['missing']!r}"
        pytest.skip(
            f"the API needs the library {library!r}, which this interpreter does not have (as in the engine image): "
            "the route table is built where the API's libraries are installed"
        )
    return {(method, _same_path(path)) for method, path in table["routes"]}


# ── The guard ────────────────────────────────────────────────────────────────

def test_every_called_path_is_served_or_listed(served, capsys):
    sites, unread = call_sites(ROOT)
    unknown = [site for site in sites if (site[3], site[4]) not in served]
    tolerated = [site for site in unknown if (site[0], site[3], site[4]) in TOLERATED]
    new = [site for site in unknown if site not in tolerated]
    by_ticket = Counter(TOLERATED[(site[0], site[3], site[4])] for site in tolerated)

    with capsys.disabled():
        print(
            f"\nS-250 path contract: {len(sites)} call sites read, {len(sites) - len(unknown)} served by a route, "
            f"{len(tolerated)} tolerated ({', '.join(f'{ticket}: {count}' for ticket, count in sorted(by_ticket.items())) or 'none'}); "
            f"{len(served)} routes registered."
        )

    assert len(sites) > 150 and ("aria_skills/goals/__init__.py", "POST", "/goals") in {
        (site[0], site[3], site[4]) for site in sites
    }, "the reader no longer finds the call sites: check call_sites()"
    assert not new, "a skill or the client calls a path no router serves:\n" + "\n".join(
        f"  {rel}:{line} {function}: {method} {path}" for rel, line, function, method, path in new
    ) + "\nPoint the call at a route that exists, or add the route; TOLERATED is for calls a named ticket removes."
    hidden = [site for site in unread if (site[0], site[2]) not in PATH_IS_AN_ARGUMENT]
    assert not hidden, "the path of these calls cannot be read:\n" + "\n".join(
        f"  {rel}:{line} {function}: {method} {source}" for rel, line, function, method, source in hidden
    ) + "\nWrite the path as a literal or an f-string that starts with '/'."


def test_the_route_table_is_the_applications(served):
    """The pairs the comparison rests on: a route with a parameter, a named route, and three that never existed."""
    assert {("PATCH", "/goals/{}"), ("GET", "/goals/board"), ("GET", "/artifacts/{}/{}"), ("POST", "/hourly-goals")} <= served
    assert not {("POST", "/goals/sprints"), ("POST", "/goals/{}/subtasks"), ("POST", "/skill-latency")} & served


def test_a_tolerated_site_names_its_ticket_and_is_reported_when_it_is_gone():
    sites, _ = call_sites(ROOT)
    present = {(site[0], site[3], site[4]) for site in sites}
    assert all(re.fullmatch(r"S-\d+[a-z]?", ticket) for ticket in TOLERATED.values())
    for site in sorted(set(TOLERATED) - present):
        # Not a failure: the ticket named beside it has landed. The entry is then deleted.
        warnings.warn(f"TOLERATED lists a call that is no longer in the code, delete the entry: {site}")


# ── The reader reads what it claims to read ──────────────────────────────────

def _read(tmp_path, source: str, file: str = "aria_skills/demo/__init__.py"):
    target = tmp_path / file
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source, encoding="utf-8")
    sites, unread = call_sites(tmp_path)
    return [(method, path) for _, _, _, method, path in sites], unread


@pytest.mark.parametrize("call, expected", [
    ('await self._api.get("/goals")', [("GET", "/goals")]),
    ('await self._api.patch(f"/goals/{goal_id}/move", data={})', [("PATCH", "/goals/{}/move")]),
    ('await self._api.get(f"/goals/board?sprint={sprint}")', [("GET", "/goals/board")]),
    ('await self._api.delete(f"/social/{quote(str(post_id), safe=\'\')}")', [("DELETE", "/social/{}")]),
    ('await api.post("/social", data={})', [("POST", "/social")]),
    ('await (await get_api_client()).get("/status")', [("GET", "/status")]),
    ('await self._api.post(data={}, path="/goals")', [("POST", "/goals")]),
    ('await self._api.get("/jobs/live" if live else "/jobs")', [("GET", "/jobs"), ("GET", "/jobs/live")]),
])
def test_a_literal_an_fstring_and_a_conditional_are_read(tmp_path, call, expected):
    found, unread = _read(tmp_path, f"class Demo:\n    async def tool(self, goal_id, sprint, post_id, live, api):\n        {call}\n")

    assert found == expected and unread == []


def test_a_path_built_in_a_variable_and_a_local_helper_are_read(tmp_path):
    found, unread = _read(tmp_path, '''
class Demo:
    async def listing(self, limit, status):
        url = f"/goals?limit={limit}"
        if status:
            url += f"&status={status}"
        return await self._api.get(url)

    async def overview(self):
        async def _safe_get(path):
            return await self._api.get(path)
        return await _safe_get("/status"), await _safe_get("/heartbeat?limit=20")
''')

    assert found == [("GET", "/goals"), ("GET", "/heartbeat"), ("GET", "/status")] and unread == []


def test_the_clients_own_requests_are_read_and_another_services_client_is_not(tmp_path):
    client, _ = _read(tmp_path, '''
class Client:
    async def get_goal(self, goal_id):
        return await self._request_with_retry("GET", f"/goals/{goal_id}")

    async def log(self, data):
        return await self.post("/performance", data=data)

    async def get(self, path, params=None):
        return await self._request_with_retry("GET", path, params=params)
''', CLIENT)
    other, unread = _read(tmp_path, '''
class Browser:
    async def fetch(self, cache, client):
        cache.get("/content")
        await client.post("/api/prophecy")
        return await self._client.post("/content", json={})
''')

    assert ("GET", "/goals/{}") in client and ("POST", "/performance") in client
    assert ("POST", "/content") not in other and ("POST", "/api/prophecy") not in other and ("GET", "/content") not in other
    assert [(rel, function) for rel, _, function, _, _ in unread] == [(CLIENT, "get")]  # the caller's path


@pytest.mark.parametrize("call", [
    'await self._api.get("/goals/" + goal_id)',
    'await self._api.get("/goals/{}".format(goal_id))',
    'await self._api.get(path)',
    'await self._api.get(f"{base}/goals")',
    'await self._api.get("goals")',
    'await self._api.get()',
])
def test_a_path_that_cannot_be_read_is_reported_not_skipped(tmp_path, call):
    found, unread = _read(tmp_path, f"class Demo:\n    async def tool(self, goal_id, path, base):\n        {call}\n")

    assert found == [] and [(function, method) for _, _, function, method, _ in unread] == [("tool", "GET")]


def test_a_request_of_the_client_whose_method_is_not_a_literal_is_reported(tmp_path):
    found, unread = _read(tmp_path, '''
class Client:
    async def send(self, method):
        return await self._request_with_retry(method, "/goals")
''', CLIENT)

    assert found == [] and [(function, method) for _, _, function, method, _ in unread] == [("send", "?")]


# ── The declared map (PKG 16-T) rests on the same reading ────────────────────

def _keys(value):
    """Every key of a nested answer."""
    if isinstance(value, dict):
        return set(value) | {key for inner in value.values() for key in _keys(inner)}
    return {key for inner in value for key in _keys(inner)} if isinstance(value, list) else set()


def test_the_declared_map_holds_the_calls_this_test_reads_and_the_routes_the_application_serves(served, capsys):
    built = declared_map.build(ROOT, API, consent=lambda name: name.endswith("__held"))
    sites, _ = call_sites(ROOT)
    called = {declared_map.route_key(site[3], site[4]) for site in sites if (site[0], site[3], site[4]) not in TOLERATED}
    manifests = {path.parent.name for path in (ROOT / "aria_skills").glob("[!_]*/skill.json")}

    with capsys.disabled():
        print(f"\n16-T declared map: {built['sizes']}")

    assert built["unavailable"] == [] and set(built["skills"]) == manifests
    # Every route of the map is one the application serves, and every call the reader finds lands on one.
    # A router main.py includes under a condition is served only where the condition holds.
    sure = {tuple(key.split(" ", 1)) for key, route in built["routes"].items() if not route["included_if"]}
    assert sure <= served, sorted(sure - served)[:10]
    assert called <= set(built["routes"]), sorted(called - set(built["routes"]))[:10]
    # A tool's routes are routes of the map; a route's tools and a table's routes are the same links, read backwards.
    links = {(tool["id"], link["route"]) for tool in built["tools"].values() for link in tool["routes"]}
    assert links and {route for _, route in links} <= set(built["routes"])
    assert links == {(tool, route) for route, tools in built["route_tools"].items() for tool in tools}
    assert any(route == "POST /goals" and tool.startswith("tool:goals:") for tool, route in links)
    # One level through the client: a tool of another skill that calls a client method has that method's route.
    assert any(link["via"].startswith("api_client.") for tool in built["tools"].values() for link in tool["routes"])
    assert {link["access"] for route in built["routes"].values() for link in route["tables"]} == {"read", "write"}
    assert all(link["table"] in built["tables"] for route in built["routes"].values() for link in route["tables"])
    # Nothing in the map is a count.
    assert not {"count", "calls", "requests"} & _keys(built)


def test_a_folder_the_map_cannot_read_is_named_and_the_rest_is_built(tmp_path):
    built = declared_map.build(tmp_path, API)

    assert built["unavailable"] == ["the skills folder", "the skill manifests", "the consent gate"]
    assert built["tools"] == {} and len(built["routes"]) > 100


def test_a_tool_reaches_its_routes_directly_through_the_client_and_through_its_own_method(tmp_path):
    for file, source in {
        "aria_skills/demo/__init__.py": """
class Demo:
    async def listing(self):
        return await self._api.get("/goals")

    async def make(self, data):
        await self._note()
        return await self._api.create_goal(data)

    async def _note(self):
        return await self._api.post("/thoughts", data={})

    async def blind(self, path):
        return await self._api.get(path)
""",
        "aria_skills/api_client/__init__.py": """
class Client:
    async def create_goal(self, data):
        return await self._request_with_retry("POST", "/goals", json=data)
""",
        "aria_skills/demo/skill.json": '{"name": "demo", "tools": [{"name": "listing"}, {"name": "make"}, {"name": "blind"}]}',
    }.items():
        target = tmp_path / file
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source, encoding="utf-8")
    tools = declared_map.build(tmp_path, API, consent=lambda name: name == "demo__make")["tools"]

    assert tools["tool:demo:listing"]["routes"] == [{"route": "GET /goals", "via": "direct"}]
    assert tools["tool:demo:make"]["routes"] == [{"route": "POST /goals", "via": "api_client.create_goal"},
                                                 {"route": "POST /thoughts", "via": "self._note"}]
    assert tools["tool:demo:make"]["guards"] == ["consent_gate"] and tools["tool:demo:listing"]["guards"] == []
    assert tools["tool:demo:blind"]["routes"] == [] and tools["tool:demo:blind"]["unread"] is True
