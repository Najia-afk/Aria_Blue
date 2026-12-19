"""Operator clean-up commands (package 16-D). Nothing here runs at start-up, from a route or from a job.

Run inside the aria-api container, from /app:

    python cleanup_commands.py semantic-duplicates            # dry run: counts, nothing changes
    python cleanup_commands.py semantic-duplicates --yes      # export, then delete
    python cleanup_commands.py rate-limit-windows [--yes]

Every command is a dry run unless --yes is given. A removal follows _export_then_delete of
routers/working_memory.py: each row is appended whole to a file under aria_memories/exports/ and
the file is forced to disk; then exactly the rows written are deleted, and the delete is checked.
It runs in batches, each batch a transaction of its own that holds the command's advisory lock.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import Text, cast, delete, func, or_, select
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, array

from aria_engine.seed_text import TOOL_CALL_TEXT
from aria_engine.session_protection import WINDOW_SECONDS
from config import CLEANUP_BATCH_ROWS
from db.models import EngineRateLimitWindow, SemanticMemory

# ── What every command shares ────────────────────────────────────────────────


def _export_file(folder: tuple, reason: str, now: datetime) -> str:
    """The export file of a reason and a UTC day, relative to aria_memories/."""
    return "/".join((*folder, f"{reason}-{now:%Y-%m-%d}.jsonl"))


def whole(row) -> dict:
    """Every column of a row: to_dict() and the vector it leaves out, as a list of numbers."""
    line = row.to_dict()
    for attr in sa_inspect(type(row)).column_attrs:
        name = attr.columns[0].name
        if name not in line:
            value = getattr(row, attr.key)
            line[name] = None if value is None else [float(number) for number in value]
    return line


async def export_then_delete(db, model, rows: list, name: str, note) -> int:
    """Append each row, whole, to the file ``name``; then delete exactly those rows.

    ``rows`` are locked by this transaction, so the row deleted is the row written. ``note(row)``
    is what the line says besides the row (the reason, the row kept). A file that cannot be
    written raises before any delete; a delete that is not the export raises before the commit.
    Returns the number of lines written.
    """
    from routers.working_memory import _append_lines

    if not rows:
        return 0
    stamp = datetime.now(timezone.utc).isoformat()
    lines = [json.dumps({**whole(row), "exported_at": stamp, **note(row)}, default=str) + "\n" for row in rows]
    _append_lines(name, lines)
    written = {row.id for row in rows}
    gone = await db.execute(
        delete(model).where(model.id.in_(written)).returning(model.id)
        .execution_options(synchronize_session=False)
    )
    if set(gone.scalars().all()) != written:
        raise RuntimeError("the rows deleted are not the rows exported: this batch is not committed")
    return len(lines)


async def _locked(db, statement) -> list:
    from routers.working_memory import _locked_rows

    return await _locked_rows(db, statement)


async def _lock(db, name: str) -> bool:
    """Take the command's lock until this transaction ends; False when another run holds it."""
    taken = await db.execute(select(func.pg_try_advisory_xact_lock(func.hashtext(name))))
    return bool(taken.scalar())


async def _in_batches(sessions, lock: str, one_batch) -> tuple[int, bool]:
    """Run ``one_batch`` until it removes nothing, each time in a transaction that holds ``lock``.

    Returns the rows removed and whether the run ended by itself (False: another run held the lock).
    """
    total = 0
    while True:
        async with sessions() as db:
            if not await _lock(db, lock):
                return total, False
            removed = await one_batch(db)
            if not removed:
                return total, True
            await db.commit()
        total += removed


async def _number(db, statement) -> int:
    return int((await db.execute(statement)).scalar() or 0)


# ── S-154: semantic rows without content, and copies of an older row ─────────

SEMANTIC_LOCK = "aria.cleanup.semantic_memories"
SEMANTIC_EXPORT = ("exports", "semantic")
# The key of a kept row's metadata that holds the number of copies merged into it (B-50).
MERGED_KEY = "merged_copies"
# What the server adds to the metadata of a row: the four keys of POST /memories/semantic and the
# key above. The rest is what the caller stored, and rows that differ there are not copies.
SERVER_METADATA_KEYS = (
    "original_length", "is_fallback_embedding", "embedding_model", "embedding_dimensions", MERGED_KEY,
)
# A text that holds no content, by class, as a regular expression PostgreSQL and Python read alike:
# nothing, the bare label of an activity (aria_engine/seed_text.py: no payload after action and
# skill), a tool call printed as text.
CONTENT_FREE = {
    "empty": r"^\s*$",
    "activity_label": r"^Action: \S+( \| Skill: \S+)?\s*$",
    "tool_call_text": TOOL_CALL_TEXT.pattern,
}


def content_free_clause(classes=None):
    return or_(*(SemanticMemory.content.op("~")(CONTENT_FREE[name]) for name in classes or CONTENT_FREE))


def caller_metadata(row) -> dict:
    """The metadata the caller stored with a row: all of it but the server's keys."""
    return {key: value for key, value in (row.metadata_json or {}).items() if key not in SERVER_METADATA_KEYS}


def _caller_metadata_sql():
    stored = func.coalesce(SemanticMemory.metadata_json, cast({}, JSONB))
    return stored.op("-", return_type=JSONB)(cast(array(list(SERVER_METADATA_KEYS)), ARRAY(Text)))


def same_memory(copy, kept) -> bool:
    """Whether two rows are one memory: same source, same text, same metadata of the caller."""
    return (
        copy.source == kept.source and copy.content == kept.content
        and caller_metadata(copy) == caller_metadata(kept)
    )


def duplicates_statement():
    """(id, kept_id) of every row that repeats an older row: the oldest of a group is kept.

    A group is one source, one text and one metadata of the caller. Rows without content are
    not looked at: they leave whole, copies or not.
    """
    group = (SemanticMemory.source, func.md5(SemanticMemory.content), _caller_metadata_sql())
    oldest_first = (SemanticMemory.created_at, SemanticMemory.id)
    ranked = select(
        SemanticMemory.id.label("id"),
        func.first_value(SemanticMemory.id).over(partition_by=group, order_by=oldest_first).label("kept_id"),
        func.row_number().over(partition_by=group, order_by=oldest_first).label("nth"),
    ).where(~content_free_clause()).subquery("ranked")
    return select(ranked.c.id, ranked.c.kept_id).where(ranked.c.nth > 1)


async def semantic_counts(db) -> dict:
    """What a run would remove, read only."""
    rows = select(func.count()).select_from(SemanticMemory)
    copies = duplicates_statement().subquery("copies")
    return {
        "rows": await _number(db, rows),
        "content_free": await _number(db, rows.where(content_free_clause())),
        "by_class": {name: await _number(db, rows.where(content_free_clause([name]))) for name in CONTENT_FREE},
        "copies": await _number(db, select(func.count()).select_from(copies)),
        "groups": await _number(db, select(func.count(func.distinct(copies.c.kept_id))).select_from(copies)),
    }


async def _content_free_batch(db, batch: int, name: str) -> int:
    rows = await _locked(db, (
        select(SemanticMemory).where(content_free_clause())
        .order_by(SemanticMemory.created_at, SemanticMemory.id).limit(batch)
    ))
    return await export_then_delete(db, SemanticMemory, rows, name, lambda row: {"reason": "content_free"})


async def _duplicates_batch(db, batch: int, name: str) -> int:
    """Remove up to ``batch`` copies and add their number to the rows they repeat.

    A copy and the row kept are locked and compared again as the database holds them now; a pair
    another transaction holds, or that is no longer one memory, stays for the next run.
    """
    kept_of = dict((await db.execute(duplicates_statement().limit(batch))).all())
    if not kept_of:
        return 0
    kept = {row.id: row for row in await _locked(
        db, select(SemanticMemory).where(SemanticMemory.id.in_(set(kept_of.values()))))}
    copies = [
        row for row in await _locked(db, select(SemanticMemory).where(SemanticMemory.id.in_(set(kept_of))))
        if kept_of[row.id] in kept and same_memory(row, kept[kept_of[row.id]])
    ]
    removed = await export_then_delete(
        db, SemanticMemory, copies, name,
        lambda row: {"reason": "duplicate", "kept_id": str(kept_of[row.id])},
    )
    for kept_id, merged in Counter(kept_of[row.id] for row in copies).items():
        row = kept[kept_id]
        metadata = dict(row.metadata_json or {})
        row.metadata_json = {**metadata, MERGED_KEY: int(metadata.get(MERGED_KEY) or 0) + merged}
    return removed


async def semantic_duplicates(sessions, act: bool, batch: int = CLEANUP_BATCH_ROWS, now: datetime | None = None) -> dict:
    """Count, and with ``act`` remove, the semantic rows without content and the copies of an older row."""
    name = _export_file(SEMANTIC_EXPORT, "duplicates", now or datetime.now(timezone.utc))
    async with sessions() as db:
        report = {"file": name, "before": await semantic_counts(db)}
    if not act:
        return report
    free, ended = await _in_batches(sessions, SEMANTIC_LOCK, lambda db: _content_free_batch(db, batch, name))
    copies = 0
    if ended:
        copies, ended = await _in_batches(sessions, SEMANTIC_LOCK, lambda db: _duplicates_batch(db, batch, name))
    async with sessions() as db:
        report["after"] = await semantic_counts(db)
    return {**report, "removed": {"content_free": free, "copies": copies}, "lock_was_held": not ended}


def _semantic_lines(report: dict) -> list[str]:
    before = report["before"]
    classes = ", ".join(f"{name} {count}" for name, count in before["by_class"].items())
    lines = [
        f"rows in aria_data.semantic_memories: {before['rows']}",
        f"without content: {before['content_free']} ({classes})",
        f"copies of an older row (same source, text and caller metadata): {before['copies']} "
        f"in {before['groups']} groups; the oldest row of a group is kept and counts them in "
        f"metadata.{MERGED_KEY}",
    ]
    if "removed" not in report:
        return lines + [f"a run with --yes writes {before['content_free'] + before['copies']} rows to "
                        f"aria_memories/{report['file']}, then deletes them"]
    removed, after = report["removed"], report["after"]
    return lines + [
        f"written to aria_memories/{report['file']}, then deleted: {removed['content_free'] + removed['copies']} "
        f"rows ({removed['content_free']} without content, {removed['copies']} copies)",
        f"left: {after['rows']} rows, {after['content_free']} without content, {after['copies']} copies",
    ]


# ── C-10: rate-limit windows whose hour has passed ───────────────────────────

RATE_LIMIT_LOCK = "aria.cleanup.rate_limit_windows"
RATE_LIMIT_EXPORT = ("exports", "rate_limit")


def stale_windows_clause(now: datetime):
    """A window last written before the longest window began: every event in it has passed.

    The engine writes a row whole with each event, so updated_at is the time of its newest event;
    no limit counts such a row, and the engine leaves it out when it loads the windows at start.
    """
    return EngineRateLimitWindow.updated_at < now - timedelta(seconds=WINDOW_SECONDS)


async def _window_counts(db, now: datetime) -> dict:
    rows = select(func.count()).select_from(EngineRateLimitWindow)
    return {"rows": await _number(db, rows), "stale": await _number(db, rows.where(stale_windows_clause(now)))}


async def _stale_windows_batch(db, batch: int, name: str, now: datetime) -> int:
    rows = await _locked(db, (
        select(EngineRateLimitWindow).where(stale_windows_clause(now))
        .order_by(EngineRateLimitWindow.updated_at).limit(batch)
    ))
    return await export_then_delete(db, EngineRateLimitWindow, rows, name, lambda row: {"reason": "stale"})


async def rate_limit_windows(sessions, act: bool, batch: int = CLEANUP_BATCH_ROWS, now: datetime | None = None) -> dict:
    """Count, and with ``act`` remove, the rate-limit windows that hold only passed events."""
    now = now or datetime.now(timezone.utc)
    name = _export_file(RATE_LIMIT_EXPORT, "stale", now)
    async with sessions() as db:
        report = {"file": name, "before": await _window_counts(db, now)}
    if not act:
        return report
    removed, ended = await _in_batches(
        sessions, RATE_LIMIT_LOCK, lambda db: _stale_windows_batch(db, batch, name, now))
    async with sessions() as db:
        report["after"] = await _window_counts(db, now)
    return {**report, "removed": removed, "lock_was_held": not ended}


def _window_lines(report: dict) -> list[str]:
    before = report["before"]
    lines = [
        f"rows in aria_engine.rate_limit_windows: {before['rows']}",
        f"stale (last written more than {int(WINDOW_SECONDS // 60)} minutes ago, so every event has passed): {before['stale']}",
    ]
    if "removed" not in report:
        return lines + [f"a run with --yes writes {before['stale']} rows to aria_memories/{report['file']}, then deletes them"]
    after = report["after"]
    return lines + [
        f"written to aria_memories/{report['file']}, then deleted: {report['removed']} rows",
        f"left: {after['rows']} rows, {after['stale']} of them stale at the start of this run",
    ]


# ── The command line ─────────────────────────────────────────────────────────

# name: (what it does, the coroutine, the lines of its report)
COMMANDS = {
    "semantic-duplicates": (
        "semantic rows without content and copies of an older row of the same source (S-154)",
        semantic_duplicates, _semantic_lines,
    ),
    "rate-limit-windows": (
        "rows of aria_engine.rate_limit_windows whose window has passed (C-10)",
        rate_limit_windows, _window_lines,
    ),
}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cleanup_commands",
        description="Operator clean-up. A dry run unless --yes is given; every removal is exported first.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, (what, _, _) in COMMANDS.items():
        command = commands.add_parser(name, help=what, description=what)
        mode = command.add_mutually_exclusive_group()
        mode.add_argument("--dry-run", action="store_true", help="print the counts and change nothing (the default)")
        mode.add_argument("--yes", action="store_true", help="act: export, then remove")
        command.add_argument("--batch", type=int, default=CLEANUP_BATCH_ROWS,
                             help=f"rows per transaction (default: CLEANUP_BATCH_ROWS, {CLEANUP_BATCH_ROWS})")
    return parser


async def _on_the_database(run):
    from db.session import AsyncSessionLocal, async_engine

    try:
        return await run(AsyncSessionLocal)
    finally:
        await async_engine.dispose()


def main(argv: list[str] | None = None, sessions=None) -> int:
    """Print the report of one command. 0: done; 1: stopped, or another run held the lock."""
    parser = _parser()
    args = parser.parse_args(argv)
    if args.batch < 1:
        parser.error("--batch is at least 1")
    _, command, lines = COMMANDS[args.command]
    options = {key: value for key, value in vars(args).items() if key not in ("command", "dry_run", "yes")}

    def run(factory):
        return command(factory, args.yes, **options)

    print(f"{args.command}: " + ("ACTING (--yes)" if args.yes else "DRY RUN, nothing is written or deleted (act with --yes)"))
    try:
        report = asyncio.run(run(sessions) if sessions else _on_the_database(run))
    except (OSError, RuntimeError) as exc:
        print(f"stopped, the last batch is not committed: {exc}")
        return 1
    print("\n".join(f"  {line}" for line in lines(report)))
    if report.get("lock_was_held"):
        print("  another run of this command holds the lock: this one stopped early")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
