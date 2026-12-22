"""Sessions whose turn this process is running now.

A turn's messages are stored when the turn ends: until then a session at work looks like one
that never received a message. The process that drives the turns (the API) keeps their session
ids here, in memory only: nothing is stored, and the set is empty when the process starts.
"""
import functools
import inspect
from collections import Counter
from contextlib import contextmanager
from typing import Any

_running: Counter = Counter()


def is_running(session_id: Any) -> bool:
    """Whether a turn of this session is running in this process."""
    return _running[str(session_id).lower()] > 0


def running_sessions() -> list[str]:
    """The sessions whose turn is running in this process."""
    return [key for key, turns in _running.items() if turns > 0]


@contextmanager
def turn_running(session_id: Any):
    """The session is running until the block ends, however it ends."""
    key = str(session_id).lower()
    _running[key] += 1
    try:
        yield
    finally:
        _running[key] -= 1
        if _running[key] <= 0:
            del _running[key]


def runs_a_turn(turn):
    """Decorator of a turn: the session its ``session_id`` argument names is running until it returns."""
    signature = inspect.signature(turn)

    @functools.wraps(turn)
    async def running(*args, **kwargs):
        with turn_running(signature.bind(*args, **kwargs).arguments.get("session_id")):
            return await turn(*args, **kwargs)

    running.runs_a_turn = True
    return running
