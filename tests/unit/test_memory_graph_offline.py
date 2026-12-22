"""What the memory graph draws: recorded links, measured closeness, and no memory that has neither."""
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.api import memory_links as links

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)


def memory(name, category, age=0, session=None, **metadata):
    return SimpleNamespace(id=name, summary=f"about {name}", category=category, importance=0.5, metadata_json=metadata,
                           created_at=NOW - timedelta(days=age), origin_session_id=session)


def kinds(found):
    return {(link["from"], link["to"]): link["type"] for link in found}


def test_recorded_links_join_what_belongs_together():
    rows = [
        memory("day", "day", day="2026-12-21"), memory("fix", "ticket", ticket_id="goal-1", experiments=["EXP-055"]),
        memory("talk", "conversation", session="s1", tickets=["goal-1", "goal-unknown"]), memory("talk2", "conversation", age=-1, session="s1"),
        memory("task", "delegation", age=3, session="s2", parent_session="s1"),
        memory("page", "souvenir", file_path="notes/a.md"), memory("alone", "decision", age=9),
    ]
    assert kinds(links.recorded(rows)) == {
        ("fix", "day"): links.ON_DAY, ("fix", "experiment:EXP-055"): links.IN_EXPERIMENT,
        ("talk", "day"): links.ON_DAY, ("talk", "fix"): links.ABOUT, ("talk", "talk2"): links.SAME_CHAT,
        ("task", "talk"): links.HANDED_ON, ("page", "file:notes/a.md"): links.IN_FILE,
    }


def test_no_kind_fills_the_drawing():
    rows = [memory(f"s{i}", "souvenir") for i in range(50)] + [memory("t", "ticket", age=30), memory("d", "day", age=40)]
    assert {row.category for row in links.choose(rows, 4)} == {"souvenir", "ticket", "day"}


def test_only_close_vectors_are_linked_once_and_not_when_already_linked():
    pytest.importorskip("numpy")
    vectors = [[1, 0], [1, 0.1], [0, 1], [0.1, 1]]
    assert kinds(links.similar(["a", "b", "c", "d"], vectors, {("d", "c")})) == {("a", "b"): links.SIMILAR}
    assert links.similar(["a"], [[1, 0]], set()) == []


def test_a_memory_without_a_link_is_counted_not_drawn_and_a_file_needs_two_sections():
    rows = [memory("one", "souvenir", file_path="a.md"), memory("two", "souvenir", file_path="a.md"),
            memory("single", "souvenir", file_path="b.md"), memory("hidden", "ticket")]
    drawn = links.drawing(rows, rows[:3], links.recorded(rows), [], lambda value: value.isoformat())
    assert [(node["id"], node["type"]) for node in drawn["nodes"]] == [("one", "souvenir"), ("two", "souvenir"), ("file:a.md", "file")]
    assert drawn["stats"] == {
        "total_nodes": 3, "total_edges": 2, "by_type": {"souvenir": 2, "file": 1}, "by_link": {links.IN_FILE: 2},
        "memories": 4, "selected": 3, "without_link": 1}


def test_graph_ui_contracts():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    subprocess.run([node, "--test", str(ROOT / "tests/unit/memory_graph_ui.test.js")], check=True)
