"""Persona (focus) switching: skill auth and target, prompt overlay, stale model guard."""
from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from aria_engine import focus_overlay
from aria_engine.agent_pool import EngineAgent
from aria_skills import focus as focus_mod
from aria_skills.base import SkillConfig, SkillResult, SkillStatus

CREATIVE = {"focus_id": "creative", "enabled": True, "token_budget_hint": 3000,
            "delegation_level": 2, "system_prompt_addon": "Be playful."}


async def _skill(get=None, patch_result=None):
    api = MagicMock()
    api.get = AsyncMock(return_value=get)
    api.patch = AsyncMock(return_value=patch_result)
    with patch.object(focus_mod, "get_api_client", AsyncMock(return_value=api)):
        skill = focus_mod.FocusSkill(SkillConfig(name="focus", config={}))
        assert await skill.initialize()
    return skill, api


@pytest.mark.asyncio
async def test_api_rejection_is_a_reported_failure_not_a_healthy_skill():
    skill, _ = await _skill(get=SkillResult.fail("GET /engine/focus failed: 401 Unauthorized"))

    result = await skill.focus__list()

    assert not result.success and "401" in result.error
    assert await skill.health_check() is SkillStatus.UNAVAILABLE


@pytest.mark.asyncio
async def test_activate_targets_the_existing_orchestrator_by_default(monkeypatch):
    monkeypatch.delenv("ARIA_AGENT_ID", raising=False)
    skill, api = await _skill(
        get=SkillResult.ok(CREATIVE),
        patch_result=SkillResult.ok({"agent_id": "aria", "focus_type": "creative"}),
    )

    result = await skill.focus__activate(focus_id="creative")

    assert result.success and result.data["agent_id"] == "aria"
    api.patch.assert_awaited_once_with("/engine/agents/aria", data={"focus_type": "creative"})


@pytest.mark.asyncio
@pytest.mark.parametrize("patch_result", [
    SkillResult.fail("PATCH /engine/agents/aria failed: 404"),
    SkillResult.ok({"agent_id": "aria", "focus_type": "orchestrator"}),
])
async def test_activate_fails_unless_the_api_confirms_the_new_focus(patch_result):
    skill, _ = await _skill(get=SkillResult.ok(CREATIVE), patch_result=patch_result)

    assert not (await skill.focus__activate(focus_id="creative")).success


@pytest.mark.asyncio
async def test_disabled_profile_is_never_applied():
    skill, api = await _skill(get=SkillResult.ok({**CREATIVE, "enabled": False}))

    assert not (await skill.focus__activate(focus_id="creative")).success
    api.patch.assert_not_awaited()


def test_overlay_is_additive_and_a_switch_replaces_the_previous_persona():
    base = "You are Aria.\n"

    as_a = focus_overlay.apply_focus_addon(base, "Persona A")
    as_b = focus_overlay.apply_focus_addon(base, "Persona B")

    assert as_a == "You are Aria.\n\n---\nPersona A"
    assert as_b.count("Persona B") == 1 and "Persona A" not in as_b
    assert focus_overlay.apply_focus_addon(base, None) == base


@pytest.mark.asyncio
async def test_overlay_lookup_error_is_logged_and_falls_back_to_base_prompt(caplog):
    with patch.object(focus_overlay, "_lookup_addon", AsyncMock(side_effect=RuntimeError("db down"))):
        with caplog.at_level(logging.WARNING, logger="aria.engine.focus"):
            assert await focus_overlay.resolve_focus_addon(MagicMock(), "aria") is None
    assert "db down" in caplog.text

    with patch.object(focus_overlay, "_lookup_addon", AsyncMock(return_value=("data", "  Be precise.  "))):
        with caplog.at_level(logging.INFO, logger="aria.engine.focus"):
            assert await focus_overlay.resolve_focus_addon(MagicMock(), "aria") == "Be precise."
    assert "agent=aria focus=data" in caplog.text
    with patch.object(focus_overlay, "_lookup_addon", AsyncMock(return_value=None)):
        assert await focus_overlay.resolve_focus_addon(MagicMock(), "aria") is None
    assert await focus_overlay.resolve_focus_addon(MagicMock(), None) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("known, expected", [(False, "agent-model"), (True, "focus-model")])
async def test_focus_model_override_must_exist_in_the_catalog(known, expected):
    agent = EngineAgent(agent_id="devops", model="agent-model", focus_type="devsecops")
    agent._focus_profile = {"focus_id": "devsecops", "model_override": "focus-model",
                            "system_prompt_addon": "Secure first."}
    agent._llm_gateway = MagicMock()
    agent._llm_gateway.complete = AsyncMock(return_value=MagicMock(content="ok"))

    with patch("aria_models.loader.get_model_entry", return_value={"id": "x"} if known else None):
        await agent.process("hello")

    call = agent._llm_gateway.complete.await_args.kwargs
    assert call["model"] == expected
    assert call["messages"][0]["content"].endswith("\n\n---\nSecure first.")
