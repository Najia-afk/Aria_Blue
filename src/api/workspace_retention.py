"""The clean-up of machine files under aria_memories/ (retention.files of the workspace catalog).

The hourly session clean-up of the API calls ``run``; an operator sees the same plan, and changes
nothing, with ``python cleanup_commands.py workspace-files``. The rules are those of
aria_models/workspace_files.py; this module adds what the database knows: the texts of the tickets,
the open experiments and the files marked "keep". Without that answer nothing is removed.
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import delete, select

from aria_engine.tickets import catalog
from aria_models import workspace, workspace_files

logger = logging.getLogger("aria.api.workspace_retention")

LOCK = "aria.cleanup.workspace_files"
_EXPERIMENTS = "experiments/experiments.jsonl"
_ENDED = ("completed", "complete", "failed", "cancelled", "canceled", "closed", "stopped", "archived", "rejected")
_NAMES_FILES = ("executor_result", "deliverable")


def experiments(root: Path) -> list[dict]:
    """The experiments of the skill's own file, each as its last line says: id, whether it is open, its text."""
    latest: dict = {}
    try:
        lines = (root / _EXPERIMENTS).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for line in lines:
        try:
            row = json.loads(line)
            latest[str(row["id"])] = row
        except (ValueError, KeyError, TypeError):
            continue
    return [{"id": name, "open": str(row.get("status")).lower() not in _ENDED, "text": json.dumps(row, ensure_ascii=False)}
            for name, row in latest.items()]


async def known(db, root: Path) -> dict:
    """What the records say: every ticket with its texts, the experiments, and the paths marked "keep"."""
    from db.models import (
        ArtifactIndex, Goal, Ticket, TicketCheck, TicketCriterion, TicketEvent, TicketQueueEntry,
    )

    async def rows(*columns, where=None):
        query = select(*columns)
        return (await db.execute(query if where is None else query.where(where))).all()

    texts = defaultdict(list)
    for ticket, text in await rows(TicketCriterion.ticket_id, TicketCriterion.criterion):
        texts[ticket].append(text)
    for ticket, paths, note in await rows(TicketQueueEntry.ticket_id, TicketQueueEntry.paths, TicketQueueEntry.note):
        texts[ticket] += [json.dumps(paths or []), note]
    handed_in = defaultdict(list)  # the files named as deliverable or result of a ticket, with their time
    for ticket, params, at, occasion in await rows(
            TicketCheck.ticket_id, TicketCheck.params, TicketCheck.created_at, TicketCheck.occasion):
        params = params or {}
        texts[ticket].append(json.dumps(params))
        if occasion == "deliverable" and params.get("path"):
            handed_in[ticket].append((at, params["path"]))
    for ticket, details, at in await rows(
            TicketEvent.ticket_id, TicketEvent.details, TicketEvent.created_at, where=TicketEvent.event.in_(_NAMES_FILES)):
        details = details or {}
        texts[ticket].append(json.dumps(details, default=str))
        handed_in[ticket] += [(at, path) for path in [details.get("path"), *(details.get("artifacts") or [])] if path]
    tickets, seen = [], set()
    for id_, ticket_id, title, description, details, state, completed in await rows(
            Ticket.id, Ticket.ticket_id, Ticket.title, Ticket.description, Ticket.details, Ticket.state, Ticket.completed_at):
        entry = catalog.state(state)
        seen.add(ticket_id)
        tickets.append({
            "ticket_id": ticket_id, "title": title or "", "open": bool(entry.get("open")), "done": bool(entry.get("met")),
            "completed_at": completed.isoformat() if completed else None,
            "paths": [path for _, path in sorted(handed_in[id_], key=lambda named: named[0])],
            "text": "\n".join(filter(None, [title, description, json.dumps(details or {}, default=str), *texts[id_]])),
        })
    # A goal whose ticket was not written (ticket_mirror counts them) still speaks for its files.
    for goal_id, title, description, status in await rows(Goal.goal_id, Goal.title, Goal.description, Goal.status):
        if goal_id not in seen:
            done = status == "completed"
            tickets.append({"ticket_id": goal_id, "title": title or "", "open": not done and status != "cancelled", "done": done,
                            "completed_at": None, "text": "\n".join(filter(None, [title, description]))})
    keep = [path for (path,) in await rows(ArtifactIndex.path, where=ArtifactIndex.mark == ArtifactIndex.KEEP)]
    return {"tickets": tickets, "experiments": await asyncio.to_thread(experiments, root), "keep": keep}


def names(state: dict) -> set[str]:
    """What the tickets and the open experiments name."""
    return workspace_files.names_in(
        [ticket["text"] for ticket in state["tickets"]] + [row["text"] for row in state["experiments"] if row["open"]])


async def run(sessions, act: bool, batch: int | None = None, now: datetime | None = None) -> dict:
    """List, and with ``act`` remove, at most ``batch`` files whose period is over and that nobody names."""
    from cleanup_commands import _lock
    from db.models import ArtifactIndex
    from routers import artifacts

    now, root = now or datetime.now(timezone.utc), artifacts._storage_root()
    batch = batch or workspace.value("retention", "files", "batch")
    due = await asyncio.to_thread(workspace_files.past_their_time, root, now)
    report = {"due": len(due), "named": 0, "files": [], "left_for_later": 0}
    if not due:
        return {**report, **({"removed": 0} if act else {})}
    async with sessions() as db:
        if act and not (await _lock(db, LOCK)):
            return {**report, "lock_was_held": True}
        state = await known(db, root)
        free = workspace_files.unnamed(due, names(state), set(state["keep"]))
        report.update(named=len(due) - len(free), files=free[:batch], left_for_later=max(0, len(free) - batch))
        if not act:
            return report
        gone = await asyncio.to_thread(workspace_files.remove, root, report["files"], now)
        if gone:
            await db.execute(delete(ArtifactIndex).where(ArtifactIndex.path.in_([file["path"] for file in gone])))
        await db.commit()
    for file in gone:
        logger.info("Removed %s (%s, %d bytes, since %s)", file["path"], file["kind"], file["bytes"], file["since"][:10])
    if gone:
        logger.info("Workspace clean-up: %d files removed (%s), %d kept because a ticket or an experiment names them",
                    len(gone), ", ".join(f"{kind} {count}" for kind, count in Counter(f["kind"] for f in gone).items()),
                    report["named"])
    return {**report, "files": gone, "removed": len(gone)}


def lines(report: dict) -> list[str]:
    """The report of the operator's command."""
    kinds = Counter(file["kind"] for file in report["files"])
    size = sum(file["bytes"] for file in report["files"])
    shown = [f"  {file['path']} ({file['kind']}, since {file['since'][:10]})" for file in report["files"][:20]]
    more = [f"  … and {len(report['files']) - 20} more"] if len(report["files"]) > 20 else []
    return [
        f"past their time: {report['due']} files; left because a ticket, an open experiment or a mark names them: {report['named']}",
        f"{'removed' if 'removed' in report else 'a run with --yes removes'}: {len(report['files'])} files, {size} bytes "
        f"({', '.join(f'{kind} {count}' for kind, count in kinds.items()) or 'none'})",
        *shown, *more, f"left for the next run: {report['left_for_later']}",
    ]
