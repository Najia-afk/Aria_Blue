"""
The advisory watch (S-214): the component inventory, the advisories held against it, its runs.

Every answer is built from typed columns; the link of an advisory is the configured address plus
its id. No route takes a body: a caller starts a run, the server reads the inventory and the source.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

import advisory_watch
from db.models import AdvisoryScanRun, SecurityAdvisory, StackComponent
from db.session import AsyncSessionLocal
from deps import get_db

router = APIRouter(tags=["Security"])
_RUN_FIELDS = ("status", "source", "inventory_hash", "components", "not_covered", "queries_ok",
               "queries_failed", "new_advisories", "open_advisories", "error")


def _time(value) -> str | None:
    return value.isoformat() if value else None


def _run(row) -> dict | None:
    if row is None:
        return None
    return {"run_id": str(row.id), "started_at": _time(row.started_at), "finished_at": _time(row.finished_at),
            **{name: getattr(row, name) for name in _RUN_FIELDS}}


def _advisory(row, component, link: str) -> dict:
    return {
        "advisory_id": row.advisory_id, "url": link + row.advisory_id, "status": row.status,
        "kind": component.kind, "name": component.name, "version": component.version,
        "where": component.location or [], "severity": row.severity, "cvss_vector": row.cvss_vector,
        "aliases": row.aliases or [], "fixed_versions": row.fixed_versions or [], "source": row.source,
        "published_at": _time(row.published_at), "modified_at": _time(row.modified_at),
        "first_seen": _time(row.first_seen), "last_seen": _time(row.last_seen), "closed_at": _time(row.closed_at),
    }


async def _last_run(db: AsyncSession, status: str | None = None):
    statement = select(AdvisoryScanRun).order_by(AdvisoryScanRun.started_at.desc()).limit(1)
    if status:
        statement = statement.where(AdvisoryScanRun.status == status)
    return (await db.execute(statement)).scalars().first()


async def _watch_state(db: AsyncSession, watch: dict) -> dict:
    """The last run, the last complete run and how old it is: read with every list."""
    last_ok = await _last_run(db, "ok")
    return {
        "last_run": _run(await _last_run(db)), "last_ok_run": _run(last_ok), "stale_hours": watch["stale_hours"],
        **advisory_watch.freshness(last_ok.started_at if last_ok else None, datetime.now(timezone.utc), watch["stale_hours"]),
    }


@router.get("/security/advisories")
async def api_security_advisories(status: str = "open", limit: int = 200, db: AsyncSession = Depends(get_db)):
    """Advisories held against the inventory (`status`: open, resolved or all), with the state of the watch."""
    watch = advisory_watch.settings()
    statement = (select(SecurityAdvisory, StackComponent)
                 .join(StackComponent, StackComponent.id == SecurityAdvisory.component_id)
                 .order_by(SecurityAdvisory.first_seen.desc(), SecurityAdvisory.advisory_id)
                 .limit(max(1, min(limit, 1000))))
    if status != "all":
        statement = statement.where(SecurityAdvisory.status == status)
    rows = (await db.execute(statement)).all()
    return {"advisories": [_advisory(row, component, watch["link"]) for row, component in rows],
            "count": len(rows), **await _watch_state(db, watch)}


@router.get("/security/components")
async def api_security_components(kind: str | None = None, active: bool = True, db: AsyncSession = Depends(get_db)):
    """The inventory as the last run stored it: kind, name, version, where, licence."""
    statement = select(StackComponent).where(StackComponent.active.is_(active)).order_by(
        StackComponent.kind, func.lower(StackComponent.name), StackComponent.version)
    if kind:
        statement = statement.where(StackComponent.kind == kind)
    rows = (await db.execute(statement)).scalars().all()
    return {"count": len(rows), "components": [
        {"kind": row.kind, "name": row.name, "version": row.version, "ecosystem": row.ecosystem,
         "where": row.location or [], "digest": row.digest, "licence": row.licence,
         "licence_source": row.licence_source, "active": row.active,
         "first_seen": _time(row.first_seen), "last_seen": _time(row.last_seen)} for row in rows]}


@router.get("/security/advisory-scans/latest")
async def api_security_advisory_scan_latest(db: AsyncSession = Depends(get_db)):
    """The last run of the watch and the last complete one."""
    return await _watch_state(db, advisory_watch.settings())


@router.post("/security/advisory-scans")
async def api_security_advisory_scan_run():
    """Run the watch once: read the inventory, ask the source, store what answers. One run at a time."""
    return await advisory_watch.run_scan(AsyncSessionLocal)
