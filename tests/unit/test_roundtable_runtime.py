from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from aria_engine.roundtable import Roundtable, RoundtableTurn


def _make_roundtable() -> Roundtable:
    roundtable = Roundtable(
        db_engine=MagicMock(),
        agent_pool=MagicMock(),
        router=MagicMock(),
    )
    roundtable._pool.get_agent.return_value = None
    return roundtable


@pytest.mark.asyncio
async def test_run_round_keeps_fast_turns_when_one_agent_times_out():
    roundtable = _make_roundtable()

    async def fake_get_agent_response(**kwargs):
        agent_id = kwargs["agent_id"]
        if agent_id == "slow":
            await asyncio.sleep(0.2)
        return RoundtableTurn(
            agent_id=agent_id,
            round_number=kwargs["round_number"],
            content=f"reply from {agent_id}",
            duration_ms=10,
        )

    roundtable._get_agent_response = AsyncMock(side_effect=fake_get_agent_response)

    turns = await roundtable._run_round(
        session_id="sess-1",
        topic="topic",
        agent_ids=["slow", "fast"],
        round_number=1,
        prior_turns=[],
        agent_timeout=1,
        round_timeout=0.05,
    )

    assert [turn.agent_id for turn in turns] == ["fast"]


@pytest.mark.asyncio
async def test_a_failed_turn_is_shown_but_neither_discussed_nor_credited():
    prompts: list[str] = []

    async def process(agent_id, message, session_id):
        prompts.append(message)
        if agent_id == "dead":
            raise RuntimeError("gateway down")
        return {"content": f"{agent_id} says so", "input_tokens": 300, "output_tokens": 100}

    roundtable = _make_roundtable()
    roundtable._pool.process_with_agent = process
    roundtable._create_session = roundtable._persist_message = AsyncMock()
    roundtable._router.update_scores = AsyncMock()

    result = await roundtable.discuss("topic", ["good", "dead"], rounds=2, synthesizer_id="main")

    assert [turn.content for turn in result.turns].count("[dead error: gateway down]") == 2
    assert len(prompts) == 5 and not any("gateway down" in prompt for prompt in prompts)
    assert "2 contributions from 1 agents" in prompts[-1]
    credited = {call.kwargs["agent_id"]: call.kwargs for call in roundtable._router.update_scores.await_args_list}
    assert (credited["good"]["success"], credited["good"]["tokens"]) == (True, 400)
    assert credited["dead"]["success"] is False


def test_delegation_level_zero_is_the_top_and_a_missing_one_is_a_specialist():
    def seat(name, profile):
        return SimpleNamespace(agent_id=name, status="idle", focus_type=None, metadata={}, _focus_profile=profile)

    seats = [seat("plain", None), seat("unset", {"delegation_level": None}), seat("top", {"delegation_level": 0})]
    roundtable = _make_roundtable()
    roundtable._pool._agents = {item.agent_id: item for item in seats}

    assert roundtable._select_agents_for_topic("a topic") == ["top", "plain", "unset"]
