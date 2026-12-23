"""Stop work that was handed on, with everything handed on below it.

Work that waits is taken back. A turn that runs is fenced: it ends before its next step, by the same
check every turn makes before it asks a model or a tool (durable_turns.authorize_turn_work), in
whatever process it runs. What a tool already does is not undone.
"""
import uuid

from fastapi import HTTPException
from sqlalchemy import or_, select

from aria_engine import orchestration
from db.models import EngineChatSession, TicketEvent, TicketQueueEntry as Entry

WITHDRAWN = {"status": "cancelled", "content": "", "content_truncated": False, "artifacts": [],
             "artifacts_truncated": False, "error": "Stopped before it started.", "error_truncated": False}


async def _stop_entry(db, entry_id: uuid.UUID, by: str) -> tuple[str, uuid.UUID | None]:
    """Mark one entry as stopped, or take it back while it waits: (what happened, its session)."""
    entry = (await db.execute(select(Entry).where(Entry.id == entry_id).with_for_update()
                              .execution_options(populate_existing=True))).scalar_one_or_none()
    if entry is None:
        raise HTTPException(status_code=404, detail="Background work not found.")
    session_id = entry.session_id
    if orchestration.state_of(entry).get("asks") and not orchestration.state_of(entry).get("stop"):
        orchestration.put(entry, stop={"by": by, "at": orchestration.now().isoformat()}, wake=False)
        await db.commit()
        return "withdrawn", session_id
    if entry.state not in orchestration.OPEN_STATES:
        await db.rollback()
        return "over", session_id
    held = orchestration.state_of(entry)
    orchestration.put(entry, stop=held.get("stop") or {"by": by, "at": orchestration.now().isoformat()}, wake=False)
    said = "stopping"
    if entry.state == "queued":
        entry.state, entry.ended_at, said = "withdrawn", orchestration.now(), "withdrawn"
        if entry.entry_kind == "chat":
            entry.work_result = dict(WITHDRAWN)
        else:
            db.add(TicketEvent(ticket_id=entry.ticket_id, event="queue_withdrawn", actor=entry.queued_by if by != "owner" else by,
                               session_id=entry.queued_by_session, details={"entry": str(entry.id), "by": "stop"}))
    await db.commit()
    return said, session_id


async def _fence(db, session_id: uuid.UUID) -> bool:
    session = (await db.execute(select(EngineChatSession).where(EngineChatSession.id == session_id).with_for_update()
                                .execution_options(populate_existing=True))).scalar_one_or_none()
    running = [turn for turn, state in ((session.active_turns or {}) if session is not None else {}).items() if state == "running"]
    if running:
        session.active_turns = {**session.active_turns, **{turn: orchestration.STOPPED for turn in running}}
    await db.commit()
    return bool(running)


async def stop_work(db_factory, entry_id: uuid.UUID, *, by: str) -> dict:
    """Stop an entry and, from the top down, all work below it. Asked again, it answers the same."""
    async with db_factory() as db:
        entry = await db.get(Entry, entry_id)
        entry_id = (await orchestration.newest_round(db, entry)).id if entry is not None else entry_id
        await db.rollback()
        said, session_id = await _stop_entry(db, entry_id, by)
    below, sessions, seen = 0, [session_id] if session_id else [], set()
    while sessions:
        current = sessions.pop()
        if current in seen:
            continue
        seen.add(current)
        async with db_factory() as db:
            await _fence(db, current)
            entries = (await db.execute(select(Entry.id, Entry.session_id).where(
                Entry.queued_by_session == current, or_(
                    Entry.state.in_(orchestration.OPEN_STATES), Entry.work_state.has_key("asks"))))).all()
            opened = (await db.execute(select(EngineChatSession.id).where(
                EngineChatSession.metadata_json[orchestration.STARTER_KEY].astext == str(current),
                EngineChatSession.active_turns != {}))).scalars().all()
        for child_entry, child_session in entries:
            async with db_factory() as db:
                told, _ = await _stop_entry(db, child_entry, "chain")
            below += told != "over"
            if child_session:
                sessions.append(child_session)
        sessions += [child for child in opened if child not in seen]
    if said == "over":
        if not below:
            raise HTTPException(status_code=409, detail="This work has ended already; there is nothing to stop.")
        said = "ended"
    from background_delegation import look_now
    look_now()
    return {"entry": str(entry_id), "state": said, "stopped_below": below, "repeated": False,
            "note": ("It had not started." if said == "withdrawn" else
                     "It had ended; what it had handed on is stopped." if said == "ended" else
                     "It ends before its next step. What it had already started may still take effect.")}
