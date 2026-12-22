"""Exercise graph sampling and the real expiry expression without a database."""
import ast
import asyncio
import shutil
import subprocess
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 21, tzinfo=timezone.utc)


class Expression:
    def __init__(self, value):
        self.value = value if callable(value) else lambda row: value

    def __or__(self, other):
        return Expression(lambda row: self.value(row) or other.value(row))

    def __add__(self, other):
        return Expression(lambda row: self.value(row) + other.value(row))

    def __gt__(self, other):
        return Expression(lambda row: self.value(row) > other.value(row))

    def is_(self, value):
        return Expression(lambda row: self.value(row) is value)

    def desc(self):
        return self


def field(name):
    return Expression(lambda row: getattr(row, name))


class Func:
    @staticmethod
    def coalesce(a, b):
        return Expression(lambda row: a.value(row) or b.value(row))

    @staticmethod
    def make_interval(_years, _months, _days, _hours, hours):
        return Expression(lambda row: timedelta(hours=hours.value(row)))

    @staticmethod
    def now():
        return Expression(NOW)


class Semantic:
    importance = field("importance")


class Working:
    importance, ttl_hours = field("importance"), field("ttl_hours")
    updated_at, created_at = field("updated_at"), field("created_at")


class KV:
    updated_at = field("updated_at")


class Thought:
    created_at = field("created_at")


class Lesson:
    occurrences = field("occurrences")


class Query:
    def __init__(self, model):
        self.model, self.conditions, self.cap = model, [], None

    def where(self, *conditions):
        self.conditions.extend(conditions)
        return self

    def order_by(self, *_):
        return self

    def limit(self, cap):
        self.cap = cap
        return self


class Database:
    def __init__(self, rows):
        self.rows = rows

    async def execute(self, query):
        rows = [row for row in self.rows.get(query.model, [])
                if all(condition.value(row) for condition in query.conditions)]
        return types.SimpleNamespace(scalars=lambda: types.SimpleNamespace(all=lambda: rows[:query.cap]))


def function_from_source(path, name, namespace):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    function = next(node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and node.name == name)
    function.decorator_list = []
    function.args.defaults = []
    module = ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0),
                              function], type_ignores=[])
    exec(compile(ast.fix_missing_locations(module), str(path), "exec"), namespace)
    return namespace[name]


class MemoryGraphOfflineTest(unittest.TestCase):
    def test_expiry_sampling_and_real_nodes(self):
        working_module = types.ModuleType("routers.working_memory")
        working_module._not_expired_clause = function_from_source(
            ROOT / "src/api/routers/working_memory.py", "_not_expired_clause", {"WorkingMemory": Working, "func": Func}
        )
        cache_module = types.ModuleType("aria_engine.memory_cache")
        cache_module.get_memory_cache = lambda: types.SimpleNamespace(
            get_graph=lambda *a, **k: None, put_graph=lambda *a, **k: None
        )
        namespace = {
            "select": Query, "SemanticMemory": Semantic, "WorkingMemory": Working, "Memory": KV,
            "Thought": Thought, "LessonLearned": Lesson,
            "memory_scope": types.SimpleNamespace(as_scope=lambda scope: scope,
                                                  readable=lambda model, reader: Expression(True)),
            "in_use": lambda model: Expression(True),
            "_dt_iso_utc": lambda value: value.isoformat() if value else None,
        }
        graph = function_from_source(ROOT / "src/api/routers/memories.py", "get_memory_graph", namespace)
        row = types.SimpleNamespace
        common = dict(importance=0.5, source=None, created_at=NOW)
        db = Database({
            Semantic: [
                row(id="user", summary="User preference", content="detail", category="user", access_count=0, **common),
                row(id="empty", summary="", content="", category="user", access_count=0, **common),
                row(id="extra", summary="extra", content="detail", category="user", access_count=0, **common),
            ],
            Working: [
                row(id="rpg", category="rpg", key="campaign", ttl_hours=3, updated_at=NOW - timedelta(hours=2),
                    importance=0.5, source=None, created_at=NOW - timedelta(days=1)),
                row(id="expired", category="other", key="old", ttl_hours=3, updated_at=NOW - timedelta(hours=3), **common),
                row(id="old", category="other", key="old", ttl_hours=3, updated_at=None,
                    importance=0.5, source=None, created_at=NOW - timedelta(hours=4)),
                row(id="permanent", category="other", key="permanent", ttl_hours=None, updated_at=None, **common),
            ],
        })
        modules = {"routers": types.ModuleType("routers"), "routers.working_memory": working_module,
                   "aria_engine": types.ModuleType("aria_engine"), "aria_engine.memory_cache": cache_module}
        with patch.dict(sys.modules, modules):
            result = asyncio.run(graph(2, "semantic,working", row(reader="operator"), db))
            thoughts = Database({Thought: [row(id=str(i), content=f"thought {i}", category="general",
                                                created_at=NOW) for i in range(101)]})
            capped = asyncio.run(graph(200, "thought", row(reader="operator"), thoughts))
        self.assertEqual([node["id"] for node in result["nodes"]], ["sem_user", "sem_empty", "wm_rpg", "wm_permanent"])
        self.assertEqual(result["nodes"][1]["label"], "")
        self.assertEqual(result["stats"]["store_samples"], {
            "semantic": {"limit": 2, "shown": 2, "truncated": True},
            "working": {"limit": 2, "shown": 2, "truncated": False},
        })
        self.assertEqual(result["edges"][0]["type"], "same_category")
        self.assertEqual(capped["stats"]["store_samples"]["thought"],
                         {"limit": 100, "shown": 100, "truncated": True})
        self.assertEqual(len(capped["edges"]), 8)

    def test_graph_ui_contracts(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        subprocess.run([node, "--test", str(ROOT / "tests/unit/memory_graph_ui.test.js")], check=True)


if __name__ == "__main__":
    unittest.main()
