"""Who is acting: the agent and the chat session whose turn is running (S-220a, S-220).

The engine calls ``begin_turn`` when a turn starts. ``api_client`` then sends both names with
every request of that turn, and ``src/api/deps.py`` is the only reader on the API side. The
names never come from a tool argument: the model writes those.

The names alone are not a proof of identity. Any caller that holds the API key can send the
headers; the dashboard proxy drops them (``src/web/app.py``). On the names alone a route may
refuse (no caller, or not a registered agent), never grant more than the API key already grants.

S-220: a process that holds the signing key (``use_signing_key``; read from its database row by
aria_engine/turn_signing.py) also sends the time and a signature over agent, session and time.
``verified_turn`` is the proof, and a route may grant on it. Without the key, without a
signature, or with a bad or an old one, the names are what they were: good to refuse on.
"""
import hashlib
import hmac
import secrets
import time
import uuid
from contextvars import ContextVar

AGENT_HEADER = "X-Aria-Agent"
SESSION_HEADER = "X-Aria-Caller-Session"
SIGNED_AT_HEADER = "X-Aria-Signed-At"
SIGNATURE_HEADER = "X-Aria-Signature"
NONCE_HEADER = "X-Aria-Signature-Nonce"
TURN_HEADER = "X-Aria-Turn-ID"
# Seconds a signature is accepted before and after its time: signer and verifier share a clock.
SIGNATURE_MAX_AGE_SECONDS = 300
_MAX_LENGTH = 100
_SIGNED_FORMAT = "aria-turn-v1"

_acting_agent: ContextVar[str] = ContextVar("aria_acting_agent", default="")
_acting_session: ContextVar[str] = ContextVar("aria_acting_session", default="")
_acting_turn: ContextVar[str] = ContextVar("aria_acting_turn", default="")
_signing_key = b""
_used_signatures: set[str] = set()


def _header_value(value) -> str:
    """A value fit for an HTTP header as it is, or "": a name the HTTP client would refuse is not sent.

    Nor is one it would alter: a stored name with a space around it is not the name without it.
    """
    text = str(value or "")
    plain = text == text.strip() and len(text) <= _MAX_LENGTH and text.isascii() and text.isprintable()
    return text if text and plain else ""


def begin_turn(agent_id, session_id) -> None:
    """Name the agent and the session for the rest of this task and the tasks it starts."""
    _acting_agent.set(_header_value(agent_id))
    _acting_session.set(_header_value(session_id))
    _acting_turn.set("")


def bind_turn_id(turn_id):
    """Bind the durable turn after its transaction commits."""
    return _acting_turn.set(str(uuid.UUID(str(turn_id))))


def reset_turn_id(token) -> None:
    _acting_turn.reset(token)


def acting_agent() -> str:
    """The agent whose turn is running in this task, or "" outside a turn."""
    return _acting_agent.get()


def acting_session() -> str:
    """The chat session whose turn is running in this task, or "" outside a turn."""
    return _acting_session.get()


def use_signing_key(secret) -> None:
    """Sign and verify with ``secret`` (text or bytes) from now on; an empty value means no key."""
    global _signing_key
    _signing_key = secret.encode() if isinstance(secret, str) else bytes(secret or b"")


def has_signing_key() -> bool:
    """Whether this process can sign and verify."""
    return bool(_signing_key)


def _signature(agent: str, session: str, signed_at: str, nonce: str, turn_id: str = "") -> str:
    """The MAC over the names, time and nonce of one turn."""
    fields = ("aria-turn-v2", agent, session, turn_id, signed_at, nonce) if turn_id else (
        _SIGNED_FORMAT, agent, session, signed_at, nonce,
    )
    message = "\n".join(fields).encode()
    return hmac.new(_signing_key, message, hashlib.sha256).hexdigest()


def turn_headers() -> dict[str, str]:
    """The headers that name the running turn, signed when this process holds the key; empty outside a turn."""
    agent, session = _acting_agent.get(), _acting_session.get()
    turn_id = _acting_turn.get()
    headers = {AGENT_HEADER: agent, SESSION_HEADER: session}
    if turn_id:
        headers[TURN_HEADER] = turn_id
    if _signing_key and (agent or session):
        signed_at = str(int(time.time()))
        nonce = secrets.token_urlsafe(18)
        headers |= {
            SIGNED_AT_HEADER: signed_at,
            NONCE_HEADER: nonce,
            SIGNATURE_HEADER: _signature(agent, session, signed_at, nonce, turn_id),
        }
    return {name: value for name, value in headers.items() if value}


def verified_turn_details(headers, now: float | None = None) -> tuple[str, str, str] | None:
    """(agent, session) when ``headers`` carry a good signature made with this process's key, else None.

    None also when this process holds no key, and for a signature whose time is further than
    SIGNATURE_MAX_AGE_SECONDS from now. The names are compared as they were sent; the caller
    reads them in its own form afterwards. ``headers`` is any mapping with ``get``.
    """
    agent, session, signed_at, nonce, signature = (
        (headers.get(name) or "").strip()
        for name in (AGENT_HEADER, SESSION_HEADER, SIGNED_AT_HEADER, NONCE_HEADER, SIGNATURE_HEADER)
    )
    turn_id = (headers.get(TURN_HEADER) or "").strip()
    if turn_id:
        try:
            if str(uuid.UUID(turn_id)) != turn_id:
                return None
        except ValueError:
            return None
    if not (_signing_key and signature.isascii() and signed_at.isascii() and signed_at.isdigit()):
        return None
    if len(signed_at) > 12 or len(nonce) < 16 or len(nonce) > 128:
        return None
    if not hmac.compare_digest(signature, _signature(agent, session, signed_at, nonce, turn_id)):
        return None
    age = (time.time() if now is None else now) - int(signed_at)
    if abs(age) > SIGNATURE_MAX_AGE_SECONDS:
        return None
    if now is None:
        if signature in _used_signatures:
            return None
        _used_signatures.add(signature)
        if len(_used_signatures) > 4096:
            _used_signatures.clear()
    return (agent, session, turn_id)


def verified_turn(headers, now: float | None = None) -> tuple[str, str] | None:
    turn = verified_turn_details(headers, now)
    return turn[:2] if turn else None


def verified_turn_for_scope(scope, headers):
    """Consume verification once for a single ASGI request shared by middleware and routes."""
    state = scope.setdefault("state", {})
    key = "_aria_verified_turn"
    if key not in state:
        state[key] = verified_turn_details(headers)
    return state[key]
