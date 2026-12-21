"""Operator command (S-155): mark a selection of semantic memories as superseded by one correction.

Which memories are meant is instance data. It is given on the command line; this repository names
none. Without ``--apply`` the command is a dry run: it prints how many memories the selection holds
and how many of them carry a mark already, and it writes nothing.

Run where the API runs (its directory and its environment):

    python -m mark_superseded --contains "words of the memory" [--contains ...] [--category C]
                              [--source S] [--ids-file FILE] [--reason TEXT]
                              [--apply --correction "the text that replaces them"]

A memory is selected when its text holds every ``--contains`` value (case does not count), has the
category and the source asked and, with ``--ids-file`` (one id per line), is one of those rows.
With ``--apply`` the correction is stored once as a semantic memory, so a search finds it, and every
selected memory without a mark gets ``superseded_by``. Nothing is deleted and no text is changed; a
memory that carries a mark is left as it is. Recall caches its answers for two minutes: a turn that
starts within that time can still get a memory marked here.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

OPERATOR = "operator"
# This command is not a request, so it carries no test marker for the store to refuse.
_NO_REQUEST = SimpleNamespace(headers={})


def arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m mark_superseded", description=__doc__.split("\n\n")[0])
    parser.add_argument("--contains", action="append", default=[], metavar="TEXT",
                        help="text the memory holds; repeat it and every value must be there")
    parser.add_argument("--category", help="category of the memories")
    parser.add_argument("--source", help="source of the memories")
    parser.add_argument("--ids-file", type=Path, help="file with one memory id per line")
    parser.add_argument("--correction", help="the text that replaces the selected memories")
    parser.add_argument("--reason", help="why they are no longer valid; kept with every mark")
    parser.add_argument("--marked-by", default=OPERATOR, help=f"who puts the mark (default: {OPERATOR})")
    parser.add_argument("--apply", action="store_true", help="write; without it nothing is written")
    args = parser.parse_args(argv)
    if not (args.contains or args.category or args.source or args.ids_file):
        parser.error("nothing is selected: give --contains, --category, --source or --ids-file")
    if args.apply and not (args.correction or "").strip():
        parser.error("--apply needs --correction, the text that replaces the selected memories")
    return args


def selection(args: argparse.Namespace) -> list:
    """The conditions a selected memory meets."""
    from db.models import SemanticMemory

    wanted = [SemanticMemory.content.icontains(text, autoescape=True) for text in args.contains]
    if args.category:
        wanted.append(SemanticMemory.category == args.category)
    if args.source:
        wanted.append(SemanticMemory.source == args.source)
    if args.ids_file:
        ids = [uuid.UUID(line.strip()) for line in args.ids_file.read_text().splitlines() if line.strip()]
        wanted.append(SemanticMemory.id.in_(ids))
    return wanted


async def run(args: argparse.Namespace, session_factory=None, out=print) -> dict:
    """Count the selection; with ``--apply`` store the correction and mark what carries no mark."""
    from sqlalchemy import func, select

    from db.models import SemanticMemory
    from aria_engine import memory_scope
    from routers.memory_validity import mark_superseded, store_correction

    if session_factory is None:
        from db.session import AsyncSessionLocal as session_factory
    wanted = selection(args)
    count = select(func.count()).select_from(SemanticMemory).where(*wanted)
    async with session_factory() as db:
        selected = (await db.execute(count)).scalar() or 0
        marked = (await db.execute(count.where(SemanticMemory.superseded_by.isnot(None)))).scalar() or 0
        counts = {"selected": selected, "already_marked": marked, "to_mark": selected - marked, "marked": 0}
        if not args.apply:
            out(f"Dry run, nothing was written: {selected} memories selected, {marked} of them already marked, "
                f"{selected - marked} would be marked. Run again with --apply and --correction to mark them.")
            return counts
        # Read before the correction is stored: its own text may meet the selection.
        rows = (await db.execute(
            select(SemanticMemory).where(*wanted, SemanticMemory.superseded_by.is_(None))
        )).scalars().all()
        if not rows:
            out(f"Nothing was written: {selected} memories selected, all of them already marked.")
            return counts
        sensitivity = memory_scope.stricter(*(getattr(row, "sensitivity", None) for row in rows))
        new_id = await store_correction(db, _NO_REQUEST, args.correction, args.marked_by, args.reason,
                                        sensitivity=sensitivity)
        for row in rows:
            if row.id != new_id:
                mark_superseded(row, new_id, args.marked_by, args.reason)
                counts["marked"] += 1
        await db.commit()
    out(f"{counts['marked']} memories marked as superseded by {new_id}, the correction, which a search finds. "
        f"{marked} were already marked and are as they were. Nothing was deleted.")
    return counts


def main(argv: list[str] | None = None) -> int:
    asyncio.run(run(arguments(argv)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
