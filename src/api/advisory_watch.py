"""The advisory watch (S-214): the component inventory of S-213 looked up at OSV. No model call.

A run reads src/api/data/stack_components.json (generated, never written by an agent), asks the
source about every package and front-end library that has a plain version, and stores what
answers. The requests carry names and versions only.

What a stranger wrote never reaches a row: an advisory is kept as typed fields (an id, ids of
aliases, a severity word, a CVSS vector, versions, dates), each one checked against its form, and
its link is built from the id. An open advisory is never aged out: a run that did not return it,
or that failed, leaves it open. A run that fails is a row too (B-92).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import yaml
from sqlalchemy import delete, select, update

from db.models import AdvisoryScanRun, SecurityAdvisory, StackComponent

logger = logging.getLogger("aria.api.advisory_watch")

_DATA = Path(__file__).resolve().parent / "data"
SEVERITIES = ("critical", "high", "moderate", "low")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{2,79}")
_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+!-]{0,63}")
_PLAIN_VERSION = re.compile(r"\d+(\.\d+)+")
_CVSS = re.compile(r"CVSS:\d\.\d(/[A-Za-z]{1,4}:[A-Za-z0-9.]{1,8}){1,40}")
_MOST = 20  # aliases or fixed versions kept of one advisory
_running = asyncio.Lock()


def settings() -> dict:
    """The advisory_watch block of the component policy."""
    return yaml.safe_load((_DATA / "component_policy.yaml").read_text(encoding="utf-8"))["advisory_watch"]


def read_inventory() -> tuple[list, str]:
    """The components of the generated inventory and the sha256 of the file."""
    raw = (_DATA / "stack_components.json").read_bytes()
    return json.loads(raw)["components"], hashlib.sha256(raw).hexdigest()


def _key(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _list(value) -> list:
    return value if isinstance(value, list) else []


def query_of(component: dict, ecosystems: dict) -> dict | None:
    """What the source is asked about a component; None when it has no ecosystem there or no plain version."""
    ecosystem, version = ecosystems.get(component["kind"]), component.get("version") or ""
    if not ecosystem or not _PLAIN_VERSION.fullmatch(version):
        return None
    name = _key(component["name"]) if component["kind"] == "pypi" else component["name"].lower()
    return {"package": {"name": name, "ecosystem": ecosystem}, "version": version}


# ── Typed fields ───────────────────────────────────────────────────────────────

def _identifier(value) -> str | None:
    return value if isinstance(value, str) and _ID.fullmatch(value) else None


def _moment(value) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _fixed_versions(record: dict, query: dict) -> list:
    """The versions the record says fix the package that was asked about."""
    fixed = set()
    for affected in _list(record.get("affected")):
        package = affected.get("package") if isinstance(affected, dict) else None
        if not isinstance(package, dict) or package.get("ecosystem") != query["package"]["ecosystem"] \
                or _key(str(package.get("name"))) != _key(query["package"]["name"]):
            continue
        for found in _list(affected.get("ranges")):
            for event in _list(found.get("events") if isinstance(found, dict) else None):
                version = event.get("fixed") if isinstance(event, dict) else None
                if isinstance(version, str) and _VERSION.fullmatch(version):
                    fixed.add(version)
    return sorted(fixed)[:_MOST]


def typed_advisory(record, query: dict) -> dict | None:
    """The typed fields of a record of the source; None when it has no id of the known form.

    Summary, details, references and every other text of the record are left behind.
    """
    advisory_id = _identifier(record.get("id")) if isinstance(record, dict) else None
    if not advisory_id:
        return None
    severity = record.get("database_specific")
    severity = str(severity.get("severity") or "").lower() if isinstance(severity, dict) else ""
    vectors = [entry.get("score") for entry in _list(record.get("severity")) if isinstance(entry, dict)]
    return {
        "advisory_id": advisory_id,
        "aliases": sorted({alias for alias in map(_identifier, _list(record.get("aliases"))) if alias})[:_MOST],
        "severity": severity if severity in SEVERITIES else "unknown",
        "cvss_vector": next((v for v in vectors if isinstance(v, str) and _CVSS.fullmatch(v)), None),
        "fixed_versions": _fixed_versions(record, query),
        "published_at": _moment(record.get("published")),
        "modified_at": _moment(record.get("modified")),
    }


# ── The source ─────────────────────────────────────────────────────────────────

class OsvClient:
    """The two requests the watch makes: a batch of package queries, and one advisory by its id."""

    def __init__(self, watch: dict):
        self._url, self._timeout = watch["url"].rstrip("/"), watch["timeout_seconds"]

    async def query_batch(self, queries: list) -> list:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            answer = await client.post(f"{self._url}/querybatch", json={"queries": queries})
            answer.raise_for_status()
            return answer.json()["results"]

    async def advisory(self, advisory_id: str) -> dict:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            answer = await client.get(f"{self._url}/vulns/{advisory_id}")
            answer.raise_for_status()
            return answer.json()


async def _ids(asked: dict, client, watch: dict) -> tuple[dict, set]:
    """The advisory ids the source names for each query, and the queries it did not answer in full."""
    ids, failed = {index: set() for index in asked}, set()
    pending = list(asked.items())
    for _ in range(watch["pages"]):
        following = []
        for start in range(0, len(pending), watch["batch"]):
            part = pending[start:start + watch["batch"]]
            try:
                results = await client.query_batch([query for _, query in part])
                if not isinstance(results, list) or len(results) != len(part):
                    raise ValueError("answer does not match the queries")
            except Exception as error:
                logger.warning("Advisory watch: %d queries unanswered (%s)", len(part), type(error).__name__)
                failed.update(index for index, _ in part)
                continue
            for (index, query), result in zip(part, results):
                result = result if isinstance(result, dict) else {}
                named = [entry.get("id") for entry in _list(result.get("vulns")) if isinstance(entry, dict)]
                ids[index].update(filter(None, map(_identifier, named)))
                if result.get("next_page_token"):
                    following.append((index, {**asked[index], "page_token": result["next_page_token"]}))
        pending = following
        if not pending:
            break
    failed.update(index for index, _ in pending)
    return ids, failed


async def look_up(components: list, client, watch: dict) -> dict:
    """Ask the source about every component it covers.

    `advisories`: the typed advisories of each answered component, by its place in `components`;
    `answered` and `failed`: the places of the components asked about; `not_covered`: how many
    components the source cannot be asked about (an image, a model, a library with no version).
    """
    asked = {index: query for index, component in enumerate(components)
             if (query := query_of(component, watch["ecosystems"]))}
    ids, failed = await _ids(asked, client, watch)
    records = {}
    for advisory_id in sorted({name for index, names in ids.items() if index not in failed for name in names}):
        try:
            record = await client.advisory(advisory_id)
            if not isinstance(record, dict):
                raise ValueError("answer is not a record")
            records[advisory_id] = {**record, "id": advisory_id}
        except Exception as error:
            logger.warning("Advisory watch: %s unanswered (%s)", advisory_id, type(error).__name__)
    failed.update(index for index, names in ids.items() if names - set(records))
    answered = set(asked) - failed
    advisories = {index: [typed for name in sorted(ids[index]) if (typed := typed_advisory(records[name], asked[index]))]
                  for index in answered}
    return {"advisories": advisories, "answered": answered, "failed": failed, "not_covered": len(components) - len(asked)}


# ── The rows ───────────────────────────────────────────────────────────────────

async def _sync_components(db, inventory: list, ecosystems: dict, now: datetime) -> dict:
    """Make the table say what the inventory says; a component it no longer names becomes inactive."""
    held = {(row.kind, row.name, row.version): row for row in (await db.execute(select(StackComponent))).scalars().all()}
    current = {}
    for index, component in enumerate(inventory):
        key = (component["kind"], component["name"], component["version"])
        row = held.pop(key, None)
        if row is None:
            row = StackComponent(kind=key[0], name=key[1], version=key[2], first_seen=now)
            db.add(row)
        row.ecosystem, row.location, row.digest = ecosystems.get(key[0]), component["where"], component["digest"] or None
        row.licence, row.licence_source = component["licence"], component["licence_source"]
        row.active, row.inactive_since, row.last_seen = True, None, now
        current[index] = row
    for row in held.values():
        if row.active:
            row.active, row.inactive_since = False, now
    await db.flush()
    return current


async def _store_advisories(db, current: dict, looked: dict, source: str, now: datetime) -> tuple[int, int]:
    """Add what is new, refresh what was returned, close what belongs to a component that left.

    An open advisory the run did not return stays open. Returns (new, open).
    """
    rows = (await db.execute(select(SecurityAdvisory))).scalars().all()
    held = {(row.advisory_id, row.component_id): row for row in rows}
    new = 0
    for index, found in looked["advisories"].items():
        for fields in found:
            row = held.get((fields["advisory_id"], current[index].id))
            if row is None:
                row = SecurityAdvisory(advisory_id=fields["advisory_id"], component_id=current[index].id,
                                       source=source, first_seen=now)
                db.add(row)
                rows.append(row)
                new += 1
            for name, value in fields.items():
                setattr(row, name, value)
            row.status, row.closed_at, row.last_seen = "open", None, now
    active = {row.id for row in current.values()}
    for row in rows:
        if row.status == "open" and row.component_id not in active:
            row.status, row.closed_at = "resolved", now
    return new, sum(1 for row in rows if row.status == "open")


async def _clean_up(db, watch: dict, run_id, now: datetime) -> None:
    """Delete what the clean-up rules of the three tables name. An open advisory is never deleted."""
    await db.flush()
    closed_before = now - timedelta(days=watch["keep_closed_days"])
    await db.execute(delete(SecurityAdvisory).where(
        SecurityAdvisory.status != "open", SecurityAdvisory.closed_at < closed_before))
    await db.execute(delete(StackComponent).where(
        StackComponent.active.is_(False), StackComponent.inactive_since < closed_before,
        StackComponent.id.not_in(select(SecurityAdvisory.component_id))))
    last_ok = (await db.execute(
        select(AdvisoryScanRun.id).where(AdvisoryScanRun.status == "ok")
        .order_by(AdvisoryScanRun.started_at.desc()).limit(1))).scalar()
    await db.execute(delete(AdvisoryScanRun).where(
        AdvisoryScanRun.started_at < now - timedelta(days=watch["keep_run_days"]),
        AdvisoryScanRun.id.not_in([found for found in (last_ok, run_id) if found])))


async def _work(db, client, run_id, now: datetime) -> dict:
    watch = settings()
    inventory, digest = read_inventory()
    if not inventory:
        raise ValueError("the inventory names no component")
    looked = await look_up(inventory, client or OsvClient(watch), watch)
    current = await _sync_components(db, inventory, watch["ecosystems"], now)
    new, still_open = await _store_advisories(db, current, looked, watch["source"], now)
    await _clean_up(db, watch, run_id, now)
    status = "ok" if not looked["failed"] else "partial" if looked["answered"] else "failed"
    return {"status": status, "source": watch["source"], "inventory_hash": digest, "components": len(inventory),
            "not_covered": looked["not_covered"], "queries_ok": len(looked["answered"]),
            "queries_failed": len(looked["failed"]), "new_advisories": new, "open_advisories": still_open,
            "error": "the source did not answer every query" if looked["failed"] else None}


async def run_scan(sessions, client=None) -> dict:
    """One run of the watch. Its row is written before the first request and closed whatever happens."""
    if _running.locked():
        return {"status": "already_running"}
    async with _running, sessions() as db:
        now = datetime.now(timezone.utc)
        await db.execute(update(AdvisoryScanRun).where(AdvisoryScanRun.status == "running")
                         .values(status="failed", finished_at=now, error="interrupted"))
        run = AdvisoryScanRun(started_at=now, status="running")
        db.add(run)
        await db.commit()
        run_id = run.id
        try:
            result = await _work(db, client, run_id, now)
        except Exception as error:
            await db.rollback()
            logger.warning("Advisory watch: the run failed (%s)", type(error).__name__, exc_info=True)
            result = {"status": "failed", "error": type(error).__name__}
        await db.execute(update(AdvisoryScanRun).where(AdvisoryScanRun.id == run_id)
                         .values(finished_at=datetime.now(timezone.utc), **result))
        await db.commit()
        return {"run_id": str(run_id), **result}


def freshness(last_ok: datetime | None, now: datetime, stale_hours: float) -> dict:
    """How far the list can be trusted: `never` (no complete run), `stale` or `current`."""
    if last_ok is None:
        return {"state": "never", "last_ok_age_hours": None}
    age = (now - last_ok).total_seconds() / 3600
    return {"state": "stale" if age > stale_hours else "current", "last_ok_age_hours": round(age, 1)}
