"""What her review jobs really ran (S-15K): GET /performance/review-runs. Pure reads.

A review job is a stored job (aria_engine.cron_jobs) whose id holds the word "review";
``six_hour_review`` is one. Each of its runs (aria_engine.runs: written by aria_engine/runs.py,
read here) is answered with its time, its state, the closing text of its session where the
session is still stored, and the tickets closed or blocked in its period: from the start of the
previous run of the same job to the end of this one. Her written reviews stay at GET /performance.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from aria_engine import runs as engine_runs
from aria_engine.tickets import catalog as ticket_catalog
from db.models import (
    EngineChatMessage, EngineChatMessageArchive, EngineCronJob, EngineRun, Ticket, TicketEvent,
)
from deps import get_db

router = APIRouter(tags=["Performance"])

REVIEW_WORD = "review"  # a stored job is a review job when its id holds this word
RUNNING = "running"     # state of a run that has not ended; an ended run answers its outcome
CLOSED = "closed"       # what a ticket move is called in the answer
BLOCKED = "blocked"
_CLOSING_ROLE = "assistant"


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment else None


def _ticket_marks() -> dict[str, str]:
    """State of the ticket catalog -> CLOSED (a finished state) or BLOCKED (a state that needs a block kind)."""
    states = ticket_catalog.load_catalog()["states"]
    marks = {name: CLOSED for name, entry in states.items() if entry.get("finished")}
    marks.update({name: BLOCKED for name, entry in states.items() if entry.get("needs") == "block_kind"})
    return marks


async def _review_jobs(db: AsyncSession) -> list[str]:
    found = await db.execute(
        select(EngineCronJob.id).where(EngineCronJob.id.ilike(f"%{REVIEW_WORD}%")).order_by(EngineCronJob.id)
    )
    return list(found.scalars().all())


async def _runs_with_previous_start(db: AsyncSession, jobs: list[str], limit: int) -> list:
    """The newest runs of the jobs, each with the start of the run of the same job before it."""
    previous = func.lag(EngineRun.started_at).over(partition_by=EngineRun.job_id, order_by=EngineRun.started_at)
    found = await db.execute(
        select(EngineRun, previous.label("previous_start"))
        .where(EngineRun.kind == engine_runs.CRON, EngineRun.job_id.in_(jobs))
        .order_by(EngineRun.started_at.desc())
        .limit(limit)
    )
    return list(found.all())


async def _closing_texts(db: AsyncSession, session_ids: list) -> dict[str, str]:
    """Session id -> its last answer, read from the archive and then from the live messages."""
    texts: dict[str, str] = {}
    if not session_ids:
        return texts
    for model in (EngineChatMessageArchive, EngineChatMessage):
        found = await db.execute(
            select(model.session_id, model.content)
            .where(model.session_id.in_(session_ids), model.role == _CLOSING_ROLE, model.content != "")
            .distinct(model.session_id)
            .order_by(model.session_id, model.created_at.desc())
        )
        texts.update({str(session_id): content for session_id, content in found.all()})
    return texts


async def _ticket_moves(db: AsyncSession, since: datetime, states: list[str]) -> list:
    """The moves of tickets into ``states`` from ``since`` on, oldest first."""
    found = await db.execute(
        select(TicketEvent.created_at, TicketEvent.to_state, Ticket.ticket_id, Ticket.title)
        .join(Ticket, Ticket.id == TicketEvent.ticket_id)
        .where(TicketEvent.to_state.in_(states), TicketEvent.from_state.is_distinct_from(TicketEvent.to_state),
               TicketEvent.created_at >= since)
        .order_by(TicketEvent.created_at)
    )
    return list(found.all())


def _moved_in(moves: list, marks: dict[str, str], mark: str, start: datetime, end: datetime) -> list[dict]:
    return [
        {"ticket_id": ticket_id, "title": title, "state": state, "at": _iso(at)}
        for at, state, ticket_id, title in moves
        if marks.get(state) == mark and start <= at <= end
    ]


@router.get("/performance/review-runs")
async def review_runs(limit: int = Query(20, ge=1, le=100), db: AsyncSession = Depends(get_db)):
    """The newest runs of the stored review jobs, newest first."""
    jobs = await _review_jobs(db)
    rows = await _runs_with_previous_start(db, jobs, limit) if jobs else []
    now = datetime.now(timezone.utc)
    periods = {run.id: (previous or run.started_at, run.ended_at or now) for run, previous in rows}
    marks = _ticket_marks()
    moves = await _ticket_moves(db, min(start for start, _ in periods.values()), sorted(marks)) if rows else []
    texts = await _closing_texts(db, [run.session_id for run, _ in rows if run.session_id])
    answered = []
    for run, _ in rows:
        start, end = periods[run.id]
        answered.append({
            "run_id": str(run.id), "job_id": run.job_id,
            "started_at": _iso(run.started_at), "ended_at": _iso(run.ended_at),
            "state": run.outcome or RUNNING, "error": run.error,
            "session_id": str(run.session_id) if run.session_id else None,
            "closing_text": texts.get(str(run.session_id)),
            "period_start": _iso(start), "period_end": _iso(end),
            "tickets_closed": _moved_in(moves, marks, CLOSED, start, end),
            "tickets_blocked": _moved_in(moves, marks, BLOCKED, start, end),
        })
    return {"jobs": jobs, "runs": answered, "count": len(answered)}
