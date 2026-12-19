"""Take the pattern findings out of semantic memory (package 15-P). An operator command, never a start-up step.

    python patterns_migrate.py --dry-run    count the rows; nothing is written, exported or removed (the default)
    python patterns_migrate.py --apply      append every finding row, whole, to a file under
                                            aria_memories/exports/patterns/, then remove it from semantic memory

Run it in the API container, from the directory of main.py. Before the store
aria_data.pattern_findings, detection kept each finding as a semantic memory (the sources and the
category of pattern_findings.py), where recall could send it into a prompt. The old findings are
not copied into the store: the next detection finds what recurs now. A row of these sources in
another category is no finding: it is counted and left as it is.

The removal is cleanup_commands.export_then_delete: a row is written whole (its vector and its
metadata, merged_copies included) and the file is forced to disk before exactly that row is
deleted, in batches that each hold the command's lock. Safe to run twice: a second run finds nothing.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from datetime import datetime, timezone

from sqlalchemy import and_, select

from cleanup_commands import MERGED_KEY, _at_least_one, _export_file, _in_batches, _locked, _on_the_database, export_then_delete
from config import CLEANUP_BATCH_ROWS
from db.models import SemanticMemory
from pattern_findings import FORMER_CATEGORY, FORMER_SOURCES

LOCK = "aria.migrate.pattern_findings"
EXPORT = ("exports", "patterns")
REASON = "pattern_finding"


def findings_clause():
    """The semantic rows that are findings of the old detection."""
    return and_(SemanticMemory.source.in_(FORMER_SOURCES), SemanticMemory.category == FORMER_CATEGORY)


async def counts(db) -> dict:
    """What semantic memory holds of the two sources: the findings by source, the copies merged into them, the rest."""
    rows = (await db.execute(
        select(SemanticMemory.source, SemanticMemory.category, SemanticMemory.metadata_json)
        .where(SemanticMemory.source.in_(FORMER_SOURCES))
    )).all()
    findings = [(source, metadata or {}) for source, category, metadata in rows if category == FORMER_CATEGORY]
    merged = [metadata.get(MERGED_KEY) for _, metadata in findings]
    return {
        "findings": len(findings), "by_source": dict(sorted(Counter(source for source, _ in findings).items())),
        "merged": sum(number for number in merged if isinstance(number, int)), "left": len(rows) - len(findings),
    }


async def _batch(db, batch: int, name: str) -> int:
    rows = await _locked(db, select(SemanticMemory).where(findings_clause()).order_by(SemanticMemory.created_at).limit(batch))
    return await export_then_delete(db, SemanticMemory, rows, name, lambda row: {"reason": REASON})


async def migrate(sessions, act: bool, batch: int = CLEANUP_BATCH_ROWS, now: datetime | None = None) -> dict:
    """Count, and with ``act`` export and remove, the finding rows of semantic memory."""
    name = _export_file(EXPORT, "findings", now or datetime.now(timezone.utc))
    async with sessions() as db:
        report = {"file": name, "before": await counts(db)}
    if not act:
        return report
    removed, ended = await _in_batches(sessions, LOCK, lambda db: _batch(db, batch, name))
    async with sessions() as db:
        report["after"] = await counts(db)
    return {**report, "removed": removed, "lock_was_held": not ended}


def _lines(report: dict) -> list[str]:
    before = report["before"]
    sources = ", ".join(f"{source} {number}" for source, number in before["by_source"].items()) or "none"
    lines = [
        f"rows in aria_data.semantic_memories that are pattern findings: {before['findings']} ({sources})",
        f"they stand for {before['merged']} more rows that a clean-up merged into them (metadata.{MERGED_KEY})",
        f"rows of these sources in another category, left as they are: {before['left']}",
    ]
    if "removed" not in report:
        return lines + [f"a run with --apply writes {before['findings']} rows to aria_memories/{report['file']}, "
                        "then removes them from semantic memory"]
    return lines + [
        f"written to aria_memories/{report['file']}, then removed: {report['removed']} rows",
        f"finding rows left in semantic memory: {report['after']['findings']}",
    ]


def main(argv: list[str] | None = None, sessions=None) -> int:
    """Print the report. 0: a dry run, or every finding row is exported and removed; 1: stopped, or rows are left."""
    parser = argparse.ArgumentParser(
        prog="patterns_migrate",
        description="Export the pattern findings of semantic memory, then remove them there. A dry run unless --apply is given.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="print the counts and change nothing (the default)")
    mode.add_argument("--apply", action="store_true", help="export every finding row, then remove it")
    parser.add_argument("--batch", type=_at_least_one, default=CLEANUP_BATCH_ROWS, help="rows per transaction")
    args = parser.parse_args(argv)

    def run(factory):
        return migrate(factory, args.apply, args.batch)

    print("patterns_migrate: " + ("APPLYING (--apply)" if args.apply
                                  else "DRY RUN, nothing is written, exported or removed (act with --apply)"))
    try:
        report = asyncio.run(run(sessions) if sessions else _on_the_database(run))
    except (OSError, RuntimeError) as exc:
        print(f"stopped, nothing more is changed: {exc}")
        return 1
    print("\n".join(f"  {line}" for line in _lines(report)))
    if report.get("lock_was_held"):
        print("  another run of this command holds the lock: this one stopped early")
        return 1
    if args.apply and report["after"]["findings"]:
        print("  rows are left (another transaction held them): run the command again")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
