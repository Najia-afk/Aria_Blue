"""What a request to the API was made for: the tool that runs, or the service that calls (16-R).

The tool registry names the skill and the tool around the handler it runs (``running_tool``);
``api_client`` then sends both with every request the handler makes, beside the names of the turn
(aria_skills/turn_identity.py), which stay the only proof of the agent and the session. The
dashboard proxy and the scheduler send one header that says which service they are.

    X-Aria-Skill    the skill of the running tool         api_client, inside a tool
    X-Aria-Tool     the tool as the registry names it     api_client, inside a tool
    X-Aria-Caller   dashboard | scheduler                 src/web/app.py, aria_engine/scheduler.py

The API reads them in one place, src/api/request_log.py, to describe a row of
aria_engine.request_log. They are a description, never an authorisation: any holder of the API
key can send them, so nothing may grant, refuse or filter access on them.
"""
from contextlib import contextmanager
from contextvars import ContextVar

SKILL_HEADER = "X-Aria-Skill"
TOOL_HEADER = "X-Aria-Tool"
CALLER_HEADER = "X-Aria-Caller"
DASHBOARD, SCHEDULER = "dashboard", "scheduler"
_MAX_LENGTH = 200

_running: ContextVar[tuple[str, str]] = ContextVar("aria_running_tool", default=("", ""))


def plain(value, limit: int = _MAX_LENGTH) -> str:
    """``value`` when it is a short printable ASCII text, as it is; else "": such a name is neither sent nor stored."""
    text = str(value or "")
    fits = text == text.strip() and len(text) <= limit and text.isascii() and text.isprintable()
    return text if text and fits else ""


@contextmanager
def running_tool(skill, tool):
    """Name the skill and the tool for the handler that runs inside, and for the tasks it starts."""
    token = _running.set((plain(skill), plain(tool)))
    try:
        yield
    finally:
        _running.reset(token)


def tool_headers() -> dict[str, str]:
    """The headers that name the running tool; empty outside a tool."""
    skill, tool = _running.get()
    return {name: value for name, value in ((SKILL_HEADER, skill), (TOOL_HEADER, tool)) if value}


def caller_headers(service: str) -> dict[str, str]:
    """The header by which a service (DASHBOARD, SCHEDULER) says it is the one calling."""
    return {CALLER_HEADER: service}
