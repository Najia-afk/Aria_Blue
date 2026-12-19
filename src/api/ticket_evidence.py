"""Evidence of a ticket (S-222): the checks the server runs, the server's mark, similar tickets, the register.

The closed list of checks, their parameters, the close modes, the similarity threshold and the
limits are in the catalog (aria_engine/tickets/tickets.yaml). A check reads: it starts no
program, makes no request and calls no model. Each result is a new row (ticket_checks) and
writes the server's mark only; the agent's mark is read here and never changed (B-31, B-133).
Nothing in this module refuses a write of a ticket: it informs.
"""

import hashlib
import re
import unicodedata
import uuid
from datetime import datetime, timezone
from difflib import SequenceMatcher

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import load_only
from starlette.routing import Match, Mount

from aria_engine.tickets import catalog
from db.models import SchemaStep, Ticket, TicketCheck, TicketCriterion, TicketRegisterEntry
from routers.goals import _deliverable_problem, _memories_root

NOTHING_STORED = "Nothing was stored."
# Keys of the catalog: the occasions of a check, and the two ways a title matches the register.
ASKED, AT_CLOSE, DELIVERABLE = "asked", "close", "deliverable"
EXACT, CHANGED = "exact", "changed"
_SHOWN = ("id", "kind", "params", "criterion_id", "result", "evidence", "agent_mark", "occasion",
          "settled_for", "created_at")


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ── Titles: the normalised hash and how alike two are ────────────────────────

def normalised(title: str | None) -> str:
    """A title as it is compared: one case, one form of each character, words apart by one space."""
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", title or "").casefold()))


def idea_hash(title: str | None) -> str:
    """B-33: two titles name the same idea exactly when this hash is equal."""
    return hashlib.sha256(normalised(title).encode("utf-8")).hexdigest()


def _alike(one: str, other: str, at_least: float) -> float:
    """The share of two normalised titles that is the same; 0 where it is under the threshold."""
    if not one or not other:
        return 0.0
    both = SequenceMatcher(None, one, other, autojunk=False)
    if both.real_quick_ratio() < at_least or both.quick_ratio() < at_least:
        return 0.0
    share = both.ratio()
    return share if share >= at_least else 0.0


async def similar_tickets(db, title: str, kept_private: bool) -> list[dict]:
    """Tickets that are open, parked or rejected and whose title is like this one. A hint, never a refusal."""
    known = catalog.load_catalog()["similar"]
    query = select(Ticket).options(
        load_only(Ticket.ticket_id, Ticket.title, Ticket.kind, Ticket.state, Ticket.block_kind)
    ).where(Ticket.state.in_(known["states"]))
    if kept_private:
        query = query.where(Ticket.private.is_(False))
    rows = (await db.execute(query.order_by(Ticket.created_at.desc()).limit(catalog.limit("similar_scan")))).scalars().all()
    mine = normalised(title)
    scored = [(_alike(mine, normalised(row.title), known["threshold"]), row) for row in rows]
    best = sorted((pair for pair in scored if pair[0]), key=lambda pair: -pair[0])[:catalog.limit("similar_hints")]
    return [{"ticket_id": row.ticket_id, "title": row.title, "kind": row.kind, "state": row.state,
             "block_kind": row.block_kind, "alike": round(share, 2)} for share, row in best]


# ── The register (B-33) ──────────────────────────────────────────────────────

def register_entry(ticket: Ticket, actor, reason: str | None) -> TicketRegisterEntry:
    """The entry an operator's decision on a ticket makes. The callers let only the operator through."""
    return TicketRegisterEntry(
        id=uuid.uuid4(), ticket_id=ticket.id, ticket_ref=ticket.ticket_id, idea_hash=idea_hash(ticket.title),
        title=ticket.title, decision=ticket.state, reason=reason, decided_by=actor.name, key_class=actor.key,
        created_at=_now())


async def register_entries(db, kept_private: bool, most: int, offset: int = 0) -> list[TicketRegisterEntry]:
    """Entries of the register, newest first. B-47: one made on a private ticket is kept from an isolated agent."""
    query = select(TicketRegisterEntry)
    if kept_private:
        query = query.join(Ticket, Ticket.id == TicketRegisterEntry.ticket_id).where(Ticket.private.is_(False))
    return list((await db.execute(
        query.order_by(TicketRegisterEntry.created_at.desc()).limit(most).offset(offset))).scalars().all())


async def register_match(db, title: str, kept_private: bool = False) -> dict | None:
    """What the register holds on a title: an entry of the same hash (exact), else one that is alike (changed)."""
    known = catalog.load_catalog()
    rows = await register_entries(db, kept_private, catalog.limit("register_scan"))
    mine, same = normalised(title), idea_hash(title)
    entry, match = next((row for row in rows if row.idea_hash == same), None), EXACT
    if entry is None:
        scored = [(_alike(mine, normalised(row.title), known["similar"]["threshold"]), row) for row in rows]
        share, entry = max(scored, key=lambda pair: pair[0], default=(0.0, None))
        entry, match = (entry if share else None), CHANGED
    if entry is None:
        return None
    return {"match": match, "entry_id": str(entry.id), "ticket_id": entry.ticket_ref, "title": entry.title,
            "decision": entry.decision, "reason": entry.reason, "decided_by": entry.decided_by,
            "decided_at": entry.created_at.isoformat() if entry.created_at else None,
            "note": known["register"]["matches"][match]["label"]}


async def hints(db, title: str, kept_private: bool) -> dict:
    """What a caller is told about a title: the tickets like it and the register's entry on it."""
    return {"similar": await similar_tickets(db, title, kept_private), "register": await register_match(db, title, kept_private)}


# ── The checks (B-133, Z-29) ─────────────────────────────────────────────────

def _artifact(path: str):
    """(problem, file, size) of a path under aria_memories. A path that leaves it is refused, not checked."""
    problem, target, size = _deliverable_problem(path)
    root = _memories_root().resolve()
    if target is None or target == root or not target.is_relative_to(root):
        raise HTTPException(422, f"path {path!r} {problem or 'is outside aria_memories'}. {NOTHING_STORED}")
    return problem, target, size


async def _artifact_exists(params: dict, ticket, db, app) -> tuple[bool, str]:
    problem, _, size = _artifact(params["path"])
    return problem is None, f"{params['path']} {problem}" if problem else f"{params['path']} holds {size} bytes"


async def _artifact_contains(params: dict, ticket, db, app) -> tuple[bool, str]:
    problem, target, _ = _artifact(params["path"])
    if problem:
        return False, f"{params['path']} {problem}"
    most = catalog.limit("check_read_bytes")
    with target.open("rb") as file:
        found = params["text"] in file.read(most).decode("utf-8", "ignore")
    return found, f"{params['path']} {'holds' if found else 'does not hold'} the text (its first {most} bytes were read)"


async def _artifact_written_since(params: dict, ticket, db, app) -> tuple[bool, str]:
    problem, target, _ = _artifact(params["path"])
    if problem:
        return False, f"{params['path']} {problem}"
    written = datetime.fromtimestamp(target.stat().st_mtime, timezone.utc)
    after = ticket.created_at is None or written >= ticket.created_at
    return after, (f"{params['path']} was written at {written.isoformat(timespec='seconds')}, "
                   f"{'after' if after else 'before'} the ticket was made")


async def _api_route_served(params: dict, ticket, db, app) -> tuple[bool, str]:
    """Asks the application's own routing table, as a request would be routed; no request is made."""
    method, path = params["method"], params["path"]
    scope = {"type": "http", "method": method, "path": path, "root_path": "", "path_params": {}, "headers": [],
             "query_string": b""}
    found = {route.matches(scope)[0] for route in app.router.routes if not isinstance(route, Mount)}
    if Match.FULL in found:
        return True, f"The running API serves {method} {path}"
    if Match.PARTIAL in found:
        return False, f"The running API serves {path}, but not with {method}"
    return False, f"The running API declares no route for {method} {path}"


async def _schema_step_ran(params: dict, ticket, db, app) -> tuple[bool, str]:
    row = (await db.execute(
        select(SchemaStep.number, SchemaStep.outcome).where(SchemaStep.step == params["step"])
    )).first()
    if row is None:
        return False, f"The record of schema steps holds no step '{params['step']}'"
    return True, f"Schema step '{params['step']}' is number {row[0]} of the record ({row[1]})"


# What the server can run: exactly the checks of the catalog (a test holds the two lists equal).
_RUNNERS = {
    "artifact_exists": _artifact_exists,
    "artifact_contains": _artifact_contains,
    "artifact_written_since": _artifact_written_since,
    "api_route_served": _api_route_served,
    "schema_step_ran": _schema_step_ran,
}


def validated(kind: str, params: dict | None) -> dict:
    """The parameters of a check as the catalog declares them: every one, none more, each of its type (Z-29)."""
    known = catalog.load_catalog()
    if kind not in known["checks"] or kind not in _RUNNERS:
        raise HTTPException(422, (
            f"Unknown check '{kind}'. The checks: {', '.join(known['checks'])}. A new kind is proposed with "
            f"POST /tickets/checks/kinds. {NOTHING_STORED}"))
    declared, params, most = known["checks"][kind].get("params") or {}, params or {}, catalog.limit("check_param_chars")
    if set(params) != set(declared):
        raise HTTPException(422, f"Check '{kind}' takes exactly: {', '.join(declared) or 'no parameter'}. {NOTHING_STORED}")
    clean = {}
    for name, rule in declared.items():
        value = params[name].strip() if isinstance(params[name], str) else ""
        kind_of = known["check_param_types"][rule["type"]]
        fits = value and len(value) <= most and value.isprintable() \
            and (not rule.get("among") or value in rule["among"]) \
            and (not kind_of.get("pattern") or re.fullmatch(kind_of["pattern"], value))
        if not fits:
            raise HTTPException(422, (
                f"Parameter '{name}' of check '{kind}' is a {kind_of['label']}"
                f"{' (' + ', '.join(rule['among']) + ')' if rule.get('among') else ''} of at most {most} characters. "
                f"{NOTHING_STORED}"))
        clean[name] = value
    return clean


async def run_check(db, app, ticket: Ticket, actor, kind: str, params: dict | None, occasion: str,
                    criterion: TicketCriterion | None = None) -> TicketCheck:
    """Run one check and add its result as a new row. On a criterion its server's mark follows; the agent's is read."""
    clean = validated(kind, params)
    passed, found = await _RUNNERS[kind](clean, ticket, db, app)
    marks = catalog.load_catalog()["marks"]
    row = TicketCheck(
        id=uuid.uuid4(), ticket_id=ticket.id, criterion_id=criterion.id if criterion is not None else None,
        kind=kind, params=clean, result=marks["check_passed"] if passed else marks["check_failed"],
        evidence=found[:catalog.limit("check_evidence_chars")],
        agent_mark=bool((criterion if criterion is not None else ticket).met_by_agent), occasion=occasion,
        asked_by=actor.name, key_class=actor.key, session_id=actor.session, created_at=_now())
    db.add(row)
    if criterion is not None:
        criterion.verified, criterion.verified_at, criterion.evidence = row.result, row.created_at, row.evidence
    return row


def _same(row: TicketCheck) -> tuple:
    return (str(row.criterion_id) if row.criterion_id else None, row.kind, tuple(sorted((row.params or {}).items())))


async def latest_checks(db, ticket: Ticket, fresh=()) -> list[TicketCheck]:
    """The newest result of each check of a ticket (the same criterion, kind and parameters)."""
    stored = (await db.execute(
        select(TicketCheck).where(TicketCheck.ticket_id == ticket.id).order_by(TicketCheck.created_at.desc())
        .limit(catalog.limit("checks_read"))
    )).scalars().all()
    newest: dict = {}
    for row in [*fresh, *stored]:
        newest.setdefault(_same(row), row)
    return list(newest.values())


def server_mark(ticket: Ticket, latest) -> str | None:
    """The server's mark of a ticket, from the newest result of each of its checks; None where they say nothing.

    S-173: a ticket whose kind promises a proof (a change to the running system) and whose passed
    checks prove something else (a document) gets the mark the catalog gives that proof unproven.
    """
    known = catalog.load_catalog()
    marks, results = known["marks"], {row.result for row in latest}
    if marks["check_failed"] in results:
        return marks["check_failed"]
    needed = (known["kinds"].get(ticket.kind) or {}).get("evidence")
    proven = any(row.result == marks["check_passed"] and (known["checks"].get(row.kind) or {}).get("proves") == needed
                 for row in latest)
    unproven = (known["proofs"].get(needed) or {}).get("unproven")
    if unproven and not proven:
        return unproven
    return marks["check_passed"] if results else None


async def write_mark(db, ticket: Ticket, fresh=()) -> None:
    mark = server_mark(ticket, await latest_checks(db, ticket, fresh))
    if mark is not None:
        ticket.verified, ticket.verified_at = mark, _now()


async def checks_at_close(db, app, ticket: Ticket, actor, fresh=()) -> list[TicketCheck]:
    """Run the checks of a ticket again before its close is stored. It refuses nothing; ``fresh`` ran just now."""
    standing = [row for row in await latest_checks(db, ticket, fresh) if row not in fresh]
    standing = standing[:catalog.limit("checks_at_close")]
    criteria = {}
    if any(row.criterion_id for row in standing):
        criteria = {row.id: row for row in (await db.execute(
            select(TicketCriterion).where(TicketCriterion.ticket_id == ticket.id))).scalars().all()}
    rows = []
    for old in standing:
        try:
            rows.append(await run_check(db, app, ticket, actor, old.kind, old.params, AT_CLOSE, criteria.get(old.criterion_id)))
        except HTTPException:
            continue  # the catalog no longer lists this check, or no longer takes its parameters: it is not run
    return rows


def shown(row: TicketCheck) -> dict:
    whole = row.to_dict()
    return {name: whole[name] for name in _SHOWN}


def report(ticket: Ticket, rows) -> dict:
    """What the checks found, for the answer of the call that closes the ticket. Written by the server."""
    known = catalog.load_catalog()
    failed = sum(row.result == known["marks"]["check_failed"] for row in rows)
    if failed:
        note = f"{failed} of {len(rows)} checks failed. That is the server's mark, beside yours; the close is stored as you asked."
    elif rows:
        note = f"{len(rows)} of {len(rows)} checks passed."
    else:
        note = (f"No check is recorded on this ticket. POST /tickets/{ticket.ticket_id}/checks asks for one of: "
                f"{', '.join(known['checks'])}.")
    label = (known["marks"]["verified"]["values"].get(ticket.verified) or {}).get("label")
    if label and ticket.verified not in (known["marks"]["check_passed"], known["marks"]["check_failed"]):
        note += f" The server's mark is '{ticket.verified}': {label}. It is information; nothing is refused."
    return {"ran": len(rows), "passed": len(rows) - failed, "failed": failed, "verified": ticket.verified,
            "results": [shown(row) for row in rows], "note": note}


# ── Where the two marks disagree (B-31) ──────────────────────────────────────

async def settle(db, ticket: Ticket, actor, right: str, item=None) -> int:
    """Say who was right in the open disagreements of a ticket: her mark said met and a check failed.

    ``item``: the ticket for the checks of the ticket itself, a criterion for its own, None for all.
    """
    query = select(TicketCheck).where(
        TicketCheck.ticket_id == ticket.id, TicketCheck.agent_mark.is_(True), TicketCheck.settled_for.is_(None),
        TicketCheck.result == catalog.load_catalog()["marks"]["check_failed"])
    if item is ticket:
        query = query.where(TicketCheck.criterion_id.is_(None))
    elif item is not None:
        query = query.where(TicketCheck.criterion_id == item.id)
    rows = (await db.execute(query)).scalars().all()
    for row in rows:
        row.settled_for, row.settled_by, row.settled_at = right, actor.name, _now()
    return len(rows)
