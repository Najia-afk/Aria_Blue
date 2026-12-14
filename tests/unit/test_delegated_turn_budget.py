"""A delegated session's tool loop is bounded by the budget carried in its metadata."""
from __future__ import annotations

import time
from types import SimpleNamespace

from aria_engine.chat_engine import ChatEngine


def _budget(metadata):
    engine = ChatEngine.__new__(ChatEngine)
    return engine._turn_budget(SimpleNamespace(metadata_json=metadata))


def test_ordinary_sessions_keep_the_engine_limit():
    assert _budget({}) == (ChatEngine.MAX_TOOL_ITERATIONS, None)
    assert _budget(None) == (ChatEngine.MAX_TOOL_ITERATIONS, None)
    assert _budget({"tool_budget": "lots"}) == (ChatEngine.MAX_TOOL_ITERATIONS, None)


def test_delegated_budget_only_ever_lowers_the_limit():
    before = time.monotonic()
    iterations, deadline = _budget({"tool_budget": {"max_iterations": 10, "max_seconds": 150}})
    assert iterations == 10
    assert before + 149 < deadline < time.monotonic() + 151

    raised, _ = _budget({"tool_budget": {"max_iterations": 5000}})
    assert raised == ChatEngine.MAX_TOOL_ITERATIONS
