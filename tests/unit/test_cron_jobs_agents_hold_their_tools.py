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


def test_work_cycle_informs_todo_discovery_without_vetoing_a_next_step():
    text = next(job["text"] for job in _enabled_jobs() if job["name"] == "work_cycle")
    resolution = text.split("3. Resolve goal", 1)[1].split("\n4. NO LIVE-ACTION", 1)[0]
    resolution = " ".join(resolution.split())
    discovery = resolution.split("If (c) succeeds and is empty,", 1)[1].split("A new goal must not", 1)[0]

    assert not re.search(r"\bstop\b|\bonly if\b|\bmust\b", discovery, re.IGNORECASE)
    assert 'api_client__get_goals(status="todo", limit=5)' in discovery
    assert "actual status is todo, not the todo board column" in discovery
    assert "not on_hold" in discovery
    assert "A failed lookup or a first page without an eligible goal is not proof the backlog is empty" in discovery
    assert "choose whether to continue, defer, or create a goal" in discovery
    assert "Never pick or resume an on_hold goal; only the operator does" in resolution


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


_CALL = re.compile(r"\b([a-z_]+?__[a-z_]+)\((\{.*?\})\)(?=[\s.,;:)]|$)")


def test_the_social_review_is_a_reading_the_memory_agent_can_do_and_the_brief_finds_its_note():
    jobs = {job["name"]: job for job in _enabled_jobs()}
    review = jobs["social_review"]
    tools, skill_map = _wiring()
    named = {f"{skill}__{fn}" for skill, fn in _TOOL.findall(review["text"])}

    assert review["agent"] == "memory" and named
    assert {tool for tool in named if tool not in tools or tool.split("__")[0] not in skill_map["memory"]} == set()
    writes = {tool for tool in named if re.search(r"__(set|create|write|add|record|update|delete)", tool)}
    assert writes == {
        "api_client__write_artifact", "api_client__set_memory", "api_client__create_activity", "api_client__record_lesson",
        "knowledge_graph__add_entity", "knowledge_graph__add_relation"}
    # An example call names only arguments its tool takes, and every one it cannot go without.
    calls = [(tool, json.loads(arguments)) for tool, arguments in _CALL.findall(" ".join(review["text"].split()))]
    assert {tool for tool, _ in calls} == named
    for tool, arguments in calls:
        skill, name = tool.split("__")
        manifest = json.loads((ROOT / "aria_skills" / skill / "skill.json").read_text(encoding="utf-8"))
        entry = next(entry for entry in manifest["tools"] if entry["name"] == name)
        schema = entry.get("parameters") or entry["input_schema"]
        assert set(schema.get("required") or []) <= set(arguments) <= set(schema["properties"]), tool

    note = next(arguments["key"] for tool, arguments in calls if tool == "api_client__set_memory")
    assert f'api_client__get_memory({{"key": "{note}"}})' in jobs["social_brief"]["text"]
    # After the last post, and well before the next brief. Its answer reports strangers: it leaves no thought.
    minute = lambda name: int(jobs[name]["cron"].split()[2]) * 60 + int(jobs[name]["cron"].split()[1])
    assert minute("social_x") < minute("social_review") and not review.get("thought_category")


def test_work_cycle_and_ticket_guide_show_review_first_with_evidence_and_optional_done():
    work_cycle = next(job for job in _enabled_jobs() if job["name"] == "work_cycle")
    job_text = " ".join(work_cycle["text"].split())
    guide = " ".join((ROOT / "aria_skills" / "tickets" / "SKILL.md").read_text(encoding="utf-8").split())

    for text in (job_text, guide):
        call = re.search(r"tickets__queue_ticket\((\{.*?\})\)", text)
        assert call
        arguments = json.loads(call.group(1))
        assert set(arguments) == {"ticket_id", "agent", "paths", "note"}
        assert "ticket text and criteria" in text
    assert "question and requested evidence" in json.loads(
        re.search(r"tickets__queue_ticket\((\{.*?\})\)", job_text).group(1)
    )["note"]
    for guidance in (
        "Omitting move_to uses the existing review handoff for a successful turn",
        'You may still choose move_to="done"',
        "A supported finding and a well-supported finding of no issue are both possible outcomes",
        "a missing answer or evidence is inconclusive, not proof of no issue",
        "what was checked, the result and evidence",
        "create a sub-ticket or queue another entry with the context and specific question",
        "For blocked or failed runs, report the returned state and reason",
    ):
        assert guidance in job_text
    assert 'Omit `move_to` to use the existing review handoff on a successful turn' in guide
    assert 'choose `move_to: "done"` when appropriate' in guide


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
