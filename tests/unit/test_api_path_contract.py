"""S-250: every API path a skill or the client calls is served by a router.

Served: the method-and-path pairs of the application as src/api/main.py builds it, read from its
OpenAPI description in a child interpreter (the unit suite replaces ``db`` with a mock and importing
the application reconfigures logging, so it is not imported into this process). No server, no database.
Called: the paths passed to the client's request verbs in aria_skills/, read with ``ast``.
"""
from __future__ import annotations

import ast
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
CLIENT = "aria_skills/api_client/__init__.py"
VERBS = {"get": "GET", "post": "POST", "patch": "PATCH", "put": "PUT", "delete": "DELETE"}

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
    (CLIENT, name) for name in ("get", "post", "patch", "put", "delete", "batch_get", "batch_post")
}


# ── Called: what the code asks for ───────────────────────────────────────────

def _own_nodes(function: ast.AST):
    """The nodes of a function body, without the bodies of the functions defined inside it."""
    stack = list(ast.iter_child_nodes(function))
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            stack.extend(ast.iter_child_nodes(node))


def _templates(node: ast.AST, scopes: list) -> list[str] | None:
    """The path templates an argument can hold, or None when it cannot be read.

    Read: a literal, an f-string (each expression becomes ``{}``), both branches of a conditional,
    a name assigned one of those in the same function, and the parameter of a local helper (what
    the enclosing function passes to it). ``scopes`` are the enclosing functions, outermost first.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.JoinedStr):
        return ["".join(part.value if isinstance(part, ast.Constant) else "{}" for part in node.values)]
    if isinstance(node, ast.IfExp):
        branches = [_templates(node.body, scopes), _templates(node.orelse, scopes)]
        return None if None in branches else branches[0] + branches[1]
    if not (isinstance(node, ast.Name) and scopes):
        return None
    function = scopes[-1]
    found = [
        _templates(statement.value, [])
        for statement in _own_nodes(function)
        if isinstance(statement, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == node.id for target in statement.targets)
    ]
    parameters = [argument.arg for argument in function.args.args]
    if not found and len(scopes) > 1 and node.id in parameters:
        for call in _own_nodes(scopes[-2]):
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == function.name:
                passed = dict(zip(parameters, call.args)) | {keyword.arg: keyword.value for keyword in call.keywords}
                found.append(_templates(passed[node.id], scopes[:-1]) if node.id in passed else None)
    if not found or None in found:
        return None
    return [template for templates in found for template in templates]


def _client_names(tree: ast.AST) -> set[str]:
    """The names a module binds to the API client: the targets of ``... = await get_api_client()``."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            isinstance(call, ast.Call) and getattr(call.func, "id", getattr(call.func, "attr", "")) == "get_api_client"
            for call in ast.walk(node.value)
        ):
            names |= {ast.unparse(target).rsplit(".", 1)[-1] for target in node.targets}
    return names


def _is_the_client(receiver: str, bound: set[str]) -> bool:
    """``self._api``, ``api``, ``api_client`` and what the module binds to get_api_client().

    Never another service's client: a skill keeps that one in ``self._client``.
    """
    name = receiver.rsplit(".", 1)[-1]
    return "get_api_client(" in receiver or name in bound or name in ("_api", "api", "_api_client", "api_client")


def _argument(call: ast.Call, position: int, name: str) -> ast.AST | None:
    """An argument of a call, whether it was passed by position or by name."""
    if len(call.args) > position:
        return call.args[position]
    return next((keyword.value for keyword in call.keywords if keyword.arg == name), None)


def call_sites(root: Path) -> tuple[list[tuple], list[tuple]]:
    """(sites, unread). A site is (file, line, function, method, path); unread holds the argument's source instead."""
    sites, unread = [], []

    def visit(node, scopes, rel, bound):
        for child in _own_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                visit(child, scopes + [child], rel, bound)
            if not (isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute)):
                continue
            verb, receiver = child.func.attr, ast.unparse(child.func.value)
            if verb == "_request_with_retry":
                named, argument = _argument(child, 0, "method"), _argument(child, 1, "path")
                method = str(named.value).upper() if isinstance(named, ast.Constant) else "?"
            elif verb in VERBS and (receiver == "self" if rel == CLIENT else _is_the_client(receiver, bound)):
                method, argument = VERBS[verb], _argument(child, 0, "path")
            else:
                continue
            where = (rel, child.lineno, scopes[-1].name if scopes else "<module>", method)
            templates = _templates(argument, scopes)
            if method == "?" or templates is None or not all(template.startswith("/") for template in templates):
                unread.append((*where, ast.unparse(argument) if argument is not None else ""))
                continue
            sites.extend((*where, template.split("?", 1)[0]) for template in templates)

    for path in sorted((root / "aria_skills").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        visit(tree, [], path.relative_to(root).as_posix(), _client_names(tree))
    return sorted(set(sites)), sorted(set(unread))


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


def _same_path(path: str) -> str:
    """A route path with its parameters unnamed: /goals/{goal_id} and /files/{path:path} compare as {}."""
    return re.sub(r"\{[^}]*\}", "{}", path)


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
