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


def test_an_isolated_agent_holds_the_tools_of_its_declared_skills_and_nothing_else():
    """A tool added or changed in another skill (the read tools of api_client) never reaches it."""
    from agents_sync import _parse_agents_md

    registry = _registry()
    agents = _parse_agents_md((ROOT / "aria_mind" / "AGENTS.md").read_text(encoding="utf-8"))
    skill_map = registry.build_agent_skill_map([
        {"agent_id": a["agent_id"], "focus_type": a["focus_type"], "skills": a["skills"], "isolated": a["isolated"]}
        for a in agents
    ])
    isolated = [a for a in agents if a["isolated"]]
    assert isolated, "AGENTS.md declares no isolated agent"
    for agent in isolated:
        declared = set(agent["skills"]) | set(registry.ALLOWED_L0_SKILLS)
        offered = registry.get_tools_for_llm(filter_skills=skill_map[agent["agent_id"]])
        held = sorted(tool["function"]["name"] for tool in offered)
        assert held == sorted(name for name, tool in registry._tools.items() if tool.skill_name in declared)
        assert held and not [name for name in held if name.startswith("api_client__")]


# The tools the isolated agent held before the refusal tool of S-152. Nothing else may join or leave.
HELD_BEFORE_THE_REFUSAL_TOOL = [
    "input_guard__analyze_input", "input_guard__build_safe_query", "input_guard__check_path_safety",
    "input_guard__check_sql_safety", "input_guard__filter_output", "input_guard__get_security_summary",
    "input_guard__sanitize_for_html", "input_guard__validate_api_params",
    "moltbook__add_comment", "moltbook__check_status", "moltbook__create_post", "moltbook__create_submolt",
    "moltbook__delete_post", "moltbook__downvote", "moltbook__follow", "moltbook__get_agent_profile",
    "moltbook__get_comments", "moltbook__get_feed", "moltbook__get_home", "moltbook__get_my_profile",
    "moltbook__get_notifications", "moltbook__get_post", "moltbook__get_submolt", "moltbook__list_submolts",
    "moltbook__mark_notifications_read", "moltbook__mark_post_notifications_read", "moltbook__search",
    "moltbook__subscribe_submolt", "moltbook__unfollow", "moltbook__unsubscribe_submolt",
    "moltbook__update_profile", "moltbook__upvote", "moltbook__upvote_comment", "moltbook__verify_challenge",
    "social__social_list", "social__social_post", "social__social_schedule", "social__source_add",
    "social__source_list", "social__source_remove", "social__source_stats",
    "x__create_post", "x__get_mentions", "x__get_status", "x__reply",
]


def test_the_isolated_agent_holds_what_it_held_and_exactly_one_more_tool():
    """S-152 adds the editor's refusal, and nothing else, to what the isolated agent can call.

    Computed as the API wires agents at start-up (AGENTS.md and the manifests), so a tool
    added to a skill this agent carries shows here.
    """
    from agents_sync import _parse_agents_md

    registry = _registry()
    agents = _parse_agents_md((ROOT / "aria_mind" / "AGENTS.md").read_text(encoding="utf-8"))
    skill_map = registry.build_agent_skill_map([
        {"agent_id": a["agent_id"], "focus_type": a["focus_type"], "skills": a["skills"], "isolated": a["isolated"]}
        for a in agents
    ])
    isolated = [a["agent_id"] for a in agents if a["isolated"]]
    assert isolated
    for agent_id in isolated:
        held = sorted(tool["function"]["name"] for tool in registry.get_tools_for_llm(filter_skills=skill_map[agent_id]))
        assert held == sorted([*HELD_BEFORE_THE_REFUSAL_TOOL, "moltbook__refuse_draft"])
    others = {name for agent_id, skills in skill_map.items() if agent_id not in isolated
              for name in (t["function"]["name"] for t in registry.get_tools_for_llm(filter_skills=skills))}
    assert "moltbook__refuse_draft" not in others


def test_deferred_loading_leaves_the_isolated_agent_the_tools_it_holds(monkeypatch):
    """S-271: with the setting on, a turn of the isolated agent gets the registry's own list, skills and execute."""
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from aria_engine import deferred

    async def _called(_db, _agent_id, _days):
        return {"x__reply"}

    monkeypatch.setattr("sqlalchemy.select", MagicMock())  # db.models is a stub under tests/unit
    monkeypatch.setattr(deferred, "_called_with_success", _called)

    class _Db:
        def __init__(self, metadata):
            self.metadata = metadata

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def execute(self, _statement):
            return SimpleNamespace(first=lambda: (self.metadata,))

    registry = _registry()
    skills = ["input_guard", "moltbook", "social", "x"]
    tools = registry.get_tools_for_llm(filter_skills=skills)
    config = SimpleNamespace(deferred_loading=True, deferred_window_days=7, always_loaded_words="rule")

    def _turn(metadata):
        return asyncio.run(deferred.tools_for_turn(config, registry, lambda: _Db(metadata), "publisher", tools, skills))

    isolated = _turn({"isolated": True, "pinned_tools": ["x__get_status"]})
    assert isolated.carried is tools and isolated.allowed_skills is skills
    unknown = asyncio.run(isolated.execute("c1", deferred.FIND, {"query": "post"}))  # the engine's tools do not exist
    assert f"Unknown tool: {deferred.FIND}" in unknown.content
    assert sorted(t["function"]["name"] for t in isolated.carried) == sorted(
        [*HELD_BEFORE_THE_REFUSAL_TOOL, "moltbook__refuse_draft"]
    )
    # the same lookups without the flag: the carried set and the engine's tools
    carried = [t["function"]["name"] for t in _turn({"pinned_tools": ["x__get_status"]}).carried]
    assert carried[:2] == ["x__get_status", "x__reply"] and carried[2:] == [
        deferred.FIND, deferred.PIN, deferred.UNPIN, deferred.AWAY, deferred.READ,
    ]


def test_moltbook_label_requires_a_real_post_id():
    from routers.social import effective_platform

    assert effective_platform("moltbook", None) == "moltbook_draft"
    assert effective_platform("Moltbook", "  ") == "moltbook_draft"
    assert effective_platform("moltbook", "2bcd6c9e-e4b0") == "moltbook"
    assert effective_platform("moltbook_feedback", None) == "moltbook_feedback"
    assert effective_platform("x", "") == "x_draft"
    assert effective_platform("moltbook_reply", None) == "moltbook_reply_draft"
