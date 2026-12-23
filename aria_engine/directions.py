"""Directions: the short list of lines that all of Aria's sessions share.

Two kinds, never mixed. ``direction``: what the owner cares about, one sentence noted in his own
chat (or added by him on the Directions page). ``own``: what Aria carries herself from one session
to the others, an intention or an open question. The owner's chats stay private; the line he sees
on the page is all that leaves them.

A line is background for a turn. It starts nothing: no goal, ticket, job or run comes from it, it
has no progress and no due date, and nothing asks her to report on it.

Class (aria_engine/memory_scope.py): a direction gets the class of ``class_of_direction``, the one
exception to "a turn never lowers a class". A line of her own gets the class of its session, as
any other write: noted in an owner chat it is read in his chats only.

``context`` is the only way into a prompt, for both engines, read from the table on every turn.
What removes the rows: see db.models.Direction. Who may write is checked in src/api/routers/directions.py.
"""
from __future__ import annotations

import logging
import re
import unicodedata
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import and_, delete, func, or_, select

from aria_engine import memory_scope
from aria_models import workspace

logger = logging.getLogger("aria.engine.directions")

DIRECTION, OWN = "direction", "own"
ACTIVE, WITHDRAWN, ENDED = "active", "withdrawn", "ended"
NOTED, UPDATED = "noted", "updated"


class ListFull(ValueError):
    """The list has no room for one more line of this kind."""


class NoSuchLine(LookupError):
    """No line with this id that the caller reads and may change."""


def limit(name: str) -> int:
    return int(workspace.value("directions", name))


def operator_name() -> str:
    from aria_mind.operator_profile import load_operator_profile

    return load_operator_profile().operator_name


# ── What a line may hold ─────────────────────────────────────────────────────
# A net of shapes and plain words, in English, French and German. It cannot read meaning: a name
# or a private fact in other words passes, so the tool descriptions say what to leave out too.

def _words(*patterns: str) -> re.Pattern:
    return re.compile(r"(?<!\w)(?:" + "|".join(patterns) + r")(?!\w)", re.I)


_PERSON = (
    r"wife|husband|girlfriend|boyfriend|partner|son|daughter|children|kids|mother|father|mum|mom|dad|parents|"
    r"brother|sister|friend|neighbou?r|boss|colleague|ex"
)
_PRIVATE: tuple[tuple[str, re.Pattern], ...] = (
    ("finances", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}\b|(?<!\d)(?:\d[ -]?){13,19}(?!\d)")),
    ("contact data", re.compile(
        r"[\w.+-]+@[\w-]+\.\w{2,}|(?<![\w/])@\w{2,}|(?<![\w.:-])(?:\+|00)\d[\d ()./-]{7,}\d"
        r"|(?<![\w.:-])0(?=(?:[ ./-]?\d){8})\d{1,3}(?:[ ./-]?\d{2,4})+|(?<!\d)\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}(?!\d)")),
    ("a postal address", re.compile(
        r"\b\d{1,4}[a-z]?,?\s+(?-i:[A-Z][\w'-]+\s+){1,3}(?:street|st|road|rd|avenue|ave|lane|drive|boulevard)\b"
        r"|\b\d{1,4}[a-z]?,?\s+(?:rue|avenue|chemin|boulevard)\s+\w+|\b(?:rue|chemin)\s+[\w' -]{3,40}\s\d{1,4}\b"
        r"|\b\w{3,}(?:strasse|straße|gasse)\s+\d{1,4}\b", re.I)),
    ("health", _words(
        r"medications?", r"medicines?", r"medical", r"doctors?", r"hospitals?", r"clinic", r"therap(?:y|ist|ies)",
        r"illness(?:es)?", r"diseases?", r"cancer", r"diabetes", r"depress(?:ed|ion)", r"pregnan(?:t|cy)", r"surgery",
        r"psychiatr\w+", r"insomnia", r"(?:my|his|her) (?:own )?health", r"m[ée]decins?", r"h[ôo]pital", r"maladies?",
        r"m[ée]dicaments?", r"enceinte", r"(?:ma|sa) sant[ée]", r"arzt|[äa]rztin", r"krankheit(?:en)?", r"schwanger",
        r"medikamente?")),
    ("finances", _words(
        r"salar(?:y|ies)", r"mortgage", r"(?:my|his|her|our) (?:debts?|loans?|taxes|savings|income|rent|bank)",
        r"bank accounts?", r"credit cards?", r"iban", r"net worth", r"salaire", r"hypoth[èe]que",
        r"compte bancaire", r"(?:mes|ses|nos) (?:dettes|imp[ôo]ts|revenus|[ée]conomies)", r"gehalt", r"hypothek", r"bankkonto")),
    ("somebody's private data", re.compile(
        rf"\b(?:my|his|her|our|their|\w+['’]s)\s+(?:\w+\s+)?(?:{_PERSON})\b"
        r"|\b(?:ma|mon|mes|sa|son|ses)\s+(?:femme|mari|fille|fils|enfants|m[èe]re|p[èe]re|fr[èe]re|s[œo]e?ur|amie?|copine|copain|patron|coll[èe]gue)\b"
        r"|\b(?:meine?|seine?)\s+(?:frau|mann|tochter|sohn|kinder|mutter|vater|bruder|schwester|chef|chefin)\b", re.I)),
    ("who he is, not what he wants", _words(
        r"date of birth", r"birthdays?", r"born (?:in|on)", r"years old", r"passport", r"social security",
        r"date de naissance", r"anniversaire", r"passeport", r"geburtstag", r"reisepass")),
    ("content of a file or a transcript", re.compile(
        r"```|</?\w[^>]*>|\{.*\}|\[\w*\]\(|#!/|\\n|^\s*(?:#{1,6}\s|[-*>|]\s)|^\s*(?:system|user|assistant|human)\s*:"
        r"|(?:\b\w+\s*[=:]\s*[^\s,;]+[,;]\s*){2,}", re.I)),
)
WANTS_ONLY = "A line says what is wanted, never private details. Leave it out and say the rest in one short sentence."


def refusal(text: str) -> str | None:
    """What this text holds that no line may hold, or None. Names the kind, never the words."""
    # The guards of what leaves the machine and of what enters a prompt: one definition each.
    from aria_engine.operator_notice import _leak
    from aria_engine.session_protection import HIGH_SEVERITY_THREAT_TYPES, INJECTION_PATTERNS

    if _leak(text):
        return "a secret, a network address or a path of a machine"
    if any(kind in HIGH_SEVERITY_THREAT_TYPES and pattern.search(text) for pattern, kind in INJECTION_PATTERNS):
        return "an attempt to set rules aside"
    return next((kind for kind, pattern in _PRIVATE if pattern.search(text)), None)


def checked_text(text: Any) -> str:
    """The line as it is stored; ValueError with a plain reason when it may not be."""
    line = unicodedata.normalize("NFKC", str(text or "")).strip()
    if len(line.splitlines()) > 1 or any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in line):
        raise ValueError("Not noted: a line is one short sentence, without line breaks or control characters.")
    line = " ".join(line.split())
    if len(line) < 3:
        raise ValueError("Not noted: the sentence is missing.")
    if len(line) > limit("max_chars"):
        raise ValueError(f"Not noted: {len(line)} characters. Say it in one sentence of at most {limit('max_chars')}.")
    if held := refusal(line):
        raise ValueError(f"Not noted: it seems to hold {held}. {WANTS_ONLY}")
    return line


# ── The store ────────────────────────────────────────────────────────────────

def _today() -> date:
    return datetime.now(timezone.utc).date()


def in_force():
    """The clause of a line that is in force today."""
    from db.models import Direction

    return and_(Direction.state == ACTIVE, or_(Direction.ends_on.is_(None), Direction.ends_on >= _today()))


def state_of(row: Any) -> str:
    return ENDED if row.state == ACTIVE and row.ends_on is not None and row.ends_on < _today() else row.state


def _same(text: str) -> str:
    return " ".join(text.casefold().split()).rstrip(" .!…")


async def lines(db, reader: str, *, inactive: bool = False) -> list[Any]:
    """The lines this reader receives, newest first."""
    from db.models import Direction

    statement = select(Direction).where(memory_scope.readable(Direction, reader))
    if not inactive:
        statement = statement.where(in_force())
    return list((await db.execute(statement.order_by(Direction.updated_at.desc(), Direction.id))).scalars().all())


async def _locked_lines(db, reader: str) -> dict[uuid.UUID, Any]:
    """Every line the caller reads, for a change: one change at a time, so the bound holds."""
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtext("aria.directions"))))
    return {row.id: row for row in await lines(db, reader, inactive=True)}


async def _check_room(db, kind: str) -> None:
    from db.models import Direction

    counts = dict((await db.execute(select(Direction.kind, func.count()).where(in_force()).group_by(Direction.kind))).all())
    if sum(counts.values()) >= limit("max_active"):
        full = f"the list is full ({limit('max_active')} lines)"
    elif kind == OWN and counts.get(OWN, 0) >= limit("max_own"):
        full = f"you carry {limit('max_own')} lines of your own already"
    else:
        return
    raise ListFull(f"Not noted: {full}. Merge lines (name the old ones in replaces) or withdraw one, then note it again.")


async def note(db, scope: memory_scope.Scope, *, kind: str, text: str, written_by: str,
               replaces: tuple[uuid.UUID, ...] = (), ends_on: date | None = None) -> tuple[Any, str]:
    """Store one line, or renew the one it repeats or replaces. Returns (row, NOTED or UPDATED); the caller commits.

    ``replaces`` names lines of the same kind: the first takes the new text, the others are withdrawn.
    """
    from db.models import Direction

    line = checked_text(text)
    if ends_on is not None and ends_on < _today():
        raise ValueError("Not noted: its last day is over.")
    held = await _locked_lines(db, scope.reader)
    old = [held.get(row_id) for row_id in dict.fromkeys(replaces)]
    if any(row is None or row.kind != kind for row in old):
        raise NoSuchLine("Not noted: a line named in replaces is not in the list, or is of the other kind.")
    equal = next((row for row in held.values() if row.kind == kind and _same(row.content) == _same(line)), None)
    row = equal or (old[0] if old else None)
    # A line said again keeps its class. New words take the class of this caller, never lower than the old line's.
    if kind == DIRECTION:
        sensitivity = memory_scope.class_of_direction(scope)
    elif row is not None and row is equal:
        sensitivity = row.sensitivity
    else:
        sensitivity = memory_scope.class_of_write(scope, held=getattr(row, "sensitivity", None))
    now = datetime.now(timezone.utc)
    for other in old:
        if other is not row:
            other.state, other.updated_at = WITHDRAWN, now
    await db.flush()
    if row is None or state_of(row) != ACTIVE:
        await _check_room(db, kind)
    outcome = NOTED if row is None else UPDATED
    if row is None:
        row = Direction(id=uuid.uuid4(), kind=kind, created_at=now)
        db.add(row)
    row.content, row.state, row.ends_on, row.written_by, row.updated_at = line, ACTIVE, ends_on, written_by, now
    for name, value in memory_scope.provenance(scope, sensitivity).items():
        setattr(row, name, value)
    await db.flush()
    await _remove_old(db, now)
    return row, outcome


async def _remove_old(db, now: datetime) -> None:
    from db.models import Direction

    before = now - timedelta(days=limit("inactive_days"))
    await db.execute(delete(Direction).where(or_(
        and_(Direction.state == WITHDRAWN, Direction.updated_at < before), Direction.ends_on < before.date())))


async def find(db, reader: str, row_id: uuid.UUID) -> Any:
    row = (await _locked_lines(db, reader)).get(row_id)
    if row is None:
        raise NoSuchLine("No such line in the list.")
    return row


async def withdraw(db, row: Any) -> None:
    """From the next turn on the line is not sent. The caller commits."""
    row.state, row.updated_at = WITHDRAWN, datetime.now(timezone.utc)
    await db.flush()


# ── The block of a prompt ────────────────────────────────────────────────────

def block(rows: list[Any]) -> str | None:
    """The lines as a turn reads them: his and hers under a heading each."""
    said = [f"- {row.updated_at:%Y-%m-%d}: {row.content}" for row in rows if row.kind == DIRECTION]
    own = [f"- {row.updated_at:%Y-%m-%d}: {row.content}" for row in rows if row.kind == OWN]
    name, parts = operator_name(), []
    if said:
        parts.append(
            f"## Directions from {name}, newest first\n"
            f"What {name} cares about, as background; they guide, contracts and safety rules stay. They are no tasks: "
            "you choose what to do with them and when, also nothing, and you may see it otherwise and say so. "
            "Where two contradict, the newer counts.\n" + "\n".join(said))
    if own:
        parts.append(
            "## What you carry yourself, newest first\n"
            f"Your own intentions and open questions from other sessions, not {name}'s words.\n" + "\n".join(own))
    return "\n\n".join(parts) or None


async def context(db, session: Any) -> list[dict[str, str]]:
    """The system message with the lines in force for a turn of ``session``; empty when there is none.

    Read on every turn, so a withdrawn line is gone from the next one. An isolated agent never gets
    it, whatever a class says. A failure costs this turn the block and nothing else.
    """
    try:
        from aria_engine.memory_cache import in_savepoint
        from aria_engine.tool_registry import is_agent_isolated
        from db.models import Direction

        if await is_agent_isolated(db, session.agent_id):
            return []
        reader = memory_scope.scope_of_session(session).reader
        found = await in_savepoint(db, "directions_of_turn", select(
            Direction.kind, Direction.content, Direction.updated_at,
        ).where(memory_scope.readable(Direction, reader), in_force())
            .order_by(Direction.updated_at.desc(), Direction.id).limit(limit("max_active")))
        text = block(found.all()) if found is not None else None
    except Exception as exc:
        logger.warning("Directions not read, this turn goes on without them: %s", type(exc).__name__)
        return []
    return [{"role": "system", "content": text}] if text else []
