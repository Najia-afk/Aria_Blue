"""S-292: an agent holds the same skills at every start.

The API computes each agent's skills at start (ToolRegistry.build_agent_skill_map) from the skill
manifests, and keeps at most a set number per agent. The cut sorted a set on the layer alone, so
which of several skills of one layer fell off changed with the process. Here the wiring is
computed as the API computes it, from aria_skills/*/skill.json and aria_mind/AGENTS.md.
"""
from __future__ import annotations

import json
import logging
import os
import random
import subprocess
import sys
from pathlib import Path

import pytest

from agents_sync import _parse_agents_md
from aria_engine.tool_registry import ToolRegistry, _max_skills_per_agent

ROOT = Path(__file__).resolve().parents[2]
SETTING = "ARIA_MAX_SKILLS_PER_AGENT"
ORCHESTRATOR = "aria"
# What the declarations give the orchestrator today: 27 skills, the five of layer 4 included.
# `tickets` (S-225) is the newest and is of layer 4 with the most tools: at a limit that cuts it
# falls off first, so no agent loses a skill it held before `tickets` was added.
ORCHESTRATOR_SKILLS = [
    "agent_manager", "api_client", "brainstorm", "browser", "goals", "health", "hourly_goals", "input_guard",
    "knowledge_graph", "litellm", "llm", "memory_compression", "model_switcher", "moonshot", "ollama",
    "pattern_recognition", "performance", "pipeline_skill", "rpg_campaign", "rpg_pathfinder", "schedule",
    "session_manager", "skill_guide", "sprint_manager", "tickets", "unified_search", "working_memory",
]
# Run in a process of its own: the order in which Python walks a set of names changes with the hash seed.
WIRING_SCRIPT = """
import json, logging
from pathlib import Path
logging.disable(logging.CRITICAL)
from agents_sync import _parse_agents_md
from aria_engine.tool_registry import ToolRegistry
registry = ToolRegistry()
registry.discover_from_manifests(Path("aria_skills"))
declared = _parse_agents_md(Path("aria_mind/AGENTS.md").read_text(encoding="utf-8"))
print(json.dumps(registry.build_agent_skill_map([
    {"agent_id": a["agent_id"], "focus_type": a["focus_type"], "skills": a["skills"], "isolated": a["isolated"]}
    for a in declared
]), sort_keys=True))
"""


def _declared():
    """The agents of aria_mind/AGENTS.md, in the shape the API hands to the wiring at start."""
    agents = _parse_agents_md((ROOT / "aria_mind" / "AGENTS.md").read_text(encoding="utf-8"))
    return [
        {"agent_id": a["agent_id"], "focus_type": a["focus_type"], "skills": list(a["skills"]), "isolated": a["isolated"]}
        for a in agents
    ]


def _registry():
    registry = ToolRegistry()
    registry.discover_from_manifests(ROOT / "aria_skills")
    return registry


@pytest.fixture
def limit(monkeypatch):
    """Set the limit for one test; without a call it is the default of the setting."""
    monkeypatch.delenv(SETTING, raising=False)
    monkeypatch.setattr(ToolRegistry, "MAX_SKILLS_PER_AGENT", _max_skills_per_agent())
    return lambda value: monkeypatch.setattr(ToolRegistry, "MAX_SKILLS_PER_AGENT", value)


# ── What she holds ────────────────────────────────────────────────────────────

def test_the_orchestrator_holds_all_27_of_its_candidate_skills(limit):
    wired = _registry().build_agent_skill_map(_declared())

    assert wired[ORCHESTRATOR] == ORCHESTRATOR_SKILLS and len(wired[ORCHESTRATOR]) == 27


def test_no_declared_agent_is_cut_at_the_default_limit(limit):
    registry, declared = _registry(), _declared()
    at_default = registry.build_agent_skill_map(declared)
    limit(10**6)
    uncut = registry.build_agent_skill_map(declared)

    assert at_default == uncut
    assert max(len(skills) for skills in uncut.values()) == 27 <= _max_skills_per_agent()
    for agent in declared:  # the isolated agent: its declared skills and the global one, whatever the limit
        if agent["isolated"]:
            assert uncut[agent["agent_id"]] == sorted({*agent["skills"], *ToolRegistry.ALLOWED_L0_SKILLS})


# ── The same list, however the input is ordered and whichever process computes it ────

@pytest.mark.parametrize("value", [None, 25, 23, 12])
def test_the_same_input_gives_the_same_list_on_repeated_calls_and_in_any_input_order(limit, value):
    if value:
        limit(value)
    registry, declared = _registry(), _declared()
    first = registry.build_agent_skill_map(declared)

    assert registry.build_agent_skill_map(declared) == first
    for seed in range(25):
        shuffle = random.Random(seed).shuffle
        agents = [dict(agent, skills=list(agent["skills"])) for agent in declared]
        manifests, tools = list(registry._manifests.items()), list(registry._tools.items())
        for part in (agents, manifests, tools, *(agent["skills"] for agent in agents)):
            shuffle(part)
        shuffled = _registry()
        shuffled._manifests, shuffled._tools = dict(manifests), dict(tools)

        assert shuffled.build_agent_skill_map(agents) == first, seed


def test_every_process_start_gives_the_same_list_at_a_limit_that_cuts():
    environment = {  # nothing of this process's environment but the path: no key, no database (S-289)
        "PATH": os.environ.get("PATH", ""), "PYTHONPATH": os.pathsep.join([str(ROOT), str(ROOT / "src" / "api")]),
        "PYTHONDONTWRITEBYTECODE": "1", "DATABASE_URL": "postgresql+asyncpg://test:test@127.0.0.1:1/test", SETTING: "25",
    }
    lists = set()
    for seed in range(5):
        run = subprocess.run(
            [sys.executable, "-c", WIRING_SCRIPT], cwd=ROOT, env={**environment, "PYTHONHASHSEED": str(seed)},
            capture_output=True, text=True, timeout=120,
        )
        assert run.returncode == 0, run.stderr[-2000:]
        lists.add(run.stdout.strip())

    assert len(lists) == 1
    wired = json.loads(lists.pop())
    assert len(wired[ORCHESTRATOR]) == 25 and set(ORCHESTRATOR_SKILLS) - set(wired[ORCHESTRATOR]) == {"hourly_goals", "tickets"}


@pytest.mark.parametrize("value", [None, 25])
def test_a_second_start_from_the_stored_list_changes_nothing(limit, value):
    """The API hands the wiring the list it stored at the last start (src/api/main.py)."""
    if value:
        limit(value)
    registry, declared = _registry(), _declared()
    stored = registry.build_agent_skill_map(declared)

    restarted = registry.build_agent_skill_map([dict(agent, skills=stored[agent["agent_id"]]) for agent in declared])

    assert restarted == stored


# ── When the limit is reached ─────────────────────────────────────────────────

@pytest.mark.parametrize("value, falls_off", [
    (26, ["tickets"]),                                                   # what she held before S-225, whole
    (25, ["hourly_goals", "tickets"]),                                   # the limit until S-292
    (23, ["hourly_goals", "performance", "pipeline_skill", "tickets"]),  # most tools first; `schedule` has the fewest
])
def test_at_a_lower_limit_the_skills_of_the_highest_layer_with_the_most_tools_fall_off(limit, caplog, value, falls_off):
    limit(value)
    with caplog.at_level(logging.WARNING, logger="aria.engine.tools"):
        wired = _registry().build_agent_skill_map(_declared())

    assert sorted(set(ORCHESTRATOR_SKILLS) - set(wired[ORCHESTRATOR])) == falls_off
    assert f"cap={value}) — trimming: {', '.join(falls_off)}" in caplog.text  # the start log names them


def test_a_lower_layer_never_falls_off_before_a_higher_one(limit):
    registry = _registry()
    layer = {name: manifest.get("layer", 3) for name, manifest in registry._manifests.items()}
    core = [name for name in ORCHESTRATOR_SKILLS if layer[name] <= 2]
    limit(len(core))

    assert registry.build_agent_skill_map(_declared())[ORCHESTRATOR] == core


# ── The setting ───────────────────────────────────────────────────────────────

def test_the_limit_is_the_setting_when_it_is_a_positive_number_and_the_default_otherwise(monkeypatch):
    monkeypatch.delenv(SETTING, raising=False)
    default = _max_skills_per_agent()
    read = {}
    for raw in ("40", " 28 ", "", "0", "-4", "2.5", "many"):
        monkeypatch.setenv(SETTING, raw)
        read[raw] = _max_skills_per_agent()

    assert read == {"40": 40, " 28 ": 28, "": default, "0": default, "-4": default, "2.5": default, "many": default}
