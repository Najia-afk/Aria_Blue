"""S-175: who a memory or a session belongs to, how sensitive it is, and the one filter of its readers.

The classes, the defaults and which reader receives which class are in the catalog
(aria_models/workspace.yaml, memory_scope). A session, an archived session and a memory carry
owner_id, sensitivity and provenance; a memory also the session it was written from. Every read
that feeds a prompt, a search, an export or a public post goes through ``readable``, and a cache
of such a read has the reader in its key.

What removes the data of these columns: nothing of its own, it leaves with its row.
"""
from __future__ import annotations

import contextlib
import contextvars
import re
from typing import Any, NamedTuple

from sqlalchemy import func, select

from aria_engine.config import AT_HOME
from aria_models import workspace

# The readers the catalog gives classes to. A caller is one of them; what it writes records which.
OWNER_CHAT, OPERATOR, AGENT_WORK, PUBLIC_POST = "owner_chat", "operator", "agent_work", "public_post"
HOME = "at_home"  # the reader of a session of class ``home``: no cloud model answers there
SERVER = "server"  # provenance of a row a seeder or a background job writes
REFUSED = "A memory of class {name!r} is not stored. Leave the secret out and write the rest."
NOT_A_DIRECTION = (
    "Not noted: a direction is what the owner says in his own chat. It cannot be written from a scheduled, "
    "delegated, isolated or private session. What you want to carry yourself: note_intention."
)
WITHHELD = "Withheld from this session: class {name}."


class Scope(NamedTuple):
    """A caller: the reader it is, whose rows it writes, from which session, and their class."""

    reader: str
    owner_id: str
    sensitivity: str
    session_id: Any = None


def _catalog(key: str) -> Any:
    return workspace.value("memory_scope", key)


def classes() -> tuple[str, ...]:
    """The classes, least to most sensitive."""
    return tuple(_catalog("classes"))


def default_class() -> str:
    return _catalog("default_class")


def owner_chat_class() -> str:
    return _catalog("owner_chat_class")


def classes_for(reader: str) -> tuple[str, ...]:
    """The classes a reader receives. A reader the catalog does not name receives what a public post does."""
    readers = _catalog("readers")
    return tuple(readers.get(reader) or readers[PUBLIC_POST])


def check_class(name: str) -> str:
    if name not in classes():
        raise ValueError(f"Unknown class {name!r}; the classes are: {', '.join(classes())}")
    return name


def stricter(*names: str | None) -> str:
    """The most sensitive of the classes given; the default class when none is."""
    order = classes()
    known = [name for name in names if name in order]
    return max(known, key=order.index) if known else default_class()


def operator_scope() -> Scope:
    return Scope(OPERATOR, _catalog("default_owner"), default_class())


def as_scope(scope: Any) -> Scope:
    """A route called in the process, without a request, reads and writes as the operator."""
    return scope if isinstance(scope, Scope) else operator_scope()


def scope_of_session(session: Any, isolated: bool = False) -> Scope:
    """The scope of a turn of ``session``: the owner's own chat, an isolated agent, or agent work."""
    owner = getattr(session, "owner_id", None) or _catalog("default_owner")
    held = getattr(session, "sensitivity", None)
    session_id = getattr(session, "id", None)
    if isolated:
        return Scope(PUBLIC_POST, owner, default_class(), session_id)
    if held == AT_HOME:
        return Scope(HOME, owner, held, session_id)
    if held == owner_chat_class():
        return Scope(OWNER_CHAT, owner, held, session_id)
    return Scope(AGENT_WORK, owner, held if held in classes() else default_class(), session_id)


def scope_of_new_session(caller: Scope, session_type: str) -> Scope:
    """What a new session holds: a chat the operator opens is the owner's own; anything else is agent work.
    What is started from a session that stays at home stays there too."""
    if caller.sensitivity == AT_HOME:
        return caller._replace(sensitivity=AT_HOME)
    own = caller.reader == OPERATOR and session_type in _catalog("owner_chat_session_types")
    return caller._replace(sensitivity=owner_chat_class() if own else default_class())


def class_of_write(scope: Scope, asked: str | None = None, held: str | None = None) -> str:
    """The class a write gets. A turn can raise the class of its session, never lower it; ValueError when refused."""
    if asked is not None:
        check_class(asked)
    wanted = (asked or scope.sensitivity) if scope.reader == OPERATOR else stricter(asked, scope.sensitivity)
    wanted = stricter(wanted, held)
    if wanted in _catalog("refused_at_write"):
        raise ValueError(REFUSED.format(name=wanted))
    return wanted


def class_of_direction(scope: Scope) -> str:
    """THE ONE EXCEPTION to class_of_write: the class of a direction of the owner (aria_engine/directions.py).

    It is lower than the class of the chat it is noted in, so that her other sessions
    receive it. It holds for that one line and only for the callers the catalog names; the route
    also checks that he started the turn. PermissionError for every other caller.
    """
    rule = _catalog("direction")
    if scope.reader not in rule["noted_by"]:
        raise PermissionError(NOT_A_DIRECTION)
    return rule["class"]


def is_public_key(key: str) -> bool:
    """Whether this key names a counter the publisher must be able to read back."""
    return any(re.fullmatch(pattern, key) for pattern in _catalog("public_keys"))


def provenance(scope: Scope, sensitivity: str) -> dict[str, Any]:
    """The scope columns of a new memory: set from the caller the server verified, never from a body."""
    return {"owner_id": scope.owner_id, "sensitivity": sensitivity, "provenance": scope.reader,
            "origin_session_id": scope.session_id}


def readable(model: Any, reader: str):
    """THE filter: the rows of ``model`` this reader receives."""
    return model.sensitivity.in_(classes_for(reader))


def _hidden(reader: str) -> list[str]:
    """The classes a row can hold that this reader does not receive."""
    return [name for name in classes()
            if name not in classes_for(reader) and name not in _catalog("refused_at_write")]


def narrows(reader: str) -> bool:
    """Whether the filter can keep a row from this reader."""
    return bool(_hidden(reader))


def withheld_row(row: Any) -> dict[str, Any]:
    """What a read of one withheld row answers: the count by class, as a search does, and a sentence."""
    return {"withheld": {row.sensitivity: 1}, "message": WITHHELD.format(name=row.sensitivity)}


def is_withheld(row: Any, reader: str) -> bool:
    held = getattr(row, "sensitivity", None)
    return isinstance(held, str) and held not in classes_for(reader)


def inherited(row: Any, session_id: Any = None) -> dict[str, Any]:
    """The scope columns of a memory the server derives from ``row``: its owner and its class."""
    return {"owner_id": getattr(row, "owner_id", None) or _catalog("default_owner"),
            "sensitivity": stricter(getattr(row, "sensitivity", None)),
            "provenance": SERVER, "origin_session_id": session_id}


def filtered(statement: Any, model: Any, reader: str):
    """A vector search with THE filter. A reader that receives every class a row can hold gets the
    statement as it is: nothing is added to the index read (S-145)."""
    return statement.where(readable(model, reader)) if narrows(reader) else statement


async def withheld(db, model: Any, reader: str, *where) -> dict[str, int]:
    """How many rows matching ``where`` the filter keeps from this reader, by class. No read when none can be."""
    hidden = _hidden(reader)
    if not hidden:
        return {}
    counted = await db.execute(
        select(model.sensitivity, func.count()).where(model.sensitivity.in_(hidden), *where).group_by(model.sensitivity)
    )
    return {row[0]: int(row[1]) for row in counted.all()}


def add_counts(*counts: dict[str, int]) -> dict[str, int]:
    total: dict[str, int] = {}
    for part in counts:
        for name, number in part.items():
            total[name] = total.get(name, 0) + number
    return total


# The reader of the recall that runs now (memory_cache): set from the session of the turn.
_reader: contextvars.ContextVar[str] = contextvars.ContextVar("memory_reader", default=AGENT_WORK)


def current_reader() -> str:
    return _reader.get()


@contextlib.contextmanager
def reading_as(reader: str):
    token = _reader.set(reader)
    try:
        yield reader
    finally:
        _reader.reset(token)
