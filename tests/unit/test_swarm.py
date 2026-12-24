"""
Unit tests for aria_engine.swarm (T-08 — Audit).

Pure-Python subset: tests the sync methods and dataclasses directly
without live DB or agent pool. The conftest.py db stub handles imports.

Tests cover:
- SwarmVote dataclass construction
- SwarmResult.vote_count property
- SwarmResult.to_dict() structure and key presence
- SwarmOrchestrator._parse_vote() — explicit [VOTE:] tags
- SwarmOrchestrator._parse_vote() — prose is never read as a vote
- SwarmOrchestrator._parse_vote() — confidence clamping (0-1)
- SwarmOrchestrator._calculate_consensus() — share of agreeing votes + confidence
- SwarmOrchestrator._calculate_consensus() — empty input
- SwarmOrchestrator._calculate_consensus() — unanimous result = 1.0
- SwarmOrchestrator._build_trail() — empty votes
- SwarmOrchestrator._build_trail() — ordering by pheromone weight
- SwarmOrchestrator._fallback_consensus() — empty votes
- SwarmOrchestrator._fallback_consensus() — formats final iteration
- SwarmOrchestrator.execute() — raises EngineError if < MIN_AGENTS
- SwarmOrchestrator.execute() — raises EngineError if > MAX_AGENTS
- SwarmOrchestrator._build_iteration_prompt() — phase labels per iteration
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from unittest.mock import MagicMock, AsyncMock

import pytest

from aria_engine.swarm import (
    SwarmOrchestrator,
    SwarmResult,
    SwarmVote,
    DEFAULT_CONSENSUS_THRESHOLD,
    MIN_AGENTS,
    MAX_AGENTS,
)
from aria_engine.exceptions import EngineError


# ── Helpers ───────────────────────────────────────────────────────────────────


def _make_orchestrator() -> SwarmOrchestrator:
    """Return a SwarmOrchestrator with all heavy deps mocked."""
    return SwarmOrchestrator(
        db_engine=MagicMock(),
        agent_pool=MagicMock(),
        router=MagicMock(),
    )


def _vote(
    agent_id: str = "main",
    iteration: int = 1,
    vote: str = "agree",
    confidence: float = 0.8,
    content: str = "I agree with this approach.",
    duration_ms: int = 100,
) -> SwarmVote:
    return SwarmVote(
        agent_id=agent_id,
        iteration=iteration,
        content=content,
        vote=vote,
        confidence=confidence,
        duration_ms=duration_ms,
    )


# ── SwarmVote ─────────────────────────────────────────────────────────────────


def test_swarm_vote_construction():
    v = _vote()
    assert v.agent_id == "main"
    assert v.vote == "agree"
    assert v.confidence == 0.8
    assert v.iteration == 1
    assert isinstance(v.created_at, datetime)


def test_swarm_vote_created_at_is_utc():
    v = _vote()
    assert v.created_at.tzinfo is not None


# ── SwarmResult ───────────────────────────────────────────────────────────────


def _make_result(votes: list[SwarmVote] | None = None) -> SwarmResult:
    v = votes or [_vote("a"), _vote("b"), _vote("c")]
    return SwarmResult(
        session_id="sess-1",
        topic="Test topic",
        participants=["a", "b", "c"],
        iterations=1,
        votes=v,
        consensus="Consensus text",
        consensus_score=0.75,
        converged=True,
        total_duration_ms=1500,
    )


def test_swarm_result_vote_count():
    r = _make_result([_vote("a"), _vote("b")])
    assert r.vote_count == 2


def test_swarm_result_vote_count_zero():
    r = SwarmResult(
        session_id="sess-1",
        topic="Test topic",
        participants=[],
        iterations=0,
        votes=[],
        consensus="",
        consensus_score=0.0,
        converged=False,
        total_duration_ms=0,
    )
    assert r.vote_count == 0


def test_swarm_result_to_dict_keys():
    r = _make_result()
    d = r.to_dict()
    for key in ("session_id", "topic", "participants", "iterations",
                "vote_count", "consensus", "consensus_score",
                "converged", "total_duration_ms", "created_at", "votes"):
        assert key in d, f"Missing key: {key}"


def test_swarm_result_to_dict_vote_list():
    votes = [_vote("a"), _vote("b")]
    r = _make_result(votes)
    d = r.to_dict()
    assert len(d["votes"]) == 2
    assert d["votes"][0]["agent_id"] == "a"


def test_swarm_result_to_dict_consensus_score_rounded():
    r = _make_result()
    d = r.to_dict()
    # to_dict rounds to 3 decimal places
    assert isinstance(d["consensus_score"], float)


def test_swarm_result_to_dict_long_vote_content_truncated():
    long_content = "x" * 500
    v = _vote(content=long_content)
    r = _make_result([v])
    d = r.to_dict()
    assert len(d["votes"][0]["content"]) <= 203  # 200 + "..."


# ── _parse_vote ───────────────────────────────────────────────────────────────


def test_parse_vote_explicit_agree_tag():
    orch = _make_orchestrator()
    vote, conf = orch._parse_vote("This is correct. [VOTE: agree] [CONFIDENCE: 0.9]")
    assert vote == "agree"
    assert abs(conf - 0.9) < 0.01


def test_parse_vote_explicit_disagree_tag():
    orch = _make_orchestrator()
    vote, conf = orch._parse_vote("[VOTE: disagree] [CONFIDENCE: 0.7] I disagree.")
    assert vote == "disagree"
    assert abs(conf - 0.7) < 0.01


def test_parse_vote_explicit_extend_tag():
    orch = _make_orchestrator()
    vote, _ = orch._parse_vote("[VOTE: extend] I'd add more context here.")
    assert vote == "extend"


def test_parse_vote_explicit_pivot_tag():
    orch = _make_orchestrator()
    vote, _ = orch._parse_vote("[VOTE: pivot] We should take a completely different approach.")
    assert vote == "pivot"


def test_parse_vote_confidence_clamped_above_one():
    orch = _make_orchestrator()
    _, conf = orch._parse_vote("[VOTE: agree] [CONFIDENCE: 1.5]")
    assert conf <= 1.0


def test_parse_vote_confidence_clamped_below_zero():
    orch = _make_orchestrator()
    _, conf = orch._parse_vote("[VOTE: extend] [CONFIDENCE: -0.5]")
    assert conf >= 0.0


@pytest.mark.parametrize("text", [
    "I definitely agree, this is exactly correct and absolutely right.",
    "No, however useful, but instead we should do X.",
    "This is an observation about the topic.",
    "Reply with [VOTE: agree|disagree|extend|pivot].",
    "[VOTE: agree] or rather [VOTE: pivot]",
])
def test_an_answer_without_one_clear_tag_is_no_vote(text):
    assert _make_orchestrator()._parse_vote(text) == ("none", 0.0)


def test_prose_does_not_change_a_tagged_vote():
    orch = _make_orchestrator()
    assert orch._parse_vote("[VOTE: agree] But no, however wrong it looks, instead of X.") == ("agree", 0.5)


@pytest.mark.parametrize("text", [
    "[vote:DISAGREE] [Confidence : 0.7]",
    "**[ VOTE : Disagree ]** **[CONFIDENCE: 0.7]**",
    "[VOTE: **disagree**] [CONFIDENCE: `0.7`]",
    "Too early.\n- **VOTE:** disagree\n- **CONFIDENCE:** 0.7",
])
def test_harmless_variations_of_the_tags_are_read(text):
    assert _make_orchestrator()._parse_vote(text) == ("disagree", 0.7)


def test_parse_vote_invalid_confidence_falls_back():
    orch = _make_orchestrator()
    _, conf = orch._parse_vote("[VOTE: extend] [CONFIDENCE: xyz-invalid]")
    assert conf == 0.5


# ── _calculate_consensus ─────────────────────────────────────────────────────


def test_calculate_consensus_empty_votes():
    orch = _make_orchestrator()
    assert orch._calculate_consensus([]) == 0.0


def test_calculate_consensus_unanimous_agree():
    orch = _make_orchestrator()
    votes = [_vote("a", vote="agree", confidence=1.0),
             _vote("b", vote="agree", confidence=1.0),
             _vote("c", vote="agree", confidence=1.0)]
    score = orch._calculate_consensus(votes)
    # 100% agreement + 100% confidence → max possible score
    assert score == pytest.approx(1.0, abs=1e-3)


def test_calculate_consensus_split_vote():
    orch = _make_orchestrator()
    votes = [_vote("a", vote="agree", confidence=0.8),
             _vote("b", vote="disagree", confidence=0.8)]
    score = orch._calculate_consensus(votes)
    # 50% base + weighted confidence → should be ~0.62
    assert 0.4 < score < 0.8


def test_calculate_consensus_three_agree_one_dissent():
    orch = _make_orchestrator()
    votes = [_vote("a", vote="agree", confidence=0.9),
             _vote("b", vote="agree", confidence=0.8),
             _vote("c", vote="agree", confidence=0.7),
             _vote("d", vote="disagree", confidence=0.9)]
    score = orch._calculate_consensus(votes)
    # Majority (75%) agree → score should exceed threshold
    assert score > DEFAULT_CONSENSUS_THRESHOLD


def test_untagged_answers_never_converge():
    votes = [_vote("a", vote="none", confidence=0.0), _vote("b", vote="none", confidence=0.0)]
    assert _make_orchestrator()._calculate_consensus(votes) == 0.0


@pytest.mark.parametrize("kind", ["pivot", "disagree"])
def test_unanimous_opposition_is_no_consensus(kind):
    votes = [_vote(name, vote=kind, confidence=1.0) for name in "abc"]
    assert _make_orchestrator()._calculate_consensus(votes) == 0.0


@pytest.mark.parametrize("others", [[], [_vote("b", vote="none", confidence=0.0)]])
def test_one_confident_voice_of_two_is_no_consensus(others):
    votes = [_vote("a", confidence=1.0), *others]
    assert _make_orchestrator()._calculate_consensus(votes, 2) < DEFAULT_CONSENSUS_THRESHOLD


def test_extend_agrees_with_agree():
    votes = [_vote("a", vote="agree", confidence=0.8), _vote("b", vote="extend", confidence=0.8)]
    assert _make_orchestrator()._calculate_consensus(votes) == pytest.approx(0.92)


def test_calculate_consensus_score_between_0_and_1():
    orch = _make_orchestrator()
    votes = [_vote(str(i), vote=["agree", "disagree", "extend", "pivot"][i % 4])
             for i in range(8)]
    score = orch._calculate_consensus(votes)
    assert 0.0 <= score <= 1.0


# ── _build_trail ─────────────────────────────────────────────────────────────


def test_build_trail_empty_returns_placeholder():
    orch = _make_orchestrator()
    trail = orch._build_trail([], {})
    assert "No prior" in trail


def test_build_trail_includes_agent_ids():
    orch = _make_orchestrator()
    votes = [_vote("aria-analyst"), _vote("aria-devops")]
    trail = orch._build_trail(votes, {"aria-analyst": 0.8, "aria-devops": 0.4})
    assert "aria-analyst" in trail
    assert "aria-devops" in trail


def test_build_trail_orders_by_pheromone_weight():
    orch = _make_orchestrator()
    # aria-analyst has higher weight — should appear first in trail
    votes = [_vote("aria-devops"), _vote("aria-analyst")]
    trail = orch._build_trail(votes, {"aria-analyst": 0.9, "aria-devops": 0.2})
    pos_analyst = trail.index("aria-analyst")
    pos_devops = trail.index("aria-devops")
    assert pos_analyst < pos_devops


def test_build_trail_high_weight_gets_star_marker():
    orch = _make_orchestrator()
    votes = [_vote("aria-analyst")]
    trail = orch._build_trail(votes, {"aria-analyst": 0.9})
    assert "★" in trail


def test_build_trail_low_weight_gets_circle_marker():
    orch = _make_orchestrator()
    votes = [_vote("aria-newbie")]
    trail = orch._build_trail(votes, {"aria-newbie": 0.1})
    assert "○" in trail


# ── _fallback_consensus ───────────────────────────────────────────────────────


def test_fallback_consensus_empty():
    orch = _make_orchestrator()
    result = orch._fallback_consensus([])
    assert "No votes" in result


def test_fallback_consensus_contains_iteration_count():
    orch = _make_orchestrator()
    votes = [_vote("a", iteration=2), _vote("b", iteration=2)]
    result = orch._fallback_consensus(votes)
    assert "2" in result or "votes" in result.lower()


def test_fallback_consensus_returns_string():
    orch = _make_orchestrator()
    votes = [_vote("a"), _vote("b"), _vote("c")]
    result = orch._fallback_consensus(votes)
    assert isinstance(result, str)
    assert len(result) > 0


# ── _build_iteration_prompt ───────────────────────────────────────────────────


def test_iteration_prompt_phase_1_is_explore():
    orch = _make_orchestrator()
    prompt = orch._build_iteration_prompt("Topic", 1, "(trail)", 3)
    assert "EXPLORE" in prompt


def test_iteration_prompt_phase_2_is_converge():
    orch = _make_orchestrator()
    prompt = orch._build_iteration_prompt("Topic", 2, "(trail)", 3)
    assert "CONVERGE" in prompt


def test_iteration_prompt_phase_5_is_finalize():
    orch = _make_orchestrator()
    prompt = orch._build_iteration_prompt("Topic", 5, "(trail)", 3)
    assert "FINALIZE" in prompt


def test_iteration_prompt_contains_vote_instructions():
    orch = _make_orchestrator()
    prompt = orch._build_iteration_prompt("Should we refactor DB?", 1, "(trail)", 2)
    assert "[VOTE:" in prompt
    assert "[CONFIDENCE:" in prompt


# ── execute() validation ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_agent_vote_persists_vote_fields():
    orch = _make_orchestrator()
    orch._pool.process_with_agent = AsyncMock(
        return_value={"content": "[VOTE: pivot] [CONFIDENCE: 0.0]"}
    )
    orch._persist_message = AsyncMock()

    vote = await orch._get_agent_vote("session", "agent", "prompt", 2, 5)

    orch._persist_message.assert_awaited_once_with(
        "session", "agent", vote.content, "swarm-2",
        metadata={"iteration": 2, "vote": "pivot", "confidence": 0.0, "duration_ms": vote.duration_ms},
    )


@pytest.mark.asyncio
async def test_vote_metadata_reaches_message_store_with_agent_id(monkeypatch):
    from types import SimpleNamespace
    import aria_engine.swarm as swarm

    stored, counted = [], []

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        def begin(self):
            return self

        def add(self, message):
            stored.append(message)

        async def execute(self, statement):
            counted.append(statement)

    orch = _make_orchestrator()
    orch._async_session = Session
    monkeypatch.setattr(swarm, "EngineChatMessage", lambda **kwargs: SimpleNamespace(**kwargs))
    monkeypatch.setattr(swarm, "update", MagicMock())
    orch._pool.process_with_agent = AsyncMock(return_value={"content": "[VOTE: disagree] [CONFIDENCE: 0.0]"})

    vote = await orch._get_agent_vote("session", "agent", "prompt", 1, 5)

    assert len(stored) == len(counted) == 1
    assert (stored[0].role, stored[0].session_id) == ("swarm-1", "session")
    assert stored[0].metadata_json == {
        "agent_id": "agent", "iteration": 1, "vote": "disagree", "confidence": 0.0, "duration_ms": vote.duration_ms,
    }


@pytest.mark.asyncio
async def test_execute_persists_computed_consensus_and_chunk_metadata():
    orch = _make_orchestrator()
    orch._create_session = AsyncMock()
    orch._get_pheromone_weights = AsyncMock(return_value={})
    orch._run_iteration = AsyncMock(return_value=[_vote("a", confidence=0.8), _vote("b", confidence=0.8)])
    orch._build_consensus = AsyncMock(return_value=("result", {
        "chunk_count": 2, "notice": "chunked", "kind": "swarm",
    }))
    orch._persist_message = AsyncMock()
    orch._router.update_scores = AsyncMock()

    result = await orch.execute("topic", ["a", "b"], max_iterations=1)

    orch._persist_message.assert_awaited_once_with(
        result.session_id, "swarm", "result", "consensus",
        metadata={
            "agent_id": "swarm", "consensus_score": result.consensus_score,
            "converged": result.converged, "iterations": result.iterations,
            "vote_count": result.vote_count,
            "total_duration_ms": result.total_duration_ms,
            "chunked_mode": True, "chunk_count": 2,
            "chunk_notice": "chunked", "chunk_kind": "swarm",
        },
    )


@pytest.mark.asyncio
async def test_execute_raises_with_one_agent():
    orch = _make_orchestrator()
    with pytest.raises(EngineError, match=str(MIN_AGENTS)):
        await orch.execute(topic="test", agent_ids=["main"])


@pytest.mark.asyncio
async def test_execute_raises_with_too_many_agents():
    orch = _make_orchestrator()
    too_many = [f"agent-{i}" for i in range(MAX_AGENTS + 1)]
    with pytest.raises(EngineError, match=str(MAX_AGENTS)):
        await orch.execute(topic="test", agent_ids=too_many)


@pytest.mark.asyncio
async def test_run_iteration_callbacks_follow_agent_order_not_completion_order():
    orch = _make_orchestrator()
    callback_order: list[str] = []

    async def fake_get_agent_vote(**kwargs):
        agent_id = kwargs["agent_id"]
        if agent_id == "slow-first":
            await asyncio.sleep(0.02)
        return _vote(agent_id=agent_id)

    async def on_vote(vote: SwarmVote):
        callback_order.append(vote.agent_id)

    orch._get_agent_vote = AsyncMock(side_effect=fake_get_agent_vote)

    votes = await orch._run_iteration(
        session_id="sess-1",
        topic="topic",
        agent_ids=["slow-first", "fast-second"],
        iteration=1,
        prior_votes=[],
        pheromone_weights={},
        agent_timeout=1,
        round_timeout=0.5,
        on_vote=on_vote,
    )

    assert [vote.agent_id for vote in votes] == ["slow-first", "fast-second"]
    assert callback_order == ["slow-first", "fast-second"]


@pytest.mark.asyncio
async def test_run_iteration_keeps_fast_votes_when_one_agent_times_out():
    orch = _make_orchestrator()

    async def fake_get_agent_vote(**kwargs):
        agent_id = kwargs["agent_id"]
        if agent_id == "slow":
            await asyncio.sleep(0.2)
        return _vote(agent_id=agent_id)

    orch._get_agent_vote = AsyncMock(side_effect=fake_get_agent_vote)

    votes = await orch._run_iteration(
        session_id="sess-1",
        topic="topic",
        agent_ids=["slow", "fast"],
        iteration=1,
        prior_votes=[],
        pheromone_weights={},
        agent_timeout=1,
        round_timeout=0.05,
    )

    assert [vote.agent_id for vote in votes] == ["fast"]


def _executing(answers) -> SwarmOrchestrator:
    """An orchestrator without a database whose agents answer what ``answers`` holds for them."""
    async def process(agent_id, message, session_id):
        prompts.append(message)
        answer = answers[agent_id]
        if isinstance(answer, Exception):
            raise answer
        return answer

    prompts: list[str] = []
    orch = _make_orchestrator()
    orch.prompts = prompts
    orch._create_session = AsyncMock()
    orch._persist_message = AsyncMock()
    orch._get_pheromone_weights = AsyncMock(return_value={})
    orch._pool.process_with_agent = process
    orch._router.update_scores = AsyncMock()
    return orch


@pytest.mark.asyncio
async def test_a_failed_agent_is_neither_opinion_nor_credited_and_holds_consensus_back():
    orch = _executing({
        "good": {"content": "Do it. [VOTE: agree] [CONFIDENCE: 1.0]", "input_tokens": 900, "output_tokens": 100},
        "dead": RuntimeError("yes I definitely agree"),
    })

    result = await orch.execute("topic", ["good", "dead"], max_iterations=2)

    assert not result.converged and result.iterations == 2
    assert {(v.agent_id, v.vote) for v in result.votes} == {("good", "agree"), ("dead", "none")}
    assert result.vote_count == 4 and result.to_dict()["votes"][1]["vote"] == "none"
    assert len(orch.prompts) == 5 and not any("definitely agree" in prompt for prompt in orch.prompts)
    credited = {call.kwargs["agent_id"]: call.kwargs for call in orch._router.update_scores.await_args_list}
    assert (credited["good"]["success"], credited["good"]["tokens"]) == (True, 1000)
    assert (credited["dead"]["success"], credited["dead"]["tokens"]) == (False, None)


@pytest.mark.asyncio
async def test_a_swarm_in_which_nobody_answered_asks_nobody_for_a_consensus():
    orch = _executing({"a": RuntimeError("down"), "b": {"content": ""}})

    result = await orch.execute("topic", ["a", "b"], max_iterations=1)

    assert len(orch.prompts) == 2
    assert result.consensus == "(No votes to synthesize)" and not result.converged


@pytest.mark.asyncio
async def test_a_stored_score_of_zero_is_a_weight_of_zero(monkeypatch):
    import aria_engine.swarm as swarm

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def execute(self, _statement):
            from types import SimpleNamespace
            return [SimpleNamespace(agent_id="worst", pheromone_score=0)]

    orch = _make_orchestrator()
    orch._async_session = Session
    monkeypatch.setattr(swarm, "select", MagicMock())

    assert await orch._get_pheromone_weights(["worst", "new"]) == {"worst": 0.0, "new": 0.5}
