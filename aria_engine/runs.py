"""Runs: one row per attempt of a scheduled job and per turn of a delegated session (DA-4).

The scheduler opens and ends the runs of its jobs. The engine ties a turn to its run when the
turn starts (``begin_turn``) and ends the runs it opened itself (``ends_its_run``). While a run
is the run of a task, the rows of aria_data.model_usage written in that task carry its id
(aria_engine/telemetry.py); the provider requests of a run are counted from those rows when it
ends. A run row is kept for good: its session can be archived and purged, the run stays.

Nothing here raises: a run that cannot be written is logged, and the job or the turn goes on.
"""
import asyncio
import functools
import logging
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone

from sqlalchemy import func, select, update

from aria_engine.turn_outcome import TURN_CUT, UNANSWERED

logger = logging.getLogger("aria.engine.runs")

# kind of a run
CRON = "cron"              # an attempt of a scheduled job
DELEGATION = "delegation"  # a turn of a session that another session started
# outcome of a run; NULL while it is open
SUCCESS = "success"
CUT = "cut"                # the engine ended the turn at its budget (aria_engine/turn_outcome.py)
FAILED = "failed"
SKIPPED = "skipped"        # a cycle that the scheduler did not start
# session_type of the session that the scheduler creates for a job
SCHEDULED_SESSION_TYPE = "cron"
# error of a run that a stopped scheduler left open
RESTARTED = "the engine restarted while the run was open"

_current: ContextVar[uuid.UUID | None] = ContextVar("aria_current_run", default=None)
_ended_by_engine: ContextVar[bool] = ContextVar("aria_run_ended_by_engine", default=False)


def current_run_id() -> uuid.UUID | None:
    """The run of this task, or None. The usage rows written in the task carry it."""
    return _current.get()


def outcome_of(result) -> str:
    """The outcome of a turn that returned: CUT when the engine ended it at its budget, else SUCCESS.

    ``result`` is a ChatResponse, or the body that the message route answered with.
    """
    finish = result.get("finish_reason") if isinstance(result, dict) else getattr(result, "finish_reason", None)
    return CUT if finish == TURN_CUT else FAILED if finish == UNANSWERED else SUCCESS


def _as_uuid(value) -> uuid.UUID | None:
    return uuid.UUID(str(value)) if value else None


async def _open_run_of(db, session_id, kind: str | None = None) -> uuid.UUID | None:
    """The newest open run of a session, of ``kind`` when one is named."""
    from db.models import EngineRun

    query = select(EngineRun.id).where(EngineRun.session_id == _as_uuid(session_id), EngineRun.ended_at.is_(None))
    if kind:
        query = query.where(EngineRun.kind == kind)
    return (await db.execute(query.order_by(EngineRun.started_at.desc()).limit(1))).scalar_one_or_none()


async def open_run_of_session(db, session_id) -> uuid.UUID | None:
    """The newest open run of a session, for a row that names it (a ticket run, S-227); None when it has none."""
    if not session_id:
        return None
    try:
        return await _open_run_of(db, session_id)
    except Exception as exc:
        logger.warning("Open run of session %s not read: %s", session_id, exc)
        return None


def runs_started_by(run_id):
    """The ids of the runs that a run started, as a query: what a count that follows a run reads (S-227)."""
    from db.models import EngineRun

    return select(EngineRun.id).where(EngineRun.parent_run_id == run_id)


def cron_runs_since(since):
    """The runs of scheduled jobs started since a moment, counted by outcome, as a query: what
    "Cron runs today" of GET /stats reads (15-H). A run that has not ended counts as "open"."""
    from db.models import EngineRun

    return (select(func.coalesce(EngineRun.outcome, "open"), func.count())
            .where(EngineRun.kind == CRON, EngineRun.started_at >= since)
            .group_by(EngineRun.outcome))


def runs_of_job(job_id: str, limit: int):
    """The latest runs of a job, newest first, as a query: its history in the schedule."""
    from db.models import EngineRun

    return (select(EngineRun).where(EngineRun.kind == CRON, EngineRun.job_id == job_id)
            .order_by(EngineRun.started_at.desc()).limit(limit))


async def open_run(
    db_factory, *, kind: str, job_id: str | None = None, agent_id: str | None = None,
    session_id=None, started_by_session=None,
) -> uuid.UUID | None:
    """Write a run that starts now and make it the run of this task; None when it was not written.

    ``started_by_session`` names the session whose turn started this one: its open run is the parent.
    """
    _current.set(None)
    run_id = uuid.uuid4()
    try:
        from db.models import EngineRun

        async with db_factory() as db:
            parent = await _open_run_of(db, started_by_session) if started_by_session else None
            db.add(EngineRun(
                id=run_id, kind=kind, job_id=job_id, agent_id=agent_id or None,
                session_id=_as_uuid(session_id), parent_run_id=parent,
            ))
            await db.commit()
    except Exception as exc:
        logger.warning("Run not written (%s, job %s): %s", kind, job_id, exc)
        return None
    _current.set(run_id)
    return run_id


async def attach_session(db_factory, session_id) -> None:
    """Name the session of this task's run before its turn starts: the engine finds the run by it."""
    run_id = _current.get()
    if run_id is None:
        return
    try:
        from db.models import EngineRun

        async with db_factory() as db:
            await db.execute(update(EngineRun).where(EngineRun.id == run_id).values(session_id=_as_uuid(session_id)))
            await db.commit()
    except Exception as exc:
        logger.warning("Run %s: session not recorded: %s", run_id, exc)


async def end_run(db_factory, outcome: str, error=None) -> None:
    """End the run of this task: its outcome, the time, and its provider requests counted from the usage rows."""
    run_id = _current.get()
    if run_id is None:
        return
    _current.set(None)
    try:
        from aria_engine.telemetry import PROVIDER_REQUEST_KINDS, stored_text
        from db.models import EngineRun, ModelUsage

        async with db_factory() as db:
            requests = (await db.execute(
                select(func.count()).select_from(ModelUsage)
                .where(ModelUsage.run_id == run_id, ModelUsage.call_kind.in_(sorted(PROVIDER_REQUEST_KINDS)))
            )).scalar_one()
            await db.execute(
                update(EngineRun).where(EngineRun.id == run_id, EngineRun.ended_at.is_(None))
                .values(ended_at=func.now(), outcome=outcome, provider_requests=requests, error=stored_text(error))
            )
            await db.commit()
    except Exception as exc:
        logger.warning("Run %s not ended (%s): %s", run_id, outcome, exc)


async def record_skipped(db_factory, *, job_id: str, agent_id: str | None, reason: str) -> None:
    """A cycle that the scheduler did not start: a run that starts and ends now, with the reason."""
    try:
        from aria_engine.telemetry import stored_text
        from db.models import EngineRun

        now = datetime.now(timezone.utc)
        async with db_factory() as db:
            db.add(EngineRun(
                id=uuid.uuid4(), kind=CRON, job_id=job_id, agent_id=agent_id or None, started_at=now,
                ended_at=now, outcome=SKIPPED, provider_requests=0, error=stored_text(reason),
            ))
            await db.commit()
    except Exception as exc:
        logger.warning("Skipped run not written (job %s): %s", job_id, exc)


async def end_open_runs(db_factory, kind: str) -> None:
    """End the runs of ``kind`` that a stopped process left open: FAILED, with RESTARTED as the error."""
    try:
        from db.models import EngineRun

        async with db_factory() as db:
            await db.execute(
                update(EngineRun).where(EngineRun.kind == kind, EngineRun.ended_at.is_(None))
                .values(ended_at=func.now(), outcome=FAILED, error=RESTARTED)
            )
            await db.commit()
    except Exception as exc:
        logger.warning("Open runs (%s) not ended: %s", kind, exc)


# ── The engine's side: a turn and its run ────────────────────────────────────

async def begin_turn(db_factory, session) -> None:
    """Tie a turn to its run, when its session has one.

    The session of a scheduled job: the open run that the scheduler wrote for it; the scheduler
    ends it. A delegated session (it records the session that started it): a new run, child of
    the open run of that session, ended by ``ends_its_run``. Any other session has no run.
    """
    try:
        if session.session_type == SCHEDULED_SESSION_TYPE:
            async with db_factory() as db:
                _current.set(await _open_run_of(db, session.id, CRON))
            return
        from deps import SESSION_STARTER_KEY  # named where the session route records it

        metadata = session.metadata_json if isinstance(session.metadata_json, dict) else {}
        starter = metadata.get(SESSION_STARTER_KEY)
        if starter:
            await open_run(
                db_factory, kind=DELEGATION, agent_id=session.agent_id, session_id=session.id,
                started_by_session=starter,
            )
            _ended_by_engine.set(True)
    except ImportError as exc:  # a process without the API's modules runs no delegated turn
        logger.debug("Turn not tied to a run: %s", exc)
    except Exception as exc:
        logger.warning("Turn not tied to a run: %s", exc)


async def _end_failed(db_factory, error: str) -> None:
    """End this task's run as FAILED in a task of its own: a turn that is being cancelled still records it."""
    try:
        await asyncio.shield(end_run(db_factory, FAILED, error))
    except (Exception, asyncio.CancelledError):
        pass


def ends_its_run(turn):
    """Decorator of the engine's turn: ends the run that ``begin_turn`` opened in it, with the turn's outcome."""

    @functools.wraps(turn)
    async def ended(self, *args, **kwargs):
        tokens = _current.set(None), _ended_by_engine.set(False)
        try:
            try:
                response = await turn(self, *args, **kwargs)
            except BaseException as exc:
                if _ended_by_engine.get():
                    await _end_failed(self._db_factory, f"{type(exc).__name__}: {exc}".rstrip(": "))
                raise
            if _ended_by_engine.get():
                outcome = outcome_of(response)
                await end_run(self._db_factory, outcome, response.content if outcome == FAILED else
                              f"ended by its limit of {getattr(response, 'cut_by', '') or 'the turn'}" if outcome == CUT else None)
            return response
        finally:
            _current.reset(tokens[0])
            _ended_by_engine.reset(tokens[1])

    return ended
