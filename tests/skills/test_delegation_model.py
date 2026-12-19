"""S-236: the `model` argument of a delegation.

The ids a delegation may name are derived from aria_models/models.yaml through the loader: the
entries that support tool calling and are not of the paid tier. No model id is typed here either:
every id below is read from the catalog.
"""
from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

import aria_models.loader as loader
from aria_engine.chat_engine import ChatEngine
from aria_engine.streaming import StreamManager
from aria_models.loader import get_delegation_models, get_embedding_model, get_primary_model, load_catalog
from aria_skills.agent_manager import AgentManagerSkill
from aria_skills.base import SkillConfig, SkillResult
from tests.skills.test_agent_manager import served


def _ids(verdict):
    """The ids of the real catalog that the loader judges ``verdict`` (None: a delegation may name them)."""
    return [model_id for model_id, why_not in get_delegation_models().items() if why_not == verdict]


def _answer(path, **_sent):
    return SkillResult.ok({"id": "sess-1"} if path.endswith("/sessions") else {"content": "done"})


@pytest.fixture
def skill():
    skill = AgentManagerSkill(SkillConfig(name="agent_manager"))
    skill._api = AsyncMock()
    skill._api.get = AsyncMock(side_effect=served)
    skill._api.post = AsyncMock(side_effect=_answer)
    skill._api.delete = AsyncMock(return_value=SkillResult.ok({}))
    return skill


def _session_bodies(skill):
    return [call.kwargs["data"] for call in skill._api.post.call_args_list if call.args[0].endswith("/sessions")]


# ── Which ids: derived from each catalog entry ────────────────────────────────

def test_the_verdict_on_an_entry_is_derived_from_its_tool_calling_and_its_tier():
    catalog = {"models": {
        "free_tools": {"tier": "free", "tool_calling": True},
        "local_tools": {"tier": "local", "tool_calling": True},
        "paid_tools": {"tier": "paid", "tool_calling": True},
        "paid_spelled": {"tier": " Paid ", "tool_calling": True},
        "paid_plain": {"tier": "paid"},
        "free_plain": {"tier": "free"},
        "free_in_words": {"tier": "free", "tool_calling": "true"},
        "untiered": {"tool_calling": True},
        "broken": "not a mapping",
    }}

    assert get_delegation_models(catalog) == {
        "free_tools": None, "local_tools": None,
        "paid_tools": "paid", "paid_spelled": "paid",
        "paid_plain": "no_tool_calling", "free_plain": "no_tool_calling", "free_in_words": "no_tool_calling",
        "untiered": "no_tier", "broken": "no_tool_calling",
    }


def test_in_the_catalog_the_default_model_can_be_named_and_no_paid_or_toolless_model_can():
    models, usable = load_catalog()["models"], _ids(None)

    assert get_primary_model() in usable
    assert all(models[m]["tool_calling"] is True and models[m]["tier"] != "paid" for m in usable)
    assert set(usable) == {m for m, e in models.items() if e.get("tool_calling") is True and e["tier"] != "paid"}
    assert [m for m, entry in models.items() if entry["tier"] == "paid"] == _ids("paid") != []
    assert get_embedding_model() in _ids("no_tool_calling")
    assert set(get_delegation_models()) == set(models)  # every entry is judged, none is passed over


# ── A model she may name ──────────────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("written", ["{}", "litellm/{}", "  {} "])
@pytest.mark.parametrize("model_id", _ids(None))
async def test_a_model_she_may_name_becomes_the_model_of_the_session(skill, model_id, written):
    delegated = await skill.spawn_focused_agent(task="Run the tests", focus="devsecops", model=written.format(model_id))
    raw = await skill.spawn_agent("analyst", model=written.format(model_id))

    assert delegated.success and raw.success
    assert [body["model"] for body in _session_bodies(skill)] == [model_id, model_id]
    # the old check asked GET /models, which no router serves: the one read is the list of delegates (S-255)
    assert [read.args for read in skill._api.get.await_args_list] == [("/engine/agents",)]


@pytest.mark.asyncio
@pytest.mark.parametrize("model", [None, "", "   "])
async def test_without_a_model_the_session_is_asked_for_none_as_before(skill, model):
    delegated = await skill.spawn_focused_agent(task="Run the tests", focus="devsecops", model=model)
    raw = await skill.spawn_agent("analyst", model=model)

    assert delegated.success and raw.success
    assert not any("model" in body for body in _session_bodies(skill))


# ── Any other value ───────────────────────────────────────────────────────────

def _refused_values():
    models = load_catalog()["models"]
    provider_name = models[_ids(None)[0]]["litellm"]["model"]  # a provider's own name of a model she may name
    cases = [(model_id, "paid tier") for model_id in _ids("paid")]
    cases += [(model_id, "tool calling") for model_id in _ids("no_tool_calling")]
    cases += [(value, "not a model id of the catalog") for value in (provider_name, "no-such-model", "x" * 300)]
    return cases


@pytest.mark.asyncio
@pytest.mark.parametrize("model, said", _refused_values(), ids=lambda value: str(value)[:40])
async def test_any_other_value_is_refused_before_any_effect_with_the_reason_and_the_ids_she_can_name(skill, model, said):
    refusals = [
        await skill.spawn_focused_agent(task="t", focus="research", model=model),
        await skill.spawn_agent("analyst", model=model),
    ]

    for refused in refusals:
        assert not refused.success and refused.error.startswith("Nothing was started: model ")
        assert said in refused.error and all(model_id in refused.error for model_id in _ids(None))
        assert "x" * 61 not in refused.error and len(refused.error) < 500  # her own text is quoted in part
        # Not one of the failures on which the engines close delegation for the rest of the turn.
        assert not any(engine._is_blocking_delegation_failure(refused.error) for engine in (ChatEngine, StreamManager))
    skill._api.post.assert_not_awaited()
    skill._api.get.assert_not_awaited()
    assert skill._subagent_circuit_until is None  # a refusal does not close the delegation channel


@pytest.mark.asyncio
async def test_the_refusal_of_a_paid_model_says_whose_decision_it_is(skill):
    for model_id in _ids("paid"):
        refused = await skill.spawn_focused_agent(task="t", focus="research", model=model_id)

        assert "the owner's decision" in refused.error and "spends money" in refused.error


@pytest.mark.asyncio
async def test_an_unreadable_catalog_refuses_a_named_model_and_delegates_without_one_as_before(skill, monkeypatch):
    named = get_primary_model()
    monkeypatch.setattr(loader, "get_delegation_models", lambda: 1 / 0)

    refused = await skill.spawn_focused_agent(task="t", focus="research", model=named)
    skill._api.post.assert_not_awaited()
    unnamed = await skill.spawn_focused_agent(task="t", focus="research")

    assert not refused.success and "could not be read (ZeroDivisionError)" in refused.error
    assert unnamed.success and "model" not in _session_bodies(skill)[0]
