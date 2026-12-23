"""E12-S105: the prompt documents may only advertise tools and skills that are registered.

aria_mind/TOOLS.md, SKILLS.md and AGENTS.md are loaded into agent system prompts
(aria_engine/prompts.py). A name they teach that is not in a skill.json manifest is a
guaranteed "Unknown tool" failure at runtime, so every advertised name is checked
against the registry built from the manifests.
"""
from __future__ import annotations

import fnmatch
import re
from functools import lru_cache
from pathlib import Path

import pytest

from aria_engine.tool_registry import ToolRegistry

ROOT = Path(__file__).resolve().parents[2]
# HEARTBEAT.md is not a system-prompt file: the job contracts read it as an artifact every cycle.
DOCS = ("TOOLS.md", "SKILLS.md", "AGENTS.md", "GOALS.md", "HEARTBEAT.md")
# S-201: read by Aria, or loaded by some agents, but no skill catalogs: a container name such as
# `aria-api` stands in backticks there, so their tool names are checked and their skill tokens are not.
OTHER_DOCS = ("ARIA.md", "AWAKENING.md", "ORCHESTRATION.md", "MEMORY.md")
# local → free: the order the mind files gave before free models did all reasoning (S-141).
RETIRED_PRIORITY = re.compile(r"local\b[^\n|]{0,12}(?:→|->)\s*(?:openrouter\s+)?free", re.IGNORECASE)

# `aria-api-client.get_goals(...)` documentation shorthand for api_client__get_goals
_SHORTHAND = re.compile(r"aria-([a-z0-9]+(?:-[a-z0-9]+)*)\.([a-z_][a-z0-9_]*)")
# Native tool names: <skill>__<function>
_NATIVE = re.compile(r"(?<![A-Za-z0-9_])[a-z][a-z0-9_]*?__[a-z][a-z0-9_]*")
# `aria-working-memory` (a skill named in backticks, no function part)
_SKILL_TOKEN = re.compile(r"`aria-([a-z0-9]+(?:-[a-z0-9]+)*)`")
_AGENT_SKILLS = re.compile(r"^skills:\s*\[([^\]]*)\]", re.MULTILINE)
_BACKTICKED = re.compile(r"`([^`]+)`")
_IDENT = re.compile(r"[a-z][a-z0-9_]*")
_SKILL_NAME = re.compile(r"[a-z][a-z0-9_]*\*?")
# Table columns that list skill names
_SKILL_COLUMNS = {"skill", "skills", "primary skills", "do not use without reason"}


@lru_cache(maxsize=1)
def _registered() -> tuple[frozenset[str], frozenset[str]]:
    registry = ToolRegistry()
    registry.discover_from_manifests(ROOT / "aria_skills")
    tools = frozenset(registry._tools)
    skills = frozenset(tool.skill_name for tool in registry._tools.values())
    return tools, skills


def _tables(text: str):
    """Yield (header_cells, row_cells) for every markdown table row."""
    def cells_of(line: str) -> list[str] | None:
        stripped = line.strip()
        if not stripped.startswith("|"):
            return None
        return [cell.strip() for cell in stripped.strip("|").split("|")]

    def is_separator(cells: list[str] | None) -> bool:
        return bool(cells) and all(cell and set(cell) <= set("-: ") for cell in cells)

    rows = [cells_of(line) for line in text.splitlines()] + [None]
    header: list[str] | None = None
    for cells, following in zip(rows, rows[1:]):
        if cells is None:
            header = None
        elif is_separator(following):
            header = [re.sub(r"[^a-z ]", "", cell.lower()).strip() for cell in cells]
        elif header is not None and not is_separator(cells):
            yield header, cells


def advertised_names(text: str) -> tuple[set[str], set[str]]:
    """Return (tool names, skill names) a prompt document advertises."""
    tools = {f"{skill.replace('-', '_')}__{fn}" for skill, fn in _SHORTHAND.findall(text)}
    tools |= set(_NATIVE.findall(text))
    skills = {name.replace("-", "_") for name in _SKILL_TOKEN.findall(text)}
    for listed in _AGENT_SKILLS.findall(text):
        skills |= {name.strip() for name in listed.split(",") if name.strip()}

    for header, cells in _tables(text):
        row = dict(zip(header, cells))
        row_skill = next(iter(_BACKTICKED.findall(row.get("skill", ""))), None)
        if "functions" in row and row_skill:
            # Catalog row: | `skill` | `fn_a`, `fn_b` | notes with `fn_c(arg)` |
            for token in _BACKTICKED.findall(row["functions"]):
                match = _IDENT.match(token)
                if match:
                    tools.add(f"{row_skill}__{match.group()}")
            for column, cell in row.items():
                if column not in ("skill", "functions"):
                    for name in re.findall(r"`([a-z][a-z0-9_]*)\(", cell):
                        tools.add(f"{row_skill}__{name}")
        for column in _SKILL_COLUMNS & set(row):
            cell = row[column]
            tokens = _BACKTICKED.findall(cell) or re.sub(r"\([^)]*\)", "", cell).split(",")
            for token in tokens:
                token = token.strip()
                if "." in token or "__" in token:
                    continue  # a tool name, already collected above
                if token.startswith("aria-"):
                    token = token[len("aria-"):]
                token = token.replace("-", "_")
                if _SKILL_NAME.fullmatch(token):
                    skills.add(token)
    return tools, skills


def unregistered(text: str) -> tuple[list[str], list[str]]:
    """Return advertised (tools, skills) that are not registered."""
    registered_tools, registered_skills = _registered()
    tools, skills = advertised_names(text)
    return (
        sorted(tools - registered_tools),
        sorted(s for s in skills if not fnmatch.filter(registered_skills, s)),
    )


@pytest.mark.parametrize("name", DOCS)
def test_prompt_document_advertises_only_registered_tools_and_skills(name):
    text = (ROOT / "aria_mind" / name).read_text(encoding="utf-8")
    tools, skills = advertised_names(text)
    assert tools or skills, f"{name}: the parser found nothing to check"

    missing_tools, missing_skills = unregistered(text)
    assert not missing_tools, f"{name} advertises unregistered tools: {missing_tools}"
    assert not missing_skills, f"{name} advertises skills with no registered tool: {missing_skills}"
    assert "run_skill.py" not in text, f"{name} documents the retired run_skill.py runner"
    assert "aria-database" not in text, f"{name} documents the removed database skill"


def test_guard_detects_each_way_a_stale_name_can_be_advertised():
    stale = "\n".join([
        'aria-database.fetch_all({"query": "SELECT 1"})',
        "Call `schedule__sync_jobs` then `api_client__get_goals`.",
        "| Skill | Functions | Use For |",
        "|-------|-----------|---------|",
        "| `sandbox` | `run_code`, `execute_code` | `get_result(id)` returns output |",
        "| Focus | Primary Skills |",
        "|-------|----------------|",
        "| DevSecOps | pytest, health, rpg_* |",
        "skills: [goals, database]",
        "Use `aria-no-such-skill` and `aria-working-memory`.",
    ])
    missing_tools, missing_skills = unregistered(stale)
    assert missing_tools == [
        "database__fetch_all",
        "sandbox__execute_code",
        "sandbox__get_result",
        "schedule__sync_jobs",
    ]
    assert missing_skills == ["database", "no_such_skill", "pytest"]


def test_heartbeat_states_the_consent_gate_on_the_job_schedule_as_the_registry_applies_it():
    """S-285: what HEARTBEAT.md says about the job schedule is what the consent gate does.

    The page listed "scheduling changes" as act-then-log while the gate held the call, so
    its lines are read against the registry: when page and gate stop agreeing, this fails.
    """
    registered, _ = _registered()
    lines = (ROOT / "aria_mind" / "HEARTBEAT.md").read_text(encoding="utf-8").splitlines()

    def named(lead: str) -> set[str]:
        found = [line for line in lines if line.startswith(lead)]
        assert len(found) == 1, f"HEARTBEAT.md must have one line starting {lead!r}"
        return set(_NATIVE.findall(found[0]))

    def held(names) -> list[str]:
        return sorted(name for name in names if ToolRegistry._is_high_impact(name)[0])

    free = named("- No consent needed: reading it")
    assert free, "HEARTBEAT.md names no tool that needs no consent"
    assert not held(free), f"HEARTBEAT.md calls free what the consent gate holds: {held(free)}"

    functions = {name: name.split("__", 1)[1] for name in registered}
    job_tools = {name for name, function in functions.items() if "job" in function}
    said_held = sorted(named("- Consent required: changing it"))
    assert said_held == held(job_tools), (
        f"HEARTBEAT.md says the consent gate holds {said_held}; it holds {held(job_tools)}"
    )
    reads = ("get_", "list_")
    writers = sorted(name for name in job_tools if not functions[name].startswith(reads))
    # Held on the server, not by consent: a core job is refused, a new one needs a vote (tests/unit/test_team_postgres.py).
    writers = [name for name in writers if name not in {"schedule__create_job", "schedule__switch_job", "schedule__run_job", "schedule__delete_job"}]
    assert writers == said_held, (
        f"HEARTBEAT.md says no other tool changes a job; job tools that are not reads: {writers}"
    )

    acting = [line for line in lines if line.startswith(("| **LOW**", "| **MEDIUM**"))]
    assert len(acting) == 2, "HEARTBEAT.md no longer has the LOW and MEDIUM tier rows"
    assert not any("schedul" in line.lower() for line in acting), (
        "HEARTBEAT.md lists a schedule change in a tier that acts without consent"
    )


@pytest.mark.parametrize("name", OTHER_DOCS)
def test_mind_file_names_only_registered_tools_and_no_retired_call(name):
    text = (ROOT / "aria_mind" / name).read_text(encoding="utf-8")
    registered, _ = _registered()
    named = {f"{skill.replace('-', '_')}__{fn}" for skill, fn in _SHORTHAND.findall(text)} | set(_NATIVE.findall(text))
    assert named, f"{name}: no tool name found to check"
    assert sorted(named - registered) == [], f"{name} names tools that are not registered"
    for retired in ("run_skill.py", "spawn_subagent", "`database` skill only", "database/raw SQL"):
        assert retired not in text, f"{name} still documents {retired!r}"


def test_no_mind_file_states_the_retired_model_priority():
    """S-201: free models do all reasoning and tool work; a local model serves embeddings and sentiment only."""
    assert RETIRED_PRIORITY.search("Priority: Local → Free Cloud → Paid") and RETIRED_PRIORITY.search("local -> free -> paid")
    found = [path.name for path in sorted((ROOT / "aria_mind").glob("*.md"))
             if RETIRED_PRIORITY.search(path.read_text(encoding="utf-8"))]
    assert found == [], "free, then paid; the local models only serve embeddings and sentiment"


def test_skills_md_puts_each_skill_in_the_layer_its_manifest_declares():
    """S-201: the layer of a skill is the `layer` of its skill.json; the table of SKILLS.md follows it."""
    import json

    declared: dict[str, set[str]] = {}
    for path in sorted((ROOT / "aria_skills").glob("*/skill.json")):
        layer = json.loads(path.read_text(encoding="utf-8")).get("layer")
        if not path.parent.name.startswith("_") and layer is not None:
            declared.setdefault(f"L{layer}", set()).add(path.parent.name)
    rows = [dict(zip(header, cells)) for header, cells in _tables((ROOT / "aria_mind" / "SKILLS.md").read_text(encoding="utf-8"))]
    stated = {row["layer"].split()[0]: set(_BACKTICKED.findall(row["skills"])) for row in rows if "layer" in row and "skills" in row}
    assert stated == declared


def test_no_skill_guide_shows_a_call_in_a_form_that_cannot_be_called():
    """S-201: `skill_guide__read` serves these pages to Aria; `aria-x.y(...)` is no tool name."""
    found = [f"{path.parent.name}: {hit}" for path in sorted((ROOT / "aria_skills").glob("*/SKILL.md"))
             for hit in re.findall(r"aria-[a-z-]+\.[a-z_]+\(", path.read_text(encoding="utf-8"))]
    assert found == []


def test_agent_models_exist_in_models_yaml():
    """AGENTS.md is synced into aria_engine.agent_state; a model id that is not in
    models.yaml reaches the provider verbatim and fails on every delegated call."""
    import yaml

    catalog = yaml.safe_load((ROOT / "aria_models" / "models.yaml").read_text(encoding="utf-8"))
    valid = set(catalog["models"])
    text = (ROOT / "aria_mind" / "AGENTS.md").read_text(encoding="utf-8")
    named = re.findall(r"^(?:model|fallback):\s*([^\s#]+)", text, re.MULTILINE)
    assert named, "AGENTS.md no longer declares agent models"
    routing_tokens = {"primary", "fallback"}
    assert not sorted(set(named) - valid - routing_tokens)


def test_ollama_default_is_empty_when_no_ollama_model_is_configured():
    """An inactive Ollama route must not supply a default model."""
    from aria_models.loader import get_model_entry, get_ollama_model_name, get_task_model

    name = get_ollama_model_name()
    entry = get_model_entry(get_task_model("ollama_default"))
    assert name == "" and entry is None
