"""The analysis of a ticket: what a reader needs to decide on it, checked against the catalog (``analysis`` of tickets.yaml).

It is kept in ``details.analysis`` of the ticket. The "must" items of its scope are the criteria of the ticket and are
stored as those, never here. ``checked`` takes what a caller sent and returns what is stored, or says in plain words
what is wrong. Nothing here judges whether an analysis is good: "unknown" is an answer.
"""
import re
from difflib import SequenceMatcher
from typing import Any
from urllib.parse import urlsplit

from aria_engine.tickets import catalog, checklist

KEY = "analysis"
OUTDATED, NOT_NEEDED = "outdated", "not_needed"  # keys the server and the caller set beside the sections
_COUNTER = re.compile(r"(?im)^\W*stalled cycles\s*:.*$")


class Refused(ValueError):
    """Why an analysis is not stored, in words for the one who sent it."""


def known() -> dict[str, Any]:
    return catalog.load_catalog()[KEY]


def of(ticket) -> dict | None:
    """The analysis a ticket holds, or None."""
    held = (ticket.details or {}).get(KEY)
    return held if isinstance(held, dict) else None


def sections() -> list[str]:
    """The sections a caller can send, "must" apart."""
    return [*known()["scope"], *known()["lists"], "risks", "references", "swot", *known()["rated"]]


# ── One value ────────────────────────────────────────────────────────────────

def text(value: Any, where: str) -> str:
    most = catalog.limit("analysis_text_chars")
    if not isinstance(value, str) or not value.strip():
        raise Refused(f"{where} is a short text.")
    value = checklist.one_line(value)
    if len(value) > most:
        raise Refused(f"{where} holds {len(value)} characters; the most is {most}.")
    return value


def items(value: Any, where: str, limit_name: str = "analysis_items") -> list:
    most = catalog.limit(limit_name)
    if not isinstance(value, list):
        raise Refused(f"{where} is a list.")
    if len(value) > most:
        raise Refused(f"{where} holds {len(value)} entries; the most is {most}. Keep what matters for the decision.")
    return value


def fields(value: Any, where: str, required: set, optional: set) -> dict:
    """An entry with exactly the fields it can have; a field sent empty counts as not sent."""
    if not isinstance(value, dict):
        raise Refused(f"{where} has the fields: {', '.join(sorted(required | optional))}.")
    value = {name: held for name, held in value.items() if held not in (None, "")}
    if strange := sorted(set(value) - required - optional):
        raise Refused(f"{where} has no field {', '.join(strange)}. Its fields: {', '.join(sorted(required | optional))}.")
    if missing := sorted(required - set(value)):
        raise Refused(f"{where} lacks {', '.join(missing)}.")
    return value


def level(value: Any, where: str) -> str:
    levels = known()["levels"]
    if not isinstance(value, str) or value.strip().lower() not in levels:
        raise Refused(f"{where} is one of: {', '.join(levels)}.")
    return value.strip().lower()


def web_address(value: Any, where: str) -> str:
    """An http(s) address with a host. No other scheme passes, and none with a user name in it."""
    most = catalog.limit("analysis_url_chars")
    value = value.strip() if isinstance(value, str) else ""
    try:
        parts = urlsplit(value)
        good = parts.scheme in ("http", "https") and parts.hostname and "@" not in parts.netloc
    except ValueError:
        good = False
    if not good or len(value) > most or not value.isprintable() or re.search(r"[\s\\<>\"]", value):
        raise Refused(f"{where} is a full http or https address of at most {most} characters.")
    return value


# ── The whole ────────────────────────────────────────────────────────────────

def _risk(value: Any, where: str) -> dict:
    value = fields(value, where, {"risk", "likelihood", "impact"}, {"response"})
    return {"risk": text(value["risk"], f"{where}.risk"), "likelihood": level(value["likelihood"], f"{where}.likelihood"),
            "impact": level(value["impact"], f"{where}.impact"),
            **({"response": text(value["response"], f"{where}.response")} if "response" in value else {})}


def _reference(value: Any, where: str) -> dict:
    value = fields(value, where, {"title"}, {"url", "artifact", "ticket", "why"})
    places = [name for name in ("url", "artifact", "ticket") if name in value]
    if len(places) != 1:
        raise Refused(f"{where} names one place: url (http or https), artifact (a path under aria_memories) or ticket (an id).")
    place = places[0]
    at = web_address(value[place], f"{where}.url") if place == "url" else text(value[place], f"{where}.{place}")
    return {"title": text(value["title"], f"{where}.title"), place: at,
            **({"why": text(value["why"], f"{where}.why")} if "why" in value else {})}


def _swot(value: Any) -> dict:
    parts = known()["swot"]
    value = fields(value, "swot", set(), set(parts))
    return {part: [text(item, f"swot.{part}[{at}]") for at, item in enumerate(items(value[part], f"swot.{part}"), 1)]
            for part in parts if value.get(part)}


def checked(sent: dict[str, Any]) -> dict[str, Any]:
    """The sections of ``sent`` as they are stored. A section sent empty is there, empty: it is to be removed."""
    found: dict[str, Any] = {}
    for name in (*known()["scope"], *known()["lists"]):
        if sent.get(name) is not None:
            found[name] = [text(item, f"{name}[{at}]") for at, item in enumerate(items(sent[name], name), 1)]
    if sent.get("risks") is not None:
        found["risks"] = [_risk(item, f"risks[{at}]") for at, item in enumerate(items(sent["risks"], "risks"), 1)]
    if sent.get("references") is not None:
        listed = items(sent["references"], "references", "analysis_references")
        found["references"] = [_reference(item, f"references[{at}]") for at, item in enumerate(listed, 1)]
    if sent.get("swot") is not None:
        found["swot"] = _swot(sent["swot"])
    found.update({name: level(sent[name], name) for name in known()["rated"] if sent.get(name) is not None})
    return found


def merged(held: dict | None, new: dict[str, Any]) -> dict[str, Any]:
    """The analysis after a change: a section that was sent replaces the one held, an empty one removes it."""
    whole = {**{name: value for name, value in (held or {}).items() if name not in (OUTDATED, NOT_NEEDED)}, **new}
    return {name: value for name, value in whole.items() if value not in (None, [], {}, "")}


# ── When a ticket is to be looked at ─────────────────────────────────────────

def hint(kind: str, description: str | None, criteria: list) -> dict[str, str]:
    """The offer in the answer of a creation, for work that says nowhere when it is done. An offer: nothing waits for it."""
    if criteria or checklist.lines(description) or kind not in catalog.kinds_worded_as(catalog.load_catalog()["default_kind"]):
        return {}
    return {"analysis_hint": known()["hint"]}


def _words(description: str | None) -> list[str]:
    return re.findall(r"\w+", _COUNTER.sub("", checklist.without_criteria(description)).casefold())[:catalog.limit("analysis_words_compared")]


def note_new_text(ticket, before: str | None) -> None:
    """Mark the analysis of a ticket outdated when its text says something else now. Ticks and small edits do not count."""
    held = of(ticket)
    if not held or held.get(OUTDATED) or held.get(NOT_NEEDED):
        return
    if SequenceMatcher(None, _words(before), _words(ticket.description), autojunk=False).ratio() < known()["same_text"]:
        ticket.details = {**ticket.details, KEY: {**held, OUTDATED: True}}
