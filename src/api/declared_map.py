"""The declared map (PKG 16-T): what the code says about the way from a tool to a table.

    tool   -> the routes its handler calls (the paths passed to the API client's request verbs in
              aria_skills/, followed one level: through a method of the API client, or through a
              method of the skill itself)
    route  -> its router, the ORM models its handler names, each read or written, and the guards
              the handler names
    table  -> the routes that name its model

Read from the files with ``ast`` and from nothing else: no skill and no router is imported, no
database and no request is made. A source that is not there is named in ``unavailable``. Built
once and kept in memory (``get``).

Nothing here is a count: a link of this map says that the code can go that way, never that
anything went. No request of a skill to the API is stored anywhere.
"""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

CLIENT = "aria_skills/api_client/__init__.py"
VERBS = {"get": "GET", "post": "POST", "patch": "PATCH", "put": "PUT", "delete": "DELETE"}

# The guards a step can stand behind, by the name their refusals are recorded under
# (aria_engine/guard_events.py), with the words a page shows.
GUARDS = {
    "consent_gate": "the consent gate: a high-impact tool waits for the operator",
    "signed_identity": "the signed caller: the route asks who calls, by signature",
    "allowance": "the allowance at the model gateway",
    "memory_scope": "the memory scopes: whose a row is decides who reads it",
    "memory_path": "the write-path check: files are written under aria_memories only",
    "isolated_session": "an isolated agent's session is refused on a turn",
    "hand_on": "a delegate hands work on no further than the chain of its task allows",
    "private_session": "a private session is kept from other callers",
}
# A name in a handler that puts a guard on its route.
_GUARD_OF_NAME = {
    "verified_caller": "signed_identity", "refuse_isolated_session_on_a_turn": "isolated_session",
    "refuse_hand_on": "hand_on",
    "memory_scope": "memory_scope",
}
_READS = frozenset({"select", "get", "exists", "query"})
_WRITES = {"insert": "insert", "pg_insert": "insert", "update": "update", "delete": "delete",
           "sa_delete": "delete", "merge": "merge"}
# How the map knew whether a model is read or written when the handler does not show it.
BY_METHOD = "by the HTTP method"


# ── Called: what the skills ask of the API ───────────────────────────────────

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


def _read_skills(root: Path) -> tuple[list[tuple], list[tuple], list[tuple]]:
    """(sites, unread, calls) of aria_skills/. A site is (file, line, function, method, path, tool):
    ``function`` holds the call, ``tool`` is the outermost function around it; unread holds the
    argument's source instead of the path. A call is (file, tool, "client" or "self", name): a
    method of the API client, or of the skill itself, that the function calls."""
    sites, unread, calls = [], [], []

    def visit(node, scopes, rel, bound):
        for child in _own_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                visit(child, scopes + [child], rel, bound)
            if not (isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute)):
                continue
            verb, receiver = child.func.attr, ast.unparse(child.func.value)
            tool = scopes[0].name if scopes else "<module>"
            if verb == "_request_with_retry":
                named, argument = _argument(child, 0, "method"), _argument(child, 1, "path")
                method = str(named.value).upper() if isinstance(named, ast.Constant) else "?"
            elif verb in VERBS and (receiver == "self" if rel == CLIENT else _is_the_client(receiver, bound)):
                method, argument = VERBS[verb], _argument(child, 0, "path")
            else:
                if receiver == "self" or _is_the_client(receiver, bound):
                    calls.append((rel, tool, "self" if receiver == "self" else "client", verb))
                continue
            where = (rel, child.lineno, scopes[-1].name if scopes else "<module>", method)
            templates = _templates(argument, scopes)
            if method == "?" or templates is None or not all(template.startswith("/") for template in templates):
                unread.append((*where, ast.unparse(argument) if argument is not None else "", tool))
                continue
            sites.extend((*where, template.split("?", 1)[0], tool) for template in templates)

    for path in sorted((root / "aria_skills").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        visit(tree, [], path.relative_to(root).as_posix(), _client_names(tree))
    return sites, unread, calls


def call_sites(root: Path) -> tuple[list[tuple], list[tuple]]:
    """(sites, unread). A site is (file, line, function, method, path); unread holds the argument's source instead."""
    sites, unread, _ = _read_skills(root)
    return sorted({site[:5] for site in sites}), sorted({site[:5] for site in unread})


def same_path(path: str) -> str:
    """A route path with its parameters unnamed: /goals/{goal_id} and /files/{path:path} compare as {}."""
    return re.sub(r"\{[^}]*\}", "{}", path)


def route_key(method: str, path: str) -> str:
    return f"{method} {same_path(path)}"


# ── Served: what the routers declare, and the models their handlers name ─────

def _name(node) -> str:
    return node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else ""


def orm_models(api: Path) -> dict[str, str]:
    """{class: schema.table} of the ORM models, read from the source of db/models.py."""
    found = {}
    for node in ast.parse((api / "db" / "models.py").read_text(encoding="utf-8")).body:
        if not isinstance(node, ast.ClassDef):
            continue
        held = {target.id: statement.value for statement in node.body if isinstance(statement, ast.Assign)
                for target in statement.targets if isinstance(target, ast.Name)}
        name = held.get("__tablename__")
        if not (isinstance(name, ast.Constant) and isinstance(name.value, str)):
            continue
        schema = next((value.value for inner in ast.walk(held.get("__table_args__") or ast.Pass())
                       if isinstance(inner, ast.Dict) for key, value in zip(inner.keys, inner.values)
                       if isinstance(key, ast.Constant) and key.value == "schema" and isinstance(value, ast.Constant)), None)
        found[node.name] = f"{schema}.{name.value}" if schema else name.value
    return found


def _closure(function: ast.AST, functions: dict) -> list:
    """A handler and the functions of its module that it calls, each once."""
    found, waiting = [], [function]
    while waiting:
        node = waiting.pop()
        if any(node is held for held in found):
            continue
        found.append(node)
        waiting.extend(functions[call.func.id] for call in ast.walk(node)
                       if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id in functions)
    return found


def _access(closure: list, models: dict, method: str) -> list[dict]:
    """The tables a handler names, each read or written and how the map knows: a model in a
    ``select`` is read; one passed to ``insert``, ``update``, ``delete`` or ``merge``, or built and
    added, is written; when the code does not show it, by the HTTP method, and it says so."""
    read, wrote, built, named = set(), {}, set(), set()
    adds = changes = False
    for node in (inner for function in closure for inner in ast.walk(function)):
        if isinstance(node, (ast.Name, ast.Attribute)) and _name(node) in models:
            named.add(_name(node))
        if not isinstance(node, ast.Call):
            continue
        called, first = _name(node.func), _name(node.args[0]) if node.args else ""
        if called in _WRITES and first in models:
            wrote[first] = _WRITES[called]
        elif called in _READS:
            read |= {_name(inner) for argument in [*node.args, *(keyword.value for keyword in node.keywords)]
                     for inner in ast.walk(argument) if isinstance(inner, (ast.Name, ast.Attribute))} & models.keys()
        elif called in models:
            built.add(called)
        adds = adds or called in ("add", "add_all")
        changes = changes or called in ("commit", "flush", "delete")
    shown = bool(wrote) or bool(built and adds)
    tables = []
    for model in sorted(named | built | set(wrote)):
        ways = [("read", "select")] if model in read else []
        how = wrote.get(model) or ("add" if model in built and adds else None)
        if how:
            ways.append(("write", how))
        elif not ways:
            ways.append(("read" if method == "GET" else "write", BY_METHOD))
        elif method != "GET" and changes and not shown:
            # Selected, then changed or removed through the session: the code names no statement.
            ways.append(("write", BY_METHOD))
        tables.extend({"table": models[model], "model": model, "access": access, "how": way} for access, way in ways)
    return tables


def _route_guards(closure: list) -> list[str]:
    """The guards a handler names: a dependency or a check by its name, a refusal it records."""
    found = set()
    for node in (inner for function in closure for inner in ast.walk(function)):
        if isinstance(node, (ast.Name, ast.Attribute)) and _name(node) in _GUARD_OF_NAME:
            found.add(_GUARD_OF_NAME[_name(node)])
        if isinstance(node, ast.Call) and _name(node.func) in ("record", "_guard_refused") and node.args:
            first = node.args[0]
            if isinstance(first, ast.Constant) and first.value in GUARDS:
                found.add(first.value)
    return sorted(found)


def _prefixes(tree: ast.Module) -> dict[str, str]:
    """{variable: prefix} of the routers a module makes."""
    made = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and _name(node.value.func) == "APIRouter":
            prefix = next((keyword.value.value for keyword in node.value.keywords
                           if keyword.arg == "prefix" and isinstance(keyword.value, ast.Constant)), "")
            made.update({target.id: prefix for target in node.targets if isinstance(target, ast.Name)})
    return made


def _included(api: Path) -> tuple[dict, dict] | None:
    """How main.py includes the routers: {(module, variable): condition} of those it includes itself
    and {(module, function): condition} of the registering functions it calls with the application.
    The condition is the test of the ``if`` the call stands under, "" for none. None: no main.py."""
    try:
        main = ast.parse((api / "main.py").read_text(encoding="utf-8"))
    except OSError:
        return None
    imported = {alias.asname or alias.name: (node.module.split(".")[-1], alias.name) for node in ast.walk(main)
                if isinstance(node, ast.ImportFrom) and node.module and "routers" in node.module.split(".")
                for alias in node.names}
    under = {id(call): ast.unparse(branch.test) for branch in ast.walk(main) if isinstance(branch, ast.If)
             for statement in branch.body for call in ast.walk(statement) if isinstance(call, ast.Call)}
    routers, functions = {}, {}
    for call in ast.walk(main):
        if not (isinstance(call, ast.Call) and call.args and isinstance(call.args[0], ast.Name)):
            continue
        first, called = call.args[0].id, _name(call.func)
        if called == "include_router" and first in imported:
            routers[imported[first]] = under.get(id(call), "")
        elif first == "app" and called in imported:
            functions[imported[called]] = under.get(id(call), "")
    return routers, functions


def _routers_of(tree: ast.Module, module: str, included) -> dict[str, tuple[str, str]]:
    """{variable: (prefix, condition)} of the routers of a module that the application includes."""
    prefixes = _prefixes(tree)
    if included is None:
        return {variable: (prefix, "") for variable, prefix in prefixes.items()}
    routers, functions = included
    held = {variable: routers[(module, variable)] for variable in prefixes if (module, variable) in routers}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and (module, node.name) in functions:
            held.update({call.args[0].id: functions[(module, node.name)] for call in ast.walk(node)
                         if isinstance(call, ast.Call) and _name(call.func) == "include_router" and call.args
                         and isinstance(call.args[0], ast.Name) and call.args[0].id in prefixes})
    return {variable: (prefixes[variable], condition) for variable, condition in held.items()}


def routes_of(api: Path, models: dict) -> dict[str, dict]:
    """{route key: the route} of the routers in routers/ that the application includes: method,
    path, router, handler, tables, guards, and the condition main.py includes its router under."""
    routes, included = {}, _included(api)
    for path in sorted((api / "routers").glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        routers = _routers_of(tree, path.stem, included)
        functions = {node.name: node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
        for function in functions.values():
            for decorator in function.decorator_list:
                target = decorator.func if isinstance(decorator, ast.Call) else None
                if not (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                        and target.value.id in routers and target.attr in VERBS and decorator.args
                        and isinstance(decorator.args[0], ast.Constant)):
                    continue
                prefix, condition = routers[target.value.id]
                method, declared = VERBS[target.attr], prefix + str(decorator.args[0].value)
                closure = _closure(function, functions)
                key = route_key(method, declared)
                routes[key] = {"id": f"route:{key}", "method": method, "path": declared, "router": path.stem,
                               "function": function.name, "tables": _access(closure, models, method),
                               "guards": _route_guards(closure), "included_if": condition}
    return routes


# ── The map ──────────────────────────────────────────────────────────────────

def _manifest_tools(root: Path) -> dict[str, list[str]]:
    """{skill: the names of the tools its manifest declares}."""
    found = {}
    for manifest in sorted((root / "aria_skills").glob("*/skill.json")):
        if manifest.parent.name.startswith("_"):  # a template or a support folder, not a skill an agent holds
            continue
        try:
            declared = json.loads(manifest.read_text(encoding="utf-8")).get("tools") or []
        except (OSError, ValueError):
            continue
        found[manifest.parent.name] = [tool["name"] for tool in declared if isinstance(tool, dict) and tool.get("name")]
    return found


def _skill_of(rel: str) -> str:
    return rel.split("/")[1]


def _reached(skill: str, tool: str, by_function: dict, called: dict) -> dict:
    """{(method, path): how} of one tool: its own requests, those of the client methods it calls,
    and those of the methods of its skill it calls (one level)."""
    found: dict = {}

    def take(function, how):
        for pair in sorted(by_function.get(function, ())):
            found.setdefault(pair, how)

    def through_client(function, before=""):
        for kind, name in sorted(called.get(function, ())):
            if kind == "client":
                take(("api_client", name), f"{before}api_client.{name}")

    take((skill, tool), "direct")
    through_client((skill, tool))
    for kind, name in sorted(called.get((skill, tool), ())):
        if kind == "self" and name != tool:
            take((skill, name), f"self.{name}")
            through_client((skill, name), f"self.{name} > ")
    return found


def _source(unavailable: list, name: str, folder: Path, read, empty):
    """What ``read`` gives, or ``empty`` with the source named in ``unavailable`` when it cannot be read."""
    try:
        if not folder.exists():
            raise FileNotFoundError(str(folder))
        return read()
    except Exception:
        unavailable.append(name)
        return empty


def _held(consent, unavailable: list):
    """Whether the consent gate holds a tool, asked once per tool; None when the gate cannot be asked."""
    def ask(name: str):
        try:
            return bool(consent(name))
        except Exception:
            if "the consent gate" not in unavailable:
                unavailable.append("the consent gate")
            return None

    if consent is None:
        unavailable.append("the consent gate")
    return ask if consent is not None else (lambda name: None)


def build(root: Path, api: Path, consent=None) -> dict:
    """The map, from the folder that holds ``aria_skills`` and the folder that holds ``routers`` and
    ``db/models.py``. ``consent(name)`` says whether the consent gate holds the tool ``<skill>__<tool>``."""
    unavailable: list[str] = []
    models = _source(unavailable, "the ORM models", api / "db" / "models.py", lambda: orm_models(api), {})
    routes = _source(unavailable, "the routers", api / "routers", lambda: routes_of(api, models), {})
    sites, unread, calls = _source(unavailable, "the skills folder", root / "aria_skills", lambda: _read_skills(root), ([], [], []))
    manifests = _source(unavailable, "the skill manifests", root / "aria_skills", lambda: _manifest_tools(root), {})
    held = _held(consent, unavailable)

    by_function: dict = {}
    for rel, _, _, method, path, tool in sites:
        by_function.setdefault((_skill_of(rel), tool), set()).add((method, path))
    called: dict = {}
    for rel, tool, kind, name in calls:
        called.setdefault((_skill_of(rel), tool), set()).add((kind, name))
    hidden = {(_skill_of(site[0]), site[5]) for site in unread}

    tools, route_tools = {}, {}
    for skill, names in manifests.items():
        for name in names:
            reached = {route_key(method, path): how for (method, path), how in _reached(skill, name, by_function, called).items()}
            gate = held(f"{skill}__{name}")
            tool_id = f"tool:{skill}:{name}"
            tools[tool_id] = {
                "id": tool_id, "skill": skill, "tool": name,
                "routes": [{"route": key, "via": how} for key, how in sorted(reached.items()) if key in routes],
                "unserved": sorted(key for key in reached if key not in routes),
                "unread": (skill, name) in hidden,
                "guards": ["consent_gate"] if gate else [],
            }
            for link in tools[tool_id]["routes"]:
                route_tools.setdefault(link["route"], []).append(tool_id)
    table_routes: dict = {}
    for key, route in routes.items():
        for link in route["tables"]:
            table_routes.setdefault(link["table"], []).append({"route": key, "access": link["access"], "how": link["how"]})
    return {
        "tools": tools, "routes": routes, "route_tools": route_tools, "table_routes": table_routes,
        "skills": {skill: [f"tool:{skill}:{name}" for name in names] for skill, names in manifests.items()},
        "tables": sorted(set(models.values())),
        "sizes": {
            "skills": len(manifests), "tools": len(tools), "routes": len(routes), "tables": len(set(models.values())),
            "tools_with_a_route": sum(1 for tool in tools.values() if tool["routes"]),
            "routes_with_a_table": sum(1 for route in routes.values() if route["tables"]),
            "call_sites": len({site[:5] for site in sites}), "calls_not_read": len({site[:5] for site in unread}),
            "tools_not_read": sum(1 for tool in tools.values() if tool["unread"] and not tool["routes"]),
        },
        "unavailable": unavailable,
    }


_BUILT: dict = {}


def get(root: Path, api: Path, consent=None) -> dict:
    """The map of these two folders, built at the first call and kept for the life of the process."""
    key = (str(root), str(api))
    if key not in _BUILT:
        _BUILT[key] = build(root, api, consent)
    return _BUILT[key]
