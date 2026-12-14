"""An isolated agent holds exactly its declared skills, and a Moltbook row needs a real post id."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for _p in (ROOT / "src" / "api", ROOT):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from aria_engine.tool_registry import ToolRegistry


def _registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.discover_from_manifests(ROOT / "aria_skills")
    return registry


def test_isolated_agent_gets_only_declared_skills():
    agents = [
        {"agent_id": "publisher", "focus_type": "social", "skills": ["moltbook", "social"], "isolated": True},
        {"agent_id": "creator", "focus_type": "social", "skills": ["moltbook", "social"]},
    ]
    skill_map = _registry().build_agent_skill_map(agents)

    assert skill_map["publisher"] == ["input_guard", "moltbook", "social"]
    # the same declaration without the flag is widened by auto-wiring,
    # and loses the public-channel skill it may not hold
    assert {"api_client", "browser", "social"} <= set(skill_map["creator"])
    assert not {"moltbook", "x"} & set(skill_map["creator"])


def test_agents_md_declares_publisher_as_isolated():
    from agents_sync import _parse_agents_md

    agents = {a["agent_id"]: a for a in _parse_agents_md((ROOT / "aria_mind" / "AGENTS.md").read_text(encoding="utf-8"))}

    assert agents["publisher"]["isolated"] is True
    assert sorted(agents["publisher"]["skills"]) == ["moltbook", "social", "x"]
    assert [a for a, d in agents.items() if d["isolated"]] == ["publisher"]


def test_moltbook_label_requires_a_real_post_id():
    from routers.social import effective_platform

    assert effective_platform("moltbook", None) == "moltbook_draft"
    assert effective_platform("Moltbook", "  ") == "moltbook_draft"
    assert effective_platform("moltbook", "2bcd6c9e-e4b0") == "moltbook"
    assert effective_platform("moltbook_feedback", None) == "moltbook_feedback"
    assert effective_platform("x", "") == "x_draft"
    assert effective_platform("moltbook_reply", None) == "moltbook_reply_draft"
