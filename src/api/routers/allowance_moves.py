"""
Her share is hers to move (S-276): what the agent holds back and brings forward inside its own share.

    POST /api/engine/allowance/moves                    — hold requests back, or bring requests forward
    POST /api/engine/allowance/moves/{move_id}/release  — end a move now
    GET  /api/engine/allowance/moves                    — the moves of a UTC day (today; ?day=: an earlier day)

A move is a row of aria_engine.allowance_moves and nothing else: aria_engine.allowance.balance()
reads the rows of the UTC day and counts them inside the agent's own share only. No route, tool or
stored value here reaches the provider's counter, the usage rows or the two reserves: their shares
are the catalog's (``allowance`` of aria_models/models.yaml), and a body names no class.
Only the coordinating agent writes, on a signed turn of its own. A move ends when it is released,
when the run of the ticket it was held for opens, or at its time, at the latest the provider's
reset. Rows are kept: the rows of earlier days are the archive; at most moves.per_day are made a day.
"""
import uuid
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from aria_engine.allowance import HOLD
from db.models import EngineAllowanceMove, Ticket
from deps import get_db, refuse_test_write, verified_caller
from routers.engine_allowance import get_allowance

router = APIRouter(prefix="/engine/allowance", tags=["Allowance"])

NOTHING_STORED = "Nothing was stored."
MOVES_NOTE = (
    "A move counts inside your own share only, on its UTC day, until `until_at`. hold: these requests start no "
    "cycle and no wake-up of yours; a queue entry of the ticket the hold names starts with them, and the hold ends "
    "as its run opens. advance: this part of the day's even refill is yours now. The operator's two reserves and "
    "the provider's counter are not moved by anything."
)


class MoveAllowance(BaseModel):
    """Request body for POST /engine/allowance/moves. It names no class, reserve, limit or counter."""
    model_config = ConfigDict(extra="forbid")

    kind: str = Field(max_length=20)
    requests: int = Field(ge=1)
    ticket_id: str | None = Field(default=None, max_length=100)
    until: datetime | None = None
    note: str | None = Field(default=None, max_length=500)


def _settings() -> dict:
    from aria_models.loader import load_catalog

    return (load_catalog().get("allowance") or {}).get("moves") or {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _day(now: datetime) -> tuple[datetime, datetime]:
    """The UTC day of ``now``: its midnight and the provider's reset."""
    midnight = datetime.combine(now.date(), time.min, tzinfo=timezone.utc)
    return midnight, midnight + timedelta(days=1)


async def _mover(request: Request, db: AsyncSession) -> tuple[str, str]:
    """(agent, session) of the coordinating agent on a signed turn of its own; anyone else is refused."""
    from aria_engine.tool_registry import is_agent_isolated
    from routers.tickets import _is_specialist

    caller = await verified_caller(request)
    if caller.operator or not caller.agent:
        raise HTTPException(403, (
            "Only the agent moves its own share, on a signed turn of its own. The operator's shares are the "
            f"reserves of aria_models/models.yaml. {NOTHING_STORED}"))
    if await is_agent_isolated(db, caller.agent) or await _is_specialist(db, caller.agent):
        raise HTTPException(403, f"The share is moved by the coordinating agent, not by one it delegates to. {NOTHING_STORED}")
    return caller.agent, caller.session


async def _held_for(db: AsyncSession, body: MoveAllowance):
    """The id of the ticket a hold names, or None."""
    from routers.tickets import _by_id

    if body.ticket_id is None:
        return None
    found = (await db.execute(select(Ticket.id).where(_by_id(body.ticket_id)))).first() if body.kind == HOLD else None
    if found is None:
        raise HTTPException(422, f"ticket_id names the open ticket a hold is for; it goes with kind '{HOLD}'. {NOTHING_STORED}")
    return found[0]


@router.post("/moves")
async def move_allowance(body: MoveAllowance, request: Request, db: AsyncSession = Depends(get_db)):
    """Hold requests of the agent's own share back, or bring some of the day's refill forward. Answers the new numbers."""
    refuse_test_write(request)
    agent, session = await _mover(request, db)
    known, now = _settings(), _now()
    if body.kind not in (known.get("kinds") or {}):
        raise HTTPException(422, f"kind is one of: {', '.join(known.get('kinds') or {})}. {NOTHING_STORED}")
    midnight, reset = _day(now)
    until = (body.until if body.until.tzinfo else body.until.replace(tzinfo=timezone.utc)) if body.until else reset
    if until <= now:
        raise HTTPException(422, f"until is a time after now; a move ends at the provider's reset at the latest. {NOTHING_STORED}")
    made = (await db.execute(
        select(func.count()).select_from(EngineAllowanceMove).where(EngineAllowanceMove.created_at >= midnight)
    )).scalar() or 0
    if made >= int(known.get("per_day") or 0):
        raise HTTPException(409, (
            f"{made} moves were made today, which is the bound of a day ({known.get('per_day')}). Those that still "
            f"count can be released (POST /engine/allowance/moves/<id>/release); new ones from the provider's "
            f"reset at {reset.isoformat()}. {NOTHING_STORED}"))
    move = EngineAllowanceMove(
        id=uuid.uuid4(), kind=body.kind, requests=body.requests, ticket_id=await _held_for(db, body), note=body.note,
        until_at=min(until, reset), created_by=agent, created_by_session=uuid.UUID(session) if session else None,
        created_at=now,
    )
    db.add(move)
    await db.commit()
    return {"move": move.to_dict(), "allowance": await get_allowance(), "note": MOVES_NOTE}


@router.post("/moves/{move_id}/release")
async def release_move(move_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    """End a move now: what it held back or brought forward is counted as if it had not been made."""
    refuse_test_write(request)
    agent, _ = await _mover(request, db)
    try:
        wanted = uuid.UUID(move_id)
    except ValueError:
        raise HTTPException(422, f"move_id is not a UUID. {NOTHING_STORED}")
    move = (await db.execute(
        select(EngineAllowanceMove).where(EngineAllowanceMove.id == wanted).with_for_update()
    )).scalar_one_or_none()
    if move is None:
        raise HTTPException(404, "Move not found")
    now = _now()
    if move.ended_at is not None or move.until_at <= now:
        raise HTTPException(409, f"Move {move.id} ended already ({move.ended_reason or 'at its time'}). {NOTHING_STORED}")
    move.ended_at, move.ended_reason = now, f"Released by {agent}."
    await db.commit()
    return {"move": move.to_dict(), "allowance": await get_allowance()}


@router.get("/moves")
async def list_moves(day: date | None = None, db: AsyncSession = Depends(get_db)):
    """The moves made on a UTC day, newest first: today's, or with ``day`` those of an earlier day (the archive)."""
    known = _settings()
    start = datetime.combine(day or _now().date(), time.min, tzinfo=timezone.utc)
    rows = (await db.execute(
        select(EngineAllowanceMove)
        .where(EngineAllowanceMove.created_at >= start, EngineAllowanceMove.created_at < start + timedelta(days=1))
        .order_by(EngineAllowanceMove.created_at.desc()).limit(max(1, int(known.get("per_day") or 1)))
    )).scalars().all()
    return {"day": start.date().isoformat(), "moves": [row.to_dict() for row in rows], "per_day": known.get("per_day"),
            "kinds": known.get("kinds"), "note": MOVES_NOTE}
