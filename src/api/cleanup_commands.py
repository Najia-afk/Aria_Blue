"""Operator clean-up commands (package 16-D). Nothing here runs at start-up, from a route or from a job.

Run inside the aria-api container, from /app:

    python cleanup_commands.py semantic-duplicates            # dry run: counts, nothing changes
    python cleanup_commands.py semantic-duplicates --yes      # export, then delete
    python cleanup_commands.py rate-limit-windows [--yes]
    python cleanup_commands.py request-log [--yes]            # deletes without an export; the API's writer runs it too
    python cleanup_commands.py archive-artifacts [--days N] [--yes]   # moves folders, deletes nothing
    python cleanup_commands.py workspace-files [--yes]        # machine files past their time; the API runs it hourly

Every command is a dry run unless --yes is given. A removal follows _export_then_delete of
routers/working_memory.py: each row is appended whole to a file under aria_memories/exports/ and
the file is forced to disk; then exactly the rows written are deleted, and the delete is checked.
It runs in batches, each batch a transaction of its own that holds the command's advisory lock.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from stat import S_ISREG

from sqlalchemy import Text, cast, delete, func, or_, select
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, array

from aria_engine.seed_text import TOOL_CALL_TEXT
from aria_engine.session_protection import WINDOW_SECONDS
from config import (
    ARTIFACT_ARCHIVE_IDLE_DAYS, ARTIFACT_ARCHIVE_NOTICE_DAYS, ARTIFACT_SCRATCH_CATEGORIES, CLEANUP_BATCH_ROWS,
)
from db.models import ArtifactIndex, EngineRateLimitWindow, SemanticMemory
import request_log
import workspace_retention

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
# What the server adds to a row: embedding metadata, re-embedding audit fields, and the merge key.
# The rest is what the caller stored, and rows that differ there are not copies.
SERVER_METADATA_KEYS = (
    "original_length", "is_fallback_embedding", "embedding_model", "embedding_space",
    "embedding_dimensions", "embedding_input_hash", "embedding_reembedded_at",
    "embedding_reembed_audit", MERGED_KEY,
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
    """Whether two rows have the same owner, class, source, text and caller metadata."""
    return (
        copy.source == kept.source and copy.content == kept.content
        and copy.owner_id == kept.owner_id and copy.sensitivity == kept.sensitivity
        and caller_metadata(copy) == caller_metadata(kept)
    )


def duplicates_statement():
    """(id, kept_id) of every row that repeats an older row: the oldest of a group is kept.

    A group shares its owner, class, source, text and caller metadata. Rows without content
    are not looked at: they leave whole, copies or not.
    """
    group = (SemanticMemory.source, func.md5(SemanticMemory.content), SemanticMemory.owner_id,
             SemanticMemory.sensitivity, _caller_metadata_sql())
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
        f"copies of an older row (same owner, class, source, text and caller metadata): {before['copies']} "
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


# ── S-237: folders nobody touched go to archive/, after a notice ─────────────

ARCHIVE_LOCK = "aria.cleanup.artifact_archive"
ARCHIVE = "archive"
# Under archive/, so she reads them with her artifact tools: what is about to move, what moved.
NOTICES = (ARCHIVE, "notices")
_LISTED = 20


def idle_folders(root: Path, known: dict, idle_since: datetime) -> list[dict]:
    """The folders below a category that may move whole, the largest first found.

    A folder may move when every file in it, at any depth, is scratch (marked so, or unmarked in
    a scratch category) and was neither written nor read since ``idle_since``. A "keep" file, a
    .gitkeep, an operator-controlled file or a link holds its folder and every folder above it.
    ``known`` is path -> (mark, time of the last read) from the index.
    """
    from routers import artifacts

    protected = {name.casefold() for name in artifacts.PROTECTED_ARTIFACTS}
    found = []
    for category in sorted(entry for entry in root.iterdir() if entry.is_dir() and not entry.is_symlink()):
        if category.name == ARCHIVE or category.name.startswith("."):
            continue
        by_default = category.name in ARTIFACT_SCRATCH_CATEGORIES
        state: dict = {}  # folder -> (may move, files, bytes, last touch)
        for here, folders, files in os.walk(category, topdown=False):
            here = Path(here)
            may, count, size, touched = True, 0, 0, 0.0
            for name in files:
                info = (here / name).lstat()
                path = (here / name).relative_to(root).as_posix()
                mark, read = known.get(path, (None, None))
                last = max(info.st_mtime, read.timestamp() if read else 0.0)
                scratch = mark == ArtifactIndex.SCRATCH or (mark is None and by_default)
                may = (may and scratch and S_ISREG(info.st_mode) and name != ".gitkeep"
                       and path.casefold() not in protected and last <= idle_since.timestamp())
                count, size, touched = count + 1, size + info.st_size, max(touched, last)
            for name in folders:
                below = state.get(here / name)  # a link to a folder is not walked: it holds its parent
                may = may and below is not None and below[0]
                if below:
                    count, size, touched = count + below[1], size + below[2], max(touched, below[3])
            state[here] = (may, count, size, touched)
        for folder, (may, count, size, touched) in sorted(state.items()):
            if may and count and folder != category and (folder.parent == category or not state[folder.parent][0]):
                found.append({
                    "path": folder.relative_to(root).as_posix(), "files": count, "bytes": size,
                    "touched": datetime.fromtimestamp(touched, tz=timezone.utc).isoformat(),
                })
    return found


def _announced(root: Path) -> dict:
    """path -> the time of its latest notice, from every notice file."""
    told: dict = {}
    for file in sorted(root.joinpath(*NOTICES).glob("notice-*.jsonl")):
        for line in file.read_text(encoding="utf-8").splitlines():
            try:
                item = json.loads(line)
                when = datetime.fromisoformat(item["announced_at"])
            except (ValueError, KeyError, TypeError):
                continue
            told[item["path"]] = max(told.get(item["path"], when), when)
    return told


def archive_plan(root: Path, known: dict, now: datetime, days: int) -> dict:
    """What a run does now: the folders it moves, announces, lets wait, or cannot place."""
    told, due = _announced(root), now - timedelta(days=ARTIFACT_ARCHIVE_NOTICE_DAYS)
    month = f"{ARCHIVE}/{now:%Y-%m}"
    plan = {"days": days, "to": month, "notice": _export_file(NOTICES, "notice", now),
            "move": [], "announce": [], "waiting": [], "in_the_way": []}
    for folder in idle_folders(root, known, now - timedelta(days=days)):
        notice = told.get(folder["path"])
        if notice is None or notice < datetime.fromisoformat(folder["touched"]):
            plan["announce"].append(folder)  # never announced, or touched since: a new notice first
        elif notice > due:
            plan["waiting"].append(folder)
        elif (root / month / folder["path"]).exists():
            plan["in_the_way"].append(folder)
        else:
            plan["move"].append({**folder, "to": f"{month}/{folder['path']}"})
    return plan


def _announce(folders: list, now: datetime) -> None:
    from routers.working_memory import _append_lines

    after = (now + timedelta(days=ARTIFACT_ARCHIVE_NOTICE_DAYS)).date().isoformat()
    lines = [json.dumps({
        **folder, "announced_at": now.isoformat(), "moves_on_or_after": after, "moves_to": ARCHIVE,
        "to_keep_it": f"api_client__mark_artifact(path='{folder['path']}', mark='keep')",
    }) + "\n" for folder in folders]
    if lines:
        _append_lines(_export_file(NOTICES, "notice", now), lines)


def _move(root: Path, folder: dict, now: datetime) -> None:
    """Rename one folder into the archive, then write where it went. Nothing is overwritten."""
    from routers.working_memory import _append_lines

    target = root / folder["to"]
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise OSError(f"{folder['to']} is already there")
    os.rename(root / folder["path"], target)
    record = {"from": folder["path"], "to": folder["to"], "files": folder["files"], "bytes": folder["bytes"],
              "moved_at": now.isoformat()}
    _append_lines(_export_file(NOTICES, "moved", now), [json.dumps(record) + "\n"])


async def archive_artifacts(sessions, act: bool, days: int = ARTIFACT_ARCHIVE_IDLE_DAYS, now: datetime | None = None) -> dict:
    """List, and with ``act`` move, the folders nobody touched for ``days`` days; announce the new ones.

    A folder moves only when a notice named it at least ARTIFACT_ARCHIVE_NOTICE_DAYS days ago and
    nobody touched it since. It keeps its path below archive/<UTC month>/. Nothing is deleted.
    """
    import artifact_index
    from routers import artifacts

    now = now or datetime.now(timezone.utc)
    root = artifacts._storage_root()
    async with sessions() as db:
        if act and not await _lock(db, ARCHIVE_LOCK):
            return {"lock_was_held": True}
        plan = archive_plan(root, await artifact_index.marks_and_reads(db), now, days)
        if not act:
            return plan
        if not artifacts._is_inside_root(root / ARCHIVE, root):
            raise OSError("archive/ resolves outside the storage root")
        for folder in plan["move"]:
            _move(root, folder, now)
        _announce(plan["announce"], now)
        plan["index"] = await artifact_index.reconcile(db)
        await db.commit()
    return {**plan, "acted": True}


def _archive_lines(plan: dict) -> list[str]:
    if "move" not in plan:
        return []

    def total(folders):
        return f"{len(folders)} folders, {sum(f['files'] for f in folders)} files, {sum(f['bytes'] for f in folders)} bytes"

    def listed(folders):
        more = [f"  … and {len(folders) - _LISTED} more"] if len(folders) > _LISTED else []
        return [f"  {f['path']} ({f['files']} files, last touched {f['touched'][:10]})" for f in folders[:_LISTED]] + more

    acted = plan.get("acted")
    lines = [
        f"a folder counts when every file in it is scratch and nobody wrote or read one for {plan['days']} days",
        f"{'moved' if acted else 'a run with --yes moves'} to aria_memories/{plan['to']}/ "
        f"(announced at least {ARTIFACT_ARCHIVE_NOTICE_DAYS} days ago): {total(plan['move'])}",
        *listed(plan["move"]),
        f"{'announced' if acted else 'a run with --yes announces'} in aria_memories/{plan['notice']}: {total(plan['announce'])}",
        *listed(plan["announce"]),
        f"announced less than {ARTIFACT_ARCHIVE_NOTICE_DAYS} days ago, they wait: {total(plan['waiting'])}",
        f"not moved, that path is already below {plan['to']}/: {total(plan['in_the_way'])}",
        "nothing is deleted",
    ]
    return lines + ([f"index after the run: {plan['index']}"] if acted else [])


# ── The command line ─────────────────────────────────────────────────────────

def _at_least_one(value: str) -> int:
    if int(value) < 1:
        raise argparse.ArgumentTypeError("at least 1")
    return int(value)


_BATCH = ("--batch", {"type": _at_least_one, "default": CLEANUP_BATCH_ROWS,
                      "help": f"rows per transaction (default: CLEANUP_BATCH_ROWS, {CLEANUP_BATCH_ROWS})"})
_DAYS = ("--days", {"type": _at_least_one, "default": ARTIFACT_ARCHIVE_IDLE_DAYS,
                    "help": f"days without a write or a read (default: ARTIFACT_ARCHIVE_IDLE_DAYS, {ARTIFACT_ARCHIVE_IDLE_DAYS})"})
# name: (what it does, the coroutine, the lines of its report, its options)
COMMANDS = {
    "semantic-duplicates": (
        "semantic rows without content and copies of an older row of the same source (S-154)",
        semantic_duplicates, _semantic_lines, (_BATCH,),
    ),
    "rate-limit-windows": (
        "rows of aria_engine.rate_limit_windows whose window has passed (C-10)",
        rate_limit_windows, _window_lines, (_BATCH,),
    ),
    "request-log": (
        "rows of aria_engine.request_log older than request_log.days of the catalog; deleted without an export: "
        "a row is a measure, not content, and the writer of the API removes them on its own period too (16-R)",
        request_log.prune, request_log.prune_lines, (_BATCH,),
    ),
    "archive-artifacts": (
        "move the folders of aria_memories/ nobody touched to archive/, after a notice; nothing is deleted (S-237)",
        archive_artifacts, _archive_lines, (_DAYS,),
    ),
    "workspace-files": (
        "machine files of aria_memories/ past the days of retention.files in the catalog; a file that a ticket or an "
        "open experiment names stays; deleted without an export, as the hourly clean-up of the API does",
        workspace_retention.run, workspace_retention.lines,
        (("--batch", {"type": _at_least_one, "default": None, "help": "files at most (default: retention.files.batch)"}),),
    ),
}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cleanup_commands",
        description="Operator clean-up. A dry run unless --yes is given; every removal is exported first.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, (what, _, _, options) in COMMANDS.items():
        command = commands.add_parser(name, help=what, description=what)
        mode = command.add_mutually_exclusive_group()
        mode.add_argument("--dry-run", action="store_true", help="print the counts and change nothing (the default)")
        mode.add_argument("--yes", action="store_true", help="act")
        for flag, settings in options:
            command.add_argument(flag, **settings)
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
    _, command, lines, _ = COMMANDS[args.command]
    options = {key: value for key, value in vars(args).items() if key not in ("command", "dry_run", "yes")}

    def run(factory):
        return command(factory, args.yes, **options)

    print(f"{args.command}: " + ("ACTING (--yes)" if args.yes else "DRY RUN, nothing is written, moved or deleted (act with --yes)"))
    try:
        report = asyncio.run(run(sessions) if sessions else _on_the_database(run))
    except (OSError, RuntimeError) as exc:
        print(f"stopped, nothing more is changed: {exc}")
        return 1
    print("\n".join(f"  {line}" for line in lines(report)))
    if report.get("lock_was_held"):
        print("  another run of this command holds the lock: this one stopped early")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
