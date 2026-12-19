"""16-R: what the request log measured, read (aria_engine.request_log).

Plain async functions over a session; the route is routers/flow_measured.py. A row of the log
holds the tables of one request in two lists, so the table is read in groups (one per pair of
lists) and a group is split by table here: the statements are a GROUP BY with COUNT ... FILTER
and, for one table, jsonb @>. The log's own table is never answered as a table touched.
Limits: ``request_log.read`` of aria_models/workspace.yaml.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select

import request_log
from db.models import RequestLog

FAILURE_STATUS = 400   # refused or failed: the caller did not get what it asked for
_KEYS = ("skill", "tool", "agent", "method", "route", "table", "access")
_MEASURES = (
    func.count().label("requests"),
    func.count().filter(RequestLog.status >= FAILURE_STATUS).label("failures"),
    func.coalesce(func.sum(RequestLog.duration_ms), 0).label("ms"),
)


def _limits() -> dict:
    return request_log.settings()["read"]


def _grouped(since: datetime, until: datetime, *group):
    statement = select(*group, *_MEASURES).where(RequestLog.at >= since, RequestLog.at < until)
    return statement.group_by(*group).order_by(func.count().desc())


def _measure(requests, failures, ms) -> dict:
    return {"requests": int(requests), "failures": int(failures), "ms_avg": round(float(ms) / requests, 1) if requests else 0.0}


def paths_statement(since, until, *, tool=None, skill=None, agent=None, session=None, route=None, table=None):
    """The groups of the period: who called which route, with the two lists of tables of its requests."""
    statement = _grouped(since, until, RequestLog.skill, RequestLog.tool, RequestLog.agent_id, RequestLog.method,
                         RequestLog.route, RequestLog.tables_read, RequestLog.tables_written)
    asked = ((RequestLog.tool, tool), (RequestLog.skill, skill), (RequestLog.agent_id, agent),
             (RequestLog.session_id, session), (RequestLog.route, route))
    for column, value in asked:
        if value is not None:
            statement = statement.where(column == str(value))
    if table is not None:
        statement = statement.where(or_(RequestLog.tables_read.contains([table]), RequestLog.tables_written.contains([table])))
    return statement.limit(_limits()["max_groups"] + 1)


def split_by_table(groups, table: str | None = None) -> list[dict]:
    """One row per skill, tool, agent, method, route, table and access; a request that touched no table keeps one row."""
    own, totals = request_log.own_table(), {}
    for skill, tool, agent, method, route, read, written, requests, failures, ms in groups:
        touched = [(name, "read") for name in read or ()] + [(name, "write") for name in written or ()]
        touched = [(name, access) for name, access in touched if name != own and table in (None, name)]
        for name, access in touched or ([(None, None)] if table is None else []):
            total = totals.setdefault((skill, tool, agent, method, route, name, access), [0, 0, 0])
            total[0], total[1], total[2] = total[0] + requests, total[1] + failures, total[2] + ms
    rows = [{**dict(zip(_KEYS, key)), **_measure(*total)} for key, total in totals.items()]
    return sorted(rows, key=lambda row: (-row["requests"], str(row["route"]), str(row["table"]), str(row["access"])))


async def _paths(db, since, until, limit=None, **asked) -> tuple[list[dict], bool]:
    """The rows of measured_paths and whether something was cut (more groups or more rows than the limits)."""
    limits = _limits()
    limit = max(1, min(int(limit or limits["default_limit"]), limits["max_limit"]))
    groups = (await db.execute(paths_statement(since, until, **asked))).all()
    rows = split_by_table(groups[:limits["max_groups"]], asked.get("table"))
    return rows[:limit], len(groups) > limits["max_groups"] or len(rows) > limit


async def measured_paths(db, since, until, *, tool=None, skill=None, agent=None, session=None, route=None,
                         table=None, limit=None) -> list[dict]:
    """Rows {skill, tool, agent, method, route, table, access: read|write, requests, failures, ms_avg} of the period.

    Most requests first, at most ``limit`` rows (the catalog's default and maximum). ``table`` and
    ``access`` are None for requests that touched no table through the ORM.
    """
    rows, _ = await _paths(db, since, until, limit, tool=tool, skill=skill, agent=agent, session=session,
                           route=route, table=table)
    return rows


async def measured_callers(db, since, until) -> list[dict]:
    """Rows {caller, method, route, requests, failures, ms_avg}: the requests of the period by kind of caller and route."""
    statement = _grouped(since, until, RequestLog.caller, RequestLog.method, RequestLog.route).limit(_limits()["max_limit"])
    return [{"caller": caller, "method": method, "route": route, **_measure(requests, failures, ms)}
            for caller, method, route, requests, failures, ms in (await db.execute(statement)).all()]


async def recording_since(db) -> datetime | None:
    """The time of the oldest row: from when the measure exists."""
    return (await db.execute(select(func.min(RequestLog.at)))).scalar() or None


async def measured(db, minutes=None, *, limit=None, now: datetime | None = None, **asked) -> dict:
    """The answer of GET /flow/measured: the period, the paths, the callers, what was cut, since when it is recorded."""
    limits = _limits()
    minutes = max(1, min(int(minutes or limits["default_minutes"]), limits["max_minutes"]))
    until = now or datetime.now(timezone.utc)
    since = until - timedelta(minutes=minutes)
    paths, cut = await _paths(db, since, until, limit, **asked)
    oldest = await recording_since(db)
    return {
        "since": since.isoformat(), "until": until.isoformat(), "minutes": minutes,
        "paths": paths, "callers": await measured_callers(db, since, until),
        "cut": {"paths": cut, "limit": len(paths) if cut else None, "max_minutes": limits["max_minutes"]},
        "recording_since": oldest.isoformat() if oldest else None,
        "recording": request_log.recorder.stats(),
    }
