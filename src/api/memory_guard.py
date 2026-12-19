"""S-245: the API process reports the memory of its container and can leave before it is killed.

The figures are the cgroup's, which is what the kernel counts when it kills. Above the share of
the limit in aria_engine/limits.py the guard says so once. In mode ``exit`` it ends the process
cleanly once the share stayed above it for the sustain time and this process serves no turn and
no request: the server starts a fresh one instead of a kill in the middle of a turn. A turn is
never cut and nothing is refused: while one runs, the guard waits.

API_MEMORY_GUARD: off | report (default) | exit.
"""

import asyncio
import logging
import os
import signal
import time
from contextlib import contextmanager
from pathlib import Path

from aria_engine.limits import LIMITS
from aria_engine.turns_in_progress import running_sessions

logger = logging.getLogger("aria.memory_guard")

OFF, REPORT, EXIT = "off", "report", "exit"
MODE = os.environ.get("API_MEMORY_GUARD", REPORT).strip().lower()
EXIT_ACTION = "api_planned_exit"

# (bytes in use, limit): cgroup v2, then v1
_CGROUP = (
    ("/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory.max"),
    ("/sys/fs/cgroup/memory/memory.usage_in_bytes", "/sys/fs/cgroup/memory/memory.limit_in_bytes"),
)
_NO_LIMIT = 1 << 60  # cgroup v1 writes a number near 2**63 for "none"
_state: dict = {"above_since": None, "said": "ok", "requests": 0}


def _number(path: str) -> int | None:
    try:
        return int(Path(path).read_text().strip())
    except (OSError, ValueError):  # no such file, or "max"
        return None


def container_memory() -> dict | None:
    """Bytes the container uses and may use, as its cgroup says; None where no limit can be read."""
    for current_path, limit_path in _CGROUP:
        current, limit = _number(current_path), _number(limit_path)
        if current is not None and limit and limit < _NO_LIMIT:
            return {"current_bytes": current, "limit_bytes": limit, "share": round(current / limit, 4)}
    return None


def process_rss() -> int | None:
    """Resident bytes of this process, where /proc says it."""
    try:
        return int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError, IndexError):
        return None


@contextmanager
def serving():
    """A request is being served until the block ends."""
    _state["requests"] += 1
    try:
        yield
    finally:
        _state["requests"] -= 1


def idle() -> bool:
    """This process serves no turn and no request."""
    return not running_sessions() and _state["requests"] == 0


def observe(memory: dict | None, now: float) -> str:
    """One look: ``ok``, ``above`` the share, or ``due`` when above it for the sustain time."""
    if memory is None or memory["share"] < LIMITS.memory_guard_share:
        _state["above_since"] = None
        return "ok"
    if _state["above_since"] is None:
        _state["above_since"] = now
    return "due" if now - _state["above_since"] >= LIMITS.memory_guard_sustain_seconds else "above"


def report() -> dict:
    """The figures and the state of the guard in this process."""
    since = _state["above_since"]
    return {
        "mode": MODE,
        "container": container_memory(),
        "process_rss_bytes": process_rss(),
        "pid": os.getpid(),
        "threshold_share": LIMITS.memory_guard_share,
        "sustain_seconds": LIMITS.memory_guard_sustain_seconds,
        "above_for_seconds": None if since is None else int(time.monotonic() - since),
        "turns_running": len(running_sessions()),
        "requests_in_flight": _state["requests"],
    }


async def _record_exit(memory: dict) -> None:
    """The planned exit as an activity, so it shows where the operator and the alert rules read."""
    try:
        from db.models import ActivityLog
        from db.session import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            db.add(ActivityLog(action=EXIT_ACTION, skill="memory_guard", details={**memory, "pid": os.getpid()}))
            await db.commit()
    except Exception as e:
        logger.warning("Memory guard: the planned exit was not recorded: %s", e)


async def _leave(memory: dict) -> None:
    logger.critical(
        "Memory guard: planned exit of API process %d, its container is at %.0f%% of its limit "
        "(%d of %d MiB); no turn and no request was being served",
        os.getpid(), memory["share"] * 100, memory["current_bytes"] >> 20, memory["limit_bytes"] >> 20,
    )
    await _record_exit(memory)
    os.kill(os.getpid(), signal.SIGTERM)  # the server's own clean shutdown


async def tick(leave=_leave, now: float | None = None) -> bool:
    """One look at the figures; True when the process is leaving."""
    memory = container_memory()
    verdict = observe(memory, time.monotonic() if now is None else now)
    if verdict != _state["said"]:
        _state["said"] = verdict
        if verdict == "ok":
            logger.info("Memory guard: the container is below %.0f%% of its limit again", LIMITS.memory_guard_share * 100)
        else:
            logger.warning(
                "Memory guard: container at %.0f%% of its limit (%d of %d MiB), %s",
                memory["share"] * 100, memory["current_bytes"] >> 20, memory["limit_bytes"] >> 20,
                "above the mark" if verdict == "above" else f"for {LIMITS.memory_guard_sustain_seconds} s",
            )
    if verdict == "due" and MODE == EXIT and idle():
        await leave(memory)
        return True
    return False


async def guard_loop() -> None:
    """Look at the figures on the guard's period until the process leaves or the task is cancelled."""
    while MODE != OFF:
        await asyncio.sleep(LIMITS.memory_guard_interval_seconds)
        try:
            if await tick():
                return
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.debug("Memory guard: look failed: %s", e)
