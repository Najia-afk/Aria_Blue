"""S-15S.3: the operator's command for the security events that tests wrote.

Nothing here runs at start-up, from a route or from a job. Run inside the aria-api container,
from /app:

    python security_events_cleanup.py --dry-run     # counts by source, nothing changes
    python security_events_cleanup.py --apply       # export, then delete

The rows are those whose source is a source of tests (routers/security.py, TEST_SOURCES). As
cleanup_commands.py does: each row is appended whole to a file under
aria_memories/exports/security_events/ and the file is forced to disk; then exactly the rows
written are deleted, the delete is checked, and only then the transaction commits.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter
from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy import inspect as sa_inspect

EXPORT = ("exports", "security_events")
REASON = "test_sources"


def export_file(now: datetime) -> str:
    """The export file of a UTC day, relative to aria_memories/."""
    return "/".join((*EXPORT, f"{REASON}-{now:%Y-%m-%d}.jsonl"))


def test_rows(model, sources):
    """The rows a test wrote: their source, trimmed and in lower case, is one of ``sources``."""
    return select(model).where(func.lower(func.btrim(model.source)).in_(sorted(sources))).order_by(model.created_at)


def whole(row) -> dict:
    return {attr.columns[0].name: getattr(row, attr.key) for attr in sa_inspect(type(row)).column_attrs}


async def cleanup(sessions, act: bool, now: datetime | None = None) -> dict:
    """Count the rows of test sources; with ``act``, export them and then delete exactly those."""
    from db.models import SecurityEvent
    from routers.security import TEST_SOURCES
    from routers.working_memory import _append_lines

    now = now or datetime.now(timezone.utc)
    statement = test_rows(SecurityEvent, TEST_SOURCES)
    async with sessions() as db:
        rows = list((await db.execute(statement.with_for_update() if act else statement)).scalars().all())
        report = {"applied": act, "found": len(rows), "by_source": dict(Counter(row.source for row in rows)),
                  "file": export_file(now), "deleted": 0}
        if not act or not rows:
            return report
        stamp = now.isoformat()
        _append_lines(report["file"], [
            json.dumps({**whole(row), "exported_at": stamp, "reason": REASON}, default=str) + "\n" for row in rows
        ])
        written = {row.id for row in rows}
        gone = await db.execute(
            delete(SecurityEvent).where(SecurityEvent.id.in_(written)).returning(SecurityEvent.id)
            .execution_options(synchronize_session=False)
        )
        if set(gone.scalars().all()) != written:
            raise RuntimeError("the rows deleted are not the rows exported: nothing is committed")
        await db.commit()
        report["deleted"] = len(written)
    return report


def lines(report: dict) -> list[str]:
    by_source = ", ".join(f"{source}: {count}" for source, count in sorted(report["by_source"].items())) or "none"
    found = f"Security events of test sources: {report['found']} ({by_source})."
    if not report["applied"]:
        return [found, f"Dry run: nothing changed. --apply writes aria_memories/{report['file']} and then deletes them."]
    if not report["found"]:
        return [found, "Nothing to export, nothing deleted."]
    return [found, f"Exported to aria_memories/{report['file']}, then deleted: {report['deleted']}."]


async def _on_the_database(act: bool) -> dict:
    from db.session import AsyncSessionLocal, async_engine

    try:
        return await cleanup(AsyncSessionLocal, act)
    finally:
        await async_engine.dispose()


def main(argv: list[str] | None = None, sessions=None) -> int:
    parser = argparse.ArgumentParser(description="Export, then delete, the security events that tests wrote.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="count the rows; change nothing")
    mode.add_argument("--apply", action="store_true", help="export the rows, then delete them")
    args = parser.parse_args(argv)
    report = asyncio.run(cleanup(sessions, args.apply) if sessions else _on_the_database(args.apply))
    print("\n".join(lines(report)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
