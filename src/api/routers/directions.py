"""Directions: what the owner cares about and what Aria carries herself, one list for all her sessions.

  GET    /directions                 — the lines the caller's class receives, his and hers apart
  POST   /directions                 — note a line, or renew the one it repeats or replaces
  POST   /directions/{id}/withdraw   — stop sending a line
  DELETE /directions/{id}            — remove a line for good (operator key)

A direction is written on a turn the owner started in his own chat, or with the operator key; a line
of her own on a turn of any session that is neither isolated nor private. All of it is read from
the caller the server verified (deps.verified_caller) and from the stored session: no field of the
body says who is asking. The rules of the list and what a line may hold: aria_engine/directions.py.
"""
import uuid
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aria_engine import directions, memory_scope
from aria_models import workspace
from auth import OPERATOR, is_operator_request
from caller_scope import caller_scope
from db.models import Direction, EngineChatMessage, EngineChatSession, EngineChatTurnOrigin
from deps import (
    SESSION_STARTER_KEY, _guard_refused, get_db, names_a_turn, refuse_from_private, refuse_test_write, verified_caller,
)
from operator_log import name_action

router = APIRouter(tags=["Directions"])

OPERATOR_ONLY = "Only the operator adds or deletes a line without a turn, on the dashboard's Directions page."
NOT_A_TURN = "Not done: the turn that asks could not be verified. Try once more in this turn."
NOT_ISOLATED = "The directions are not for a session of an isolated agent."


class NoteLine(BaseModel):
    text: str
    kind: Literal["direction", "own"] = directions.DIRECTION
    replaces: list[uuid.UUID] = []
    ends_on: date | None = None


def _refuse(request: Request, reason: str, detail: str):
    _guard_refused("memory_scope", reason, detail, request)
    raise HTTPException(status_code=403, detail=detail)


async def _owner_started(db: AsyncSession, session: str, turn: str) -> bool:
    """Whether this is a turn the owner started in his own kept chat.

    Not one that another turn or an external peer started there, and not one of a session that
    was only given the class of his chats: what they say is not what he said.
    """
    from aria_engine.allowance import OPERATOR_CHAT, class_of_running_turn
    from aria_engine.private_session import NORMAL

    if class_of_running_turn(session) is not None:
        return False
    found = await db.execute(
        select(EngineChatTurnOrigin.turn_id)
        .join(EngineChatSession, EngineChatSession.id == EngineChatTurnOrigin.session_id)
        .join(EngineChatMessage, EngineChatMessage.id == EngineChatTurnOrigin.user_message_id)
        .where(
            EngineChatTurnOrigin.session_id == uuid.UUID(session), EngineChatTurnOrigin.turn_id == uuid.UUID(turn),
            EngineChatTurnOrigin.request_class == OPERATOR_CHAT, EngineChatMessage.participant_kind.is_(None),
            EngineChatSession.session_type.in_(workspace.value("memory_scope", "owner_chat_session_types")),
            EngineChatSession.sensitivity == memory_scope.owner_chat_class(), EngineChatSession.privacy_mode == NORMAL,
            ~EngineChatSession.metadata_json.has_key(SESSION_STARTER_KEY),
        ))
    return found.first() is not None


async def _writer(request: Request, scope: Any, db: AsyncSession, kind: str) -> str:
    """Who writes a line of this kind: an agent id or OPERATOR. 403 when the caller may not."""
    refuse_test_write(request)
    if not names_a_turn(request):
        if is_operator_request(request):
            return OPERATOR
        raise HTTPException(status_code=403, detail=OPERATOR_ONLY)
    if scope.reader == memory_scope.PUBLIC_POST:
        _refuse(request, "direction_isolated", NOT_ISOLATED)
    await refuse_from_private(request)
    caller = await verified_caller(request)
    if not (caller.agent and caller.session and caller.turn_id):
        _refuse(request, "direction_unverified", NOT_A_TURN)
    if kind == directions.DIRECTION:
        try:
            memory_scope.class_of_direction(scope)
        except PermissionError as refused:
            _refuse(request, "direction_not_from_owner", str(refused))
        if not await _owner_started(db, caller.session, caller.turn_id):
            _refuse(request, "direction_not_from_owner", memory_scope.NOT_A_DIRECTION)
    return caller.agent


def _shown(row: Any, reader: str) -> dict[str, Any]:
    shown = {
        "id": str(row.id), "kind": row.kind, "text": row.content, "state": directions.state_of(row),
        "noted_at": row.updated_at.isoformat(), "ends_on": row.ends_on.isoformat() if row.ends_on else None,
        "written_by": row.written_by, "sensitivity": row.sensitivity,
    }
    if reader == memory_scope.OPERATOR:
        shown["from_session"] = str(row.origin_session_id) if row.origin_session_id else None
    return shown


def _tell(row: Any) -> str:
    """What the tool answer asks her to say: he learns of a direction in the chat it was noted in."""
    name = directions.operator_name()
    if row.kind == directions.DIRECTION:
        return (f"Now tell {name} in this chat, in one short sentence, that you noted: “{row.content}”. Your other "
                f"sessions read it from their next turn; {name} can withdraw it here or on the Directions page.")
    where = (f"only your chats with {name}, because it was written in one"
             if row.sensitivity not in memory_scope.classes_for(memory_scope.AGENT_WORK) else "your other sessions too")
    return f"Kept as your own line, not {name}'s. It is read by {where}. {name} sees it on the Directions page."


@router.get("/directions")
async def list_directions(
    include_inactive: bool = False, scope: Any = Depends(caller_scope), db: AsyncSession = Depends(get_db),
):
    """The lines in force, newest first, his (directions) and hers (own) apart; include_inactive adds the others."""
    reader = memory_scope.as_scope(scope).reader
    if reader == memory_scope.PUBLIC_POST:
        raise HTTPException(status_code=403, detail=NOT_ISOLATED)
    shown = [_shown(row, reader) for row in await directions.lines(db, reader, inactive=include_inactive)]
    return {
        "operator": directions.operator_name(),
        "directions": [line for line in shown if line["kind"] == directions.DIRECTION],
        "own": [line for line in shown if line["kind"] == directions.OWN],
        "active": sum(line["state"] == directions.ACTIVE for line in shown),
        "withheld": await memory_scope.withheld(db, Direction, reader, directions.in_force()),
        "limits": workspace.value("directions"),
    }


@router.post("/directions")
async def note_line(
    body: NoteLine, request: Request, scope: Any = Depends(caller_scope), db: AsyncSession = Depends(get_db),
):
    """Note one line. 403: not a caller who may. 409: the list is full. 422: the text may not be kept."""
    writer = await _writer(request, scope, db, body.kind)
    if writer == OPERATOR and body.kind == directions.OWN:
        raise HTTPException(status_code=403, detail="A line of Aria's own is written by her.")
    try:
        row, outcome = await directions.note(
            db, scope, kind=body.kind, text=body.text, written_by=writer,
            replaces=tuple(body.replaces), ends_on=body.ends_on)
    except directions.ListFull as full:
        raise HTTPException(status_code=409, detail=str(full))
    except directions.NoSuchLine as missing:
        raise HTTPException(status_code=404, detail=str(missing))
    except ValueError as refused:
        raise HTTPException(status_code=422, detail=str(refused))
    answer = {"outcome": outcome, "line": _shown(row, scope.reader), "next": _tell(row)}
    await db.commit()
    name_action(request, f"direction {outcome}", answer["line"]["id"])
    return answer


@router.post("/directions/{line_id}/withdraw")
async def withdraw_line(
    line_id: uuid.UUID, request: Request, scope: Any = Depends(caller_scope), db: AsyncSession = Depends(get_db),
):
    """Stop sending a line: his from his own chat or the page, hers from any session that reads it."""
    await _writer(request, scope, db, directions.OWN)
    try:
        row = await directions.find(db, scope.reader, line_id)
    except directions.NoSuchLine as missing:
        raise HTTPException(status_code=404, detail=str(missing))
    if row.kind == directions.DIRECTION:
        await _writer(request, scope, db, directions.DIRECTION)
    await directions.withdraw(db, row)
    answer = {"outcome": directions.WITHDRAWN, "line": _shown(row, scope.reader)}
    await db.commit()
    name_action(request, "direction withdrawn", str(line_id))
    return answer


@router.delete("/directions/{line_id}")
async def delete_line(line_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db)):
    """Remove a line for good: the row is deleted. The operator key only."""
    if names_a_turn(request) or not is_operator_request(request):
        raise HTTPException(status_code=403, detail=OPERATOR_ONLY)
    row = await db.get(Direction, line_id)
    if row is None:
        raise HTTPException(status_code=404, detail="No such line in the list.")
    await db.delete(row)
    await db.commit()
    name_action(request, "direction deleted", str(line_id))
    return {"outcome": "deleted", "id": str(line_id)}
