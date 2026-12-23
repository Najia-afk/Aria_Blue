"""S-257: the engine's limits are one group; a module that had a copy reads the group.

BEFORE is each constant as it was typed in its module before the group existed.
"""
import ast
import importlib
from pathlib import Path

import pytest

from aria_engine.config import EngineConfig
from aria_engine.limits import LIMITS, EngineLimits

ROOT = Path(__file__).resolve().parents[2]

# (module, class or None, constant, field of the group, value before)
BEFORE = [
    ("aria_engine.agent_pool", None, "MAX_CONCURRENT_AGENTS", "max_concurrent_agents", 5),
    ("aria_agents.coordinator", None, "MAX_CONCURRENT_AGENTS", "max_concurrent_agents", 5),
    ("aria_engine.roundtable", None, "DEFAULT_AGENT_TIMEOUT", "default_agent_timeout", 60),
    ("aria_engine.swarm", None, "DEFAULT_AGENT_TIMEOUT", "default_agent_timeout", 60),
    ("aria_engine.roundtable", None, "DEFAULT_TOTAL_TIMEOUT", "roundtable_total_timeout", 300),
    ("aria_engine.swarm", None, "DEFAULT_TOTAL_TIMEOUT", "swarm_total_timeout", 600),
    ("aria_engine.chat_engine", "ChatEngine", "MAX_TOOL_ITERATIONS", "max_tool_iterations", 50),
    ("aria_engine.chat_engine", "ChatEngine", "MAX_PER_TOOL_FAILURES", "max_per_tool_failures", 3),
    ("aria_engine.chat_engine", "ChatEngine", "MAX_DELEGATION_FAILURES", "max_delegation_failures", 4),
    ("aria_engine.streaming", "StreamManager", "MAX_DELEGATION_FAILURES", "max_delegation_failures", 4),
    ("aria_engine.session_protection", None, "MAX_MESSAGE_LENGTH", "max_message_length", 100_000),
    ("aria_engine.session_manager", None, "MAX_MESSAGE_LENGTH", "max_message_length", 100_000),
    ("aria_engine.memory_cache", None, "SEMANTIC_MEMORY_LIMIT", "semantic_memory_limit", 5),
    ("aria_engine.streaming", "StreamManager", "SEMANTIC_MEMORY_LIMIT", "semantic_memory_limit", 5),
    ("aria_engine.memory_cache", None, "SEMANTIC_MEMORY_MIN_SIMILARITY", "semantic_memory_min_similarity", 0.3),
    ("aria_engine.streaming", "StreamManager", "SEMANTIC_MEMORY_MIN_SIMILARITY", "semantic_memory_min_similarity", 0.3),
    ("aria_engine.routing", None, "DECAY_FACTOR", "decay_factor", 0.95),
    ("aria_agents.scoring", None, "DECAY_FACTOR", "decay_factor", 0.95),
    ("aria_engine.routing", None, "COLD_START_SCORE", "cold_start_score", 0.5),
    ("aria_agents.scoring", None, "COLD_START_SCORE", "cold_start_score", 0.5),
    ("aria_engine.routing", None, "MAX_RECORDS_PER_AGENT", "max_records_per_agent", 200),
    ("aria_agents.scoring", "PerformanceTracker", "_MAX_RECORDS_PER_AGENT", "max_records_per_agent", 200),
]
DELEGATE_RULES_BEFORE = (
    "You are doing ONE delegated task for the orchestrator. Budget: at most 10 tool calls "
    "and about two minutes. If a tool answers human_consent_required, or the task needs "
    "something your tools cannot do (changing source code, restarting a service, bypassing "
    "a guard), stop at once and answer 'BLOCKED: <reason>'. Do not look for another way, "
    "do not submit proposals and do not create or update goals: the orchestrator does that. "
    "Write one result, not several reports: when the task names a ticket or goal, pass its id as ticket_id "
    "and filename 'result.md' to the write call; working files go to the same ticket_id under other names. "
    "Answer with what you produced: the path returned by the write call and the evidence.\n\n"
    "TASK: "
)


def _owner(module: str, cls: str | None):
    loaded = importlib.import_module(module)
    return getattr(loaded, cls) if cls else loaded


def _assigned(module: str, constant: str) -> ast.expr:
    source = ROOT / (module.replace(".", "/") + ".py")
    for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == constant for t in node.targets):
            return node.value
    raise AssertionError(f"{module} does not assign {constant}")


@pytest.mark.parametrize("module, cls, constant, field, before", BEFORE)
def test_a_constant_has_the_value_it_had_and_reads_the_group(module, cls, constant, field, before):
    value = getattr(_owner(module, cls), constant)

    assert value == before
    assert type(value) is type(before)
    assert value == getattr(LIMITS, field)
    assert not isinstance(_assigned(module, constant), ast.Constant), "typed again beside the group"


def test_the_group_holds_the_values_of_before_and_nothing_else():
    by_field = {field: before for _, _, _, field, before in BEFORE}
    by_field.update(delegate_max_iterations=10, delegate_max_seconds=150)
    by_field.update(min_conversation_turns=10, tail_size=20)  # were local to two functions each
    by_field.update(embedding_cache_entries=2000, executed_cache_entries=200)  # S-245: were typed in place
    by_field.update(executed_cache_chars=8_000_000)  # S-245: new
    by_field.update(memory_guard_share=0.85, memory_guard_sustain_seconds=600, memory_guard_interval_seconds=30)

    assert LIMITS.dump() == by_field


def _typed_numbers() -> dict[str, set[str]]:
    """NAME -> the files of aria_engine and aria_agents that assign it a number, at any depth."""
    typed: dict[str, set[str]] = {}
    for package in ("aria_engine", "aria_agents"):
        for path in sorted((ROOT / package).rglob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)):
                    continue
                name, value = node.targets[0].id, node.value
                if name.isupper() and isinstance(value, ast.Constant) and type(value.value) in (int, float):
                    typed.setdefault(name.lstrip("_"), set()).add(path.relative_to(ROOT).as_posix())
    return typed


def test_no_limit_is_typed_as_a_number_in_two_modules():
    assert {name: files for name, files in _typed_numbers().items() if len(files) > 1} == {}


def test_the_group_is_part_of_the_engine_configuration_and_cannot_be_written():
    assert EngineConfig.limits is LIMITS
    assert EngineConfig.model_fields["max_concurrent_agents"].default == 5
    assert "limits" not in EngineConfig.model_fields
    with pytest.raises(Exception):
        LIMITS.max_tool_iterations = 99
    assert EngineLimits() == LIMITS


def test_the_delegate_budget_and_its_sentence_are_what_they_were():
    from aria_skills.agent_manager import AgentManagerSkill

    assert AgentManagerSkill.DELEGATE_BUDGET == {"max_iterations": 10, "max_seconds": 150}
    assert AgentManagerSkill.DELEGATE_RULES == DELEGATE_RULES_BEFORE
