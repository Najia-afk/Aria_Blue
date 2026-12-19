"""Operator clean-up of the creative rows that tests wrote (S-15C). Nothing here runs at start-up, from a route or from a job.

Run inside the aria-api container, from /app:

    python creative_cleanup.py --dry-run    # every row it would remove, and why; nothing is written
    python creative_cleanup.py --apply      # export each row whole, then delete it

The rows are activity rows of the creative skills (routers/activities.CREATIVE_SKILL_TARGETS): the
only store that brainstorms, experiments, community items and fact-checks have in the database.
A row is a test's when a value of its details, of the item it carries or of the context the page
shows of it is one of TEST_VALUES or starts with one of TEST_PREFIXES. The removal is
cleanup_commands.export_then_delete: each row is appended whole to
aria_memories/exports/creative/test-rows-<day>.jsonl and forced to disk; then exactly the rows
written are deleted, and the delete is checked; one transaction that holds the command's lock.
The ticket of an experiment or a claim whose rows are removed is kept: it moves to the catalog's
withdrawn state. Not touched: aria_memories/experiments/experiments.jsonl, the experiment skill's own file.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from collections import Counter
from datetime import datetime, timezone

from sqlalchemy import func, select

import cleanup_commands as shared
import creative_tickets
from db.models import ActivityLog
from routers import activities

LOCK = "aria.cleanup.creative_test_rows"
EXPORT = ("exports", "creative")
REASON = "test-rows"
# What the tests send: the first four are the arguments of tests/integration/audit_invoke.py, the
# others the sources and the name prefixes by which rows of tests were recognised in other tables.
TEST_VALUES = ("audit_test", "Audit smoke test", "test ideas", "Water boils at 100C at sea level", "pytest", "integration-suite")
TEST_PREFIXES = ("dup_test_", "check_test_", "test_error_")
_SHOWN = 60


def creative_rows():
    """The activity rows of the creative skills, as the page selects them."""
    skill = func.lower(func.replace(func.coalesce(ActivityLog.skill, ""), "-", "_"))
    names = sorted(activities._creative_skill_candidates(activities.CREATIVE_SKILL_TARGETS))
    return select(ActivityLog).where(skill.in_(names)).order_by(ActivityLog.created_at, ActivityLog.id)


def _values(details) -> dict:
    """The text values of a row: of its details, of an item it carries one level down, of its creative context."""
    details, found = details if isinstance(details, dict) else {}, {}
    for name, value in details.items():
        if isinstance(value, dict):
            found.update({f"{name}.{inner}": text for inner, text in value.items() if isinstance(text, str)})
        elif isinstance(value, str):
            found[name] = value
    context = activities._normalized_creative_context(details)
    found.update({f"context.{name}": text for name, text in context.items() if isinstance(text, str)})
    return found


def recognised_by(row) -> str | None:
    """Why a row is a test's: the first value that says so, with its name; None for any other row."""
    for name, text in _values(row.details).items():
        value = text.strip()
        if value in TEST_VALUES or value.startswith(TEST_PREFIXES):
            return f"{name} = {value[:_SHOWN]!r}"
    return None


def _items(rows) -> set[tuple[str, str]]:
    """The experiments and claims that rows carry: (origin, the item's id)."""
    return {(origin, str(item["id"])) for row in rows for origin in creative_tickets.origins()
            if (item := creative_tickets.item_of(origin, row.action, row.details))}


async def creative_test_rows(sessions, act: bool, now: datetime | None = None) -> dict:
    """Find the creative rows of tests; with ``act``, export them, delete them and withdraw their tickets."""
    name = shared._export_file(EXPORT, REASON, now or datetime.now(timezone.utc))
    report = {"read": 0, "found": [], "items": 0, "removed": 0, "file": name}
    async with sessions() as db:
        if act and not await shared._lock(db, LOCK):
            return {**report, "lock_was_held": True}
        rows = await shared._locked(db, creative_rows()) if act else (await db.execute(creative_rows())).scalars().all()
        reasons = {row.id: reason for row in rows if (reason := recognised_by(row))}
        found = [row for row in rows if row.id in reasons]
        items = _items(found)
        report.update(read=len(rows), items=len(items),
                      found=[(row.id, row.created_at, row.skill, row.action, reasons[row.id]) for row in found])
        if not act or not found:
            await db.rollback()
            return report
        report["removed"] = await shared.export_then_delete(
            db, ActivityLog, found, name, lambda row: {"reason": "written by a test", "recognised_by": reasons[row.id]})
        for origin, key in sorted(items):
            await creative_tickets.withdraw(db, origin, key)
        await db.commit()
    return report


def _lines(report: dict, act: bool) -> list[str]:
    found = report["found"]
    by_skill = Counter(str(skill) for _, _, skill, _, _ in found)
    lines = [f"creative activity rows read: {report['read']}",
             f"rows written by a test: {len(found)}" + "".join(f"; {skill} {count}" for skill, count in sorted(by_skill.items()))]
    lines += [f"  {row_id} {created:%Y-%m-%d %H:%M} {skill} {action}: {why}" if created else f"  {row_id} {skill} {action}: {why}"
              for row_id, created, skill, action, why in found]
    if act:
        lines.append(f"written to aria_memories/{report['file']}, then deleted: {report['removed']} rows; "
                     f"the tickets of {report['items']} experiments and claims are withdrawn, none is removed")
    else:
        lines.append(f"a run with --apply writes {len(found)} rows to aria_memories/{report['file']}, then deletes them, "
                     f"and withdraws the tickets of {report['items']} experiments and claims")
    return lines + ["not touched: aria_memories/experiments/experiments.jsonl, the experiment skill's own file"]


def main(argv: list[str] | None = None, sessions=None) -> int:
    """Print the report. 0: done; 1: stopped, or another run held the lock."""
    parser = argparse.ArgumentParser(description="Export, then remove, the creative activity rows that tests wrote.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="list the rows and why; write and delete nothing")
    mode.add_argument("--apply", action="store_true", help="export each row whole, then delete it")
    args = parser.parse_args(argv)

    def run(factory):
        return creative_test_rows(factory, args.apply)

    print("creative test rows: " + ("ACTING (--apply)" if args.apply else "DRY RUN, nothing is written or deleted (act with --apply)"))
    try:
        report = asyncio.run(run(sessions) if sessions else shared._on_the_database(run))
    except (OSError, RuntimeError) as exc:
        print(f"stopped, nothing more is changed: {exc}")
        return 1
    print("\n".join(f"  {line}" for line in _lines(report, args.apply)))
    if report.get("lock_was_held"):
        print("  another run of this command holds the lock: this one stopped early")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
