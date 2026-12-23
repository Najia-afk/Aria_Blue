"""The executor's tick (S-226): it runs what an agent queued, one entry at a time, and chooses nothing.

A tick asks the API to claim the oldest entry of the queue (src/api/routers/ticket_queue.py).
With a claim it sends the prompt the API wrote (the ticket packet) to the session the API
opened, and reports how the turn ended in one closing call, keyed by the claim. Without an
entry a tick is one request and starts nothing. The session is not closed here: its transcript
stays while the ticket is open (aria_engine/tickets/kept.py).

Every row is written by the API; this module holds no state besides its task. A turn that is
not answered in time is reported as failed; a closing call that does not arrive is sent again
with the same key, and a lease that ran out is reclaimed by the API at a later tick.
"""
import asyncio
import logging
import os
from typing import Any

from aria_engine.tickets import catalog

logger = logging.getLogger("aria.engine.ticket_executor")

CLAIM_PATH = "/api/tickets/queue/claim"
RESULT_PATH = "/api/tickets/queue/{entry}/result"
MESSAGE_PATH = "/api/engine/chat/sessions/{session}/messages"
FAILED = "failed"  # a key of the catalog's executor.outcome_of_turn
_CLOSING_TRIES = 3
_REQUEST_SECONDS = 30


def turn_report(response: dict[str, Any]) -> dict[str, Any]:
    """How a specialist's turn ended, as a delegation reports it: status, artifact paths, the answer."""
    from aria_skills.agent_manager import AgentManagerSkill

    # The outcome of a delegated turn is read by the agent manager's own rule; it uses no state of the skill.
    outcome = AgentManagerSkill._delegate_outcome(AgentManagerSkill.__new__(AgentManagerSkill), response)
    return {"status": outcome["status"], "artifacts": outcome["artifacts"], "content": response.get("content") or "",
            **({"error": outcome["reason"]} if outcome["status"] == FAILED else {})}


class TicketExecutor:
    """The loop of ticks. Started by the engine beside its scheduler; stopped with it."""

    def __init__(self, api_base: str | None = None):
        self._api_base = api_base
        self._task: asyncio.Task | None = None

    def _url(self, path: str) -> str:
        if self._api_base is None:
            from aria_engine.scheduler import _API_BASE  # where the engine's requests to the API go

            self._api_base = _API_BASE
        return f"{self._api_base}{path}"

    @staticmethod
    def _headers() -> dict[str, str]:
        key = os.getenv("ARIA_API_KEY", "")
        return {"X-API-Key": key} if key else {}

    async def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop(), name="ticket-executor")

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _loop(self) -> None:
        while True:
            worked = False
            try:
                worked = await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Ticket executor: tick failed: %s", exc)
            if not worked:  # after a claim the next entry is asked for at once
                await asyncio.sleep(float(catalog.load_catalog()["executor"]["tick_seconds"]))

    async def _post(self, http: Any, path: str, body: dict, seconds: float) -> tuple[int, Any]:
        import aiohttp

        async with http.post(self._url(path), json=body, headers=self._headers(),
                             timeout=aiohttp.ClientTimeout(total=seconds)) as resp:
            try:
                return resp.status, await resp.json()
            except Exception:
                return resp.status, {"detail": (await resp.text())[:300]}

    async def tick(self) -> bool:
        """One claim and, with it, one turn and its closing call. True when an entry was claimed."""
        import aiohttp

        if not catalog.load_catalog()["executor"]["enabled"]:
            return False
        async with aiohttp.ClientSession() as http:
            status, answer = await self._post(http, CLAIM_PATH, {}, _REQUEST_SECONDS)
            claimed = answer.get("claimed") if status == 200 and isinstance(answer, dict) else None
            if not claimed:
                if status != 200:
                    logger.warning("Ticket executor: claim answered HTTP %s: %s", status, answer)
                return False
            if claimed.get("entry_kind") == "chat":
                logger.warning("Ticket executor refused chat work; it requires the API-local worker")
                return False
            report = await self._turn(http, claimed)
            await self._close(http, claimed, report)
            return True

    async def _turn(self, http: Any, claimed: dict) -> dict[str, Any]:
        """Send the packet to the specialist's session and wait for its turn to end."""
        if claimed.get("entry_kind") == "chat":
            return {
                "status": "unknown",
                "error": "Chat work requires the API-local worker; no specialist message was dispatched.",
            }
        body = {"content": claimed["prompt"], "enable_thinking": False, "enable_tools": True}
        try:
            status, answer = await self._post(
                http, MESSAGE_PATH.format(session=claimed["session_id"]), body, float(claimed["timeout_seconds"]))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            return {"status": FAILED, "error": f"{type(exc).__name__}: {exc}".rstrip(": ")}
        if status != 200 or not isinstance(answer, dict):
            return {"status": FAILED, "error": f"HTTP {status}: {str((answer or {}).get('detail', answer))[:300]}"}
        return turn_report({**answer, "tools_expected": True})  # a ticket's result is saved with a tool

    async def _close(self, http: Any, claimed: dict, report: dict[str, Any]) -> bool:
        """The closing call. Sent again with the same key until the API answered it: the key makes it one write."""
        body = {"idempotency_key": claimed["idempotency_key"], **report}
        for attempt in range(_CLOSING_TRIES):
            try:
                status, answer = await self._post(http, RESULT_PATH.format(entry=claimed["entry"]), body, _REQUEST_SECONDS)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                status, answer = 0, str(exc)
            if status == 200:
                return True
            logger.warning("Ticket executor: closing call of entry %s answered HTTP %s: %s", claimed["entry"], status, answer)
            if 400 <= status < 500:  # refused: the lease ran out, or the entry is another claim's
                return False
            await asyncio.sleep(2 ** attempt)
        return False
