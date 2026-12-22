"""16-R: one row per request the API served, written outside the request (aria_engine.request_log).

A row holds the time, the method, the route's path template, the status, the duration, who
called and the tables the ORM read and wrote while the request was served. It never holds the
real path, a query string, a body, an address, a key or the value of any other header.

How a row travels: RequestLogMiddleware (pure ASGI) reads the clock, lets the request through,
and at the end of the response puts one row in a queue in memory. One writer task takes the
queue in batches and writes them with a session of its own, so the session of a request is sent
nothing more than before. A full queue drops its oldest rows and counts them; a write that fails
loses its batch and is said once in the log; neither reaches a request.

The status is the one the application sent. When a handler raises and nothing was sent, the row
says 500, whatever the outer exception handler then answers (503 for a database error): that
handler runs outside every middleware. A request refused before the routes (rate limit) or that
matched no route is stored under "(no route)".

Who is calling (a description, never an authorisation: nothing may grant or refuse on it): the
names of aria_skills/request_origin.py and aria_skills/turn_identity.py. A good signature gives
the agent and the session and sets ``signed``; without one they are what the caller said. A
request the API key refused (401) keeps none of them.

Which tables: SQLAlchemy events on the Session class fill a collector held in a context variable.
Seen: every statement a session executes (the tables of a SELECT are read; the target of an
INSERT, UPDATE or DELETE is written and the other tables of that statement are read) and every
flush (the tables of new, changed and deleted rows are written; a merge ends in one). Not seen: a
raw text() statement (counted in ``raw_statements``), a statement sent on a connection without a
session, work in a thread of an executor, and whatever runs after the response ended (a
background task, a job the request started): the collector closes with the response.

The log never shows itself: its own table (the name is the model's) is never collected, the
writer and the removal of old rows run outside any request, and its read route is left out.

Settings: section ``request_log`` of aria_models/workspace.yaml. The writer reads the section
again when the file changed, at most ``flush_seconds`` later, so ``enabled: false`` stops the
recording without a restart.

The private-delegation guard below is experimental and hard-disabled: no production producer
currently reports all server-loaded sessions. When enabled it redacts unclassified delegation
routes, requests naming a caller session and session-targeted signed/tool requests, which may
include unrelated ambiguous requests. It cannot cover delegation traffic with no recognized
signal, already buffered or dequeued rows, or writes from other/older processes; it is not a
privacy or erasure guarantee.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import delete, event, func, insert, select
from sqlalchemy.orm import Session, object_mapper
from sqlalchemy.sql import visitors
from sqlalchemy.sql.elements import TextClause
from sqlalchemy.sql.schema import Table
from sqlalchemy.sql.selectable import TextualSelect

from aria_models import workspace
from aria_models.loader import _load_yaml_or_json
from aria_skills import request_origin, turn_identity
from aria_skills.request_origin import plain

logger = logging.getLogger("aria.request_log")

TOOL, OPERATOR_CHAT, OTHER = "tool", "operator_chat", "other"
NO_ROUTE = "(no route)"   # no route matched, or the request was refused before the routes
PRUNE_LOCK = "aria.cleanup.request_log"
_AFTER_A_FAILURE_SECONDS = 5
_NOBODY = {"caller": OTHER, "agent_id": None, "session_id": None, "signed": False, "skill": None, "tool": None}
_NAME_CHARS, _METHOD_CHARS, _ROUTE_CHARS = 100, 10, 300   # the widths of the columns
_said_once: set[str] = set()

# Incomplete until every delegation producer supplies server-derived lineage and all writers are coordinated.
_PRIVATE_DELEGATION_LOG_GUARD_ENABLED = False
_PRIVACY_SCOPE_KEY = object()
PRIVATE_ROUTE = "(redacted)"
PRIVATE_DELEGATION, UNKNOWN = "private_delegation", "unknown"


def _once(what: str, exc: BaseException) -> None:
    """One line per kind of failure and per process: a failure here never reaches a request."""
    if what not in _said_once:
        _said_once.add(what)
        logger.warning("Request log: %s failed (%s). Said once; requests are served as before.", what, type(exc).__name__)


# ── Settings ─────────────────────────────────────────────────────────────────

_settings: dict | None = None
_catalog_seen = 0.0


def checked(section) -> dict:
    """The section ``request_log`` in the form this module reads; ValueError when it is not well formed."""
    if not isinstance(section, dict) or not isinstance(section.get("enabled"), bool):
        raise ValueError("workspace.yaml: 'request_log.enabled' must be true or false")
    for name in ("left_out", "chat_routes"):
        paths = section.get(name)
        if not isinstance(paths, list) or not all(isinstance(path, str) and path.startswith("/") for path in paths):
            raise ValueError(f"workspace.yaml: 'request_log.{name}' must be a list of paths that start with /")
    return {**section, "left_out": tuple(section["left_out"]), "chat_routes": tuple(section["chat_routes"])}


def settings() -> dict:
    global _settings
    if _settings is None:
        _settings = checked(workspace.value("request_log"))
    return _settings


def reread_catalog() -> bool:
    """Take the section again when the catalog file changed. A file that is not well formed changes nothing."""
    global _settings, _catalog_seen
    try:
        changed = workspace.CATALOG_PATH.stat().st_mtime
        if changed == _catalog_seen:
            return False
        _catalog_seen = changed
        _settings = checked(workspace.check_workspace(_load_yaml_or_json(workspace.CATALOG_PATH))["request_log"])
        return True
    except Exception as exc:
        _once("the read of the catalog", exc)
        return False


# ── Which tables ─────────────────────────────────────────────────────────────

class Collector:
    """The tables the ORM read and wrote for one request, and its raw statements; closed with the response."""

    __slots__ = ("read", "written", "raw", "open")

    def __init__(self):
        self.read, self.written, self.raw, self.open = set(), set(), 0, True


_tables: ContextVar[Collector | None] = ContextVar("aria_request_tables", default=None)
_own: str | None = None


def own_table() -> str:
    """schema.table of the log itself, from its model: no row and no answer names it as a table touched."""
    global _own
    if _own is None:
        from db.models import RequestLog

        _own = RequestLog.__table__.fullname
    return _own


def _collecting() -> Collector | None:
    held = _tables.get()
    return held if held is not None and held.open else None


def tables_of(element) -> set[str]:
    """schema.table of every table under ``element``: named in it, behind one of its columns or behind an alias."""
    found = set()
    for part in visitors.iterate(element):
        source = part if isinstance(part, Table) else getattr(part, "table", None)
        while source is not None and not isinstance(source, Table):
            source = getattr(source, "element", None)
        if source is not None:
            found.add(source.fullname)
    return found


def _on_execute(state) -> None:
    held = _collecting()
    if held is None:
        return
    try:
        statement = state.statement
        if isinstance(statement, (TextClause, TextualSelect)):
            held.raw += 1
            return
        writes = state.is_insert or state.is_update or state.is_delete
        written = tables_of(statement.table) if writes else set()
        held.written |= written - {own_table()}
        held.read |= tables_of(statement) - written - {own_table()}
    except Exception as exc:
        _once("the tables of a statement", exc)


def _on_flush(session, flush_context) -> None:
    held = _collecting()
    if held is None:
        return
    try:
        changed = [row for row in session.dirty if session.is_modified(row)]
        for row in (*session.new, *session.deleted, *changed):
            held.written.update(table.fullname for table in object_mapper(row).tables)
        held.written.discard(own_table())
    except Exception as exc:
        _once("the tables of a flush", exc)


def listen() -> None:
    """Fill the collector from every session of this process. Without a request there is no collector."""
    for name, listener in (("do_orm_execute", _on_execute), ("after_flush", _on_flush)):
        if not event.contains(Session, name, listener):
            event.listen(Session, name, listener)


# ── Who is calling ───────────────────────────────────────────────────────────

# A browser sends this with every request it makes itself. The operator's browser reaches the API
# through the reverse proxy as well as through the web container, which names itself: a request
# that says nothing but carries this header is the dashboard too. A description, like the others.
BROWSER_HEADER = "Sec-Fetch-Mode"

_READ_HEADERS = {name.lower().encode(): name for name in (
    turn_identity.AGENT_HEADER, turn_identity.SESSION_HEADER, turn_identity.SIGNED_AT_HEADER,
    turn_identity.SIGNATURE_HEADER, request_origin.SKILL_HEADER, request_origin.TOOL_HEADER,
    request_origin.CALLER_HEADER, BROWSER_HEADER,
)}


def _said(scope) -> dict[str, str]:
    """The headers this module reads, by name. No other header is looked at."""
    return {_READ_HEADERS[name]: value.decode("latin-1")
            for name, value in scope.get("headers") or () if name in _READ_HEADERS}


def caller_of(headers, *, verified=None, verify=True) -> dict:
    """Who a request says it is, for the row. ``headers`` is any mapping with ``get``. Proves nothing."""
    turn = (turn_identity.verified_turn(headers) if verify and headers.get(turn_identity.SIGNATURE_HEADER)
            else verified)
    agent, session = turn or (headers.get(turn_identity.AGENT_HEADER), headers.get(turn_identity.SESSION_HEADER))
    skill = plain(headers.get(request_origin.SKILL_HEADER), _NAME_CHARS)
    tool = plain(headers.get(request_origin.TOOL_HEADER))
    said = (headers.get(request_origin.CALLER_HEADER) or "").strip().lower()
    kind = (TOOL if skill or tool else said if said in (request_origin.DASHBOARD, request_origin.SCHEDULER)
            else request_origin.DASHBOARD if headers.get(BROWSER_HEADER) else OTHER)
    return {"caller": kind, "agent_id": plain(agent, _NAME_CHARS) or None, "session_id": plain(session, _NAME_CHARS) or None,
            "signed": turn is not None, "skill": skill or None, "tool": tool or None}


# ── One request ──────────────────────────────────────────────────────────────

def observe_delegation_privacy(scope, classification, session_ids=()) -> None:
    """Capture trusted server-derived delegation facts before the response is queued.

    Internal producers must derive classification and IDs from authoritative server data, report
    every associated session, and mark missing/ambiguous evidence UNKNOWN. Headers, claimed
    identity and signatures do not establish privacy. The independently gated enqueue producer
    covers only some successful requests and cannot prove complete lineage.
    """
    served = scope.get(_PRIVACY_SCOPE_KEY)
    if served is None or served.ended or not served.privacy_guard:
        return
    served.privacy_complete = False
    served.privacy_observed = True
    try:
        if isinstance(session_ids, (str, bytes)):
            raise ValueError("session_ids must be an iterable of IDs")
        ids = {str(UUID(str(session_id))) for session_id in session_ids}
    except Exception:
        served.privacy_unknown = True
        return
    served.privacy_ids.update(ids)
    if classification == PRIVATE_DELEGATION:
        served.privacy_private = True
    elif classification != OTHER:
        served.privacy_unknown = True


def complete_delegation_privacy(scope) -> None:
    """The trusted producer has reported all lineage facts associated with this request."""
    served = scope.get(_PRIVACY_SCOPE_KEY)
    if served is not None and not served.ended and served.privacy_guard:
        served.privacy_complete = True


def _redact_unproven_private_row(scope, served, row):
    """Redact private or specifically identified ambiguous delegation requests before enqueue."""
    params = scope.get("path_params") or {}
    ids = set()
    for value in (row["session_id"], params.get("session_id"), params.get("parent_session_id")):
        if value:
            try:
                ids.add(str(UUID(str(value))))
            except ValueError:
                ids.add(str(value))
    path, root = scope.get("path") or "", scope.get("root_path") or ""
    if root and path.startswith(root + "/"):
        path = path[len(root):]
    routes = ("/engine/chat/delegations", "/engine/chat/delegation-snapshot", "/engine/chat/delegation-events")
    delegation_route = any(
        candidate == route or candidate.startswith(route + "/")
        for candidate in (path, row["route"]) for route in routes
    )
    signed_or_tool = bool(_said(scope).get(turn_identity.SIGNATURE_HEADER) or row["skill"] or row["tool"])
    associated = served.privacy_observed or delegation_route or bool(row["session_id"]) or bool(ids and signed_or_tool)
    unknown = (served.privacy_unknown or not served.privacy_observed or not served.privacy_complete or not served.privacy_ids
               or not ids.issubset(served.privacy_ids))
    if served.privacy_private or (unknown and associated):
        row.update(caller=OTHER, agent_id=None, session_id=None, signed=False, skill=None, tool=None,
                   route=PRIVATE_ROUTE, tables_read=[], tables_written=[], raw_statements=0)


def left_out(scope) -> bool:
    """Whether the path, without the API's root path, is one of ``left_out`` or lies under one."""
    path, root = scope.get("path") or "", scope.get("root_path") or ""
    if root and path.startswith(root + "/"):
        path = path[len(root):]
    return any(path == prefix or path.startswith(prefix + "/") for prefix in settings()["left_out"])


class _Served:
    """One request while it is served; ``end`` queues its row once, when the response ends."""

    __slots__ = ("at", "clock", "who", "tables", "status", "ended", "privacy_guard", "privacy_private",
                 "privacy_unknown", "privacy_observed", "privacy_complete", "privacy_ids")

    def __init__(self, scope):
        self.at, self.clock = datetime.now(timezone.utc), time.perf_counter()
        self.who, self.status, self.ended = caller_of(_said(scope), verify=False), None, False
        self.tables = Collector()
        self.privacy_guard = _PRIVATE_DELEGATION_LOG_GUARD_ENABLED
        self.privacy_private = self.privacy_unknown = self.privacy_observed = self.privacy_complete = False
        self.privacy_ids = set()
        if self.privacy_guard:
            scope[_PRIVACY_SCOPE_KEY] = self
        _tables.set(self.tables)

    def end(self, scope) -> None:
        if self.ended:
            return
        self.ended = True
        try:
            self.tables.open = False
            verified = scope.get("state", {}).get("_aria_verified_turn")
            self.who = caller_of(_said(scope), verified=verified[:2] if verified else None, verify=False)
            row = row_of(scope, self)
            if self.privacy_guard:
                _redact_unproven_private_row(scope, self, row)
            recorder.put(row)
        except Exception as exc:
            _once("the row of a request", exc)


def row_of(scope, served: _Served) -> dict:
    held = settings()
    route = getattr(scope.get("route"), "path", None) or NO_ROUTE
    status = served.status or 500   # the application raised before it answered
    who = dict(_NOBODY if status == 401 else served.who)
    if who["caller"] == request_origin.DASHBOARD and route.startswith(held["chat_routes"]):
        who["caller"] = OPERATOR_CHAT
    return {
        "at": served.at, "method": plain(scope.get("method"), _METHOD_CHARS) or "?", "route": route[:_ROUTE_CHARS],
        "status": status, "duration_ms": int((time.perf_counter() - served.clock) * 1000), **who,
        "tables_read": sorted(served.tables.read)[:held["tables_per_row"]],
        "tables_written": sorted(served.tables.written)[:held["tables_per_row"]],
        "raw_statements": served.tables.raw,
    }


def _begin(scope) -> _Served | None:
    """The request while it is served, or None for what is not recorded. Never raises."""
    try:
        if scope["type"] != "http" or not settings()["enabled"] or left_out(scope):
            return None
        return _Served(scope)
    except Exception as exc:
        _once("the start of a row", exc)
        return None


class RequestLogMiddleware:
    """Pure ASGI, HTTP only (a WebSocket is passed through unseen). On the path of a request it
    reads the clock and, after the last part of the response was sent, puts one row in the queue:
    a streamed answer is one row, at its end, with its whole duration. It awaits nothing of its own."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        served = _begin(scope)
        if served is None:
            await self.app(scope, receive, send)
            return

        async def send_and_see(message):
            if message["type"] == "http.response.start":
                served.status = message.get("status")
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body"):
                served.end(scope)

        try:
            await self.app(scope, receive, send_and_see)
        finally:
            served.end(scope)
            scope.pop(_PRIVACY_SCOPE_KEY, None)


# ── The queue and its writer ─────────────────────────────────────────────────

class Recorder:
    """The rows not yet written, and what became of the others."""

    def __init__(self):
        self.rows: deque = deque()
        self.written = self.dropped = self.failed = 0
        self._full = asyncio.Event()
        self._pruned = time.monotonic()

    def put(self, row: dict) -> None:
        """Queue one row. Never waits: a full queue loses its oldest rows, and the loss is counted."""
        held = settings()
        while len(self.rows) >= held["queue"]:
            self.rows.popleft()
            self.dropped += 1
        self.rows.append(row)
        if len(self.rows) >= held["batch"]:
            self._full.set()

    async def _write(self, sessions, batch: list) -> None:
        from db.models import RequestLog

        async with sessions() as db:
            await db.execute(insert(RequestLog), batch)
            await db.commit()

    async def flush(self, sessions) -> int:
        """Write what is queued, one batch per statement; the rows written. A batch that fails is lost and counted."""
        total = 0
        while self.rows:
            batch = [self.rows.popleft() for _ in range(min(len(self.rows), settings()["batch"]))]
            try:
                await self._write(sessions, batch)
            except Exception as exc:
                self.failed += len(batch)
                _once("the write of a batch", exc)
                break
            except BaseException:   # cancelled in the middle of a write: the batch waits for the last flush
                self.rows.extendleft(reversed(batch))
                raise
            self.written += len(batch)
            total += len(batch)
        return total

    async def _prune_when_due(self, sessions) -> None:
        if time.monotonic() - self._pruned < settings()["prune_seconds"]:
            return
        self._pruned = time.monotonic()
        removed, _ = await remove_old(sessions)
        if removed:
            logger.info("Request log: %d rows older than %s days removed", removed, settings()["days"])

    async def run(self, sessions) -> None:
        """Write the queue until cancelled: when a batch is full, and every ``flush_seconds``."""
        self._pruned = time.monotonic()   # never at start-up: the first removal is one period after this start
        while True:
            try:
                try:
                    await asyncio.wait_for(self._full.wait(), timeout=settings()["flush_seconds"])
                except asyncio.TimeoutError:
                    pass
                self._full.clear()
                await self.flush(sessions)
                reread_catalog()
                await self._prune_when_due(sessions)
            except Exception as exc:   # the writer ends only when it is cancelled
                _once("the writer", exc)
                await asyncio.sleep(_AFTER_A_FAILURE_SECONDS)

    def stats(self) -> dict:
        return {"enabled": settings()["enabled"], "queued": len(self.rows), "written": self.written,
                "dropped": self.dropped, "failed": self.failed}


recorder = Recorder()


def start(sessions) -> asyncio.Task:
    """Start the writer of this process; ``sessions`` opens a session of its own for each write."""
    return asyncio.create_task(recorder.run(sessions), name="request-log-writer")


async def stop(task: asyncio.Task, sessions) -> None:
    """Stop the writer and write what is still queued, for at most one ``flush_seconds``. Never raises."""
    task.cancel()
    try:
        await task
    except BaseException:
        pass
    try:
        await asyncio.wait_for(recorder.flush(sessions), timeout=settings()["flush_seconds"])
    except Exception as exc:
        _once("the last write", exc)


# ── What removes the rows ────────────────────────────────────────────────────

def _kept_since(now: datetime | None = None) -> datetime:
    return (now or datetime.now(timezone.utc)) - timedelta(days=settings()["days"])


async def _old_batch(db, batch: int, before: datetime) -> int:
    from db.models import RequestLog

    old = select(RequestLog.id).where(RequestLog.at < before).order_by(RequestLog.at).limit(batch)
    done = await db.execute(
        delete(RequestLog).where(RequestLog.id.in_(old)).execution_options(synchronize_session=False))
    return int(done.rowcount or 0)


async def remove_old(sessions, batch: int | None = None, now: datetime | None = None) -> tuple[int, bool]:
    """Delete the rows older than ``request_log.days``, in batches under the command's lock.

    Without an export: a row is a measure, not content. Returns the rows removed and whether
    the run ended by itself (False: another run held the lock).
    """
    from cleanup_commands import _in_batches

    before = _kept_since(now)
    return await _in_batches(sessions, PRUNE_LOCK, lambda db: _old_batch(db, batch or settings()["batch"], before))


async def prune(sessions, act: bool, batch: int | None = None, now: datetime | None = None) -> dict:
    """Count, and with ``act`` remove, the rows older than ``request_log.days`` (cleanup_commands.py request-log)."""
    from db.models import RequestLog

    rows = select(func.count()).select_from(RequestLog)
    async with sessions() as db:
        counts = [int((await db.execute(statement)).scalar() or 0)
                  for statement in (rows, rows.where(RequestLog.at < _kept_since(now)))]
    report = {"days": settings()["days"], "before": dict(zip(("rows", "old"), counts))}
    if not act:
        return report
    removed, ended = await remove_old(sessions, batch, now)
    return {**report, "removed": removed, "lock_was_held": not ended}


def prune_lines(report: dict) -> list[str]:
    before = report["before"]
    lines = [f"rows in aria_engine.request_log: {before['rows']}",
             f"older than {report['days']} days (request_log.days of the catalog): {before['old']}"]
    if "removed" not in report:
        return lines + [f"a run with --yes deletes {before['old']} rows, without an export: a row is a measure, not content"]
    return lines + [f"deleted: {report['removed']} rows"]
