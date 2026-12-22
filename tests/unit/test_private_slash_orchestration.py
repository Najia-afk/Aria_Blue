"""Private chat must not fan out slash work into separately retained sessions."""
from __future__ import annotations

import asyncio
import time
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from aria_engine.chat_engine import ChatEngine


@pytest.mark.parametrize("command", ["/roundtable topic", "/swarm topic"])
def test_private_slash_command_refuses_before_orchestrator_dispatch(command):
    roundtable = SimpleNamespace(discuss=AsyncMock())
    swarm = SimpleNamespace(execute=AsyncMock())
    engine = ChatEngine.__new__(ChatEngine)
    engine._roundtable = roundtable
    engine._swarm = swarm

    response = asyncio.run(engine._handle_slash_command(
        db=None,
        session=SimpleNamespace(privacy_mode="private", agent_id="aria"),
        sid=uuid.uuid4(),
        content=command,
        overall_start=time.monotonic(),
    ))

    assert response is not None
    assert "unavailable in private sessions" in response.content
    roundtable.discuss.assert_not_awaited()
    swarm.execute.assert_not_awaited()


def test_normal_slash_command_still_dispatches_to_roundtable():
    orchestrator = SimpleNamespace(discuss=AsyncMock(return_value=SimpleNamespace(
        participants=["a", "b"],
        rounds=1,
        turn_count=2,
        total_duration_ms=1,
        synthesis="answer",
        session_id="roundtable-session",
    )))
    engine = ChatEngine.__new__(ChatEngine)
    engine._roundtable = orchestrator
    engine._swarm = None
    engine._get_auto_agents = AsyncMock(return_value=["a", "b"])

    response = asyncio.run(engine._handle_slash_command(
        db=None,
        session=SimpleNamespace(privacy_mode="normal", agent_id="aria"),
        sid=uuid.uuid4(),
        content="/roundtable topic",
        overall_start=time.monotonic(),
    ))

    assert response is not None
    assert "answer" in response.content
    orchestrator.discuss.assert_awaited_once()


def test_normal_slash_command_still_dispatches_to_swarm():
    orchestrator = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(
        participants=["a", "b"],
        iterations=1,
        vote_count=2,
        consensus_score=1.0,
        converged=True,
        consensus="decision",
        session_id="swarm-session",
    )))
    engine = ChatEngine.__new__(ChatEngine)
    engine._roundtable = None
    engine._swarm = orchestrator
    engine._get_auto_agents = AsyncMock(return_value=["a", "b"])

    response = asyncio.run(engine._handle_slash_command(
        db=None,
        session=SimpleNamespace(privacy_mode="normal", agent_id="aria"),
        sid=uuid.uuid4(),
        content="/swarm topic",
        overall_start=time.monotonic(),
    ))

    assert response is not None
    assert "decision" in response.content
    orchestrator.execute.assert_awaited_once()
