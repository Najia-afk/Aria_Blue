"""
Results API — the few documents a person should read, and nothing else.

GET /results lists finished results, newest first: one document for each ticket that is done
(result.md of its folder, else the newest file named as its deliverable), the letters and the news
that name their source. What counts is declared in `artifacts.results` of the workspace catalog.
Logs and working notes are never listed. Read-only; the document itself is read with
GET /artifacts/{category}/{filename}.
"""
import asyncio
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import ticket_evidence as evidence
import workspace_history
from aria_engine.tickets import catalog
from aria_models import workspace as workspace_catalog
from aria_models import workspace_files
from db.models import Ticket, TicketCheck, TicketEvent
from deps import get_db
from routers import artifacts
from routers.tickets import _private_kept_from

router = APIRouter(tags=["Results"])

_RESULTS = workspace_catalog.value("artifacts", "results")
TICKET = "ticket"
KINDS = (TICKET, *(entry["kind"] for entry in _RESULTS["documents"]))
_TICKETS_READ = 300        # done tickets looked at, the newest first
_HEAD_BYTES = 8000         # what is read of a document for its title and its sentence
_SENTENCE_CHARS = 220
_ADDRESS = re.compile(r"https://[^\s)>\]]+\.[^\s)>\]]+")


def _when(seconds: float) -> datetime:
    return datetime.fromtimestamp(seconds, tz=timezone.utc)


def _head(root: Path, path: str) -> str:
    with (root / path).open("rb") as file:
        return file.read(_HEAD_BYTES).decode("utf-8", "replace")


def title_and_sentence(text: str) -> tuple[str | None, str | None]:
    """The first heading of a document and the first sentence of its prose, as plain text."""
    text = re.sub(r"\A---\n.*?\n---\n", "", text.replace("\r\n", "\n"), flags=re.S)
    text = re.sub(r"^```.*?(?:^```|\Z)", "", text, flags=re.S | re.M)
    title, prose, listed = None, [], None
    for raw in text.split("\n"):
        line = raw.strip()
        if title is None and (heading := re.match(r"#{1,3}\s+(.+)", line)):
            title = _plain(heading[1])
            continue
        data = re.match(r"\**[\w /-]{1,30}:\**\s|\**[\w /-]{1,30}\**:\s", line)  # **Date:** ..., Ticket: ...
        if not line or line[0] in "#|<>" or re.fullmatch(r"[-*_=\s]+", line) or data:
            if prose and not prose[-1].endswith(":"):  # "What was done:" says nothing by itself
                break
            prose = []
            continue
        if item := re.match(r"(?:[-*+]|\d+[.)])\s+(.+)", line):
            if prose and not prose[-1].endswith(":"):
                break
            prose = []
            listed = listed or item[1]
            continue
        prose.append(line)
    said = _plain(" ".join(prose) or listed or "")
    sentence = re.match(r".{15,}?[.!?](?=\s|$)", said)
    said = sentence[0] if sentence else said
    if len(said) > _SENTENCE_CHARS:
        said = said[:_SENTENCE_CHARS].rpartition(" ")[0] + " …"
    return title, said or None


def _plain(text: str) -> str:
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(\*{1,3})(?=\S)([^*]+)\1", r"\2", text.replace("`", ""))
    text = re.sub(r"(?<!\w)_([^_]+)_(?!\w)", r"\1", text)
    return re.sub(r"\s+", " ", re.sub(r"^\[[ xX]\]\s+", "", text)).strip(" #")


def _readable(root: Path, path: str) -> tuple[str, float] | None:
    """(path, mtime) of a document a person can read, followed to where it was moved; None for anything else."""
    path = str(path).strip().removeprefix("aria_memories/").strip("/")
    if not workspace_files.is_plain_file(root, path):
        moved = workspace_files.moved_to(root, path)
        path = moved["to"] if moved else ""
    if (not workspace_files.is_plain_file(root, path) or path.split("/")[0] in _RESULTS["not_from"] or "/" not in path
            or not path.lower().endswith(tuple(_RESULTS["extensions"])) or workspace_files.machine_kind(path)):
        return None
    info = (root / path).stat()
    return (path, info.st_mtime) if info.st_size else None


def _documents(root: Path) -> list[dict]:
    """The results without a ticket: letters and news. News without the address it rests on is left out."""
    found = []
    for path, info in workspace_files.walk(root):
        entry = next((entry for entry in _RESULTS["documents"] if workspace_files.matches(path, [entry["pattern"]])), None)
        if entry is None or not info.st_size:
            continue
        if entry.get("needs_address") and not _ADDRESS.search((root / path).read_text("utf-8", "replace")):
            continue
        found.append({"kind": entry["kind"], "path": path, "mtime": info.st_mtime, "date": _when(info.st_mtime)})
    return found


async def _of_tickets(db: AsyncSession, root: Path, kept_private: bool) -> list[dict]:
    """One document for each ticket that is done and has one."""
    met = [name for name, state in catalog.load_catalog()["states"].items() if state.get("met")]
    query = select(Ticket).where(Ticket.state.in_(met)).order_by(Ticket.completed_at.desc().nulls_last()).limit(_TICKETS_READ)
    if kept_private:
        query = query.where(Ticket.private.is_(False))
    tickets = (await db.execute(query)).scalars().all()
    ids, named = [ticket.id for ticket in tickets], defaultdict(list)
    if ids:
        checks = select(TicketCheck.ticket_id, TicketCheck.created_at, TicketCheck.asked_by, TicketCheck.params).where(
            TicketCheck.ticket_id.in_(ids), TicketCheck.occasion == evidence.DELIVERABLE)
        for ticket, at, agent, params in (await db.execute(checks)).all():
            named[ticket].append((at, agent, [(params or {}).get("path")]))
        events = select(TicketEvent.ticket_id, TicketEvent.created_at, TicketEvent.details).where(
            TicketEvent.ticket_id.in_(ids), TicketEvent.event.in_(("deliverable", "executor_result")))
        for ticket, at, details in (await db.execute(events)).all():
            details = details or {}
            paths = [details["path"]] if details.get("path") else list(reversed(details.get("artifacts") or []))
            named[ticket].append((at, details.get("agent"), paths))
    return await asyncio.to_thread(_choose, root, tickets, named)


def _choose(root: Path, tickets: list, named: dict) -> list[dict]:
    folders, found = workspace_files.ticket_folders(root), []
    every = [ticket.ticket_id for ticket in tickets]
    for ticket in tickets:
        claims = sorted(named[ticket.id], key=lambda claim: claim[0], reverse=True)
        own = workspace_files.ticket_folder(ticket.ticket_id, ticket.title, folders, every)
        document = _readable(root, f"{workspace_files.TICKETS}/{own}/{_RESULTS['file']}")
        agent = next((agent for _, agent, _ in claims if agent), None)
        if document is None:
            for _, by, paths in claims:
                document = next(filter(None, (_readable(root, path) for path in paths if path)), None)
                if document:
                    agent = by or agent
                    break
        if document is None:
            continue
        found.append({
            "kind": TICKET, "path": document[0], "mtime": document[1], "date": ticket.completed_at or _when(document[1]),
            "ticket_id": ticket.ticket_id, "ticket_title": ticket.title, "agent": agent or ticket.met_by or ticket.assigned_to,
        })
    return found


@router.get("/results")
async def list_results(
    request: Request,
    kind: str | None = Query(None, description=f"One of: {', '.join(KINDS)}. Without it, every kind."),
    limit: int = Query(_RESULTS["default_limit"], ge=1, le=_RESULTS["max_limit"]),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """Finished results, newest first: title, one sentence, ticket, agent and date of each.

    ``version`` changes when the document was written again. ``path`` is read with GET /artifacts/<path>.
    """
    if kind is not None and kind not in KINDS:
        raise HTTPException(422, f"kind is one of: {', '.join(KINDS)}")
    root = artifacts._storage_root()
    rows = await _of_tickets(db, root, await _private_kept_from(request, db)) if kind in (None, TICKET) else []
    if kind != TICKET:
        taken = {row["path"] for row in rows}
        rows += [row for row in await asyncio.to_thread(_documents, root)
                 if kind in (None, row["kind"]) and row["path"] not in taken]
    rows.sort(key=lambda row: (row["date"], row["path"]), reverse=True)
    page = rows[offset:offset + limit]

    def described() -> list[dict]:
        authors = workspace_history.last_authors(root, [row["path"] for row in page if not row.get("agent")])
        shown = []
        for row in page:
            title, sentence = title_and_sentence(_head(root, row["path"]))
            shown.append({
                "kind": row["kind"], "path": row["path"], "title": title or row.get("ticket_title") or Path(row["path"]).stem,
                "summary": sentence, "ticket_id": row.get("ticket_id"), "ticket_title": row.get("ticket_title"),
                "agent": row.get("agent") or authors.get(row["path"]), "date": row["date"].isoformat(),
                "version": int(row["mtime"]),
            })
        return shown

    return {"items": await asyncio.to_thread(described), "total": len(rows), "limit": limit, "offset": offset, "kinds": list(KINDS)}
