"""S-258: src/api/main.py names each router module once to import it and once to mount it."""
import ast
from collections import Counter
from pathlib import Path

API = Path(__file__).resolve().parents[2] / "src" / "api"
MAIN = ast.parse((API / "main.py").read_text(encoding="utf-8"))
# Mounted by their own register function, which takes the application and the dependencies.
REGISTERED_BY_FUNCTION = {"engine_chat": "register_engine_chat", "engine_roundtable": "register_roundtable"}


def _router_imports() -> list[ast.ImportFrom]:
    """The imports of a router module's names; the startup also reads the loaded module itself."""
    return [
        node for node in ast.walk(MAIN)
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("routers.")
    ]


def _mounted_names() -> Counter:
    return Counter(
        node.args[0].id for node in ast.walk(MAIN)
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "include_router"
        and node.args and isinstance(node.args[0], ast.Name)
    )


def test_each_router_module_is_imported_once_by_one_path():
    imports = _router_imports()
    modules = Counter(node.module.split(".", 1)[1] for node in imports)

    assert all(node.level == 0 for node in imports), "one import path: the one the container starts with"
    assert [name for name, times in modules.items() if times > 1] == []
    assert set(modules) == {path.stem for path in (API / "routers").glob("*.py") if path.stem != "__init__"}


def test_every_imported_router_is_mounted_once():
    routers = [
        alias.asname or alias.name
        for node in _router_imports() for alias in node.names
        if (alias.asname or alias.name).endswith("router")
        and node.module.split(".", 1)[1] not in REGISTERED_BY_FUNCTION
    ]
    mounted = _mounted_names()

    assert sorted(routers) == sorted(name for name in mounted if name != "gql_router")
    assert [name for name, times in mounted.items() if times > 1] == []


def test_a_module_with_a_register_function_is_mounted_by_it():
    calls = {
        node.func.id for node in ast.walk(MAIN)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    for module, function in REGISTERED_BY_FUNCTION.items():
        imported = [a.name for node in _router_imports() if node.module == f"routers.{module}" for a in node.names]
        assert function in imported and function in calls
