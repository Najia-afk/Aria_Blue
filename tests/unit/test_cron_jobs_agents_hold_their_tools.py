"""Every enabled scheduled job must run as an agent that holds the tools its text names.

A job handed to an agent without the tool still "succeeds": the model answers in prose
or records a result that never happened. The check is made against the same wiring the
API applies at start-up (AGENTS.md + skill manifests).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
for _p in (ROOT / "src" / "api", ROOT):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from aria_engine.tool_registry import ToolRegistry

_TOOL = re.compile(r"(?<![A-Za-z0-9_])([a-z][a-z0-9_]*?)__([a-z][a-z0-9_]*)")
_LEGACY = re.compile(r"run_skill\.py|api_client__(?:post|get|put|patch|delete)\b")


def _wiring():
    from agents_sync import _parse_agents_md

    registry = ToolRegistry()
    registry.discover_from_manifests(ROOT / "aria_skills")
    agents = _parse_agents_md((ROOT / "aria_mind" / "AGENTS.md").read_text(encoding="utf-8"))
    skill_map = registry.build_agent_skill_map([
        {"agent_id": a["agent_id"], "focus_type": a["focus_type"], "skills": a["skills"], "isolated": a["isolated"]}
        for a in agents
    ])
    return set(registry._tools), skill_map


def _enabled_jobs():
    jobs = yaml.safe_load((ROOT / "aria_mind" / "cron_jobs.yaml").read_text(encoding="utf-8"))["jobs"]
    return [j for j in jobs if j.get("enabled", True)]


@pytest.mark.parametrize("job", _enabled_jobs(), ids=lambda j: j["name"])
def test_job_agent_holds_every_tool_the_job_names(job):
    tools, skill_map = _wiring()
    agent = job.get("agent", "aria")
    assert agent in skill_map, f"{job['name']} runs as undeclared agent {agent!r}"
    text = job["text"]
    assert not _LEGACY.search(text), f"{job['name']} uses a call form no agent can execute"

    named = {(skill, f"{skill}__{fn}") for skill, fn in _TOOL.findall(text)}
    unknown = sorted(t for _, t in named if t not in tools)
    not_held = sorted(t for skill, t in named if t in tools and skill not in skill_map[agent])
    assert not unknown, f"{job['name']}: tools that do not exist: {unknown}"
    assert not not_held, f"{job['name']}: agent {agent!r} does not hold: {not_held}"


_PUBLISHING_CALL = re.compile(
    r"(moltbook__(?:create_post|add_comment|update_profile|create_submolt)|x__(?:create_post|reply))\((\{.*?\})\)"
)


def test_jobs_call_the_publishing_tools_with_a_draft_id_and_no_text():
    """S-152: what goes out is the writer's stored draft; no job tells the sender to pass or to write text."""
    senders = [job for job in _enabled_jobs() if _PUBLISHING_CALL.search(job["text"])]
    calls = [(tool, json.loads(arguments)) for job in senders for tool, arguments in _PUBLISHING_CALL.findall(job["text"])]

    assert {tool for tool, _ in calls} == {"moltbook__create_post", "moltbook__add_comment", "x__create_post", "x__reply"}
    for tool, arguments in calls:
        assert "draft_id" in arguments and set(arguments) <= {"draft_id", "allow_link"}, f"{tool}({arguments})"
    for job in senders:
        text = job["text"]
        assert "write ONE" not in text and "reword" not in text, f"{job['name']} tells the sender to write"
        assert "moltbook__refuse_draft({" in text, f"{job['name']} does not say what to do with a draft that fails"
