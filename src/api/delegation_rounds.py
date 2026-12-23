"""The rounds of a task that was handed on: what follows when one of them ends.

A round is an entry of the queue with its own claim and turn, in the session of the first one: the leases,
the reservation and the limits of a turn are the same for each. The next round is written in the step that
closes the look at the last one, under an id made from the task and its number, so a restart neither loses
a round nor makes two. Most tasks have one round: they are over when it is.
"""
import logging
import uuid
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select

from aria_engine import orchestration
from db.models import TicketQueueEntry as Entry

logger = logging.getLogger("aria.api.delegation_rounds")
_BATCH = 50
_NOTE_CHARS = 600
_MAIL_AT_ONCE = 10


def _follow(db, entry: Entry, **changes) -> Entry:
    """Queue the next round of the task ``entry`` was a round of. The caller commits."""
    held, payload = orchestration.state_of(entry), dict(entry.work_payload)
    root, number = held.get("root") or str(entry.id), orchestration.round_of(entry) + 1
    payload.pop("mail", None)
    payload.update(session_id=str(entry.session_id), round=number,
                   rounds=payload.get("rounds") or 1 + int(orchestration.settings()["extra_rounds"]))
    started = held.get("task_since") or entry.created_at.isoformat()
    kept = {name: held[name] for name in ("return_to", "wake", "class", "depth", "top", "tickets", "note", "until", "mail") if name in held}
    new = Entry(
        id=uuid.uuid4(), entry_kind="chat", work_request_id=uuid.uuid5(uuid.UUID(root), f"round-{number}"), work_payload=payload,
        state="queued", queued_by=entry.queued_by, queued_by_session=entry.queued_by_session, request_class=entry.request_class,
        agent_id=entry.agent_id, focus=entry.focus, move_to=entry.move_to, paths=[], attempts=0, session_id=entry.session_id,
        created_at=orchestration.now(),
        work_state={name: value for name, value in {
            **kept, "root": root, "continues": str(entry.id), "task_since": started, **changes}.items() if value is not None},
    )
    db.add(new)
    orchestration.put(entry, continued=str(new.id), settled=True, asks=None, mail=None)
    return new


def _look_at(db, entry: Entry) -> bool:
    """Decide what follows a round that ended: a further one (True), a question, or the end."""
    held, known = orchestration.state_of(entry), orchestration.settings()
    word, text = orchestration.word_of(entry)
    status, long = (entry.work_result or {}).get("status"), orchestration.is_long(entry)
    number, most = orchestration.round_of(entry), int(entry.work_payload.get("rounds") or 1 + int(known["extra_rounds"]))
    until = held.get("until")
    if long and until is None:
        until = (entry.created_at + timedelta(hours=float(entry.work_payload["hours"]))).isoformat()
    failed = int(held.get("failed_rounds") or 0) + 1 if status == "failed" else 0
    note = text[:_NOTE_CHARS] or held.get("note") if status != "failed" else held.get("note")
    goes_on = bool(held.get("mail")) or (long and (
        (status == "failed" and failed <= int(known["failed_rounds"])) or status == "cut" or word == "CONTINUE"))
    if held.get("stop"):
        goes_on = False
    elif status == "done" and word == "QUESTION" and text and not held.get("mail"):
        orchestration.put(entry, asks=text[:2000], settled=True, until=until, failed_rounds=None)
        return False
    if goes_on and number >= most:
        orchestration.put(entry, bound=f"It ended at its bound of {most} rounds; its last note says how far it came.")
    elif goes_on and until and datetime.fromisoformat(until) <= orchestration.now():
        orchestration.put(entry, bound=f"It ended at its bound of {entry.work_payload['hours']:g} hours; its last note says how far it came.")
    elif goes_on:
        _follow(db, entry, until=until, note=note, failed_rounds=failed or None)
        return True
    orchestration.put(entry, settled=True, note=note if long else None)
    return False


async def next_rounds(sessions) -> bool:
    """Look at every round that ended since. True when a further one was queued."""
    async with sessions() as db:
        entries = (await db.execute(
            select(Entry).where(Entry.entry_kind == "chat", Entry.state == "closed", Entry.work_state.has_key("return_to"),
                                ~Entry.work_state.has_key("settled"))
            .order_by(Entry.ended_at).limit(_BATCH).with_for_update(skip_locked=True)
        )).scalars().all()
        queued = [_look_at(db, entry) for entry in entries]
        await db.commit()
    return any(queued)


async def say(db, entry_id: uuid.UUID, message: str) -> dict:
    """Give a delegate a message: at its next round, or at once as the answer to its question."""
    if not message:
        raise HTTPException(status_code=422, detail="The message is empty.")
    named = await db.get(Entry, entry_id)
    newest = await orchestration.newest_round(db, named)
    entry = (await db.execute(select(Entry).where(Entry.id == newest.id).with_for_update()
                              .execution_options(populate_existing=True))).scalar_one()
    held = orchestration.state_of(entry)
    if entry.entry_kind != "chat":
        raise HTTPException(status_code=409, detail="A queued ticket takes no message: write it into the ticket.")
    if held.get("stop") or "continued" in held:
        raise HTTPException(status_code=409, detail="This work was stopped or just went on; look at it again.")
    if held.get("asks"):
        orchestration.put(entry, mail=[*(held.get("mail") or []), message])
        new = _follow(db, entry)
        await db.commit()
        return {"entry": str(new.id), "state": "queued", "note": "Its question is answered; it goes on with your answer."}
    waits = entry.state in orchestration.OPEN_STATES or (entry.state == "closed" and "settled" not in held)
    if not waits:
        raise HTTPException(status_code=409, detail=(
            "This work has ended. To go on with the same agent, start a delegation with its session_id."))
    if len(held.get("mail") or []) >= _MAIL_AT_ONCE:
        raise HTTPException(status_code=409, detail=f"{_MAIL_AT_ONCE} messages wait already; it reads them at its next round.")
    orchestration.put(entry, mail=[*(held.get("mail") or []), message])
    await db.commit()
    return {"entry": str(entry.id), "state": orchestration.outcome_of(entry),
            "note": "It reads this when it starts." if entry.state == "queued" else "It reads this at its next round, which follows the one that runs."}
