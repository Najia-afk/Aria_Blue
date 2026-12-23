"""What happens when work that was handed on ends (aria_engine/orchestration.py holds the rules).

One pass, every few seconds and after a task ended. It reads what the queue stored, so a restart
between two steps loses nothing:
  1. the goal or ticket a task named gets the result as an event;
  2. a result finds its reader: the session that asked; the one above it when that session's own task
     is over; the next work cycle when it was a job, or a chat that has ended;
  3. an open chat that has no turn soon is woken once for everything that came back, by a turn that
     begins with a notice of the server. In the owner's Telegram chat her answer goes out as one message.
"""
import asyncio
import contextvars
import json
import logging
import uuid
from datetime import datetime, timedelta

from sqlalchemy import and_, func, or_, select

from aria_engine import memory_scope, orchestration
from aria_engine.turn_outcome import UNANSWERED
from db.models import EngineChatMessage, EngineChatSession, Ticket, TicketEvent, TicketQueueEntry as Entry

from delegation_rounds import next_rounds

logger = logging.getLogger("aria.api.delegation_wake")
_BATCH = 100
NOTHING_TO_SEND = "NOTHING TO SEND"


def _is_telegram(session) -> bool:
    held = session.metadata_json if isinstance(session.metadata_json, dict) else {}
    return held.get("channel") == "telegram" or (session.title or "") == "Telegram"


def _telegram_goes_on(session_id) -> bool:
    """Whether this is the chat the owner writes in on Telegram now, not one he replaced with a new one."""
    from aria_engine import owner_delivery

    try:
        _, chat = owner_delivery.owner_chat()
        return json.loads(owner_delivery.sessions_file().read_text(encoding="utf-8")).get(chat) == str(session_id)
    except Exception:
        return False


def _pending():
    return (orchestration.has_ended(), orchestration.not_given())


class Waker:
    def __init__(self, engine):
        self._engine = engine
        self._sessions = engine._db_factory
        self._turns: dict[uuid.UUID, asyncio.Task] = {}

    async def stop(self):
        turns = list(self._turns.values())
        for turn in turns:
            turn.cancel()
        await asyncio.gather(*turns, return_exceptions=True)

    async def look(self) -> bool:
        """One pass. False: there is nothing to do again at once."""
        if await next_rounds(self._sessions):
            from background_delegation import look_now
            look_now()
        await self._tell_tickets()
        for session_id, entry_ids in (await self._route()).items():
            if session_id not in self._turns:
                await self._consider(session_id, entry_ids)
        return False

    # ── 1. The goal or ticket ────────────────────────────────────────────────

    async def _tell_tickets(self) -> None:
        from aria_engine.tickets import catalog

        async with self._sessions() as db:
            entries = (await db.execute(
                select(Entry).where(
                    Entry.entry_kind == "chat", orchestration.has_ended(), Entry.state != "unknown",
                    Entry.work_state.has_key("tickets"), ~Entry.work_state.has_key("told"),
                    ~Entry.work_state.has_key("continued"), ~Entry.work_state.has_key("asks"),
                ).order_by(Entry.ended_at).limit(_BATCH).with_for_update(skip_locked=True)
            )).scalars().all()
            for entry in entries:
                held, result = orchestration.state_of(entry), entry.work_result or {}
                details = {
                    "by": "delegation", "entry": str(entry.id), "agent": entry.agent_id, "asked_by": entry.queued_by,
                    "session_id": str(entry.session_id) if entry.session_id else None,
                    "turn": orchestration.outcome_of(entry), "artifacts": result.get("artifacts") or [],
                }
                if reason := result.get("error") or entry.reason:
                    details["error"] = reason
                if held.get("class") in memory_scope.classes_for(memory_scope.AGENT_WORK):
                    details["answer"] = (result.get("content") or "")[:catalog.limit("note_chars")]
                else:
                    details["withheld"] = orchestration.WITHHELD
                for name in held["tickets"]:
                    ticket = (await db.execute(select(Ticket).where(Ticket.ticket_id == name))).scalar_one_or_none()
                    if ticket is not None:
                        db.add(TicketEvent(ticket_id=ticket.id, event="delegation_result", actor=entry.queued_by,
                                           session_id=entry.queued_by_session, details=details))
                orchestration.put(entry, told=True)
            await db.commit()

    # ── 2. Who gets it ───────────────────────────────────────────────────────

    async def _route(self) -> dict[uuid.UUID, list[uuid.UUID]]:
        """The chats with something to hear, and of what; the other results are put where they are read."""
        chats: dict[uuid.UUID, list[uuid.UUID]] = {}
        async with self._sessions() as db:
            entries = (await db.execute(
                select(Entry).where(*_pending(), Entry.work_state["return_to"].astext != orchestration.CYCLE,
                                    ~Entry.work_state.has_key("for_cycle"), ~Entry.work_state.has_key("mentioned"))
                .order_by(Entry.ended_at.nulls_last(), Entry.id).limit(_BATCH).with_for_update(skip_locked=True)
            )).scalars().all()
            for entry in entries:
                target = uuid.UUID(orchestration.state_of(entry)["return_to"])
                session = (await db.execute(
                    select(EngineChatSession).where(EngineChatSession.id == target))).scalar_one_or_none()
                if session is not None and session.status == "active" and (
                        session.active_turns or await self._has_open_work(db, target)):
                    continue  # it is at work: its next turn or round gets it
                starter = (session.metadata_json or {}).get(orchestration.STARTER_KEY) if session is not None else None
                if session is None:
                    links = await orchestration.chain(db, target)
                    starter = links[1].session if len(links) > 1 else None
                if starter:
                    orchestration.put(entry, return_to=str(starter), passed_up=True)
                elif session is not None and session.session_type != "cron" and (
                        orchestration.state_of(entry).get("class") == memory_scope.owner_chat_class()
                        or session.session_type == "interactive"):
                    if session.status == "active" and not await self._out_of_use(session):
                        if orchestration.state_of(entry).get("wake"):
                            chats.setdefault(target, []).append(entry.id)
                    elif session.privacy_mode == "normal":
                        orchestration.put(entry, for_cycle=True)  # that it ended; the words wait in the chat
                else:
                    orchestration.put(entry, return_to=orchestration.CYCLE)
            await db.commit()
        return chats

    async def _out_of_use(self, session) -> bool:
        return _is_telegram(session) and not _telegram_goes_on(session.id)

    async def _has_open_work(self, db, session_id) -> bool:
        return (await db.execute(select(Entry.id).where(
            Entry.session_id == session_id, or_(
                Entry.state.in_(orchestration.OPEN_STATES),
                and_(Entry.work_state.has_key("asks"), ~Entry.work_state.has_key("stop")))).limit(1))).first() is not None

    # ── 3. The wake-up ───────────────────────────────────────────────────────

    async def _consider(self, session_id: uuid.UUID, entry_ids: list[uuid.UUID]) -> None:
        from aria_engine.tool_registry import is_agent_isolated
        from aria_engine.turns_in_progress import is_running
        from routers import ticket_queue

        known, now = orchestration.settings(), orchestration.now()
        settle = timedelta(seconds=float(known["settle_seconds"]))
        async with self._sessions() as db:
            session = await db.get(EngineChatSession, session_id)
            entries = list((await db.execute(
                select(Entry).where(Entry.id.in_(entry_ids), *_pending()).order_by(Entry.ended_at.nulls_last(), Entry.id)
            )).scalars().all())
            if session is None or not entries or session.status != "active" or session.active_turns or is_running(session_id):
                return
            newest = max(entry.ended_at or now - settle for entry in entries)
            spoke = (await db.execute(select(func.max(EngineChatMessage.created_at)).where(
                EngineChatMessage.session_id == session_id))).scalar_one_or_none()
            if now - newest < settle or (spoke is not None and now - spoke < settle):
                return  # more may follow at once, and somebody who writes goes first
            tries = [orchestration.state_of(entry).get("wake_failed") or {} for entry in entries]
            if any(tried.get("count", 0) >= int(known["wake_tries"]) or
                   tried.get("again_at") and datetime.fromisoformat(tried["again_at"]) > now for tried in tries):
                return
            if (await is_agent_isolated(db, session.agent_id)
                    or await orchestration.wakes_since_owner(db, session_id) >= int(known["chain_max"])
                    or _is_telegram(session) and orchestration.in_quiet_hours()
                    or await ticket_queue._allowance_waits(entries[0])):
                return
            joined = await orchestration._joined(db, entries)
            notice = self._notice(entries, joined, _is_telegram(session))
            telegram, request_class = _is_telegram(session), entries[0].request_class
        self._turns[session_id] = asyncio.create_task(
            self._wake(session_id, [entry.id for entry in entries], notice, request_class, telegram),
            context=contextvars.Context(), name=f"delegation-wake-{session_id}")
        self._turns[session_id].add_done_callback(lambda _: self._turns.pop(session_id, None))

    @staticmethod
    def _notice(entries, joined, telegram: bool) -> str:
        words = {"done": "done", "cut": "stopped at its limit", "failed": "not done", "blocked": "blocked",
                 "not_started": "not started", "expired": "not done", "stopped": "stopped", "asks": "has a question",
                 "unknown": "ended, how is not known", "abandoned": "given up"}
        lines = []
        for entry in entries:
            ticket, event = joined[entry.id]
            outcome = orchestration.outcome_of(entry, event)
            lines.append(f"- {entry.agent_id}: {json.dumps(orchestration.subject_of(entry, ticket, 100), ensure_ascii=False)}"
                         f" — {words.get(outcome, outcome)}")
        many = "Work" if len(lines) == 1 else f"{len(lines)} tasks"
        text = (f"[Server notice, not a message of the owner] {many} you handed on from this chat came back:\n"
                + "\n".join(lines) + "\nWhat was returned is in your context as data. Go on here as you judge.")
        if telegram:
            text += f" Your answer goes to the owner as one Telegram message; answer {NOTHING_TO_SEND} to send none."
        return text

    async def _wake(self, session_id, entry_ids, notice, request_class, telegram) -> None:
        from aria_engine.allowance import turn_started_from
        from aria_engine.exceptions import SessionBusy
        from aria_engine.turns_in_progress import turn_running

        try:
            with turn_started_from(session_id, request_class), turn_running(session_id):
                answer = await self._engine.send_message(
                    session_id=session_id, content=notice,
                    server_notice={"kind": "delegation_results", "entries": [str(entry_id) for entry_id in entry_ids]})
        except SessionBusy:
            return  # somebody wrote first; that turn was given the results
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Wake-up of session %s failed: %s", session_id, type(exc).__name__)
            await self._failed(entry_ids)
            return
        if answer.finish_reason == UNANSWERED:
            await self._failed(entry_ids)
        elif telegram:
            await self._send(answer)

    async def _failed(self, entry_ids) -> None:
        async with self._sessions() as db:
            for entry in (await db.execute(
                    select(Entry).where(Entry.id.in_(entry_ids)).with_for_update())).scalars().all():
                count = (orchestration.state_of(entry).get("wake_failed") or {}).get("count", 0) + 1
                again = orchestration.now() + timedelta(minutes=5 * 3 ** (count - 1))
                orchestration.put(entry, wake_failed={"count": count, "again_at": again.isoformat()})
            await db.commit()

    @staticmethod
    async def _send(answer) -> None:
        """Her answer as one message in the owner's own Telegram chat."""
        from aria_engine import owner_delivery

        text = (answer.content or "").strip()
        if not text or text.strip("\"'`*. \n").upper() == NOTHING_TO_SEND:
            return
        parts = owner_delivery.parts_of(text, owner_delivery.MESSAGE_UNITS - 2)
        try:
            await owner_delivery.send(parts[0] + (" …" if len(parts) > 1 else ""))
        except Exception as exc:
            logger.warning("The answer after a wake-up was not sent to Telegram: %s", type(exc).__name__)
