"""S-245: the API process reads the memory of its container and leaves only between turns."""
from __future__ import annotations

import asyncio

import pytest

import memory_guard
from aria_engine.limits import LIMITS
from aria_engine.turns_in_progress import turn_running

MIB = 1 << 20


@pytest.fixture()
def guard(monkeypatch, tmp_path):
    """The guard over cgroup files of the test, in mode exit, with a clean state."""
    current, limit = tmp_path / "memory.current", tmp_path / "memory.max"
    monkeypatch.setattr(memory_guard, "_CGROUP", ((str(current), str(limit)),))
    monkeypatch.setattr(memory_guard, "MODE", memory_guard.EXIT)
    monkeypatch.setattr(memory_guard, "_state", {"above_since": None, "said": "ok", "requests": 0})
    left: list = []

    def use(mib: int, of: str = str(512 * MIB)) -> None:
        current.write_text(f"{mib * MIB}\n")
        limit.write_text(f"{of}\n")

    async def leave(memory):
        left.append(memory["share"])

    def look(now: float) -> bool:
        return asyncio.run(memory_guard.tick(leave, now))

    return use, look, left


def test_the_figures_are_the_cgroups_and_no_limit_gives_none(guard):
    use, _, _ = guard
    use(448)
    assert memory_guard.container_memory() == {"current_bytes": 448 * MIB, "limit_bytes": 512 * MIB, "share": 0.875}
    use(448, of="max")
    assert memory_guard.container_memory() is None


def test_above_the_share_for_the_sustain_time_the_process_leaves_only_when_it_serves_nothing(guard):
    use, look, left = guard
    use(448)
    assert look(0.0) is False                                      # above, not for long enough
    late = float(LIMITS.memory_guard_sustain_seconds)
    with turn_running("a-session"):
        assert look(late) is False and left == []                  # a turn runs: the guard waits
    with memory_guard.serving():
        assert look(late + 1) is False and left == []              # a request is served: it waits
    assert look(late + 2) is True and left == [0.875]


def test_falling_below_the_share_starts_the_time_again(guard):
    use, look, left = guard
    use(448)
    look(0.0)
    use(300)
    look(10.0)
    use(448)
    assert look(float(LIMITS.memory_guard_sustain_seconds)) is False and left == []


def test_in_report_mode_the_process_never_leaves(guard, monkeypatch):
    use, look, left = guard
    monkeypatch.setattr(memory_guard, "MODE", memory_guard.REPORT)
    use(500)
    look(0.0)
    assert look(10.0 * LIMITS.memory_guard_sustain_seconds) is False and left == []
    assert memory_guard.report()["container"]["share"] > LIMITS.memory_guard_share
