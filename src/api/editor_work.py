"""Work an outside assistant gave Aria: a session number, and her last word on it.

She works as she likes: alone, in her lab, or with her agents in the background; the engine wakes her when they are
done (src/api/delegation_wake.py). The one who asked is told that her session goes on, with the short line she left for
them on the way, and at the end what she wrote last. How it stands is read from what the engine stored, so a dropped line or a restart loses nothing. Only the
answer of a private chat is held here, once, because the chat itself is erased.
"""
import asyncio
import json
import logging
import uuid
from datetime import timedelta
from typing import Any, NamedTuple

from fastapi import HTTPException
from sqlalchemy import Integer, func, or_, select

from aria_engine import orchestration
from aria_engine.turn_outcome import UNANSWERED
from aria_engine.turns_in_progress import is_running

logger = logging.getLogger("aria.api.editor")

CONVERSATION_KEY = "editor_conversation"
LAB_TASK = (
    "Do this task; how, is your choice. The code must have run in the lab (sandbox__run_code) with tests of the normal case and the "
    "edges, and be repaired until they pass. Your last message here is the answer: the complete final code in one block, the tests, and "
    "what the last run printed. If something does not work or was not tried, say so.\n\nTASK: "
)
GOES_ON = "Her session is still going on. Look again later with this number; do not give her the same work twice. You can ask her something in it."
POLL_SECONDS = 1.0
_LONGEST = timedelta(hours=6)
_REMEMBERED = 100
_LINE_CHARS = 300

_turns: dict[str, asyncio.Task] = {}    # the turn a question began, in a chat that is kept
_private: dict[str, asyncio.Task] = {}  # the whole work in a chat that is erased; its result is the answer


class Look(NamedTuple):
    state: str      # working, done, failed, stopped
    words: str      # her last message, when it came after the last question
    writing: bool   # a turn runs at this moment
    line: str = ""  # what she last wrote since the question, also between two steps


async def chat_of_editor(engine, number: str):
    """The kept chat an assistant may go on with or read: one that was opened for it."""
    from db.models import EngineChatSession as Session

    try:
        session_id = uuid.UUID(number.strip())
    except ValueError:
        raise HTTPException(404, "That is no session number. Take the one an earlier answer gave.") from None
    async with engine._db_factory() as db:
        found = (await db.execute(select(Session).where(
            Session.id == session_id, Session.metadata_json[CONVERSATION_KEY].astext.is_not(None)))).scalar_one_or_none()
    if found is None:
        raise HTTPException(404, "There is no such session. A private one is erased after its answer, which is given once: start a new one.")
    return found


def _comes_back(session_id):
    """The clause of work that will wake her in this session: under way, or done and not told to her yet."""
    from db.models import TicketQueueEntry as Entry

    return (Entry.work_state["return_to"].astext == str(session_id), orchestration.not_given(), Entry.work_state["wake"].astext == "true",
            ~Entry.work_state.has_key("for_cycle"),
            func.coalesce(Entry.work_state["wake_failed"]["count"].astext.cast(Integer), 0) < int(orchestration.settings()["wake_tries"]))


async def look(engine, session_id) -> Look:
    from db.models import EngineChatMessage as Message, EngineChatSession as Session, TicketQueueEntry as Entry

    session_id = uuid.UUID(str(session_id))
    async with engine._db_factory() as db:
        session = await db.get(Session, session_id)
        asked = await db.scalar(select(func.max(Message.created_at)).where(
            Message.session_id == session_id, Message.role == "user", Message.participant_kind.is_(None)))
        last = (await db.execute(select(Message).where(
            Message.session_id == session_id, Message.role == "assistant", Message.metadata_json["turn_phase"].astext == "final")
            .order_by(Message.created_at.desc()).limit(1))).scalar_one_or_none()
        line = await db.scalar(select(Message.content).where(
            Message.session_id == session_id, Message.role == "assistant", Message.content != "", Message.created_at >= asked,
            Message.metadata_json["turn_phase"].astext.in_(("final", "intermediate"))).order_by(Message.created_at.desc()).limit(1)) if asked else ""
        waits = select(Entry.id).where(*_comes_back(session_id)).limit(1)
        if await orchestration.wakes_since_owner(db, session_id) >= int(orchestration.settings()["chain_max"]):
            waits = waits.where(or_(Entry.state.in_(orchestration.OPEN_STATES)))  # what is done waits for the next question
        pending = (await db.execute(waits)).first() is not None
    writing = bool(session is not None and session.active_turns) or is_running(session_id)
    turn = _turns.get(str(session_id))
    writing = writing or (turn is not None and not turn.done())
    words = last.content if last is not None and asked is not None and last.created_at >= asked else ""
    if writing or pending:
        return Look("working", words, writing, " ".join((line or "").split())[:_LINE_CHARS])
    if turn is not None and not turn.cancelled() and (error := turn.exception()):
        return Look("failed", str(error.detail if isinstance(error, HTTPException) else type(error).__name__), False)
    if not words:
        return Look("failed", "There is no answer: the work was cut off. Ask again in this session.", False)
    ended = ((last.metadata_json or {}).get("turn_completion") or {}).get("finish_reason")
    return Look({orchestration.STOPPED: "stopped", "interrupted": "failed", UNANSWERED: "failed"}.get(ended, "done"), words, False)


async def last_word(engine, session_id) -> Look:
    """Wait until nothing goes on in the session any more."""
    until = orchestration.now() + _LONGEST
    while (seen := await look(engine, session_id)).state == "working" and orchestration.now() < until:
        await asyncio.sleep(POLL_SECONDS)
    return seen


async def lab_record(engine, session_id) -> str:
    """What the server saw of the runs since the last question, hers and those of her agents: "tested" does not rest on a word."""
    from db.models import EngineChatMessage as Message, EngineChatSession as Session

    session_id = uuid.UUID(str(session_id))
    async with engine._db_factory() as db:
        questions = (await db.execute(select(Message.content, Message.created_at).where(
            Message.session_id == session_id, Message.role == "user", Message.participant_kind.is_(None)).order_by(Message.created_at))).all()
        if not any((content or "").startswith(LAB_TASK[:60]) for content, _ in questions):
            return ""
        family, newest = {str(session_id)}, {str(session_id)}
        while newest and len(family) < 50:
            rows = await db.execute(select(Session.id).where(Session.metadata_json[orchestration.STARTER_KEY].astext.in_(newest)))
            newest = {str(row[0]) for row in rows} - family
            family |= newest
        results = (await db.execute(select(Message.tool_results, Message.content).where(
            Message.session_id.in_([uuid.UUID(one) for one in family]), Message.role == "tool", Message.created_at >= questions[-1][1])
            .order_by(Message.created_at))).all()
    return "\n\n" + said_of_runs([(held.get("name") if isinstance(held, dict) else "", content) for held, content in results])


def said_of_runs(results: list[tuple[str | None, str | None]]) -> str:
    codes = []
    for name, content in results:
        if (name or "").startswith("sandbox__run"):
            try:
                codes.append((json.loads(content or "{}").get("data") or {}).get("exit_code"))
            except (ValueError, AttributeError):
                codes.append(None)
    if not codes:
        return "Server record: nothing was run in the lab for this answer, so the code is untested."
    ending = "ended without an error" if codes[-1] == 0 else "did not end well: treat the code as not working yet"
    return f"Server record: {len(codes)} run(s) in the lab; the last one {ending}."


def begin(engine, session_id: str, turn, *, keep: bool, forget) -> None:
    """Start her turn. It does not depend on the one who asked staying on the line."""

    async def whole_work() -> str:
        try:
            await turn()
            seen = await last_word(engine, session_id)
            return seen.words + await lab_record(engine, session_id)
        finally:
            await asyncio.shield(forget(session_id))

    held = _turns if keep else _private
    held[session_id] = asyncio.create_task(turn() if keep else whole_work())
    held[session_id].add_done_callback(lambda task: task.cancelled() or task.exception())  # it is read here, or never: no warning
    for old in [key for key, task in held.items() if task.done()][:max(0, len(held) - _REMEMBERED)]:
        del held[old]


def _told(number: str, state: str, words: str = "", note: str = "") -> str:
    return f"Session {number}: {state}{note}.\n\n{words}".rstrip()


def _on_the_way(seen: Look) -> str:
    return f"She says: {seen.line}\n\n" if seen.line else ""


async def follow(engine, number: str, wait: float, *, reply: bool = False, stop: bool = False) -> str:
    """Her final answer, or that her session goes on. ``reply``: also what she says to a question asked while work goes on."""
    number = number.strip()
    if number in _private:
        task = _private[number]
        if stop:
            task.cancel()
        if not (await asyncio.wait({task}, timeout=30 if stop else wait))[0]:
            return _told(number, "working", _on_the_way(await look(engine, number)) + GOES_ON.rsplit(" You can", 1)[0])
        del _private[number]
        if task.cancelled():
            return _told(number, "stopped", note=" and erased")
        if error := task.exception():
            return _told(number, "failed", str(error.detail if isinstance(error, HTTPException) else type(error).__name__), " and erased")
        return _told(number, "done", task.result(), " and erased, it cannot be continued")
    chat = await chat_of_editor(engine, number)
    if stop:
        await _stop(engine, chat.id)
    until = asyncio.get_running_loop().time() + wait
    while (seen := await look(engine, chat.id)).state == "working" and not (reply and seen.words and not seen.writing):
        if (left := until - asyncio.get_running_loop().time()) <= 0:
            return _told(number, "working", _on_the_way(seen) + GOES_ON)
        await asyncio.sleep(min(POLL_SECONDS, left))
    if seen.state == "working":
        return _told(number, "working, and she answered", f"{seen.words}\n\n({GOES_ON})")
    return _told(number, seen.state, seen.words + (await lab_record(engine, chat.id) if seen.state == "done" else ""))


async def _stop(engine, session_id) -> None:
    """End her turn and what comes back to it; what she wrote so far stays."""
    from db.models import TicketQueueEntry as Entry

    from delegation_control import stop_work

    turn = _turns.get(str(session_id))
    if turn is not None and not turn.done():
        turn.cancel()
        await asyncio.wait({turn}, timeout=30)
    async with engine._db_factory() as db:
        entries = (await db.execute(select(Entry.id).where(
            *_comes_back(session_id), Entry.state.in_(orchestration.OPEN_STATES)))).scalars().all()
    for entry in entries:
        try:
            await stop_work(engine._db_factory, entry, by="owner")
        except HTTPException:
            pass  # it ended meanwhile
