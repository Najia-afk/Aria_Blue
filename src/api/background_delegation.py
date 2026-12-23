"""API-local execution of chat entries in the existing durable ticket queue."""

import asyncio
import contextvars
import inspect
import logging
import uuid

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select, text

from aria_engine import orchestration
from db.models import EngineChatSession, EngineChatTurnCompletion, EngineChatTurnOrigin, TicketQueueEntry
from routers import ticket_queue
from schemas.requests import ExecutorResult

logger = logging.getLogger("aria.api.background_delegation")
_BATCH = 25
_WAITING = 200  # queued entries looked at in one pass
_WAKE_SECONDS = 5.0
_CLOSING_TRIES = 3
_PROVENANCE_TRIGGERS = text("""
    SELECT count(*)
    FROM pg_catalog.pg_trigger AS t
    JOIN pg_catalog.pg_class AS c ON c.oid = t.tgrelid
    JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
    JOIN pg_catalog.pg_proc AS p ON p.oid = t.tgfoid AND p.pronamespace = n.oid
    WHERE n.nspname = 'aria_engine' AND NOT t.tgisinternal AND t.tgenabled IN ('O', 'A')
      AND (c.relname, t.tgname, p.proname, t.tgtype) IN (
        ('chat_turn_origins', 'protect_chat_turn_origin', 'protect_chat_turn_identity', 19),
        ('chat_turn_origins', 'validate_chat_turn_origin', 'validate_chat_turn_origin', 7),
        ('chat_turn_completions', 'protect_chat_turn_completion', 'protect_chat_turn_identity', 19),
        ('chat_turn_completions', 'validate_chat_turn_completion', 'validate_chat_turn_completion', 7),
        ('chat_messages', 'protect_completed_chat_message', 'protect_completed_chat_message', 19)
      )
""")


_AT_WORK = set()


def look_now():
    """Something was queued, answered or stopped: the worker of this process looks without waiting for its tick."""
    for worker in _AT_WORK:
        worker._place.set()
        worker._news.set()


class BackgroundDelegationWorker:
    """Run a few chat turns at once (delegation.parallel); database reservations fence other processes."""

    def __init__(self, engine, assembler):
        self._engine = engine
        self._assembler = assembler
        self._sessions = engine._db_factory
        self._recovery_cursor = None
        self._tasks = []
        self._late_tasks = set()
        self._running = {}  # entry -> (its task, the chat that asked)
        self._long = set()  # the entries among them that are rounds of long work
        self._waker = None
        self._news = asyncio.Event()
        self._place = asyncio.Event()
        self._waiting_long = set()

    async def start(self):
        if not self._tasks:
            from aria_engine import durable_turns

            if (getattr(durable_turns, "DURABLE_TURN_ORIGIN_VERSION", None) != 1
                    or getattr(durable_turns, "DURABLE_TURN_COMPLETION_VERSION", None) != 1
                    or not hasattr(durable_turns, "QueueReservation")
                    or "reservation" not in inspect.signature(self._engine.send_message).parameters):
                raise RuntimeError("The durable reservation writer is unavailable")
            async with self._sessions() as db:
                await db.execute(select(EngineChatTurnOrigin).limit(0))
                await db.execute(select(EngineChatTurnCompletion).limit(0))
                await db.execute(select(EngineChatSession.active_turns).limit(0))
                await db.execute(select(TicketQueueEntry).limit(0))
                if (await db.execute(_PROVENANCE_TRIGGERS)).scalar_one() != 5:
                    raise RuntimeError("The required provenance triggers are unavailable")
            from delegation_wake import Waker

            self._waker = Waker(self._engine)
            _AT_WORK.add(self)
            self._tasks = [
                asyncio.create_task(self._loop(self.tick), name="background-delegation"),
                asyncio.create_task(self._loop(self.recover), name="background-delegation-recovery"),
                asyncio.create_task(self._wake_loop(), name="background-delegation-wake"),
            ]

    async def stop(self):
        _AT_WORK.discard(self)
        tasks, self._tasks = self._tasks, []
        tasks += [task for task, _ in self._running.values()]
        for task in tasks:
            task.cancel()
        for task in self._late_tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if self._waker is not None:
            await self._waker.stop()

    async def _loop(self, action):
        while True:
            worked = False
            delay = 30.0
            try:
                settings = ticket_queue._settings()
                delay = max(1.0, float(settings["tick_seconds"]))
                if settings["enabled"]:
                    worked = await action()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Background delegation tick failed: %s", type(exc).__name__)
            if worked:
                continue
            if action != self.tick:
                await asyncio.sleep(delay)
                continue
            try:  # a place that got free is given away at once
                await asyncio.wait_for(self._place.wait(), timeout=delay)
            except TimeoutError:
                pass
            self._place.clear()

    async def _wake_loop(self):
        """What ended is looked at soon after it ended, and every few seconds for the rest."""
        while True:
            try:
                await asyncio.wait_for(self._news.wait(), timeout=_WAKE_SECONDS)
            except TimeoutError:
                pass
            self._news.clear()
            try:
                await self._waker.look()
            except Exception as exc:
                logger.warning("Results of handed-on work not looked at: %s", type(exc).__name__)

    async def _waiting(self):
        """The queued work, the first of each chat before the second of any, the chats with least at work first."""
        entry = TicketQueueEntry
        place = func.row_number().over(partition_by=entry.queued_by_session, order_by=(entry.created_at, entry.id))
        async with self._sessions() as db:
            rows = (await db.execute(
                select(entry.id, entry.queued_by_session, entry.created_at, place.label("place"),
                       entry.work_payload["effort"].astext.label("effort"))
                .where(entry.entry_kind == "chat", entry.state == ticket_queue.QUEUED)
                .order_by(place, entry.created_at, entry.id).limit(_WAITING)
            )).all()
        at_work = [chat for _, chat in self._running.values()]
        rows = sorted(rows, key=lambda row: (row[4] == "long", at_work.count(row[1]) + row[3], row[2], str(row[0])))
        self._waiting_long = {row[0] for row in rows if row[4] == "long"}
        return [(row[0], row[1]) for row in rows]

    async def _batch(self):
        cursor = self._recovery_cursor
        statement = select(TicketQueueEntry.created_at, TicketQueueEntry.id).where(
            TicketQueueEntry.entry_kind == "chat",
            or_(TicketQueueEntry.state == "unknown",
                and_(TicketQueueEntry.state == ticket_queue.CLAIMED,
                     TicketQueueEntry.lease_expires_at < ticket_queue._now())),
        )
        if cursor:
            created, entry_id = cursor
            statement = statement.where(or_(
                TicketQueueEntry.created_at > created,
                and_(TicketQueueEntry.created_at == created, TicketQueueEntry.id > entry_id),
            ))
        statement = statement.order_by(TicketQueueEntry.created_at, TicketQueueEntry.id).limit(_BATCH)
        async with self._sessions() as db:
            rows = (await db.execute(statement)).all()
        if not rows:
            self._recovery_cursor = None
        return rows

    def _free(self):
        """Places for more work. A turn that outlived its time still holds one, and only one."""
        return orchestration.parallel(getattr(self._engine.config, "max_concurrent_agents", None)) \
            - len(self._running) - len(self._late_tasks)

    async def tick(self):
        """Start what there is a place for. The next look is at once when work was started or ended."""
        started, again = False, 3
        while self._free() > 0:
            one = await self._start_one()
            started = started or bool(one)
            if one:
                continue
            if one is None or not started or not again:
                break
            again -= 1  # the turn just started holds the chat for a moment: its other work follows at once
            await asyncio.sleep(0.2)
        return started

    async def _start_one(self):
        """True: one was started. False: what waits cannot start now. None: nothing waits."""
        waiting = await self._waiting()
        if not waiting:
            return None
        for entry_id, chat in waiting:
            if entry_id in self._running:
                continue
            is_long = entry_id in self._waiting_long
            if is_long and len(self._long) >= max(1, orchestration.parallel(
                    getattr(self._engine.config, "max_concurrent_agents", None)) - 1):
                continue  # one place stays for work that is over soon
            try:
                async with self._sessions() as db:
                    claim = await ticket_queue._claim_chat_entry(db, entry_id, self._engine, self._assembler)
                    if claim is None:
                        await db.rollback()
            except Exception as exc:  # one entry that cannot be read holds up no other
                logger.warning("Background work %s not looked at: %s", entry_id, type(exc).__name__)
                continue
            if claim is not None:
                task = asyncio.create_task(self._execute(claim), name=f"delegation-{entry_id}")
                self._running[entry_id] = (task, chat)
                if is_long:
                    self._long.add(entry_id)
                task.add_done_callback(lambda done, entry=entry_id: self._ended(entry, done))
                return True
        return False

    def _ended(self, entry_id, task):
        self._running.pop(entry_id, None)
        self._long.discard(entry_id)
        self._news.set()
        self._place.set()
        if not task.cancelled() and task.exception() is not None:
            logger.warning("Background work %s: %s", entry_id, type(task.exception()).__name__)

    async def recover(self):
        for created, entry_id in await self._batch():
            self._recovery_cursor = (created, entry_id)
            try:
                async with self._sessions() as db:
                    await ticket_queue._recover_chat_entry(db, entry_id)
            except HTTPException:
                continue
        return False

    async def _execute(self, claim):
        from aria_engine.allowance import turn_started_from
        from aria_engine.durable_turns import QueueReservation
        from aria_engine.tickets.executor import turn_report
        from aria_engine.turns_in_progress import turn_running

        entry_id = uuid.UUID(claim["entry"])
        child_id = uuid.UUID(claim["session_id"])
        reservation = QueueReservation(
            parent_session_id=uuid.UUID(claim["parent_session_id"]), entry_id=entry_id,
            claim_key=uuid.UUID(claim["idempotency_key"]),
            claim_generation=uuid.UUID(claim["claim_generation"]),
            turn_id=uuid.UUID(claim["reserved_turn_id"]),
        )

        async def run_turn():
            with turn_started_from(child_id, claim["request_class"]), turn_running(child_id):
                return await self._engine.send_message(
                    session_id=child_id, content=claim["prompt"], reservation=reservation,
                )

        task = asyncio.create_task(run_turn(), context=contextvars.Context())

        def watch_late(future):
            self._late_tasks.discard(future)
            if not future.cancelled():
                future.exception()

        try:
            done, _ = await asyncio.wait({task}, timeout=float(claim["timeout_seconds"]))
            if not done:
                self._late_tasks.add(task)
                task.add_done_callback(watch_late)
                task.cancel()
                raise TimeoutError("The specialist turn exceeded its budget")
            if task.cancelled():
                raise RuntimeError("The specialist turn was cancelled")
            response = task.result()
            report = turn_report({
                "content": response.content, "finish_reason": response.finish_reason,
                "tool_calls": response.tool_calls, "tool_results": response.tool_results,
                "tools_expected": claim.get("tools_expected"),
            })
            report.pop("error", None)  # read from the stored answer when the outcome is recorded
        except asyncio.CancelledError:
            if not task.done():
                self._late_tasks.add(task)
                task.add_done_callback(watch_late)
                task.cancel()
            raise
        except Exception as exc:
            logger.warning("Background specialist turn failed: %s", type(exc).__name__)
            if task.done():
                # The turn is over. One that was adopted closed itself; one refused before that is closed here.
                from aria_engine.durable_turns import settle_turn
                try:
                    await settle_turn(self._sessions, child_id, reservation.turn_id)
                    return
                except Exception as failure:
                    logger.warning("Failed turn not closed yet: %s", type(failure).__name__)
            report = {"status": "unknown", "error": "The outcome is uncertain; external work may still continue."}

        body = ExecutorResult(idempotency_key=claim["idempotency_key"], **report)
        expected = (reservation.claim_generation, reservation.turn_id)
        for attempt in range(_CLOSING_TRIES):
            try:
                async with self._sessions() as db:
                    await ticket_queue._finish_chat_entry(db, entry_id, body, expected_reservation=expected)
                return
            except asyncio.CancelledError:
                raise
            except HTTPException as exc:
                if exc.status_code != 503:
                    return
            except Exception as exc:
                logger.warning("Background result could not be recorded: %s", type(exc).__name__)
            if attempt + 1 < _CLOSING_TRIES:
                await asyncio.sleep(2 ** attempt)
