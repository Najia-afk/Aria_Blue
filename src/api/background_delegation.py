"""API-local execution of chat entries in the existing durable ticket queue."""

import asyncio
import contextvars
import inspect
import logging
import uuid

from fastapi import HTTPException
from sqlalchemy import and_, or_, select, text

from db.models import EngineChatSession, EngineChatTurnCompletion, EngineChatTurnOrigin, TicketQueueEntry
from routers import ticket_queue
from schemas.requests import ExecutorResult

logger = logging.getLogger("aria.api.background_delegation")
_BATCH = 25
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


class BackgroundDelegationWorker:
    """Run at most one chat turn per API process; database reservations fence other processes."""

    def __init__(self, engine, assembler):
        self._engine = engine
        self._assembler = assembler
        self._sessions = engine._db_factory
        self._claim_cursor = None
        self._recovery_cursor = None
        self._tasks = []
        self._late_tasks = set()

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
            self._tasks = [
                asyncio.create_task(self._loop(self.tick), name="background-delegation"),
                asyncio.create_task(self._loop(self.recover), name="background-delegation-recovery"),
            ]

    async def stop(self):
        tasks, self._tasks = self._tasks, []
        for task in tasks:
            task.cancel()
        for task in self._late_tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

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
            if not worked:
                await asyncio.sleep(delay)

    async def _batch(self, *, recovery=False):
        cursor = self._recovery_cursor if recovery else self._claim_cursor
        statement = select(TicketQueueEntry.created_at, TicketQueueEntry.id).where(
            TicketQueueEntry.entry_kind == "chat",
        )
        if recovery:
            statement = statement.where(or_(
                TicketQueueEntry.state == "unknown",
                and_(TicketQueueEntry.state == ticket_queue.CLAIMED,
                     TicketQueueEntry.lease_expires_at < ticket_queue._now()),
            ))
        else:
            statement = statement.where(TicketQueueEntry.state == ticket_queue.QUEUED)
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
            if recovery:
                self._recovery_cursor = None
            else:
                self._claim_cursor = None
        return rows

    async def tick(self):
        if self._late_tasks:
            return False
        for created, entry_id in await self._batch(recovery=False):
            self._claim_cursor = (created, entry_id)
            async with self._sessions() as db:
                claim = await ticket_queue._claim_chat_entry(db, entry_id, self._engine, self._assembler)
                if claim is None:
                    await db.rollback()
            if claim is not None:
                await self._execute(claim)
                return True
        return False

    async def recover(self):
        for created, entry_id in await self._batch(recovery=True):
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
            })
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
