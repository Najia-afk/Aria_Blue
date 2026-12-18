"""Who is acting: the agent and the chat session whose turn is running (S-220a).

The engine calls ``begin_turn`` when a turn starts. ``api_client`` then sends both names with
every request of that turn, and ``src/api/deps.py`` is the only reader on the API side. The
names never come from a tool argument: the model writes those.

They are not a proof of identity yet. Any caller that holds the API key can send the headers;
the dashboard proxy drops them (``src/web/app.py``). Signing them is S-220. Until then a route
may use them to refuse (no caller, or not a registered agent), never to grant more than the
API key already grants.
"""
from contextvars import ContextVar

AGENT_HEADER = "X-Aria-Agent"
SESSION_HEADER = "X-Aria-Caller-Session"
_MAX_LENGTH = 100

_acting_agent: ContextVar[str] = ContextVar("aria_acting_agent", default="")
_acting_session: ContextVar[str] = ContextVar("aria_acting_session", default="")


def _header_value(value) -> str:
    """A value fit for an HTTP header, or "" (a name the HTTP client would refuse is not sent)."""
    text = str(value or "").strip()
    return text if text and len(text) <= _MAX_LENGTH and text.isascii() and text.isprintable() else ""


def begin_turn(agent_id, session_id) -> None:
    """Name the agent and the session for the rest of this task and the tasks it starts."""
    _acting_agent.set(_header_value(agent_id))
    _acting_session.set(_header_value(session_id))


def acting_agent() -> str:
    """The agent whose turn is running in this task, or "" outside a turn."""
    return _acting_agent.get()


def acting_session() -> str:
    """The chat session whose turn is running in this task, or "" outside a turn."""
    return _acting_session.get()


def turn_headers() -> dict[str, str]:
    """The headers that name the running turn; empty outside a turn."""
    headers = {AGENT_HEADER: _acting_agent.get(), SESSION_HEADER: _acting_session.get()}
    return {name: value for name, value in headers.items() if value}
