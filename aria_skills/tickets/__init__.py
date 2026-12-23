"""
Tickets skill (S-225): her tools for the ticket module, beside the goal, sprint and hourly tools.

Thin calls through the API client: a tool is one request to a route of the ticket module (a
batch: one per ticket). Every path is written where it is called, so the path contract
(tests/unit/test_api_path_contract.py) reads it. States, kinds, close modes and limits are the
catalog's (aria_engine/tickets/tickets.yaml, served at GET /tickets/metadata): none is typed
here, and a refusal of the API names the words it takes. What each goal and sprint tool becomes
is the ``replaces`` table of skill.json, shown in SKILL.md.
"""
from typing import Any

from aria_skills.api_client import AriaAPIClient, get_api_client
from aria_skills.base import BaseSkill, SkillConfig, SkillResult, SkillStatus, logged_method
from aria_skills.registry import SkillRegistry


def _sent(**fields: Any) -> dict[str, Any]:
    """The fields of a call that were given: one left out is not sent, so the API keeps what it holds."""
    return {name: value for name, value in fields.items() if value is not None}


@SkillRegistry.register
class TicketsSkill(BaseSkill):
    """Create, read, change, move and order tickets, and plan sprints of them."""

    def __init__(self, config: SkillConfig):
        super().__init__(config)
        self._api = None

    @property
    def name(self) -> str:
        return "tickets"

    async def initialize(self) -> bool:
        self._api = await get_api_client()
        self._status = SkillStatus.AVAILABLE
        return True

    async def close(self):
        """Nothing to close: the shared API client is managed by the api_client module."""
        self._api = None

    async def health_check(self) -> SkillStatus:
        return self._status

    # ── One request, and what it answers ─────────────────────────────────────

    @staticmethod
    async def _read(what: str, request) -> SkillResult:
        """The answer of a read (a request of the API client, not yet awaited), or why it was not read."""
        try:
            result = await request
        except Exception as e:
            return SkillResult.fail(f"{what} was not read: {AriaAPIClient._failure_reason(e)}")
        return SkillResult.ok(result.data) if result else SkillResult.fail(f"{what} was not read: {result.error}")

    @staticmethod
    async def _stored(what: str, request) -> SkillResult:
        """A write the API confirmed, or a failure that says what was not stored and why (S-284)."""
        try:
            result = await request
        except Exception as e:
            return SkillResult.fail(AriaAPIClient._not_stored(what, e))
        if refused := AriaAPIClient._not_stored(what, result):
            return SkillResult.fail(refused)
        return SkillResult.ok(result.data)

    async def _each(self, what: str, ticket_ids: list[str], body_of) -> SkillResult:
        """The same change on several tickets: success only when the API confirmed every one of them."""
        results = []
        for position, ticket_id in enumerate(ticket_ids):
            try:
                answer = await self._api.patch(f"/tickets/{ticket_id}", data=body_of(position))
                reason = None if answer else (answer.error or "the API gave no reason")
            except Exception as e:
                reason = AriaAPIClient._failure_reason(e)
            results.append({"ticket_id": ticket_id, "success": reason is None, **({"error": reason} if reason else {})})
        failed = [row for row in results if not row["success"]]
        if not failed:
            return SkillResult.ok({"changed": results})
        refused = AriaAPIClient._not_stored(
            f"{what} for {len(failed)} of {len(results)} tickets ({', '.join(str(row['ticket_id']) for row in failed)})",
            Exception(failed[0]["error"]),
            "What you can do: the tickets with success false in the answer were not changed; "
            "correct their ids or call again for those tickets only.",
        )
        return SkillResult(success=False, data={"changed": results}, error=refused)

    # ── Reads ────────────────────────────────────────────────────────────────

    @logged_method()
    async def list_tickets(
        self, state: str | None = None, status: str | None = None, kind: str | None = None,
        sprint: str | None = None, parent_id: str | None = None, assigned_to: str | None = None,
        limit: int | None = None, offset: int | None = None, full: bool | None = None,
        to_analyse: bool | None = None, to_do: bool | None = None,
    ) -> SkillResult:
        """Tickets in the holder's order (rank), then by priority, then newest first; one short line each, unless ``full``."""
        params = _sent(state=state, status=status, kind=kind, sprint=sprint, parent_id=parent_id,
                       assigned_to=assigned_to, limit=limit, offset=offset, short=None if full else True, to_do=to_do or None)
        if to_analyse:
            params.update(analysis_missing=True, sort="oldest")
        return await self._read("The list of tickets", self._api.get("/tickets", params=params or None))

    @logged_method()
    async def get_ticket(self, ticket_id: str) -> SkillResult:
        """One ticket with its criteria, links, checks, what its runs came to and what it cost (S-227)."""
        ticket = await self._read(f"Ticket {ticket_id}", self._api.get(f"/tickets/{ticket_id}", params=None))
        if ticket.success and isinstance(ticket.data, dict):
            cost = await self._read("The cost", self._api.get(f"/tickets/{ticket_id}/cost", params=None))
            ticket.data = {**ticket.data, "cost": (cost.data or {}).get("total") if cost.success else {"not_read": cost.error}}
        return ticket

    @logged_method()
    async def board(self, sprint: str | None = None) -> SkillResult:
        """How many tickets each state holds and the first of each, for one sprint or for all tickets."""
        return await self._read("The board", self._api.get("/tickets/board", params=_sent(sprint=sprint) or None))

    @logged_method()
    async def waiting_for_operator(self) -> SkillResult:
        """The tickets that wait for the operator, oldest first, each with the decisions open to it."""
        return await self._read("The list of what waits for the operator", self._api.get("/tickets/triage", params=None))

    # ── Writes ───────────────────────────────────────────────────────────────

    @logged_method()
    async def create_ticket(
        self, title: str, description: str | None = None, kind: str | None = None, priority: int | None = None,
        due_date: str | None = None, parent_id: str | None = None, tags: list[str] | None = None,
        sprint: str | None = None, criteria: list[str] | None = None, private: bool | None = None,
        details: dict | None = None, assigned_to: str | None = None,
    ) -> SkillResult:
        """A new ticket in the catalog's first state; with parent_id, a sub-ticket of that ticket."""
        body = _sent(title=title, description=description, kind=kind, priority=priority, due_date=due_date,
                     parent_id=parent_id, tags=tags, sprint=sprint, criteria=criteria, private=private, details=details,
                     assigned_to=assigned_to)
        return await self._stored(f"Ticket '{title}'", self._api.post("/tickets", data=body))

    @logged_method()
    async def update_ticket(
        self, ticket_id: str, title: str | None = None, description: str | None = None,
        priority: int | None = None, rank: int | None = None, progress: float | None = None,
        tags: list[str] | None = None, sprint: str | None = None, parent_id: str | None = None,
        due_date: str | None = None, met_by_agent: bool | None = None, deliverable_path: str | None = None,
        assigned_to: str | None = None,
    ) -> SkillResult:
        """Change the fields that are given. The state changes with move_ticket, never here."""
        body = _sent(title=title, description=description, priority=priority, rank=rank, progress=progress,
                     tags=tags, sprint=sprint, parent_id=parent_id, due_date=due_date, met_by_agent=met_by_agent,
                     deliverable_path=deliverable_path, assigned_to=assigned_to)
        if not body:
            move = AriaAPIClient._use_instead("tickets__move_ticket", ticket_id=str(ticket_id), to="<state>")
            return SkillResult.fail(AriaAPIClient._not_run(
                "update_ticket", "the call names no field to change.",
                f"name at least one field; to change the state of the ticket call {move}.",
            ))
        return await self._stored(
            f"The change of ticket {ticket_id}", self._api.patch(f"/tickets/{ticket_id}", data=body),
        )

    @logged_method()
    async def move_ticket(
        self, ticket_id: str, to: str, reason: str | None = None, block_kind: str | None = None,
        close_as: str | None = None, deliverable_path: str | None = None,
    ) -> SkillResult:
        """Move a ticket to one of the states its answer lists in ``transitions``."""
        body = _sent(to=to, reason=reason, block_kind=block_kind, close_as=close_as, deliverable_path=deliverable_path)
        return await self._stored(
            f"The move of ticket {ticket_id} to '{to}'", self._api.post(f"/tickets/{ticket_id}/transitions", data=body),
        )

    @logged_method()
    async def set_criterion(
        self, ticket_id: str, criterion: str | None = None, criterion_id: str | None = None,
        met: bool | None = None,
    ) -> SkillResult:
        """Add a criterion to a ticket; with criterion_id, reword that criterion or set your mark on it."""
        body = _sent(criterion=criterion, met_by_agent=met) if criterion_id else _sent(criterion=criterion)
        if not body:
            return SkillResult.fail(AriaAPIClient._not_run(
                "set_criterion", "the call names neither a text nor a mark.",
                "give criterion (the text) to add one, or criterion_id with criterion or met to change one.",
            ))
        if criterion_id:
            return await self._stored(
                f"The change of criterion of ticket {ticket_id}",
                self._api.patch(f"/tickets/{ticket_id}/criteria/{criterion_id}", data=body),
            )
        return await self._stored(
            f"The new criterion of ticket {ticket_id}", self._api.post(f"/tickets/{ticket_id}/criteria", data=body),
        )

    @logged_method()
    async def analyse_ticket(
        self, ticket_id: str, must: list[str] | None = None, should: list[str] | None = None,
        could: list[str] | None = None, wont: list[str] | None = None, risks: list[dict] | None = None,
        opportunities: list[str] | None = None, references: list[dict] | None = None, swot: dict | None = None,
        value: str | None = None, effort: str | None = None, steps: list[dict] | None = None, learned: str | None = None,
        risks_came_true: list[int] | None = None, reason: str | None = None, not_needed: str | None = None,
        remove: bool | None = None,
    ) -> SkillResult:
        """Write what a reader needs to decide on a ticket or goal, change the sections given, or remove it."""
        body = _sent(must=must, should=should, could=could, wont=wont, risks=risks, opportunities=opportunities,
                     references=references, swot=swot, value=value, effort=effort, steps=steps,
                     learned=learned, risks_came_true=risks_came_true, reason=reason, not_needed=not_needed,
                     remove=remove or None)
        return await self._stored(
            f"The analysis of ticket {ticket_id}", self._api.post(f"/tickets/{ticket_id}/analysis", data=body),
        )

    @logged_method()
    async def ask_check(
        self, ticket_id: str, check: str, params: dict | None = None, criterion_id: str | None = None,
    ) -> SkillResult:
        """Ask the server to run a check of the catalog on a ticket; its result is kept beside your mark."""
        body = _sent(check=check, params=params or {}, criterion_id=criterion_id)
        return await self._stored(
            f"The check '{check}' of ticket {ticket_id}", self._api.post(f"/tickets/{ticket_id}/checks", data=body),
        )

    @logged_method()
    async def link_ticket(self, ticket_id: str, kind: str, target: str) -> SkillResult:
        """Relate a ticket to another using one of the catalog's relation kinds."""
        body = {"kind": kind, "target": target}
        return await self._stored(
            f"The link from ticket {ticket_id}", self._api.post(f"/tickets/{ticket_id}/links", data=body),
        )

    # ── The executor's queue (S-226) ─────────────────────────────────────────

    @logged_method()
    async def queue_ticket(
        self, ticket_id: str, agent: str | None = None, focus: str | None = None, move_to: str | None = None,
        note: str | None = None, paths: list[str] | None = None,
    ) -> SkillResult:
        """Queue a ticket for the executor: a specialist gets the whole ticket, and the result returns as one event."""
        body = _sent(agent=agent, focus=focus, move_to=move_to, note=note, paths=paths)
        return await self._stored(
            f"The queue entry of ticket {ticket_id}", self._api.post(f"/tickets/{ticket_id}/queue", data=body),
        )

    @logged_method()
    async def withdraw_queued(self, entry_id: str) -> SkillResult:
        """Take a queued ticket back before the executor started it."""
        return await self._stored(
            f"The withdrawal of queue entry {entry_id}", self._api.post(f"/tickets/queue/{entry_id}/withdraw", data={}),
        )

    @logged_method()
    async def queued_tickets(
        self, state: str | None = None, ticket_id: str | None = None, limit: int | None = None,
    ) -> SkillResult:
        """The entries of the executor's queue, newest first, each with the event of its result once it has one."""
        params = _sent(state=state, ticket_id=ticket_id, limit=limit)
        return await self._read("The executor's queue", self._api.get("/tickets/queue", params=params or None))

    @logged_method()
    async def ticket_events(
        self, ticket_id: str, newest_first: bool | None = None, limit: int | None = None, offset: int | None = None,
    ) -> SkillResult:
        """The history of a ticket: every change and every result, oldest first, or newest first when asked."""
        params = _sent(newest_first=newest_first, limit=limit, offset=offset)
        return await self._read(
            f"The events of ticket {ticket_id}", self._api.get(f"/tickets/{ticket_id}/events", params=params or None),
        )

    # ── Her own schedule (S-272) ─────────────────────────────────────────────

    @logged_method()
    async def schedule_ticket(
        self, ticket_id: str, every: str | None = None, at: str | None = None, weekday: str | None = None,
        on: str | None = None, agent: str | None = None, focus: str | None = None, move_to: str | None = None,
        note: str | None = None, paths: list[str] | None = None,
    ) -> SkillResult:
        """Wake a ticket every day or week at a time, or once: the executor queues it then, charged to your own share."""
        body = _sent(every=every, at=at, weekday=weekday, on=on, agent=agent, focus=focus, move_to=move_to,
                     note=note, paths=paths)
        return await self._stored(
            f"The schedule of ticket {ticket_id}", self._api.post(f"/tickets/{ticket_id}/schedule", data=body),
        )

    @logged_method()
    async def scheduled_tickets(
        self, state: str | None = None, ticket_id: str | None = None, limit: int | None = None,
    ) -> SkillResult:
        """Your schedules, the next wake-up first; with state 'ended', the archive."""
        params = _sent(state=state, ticket_id=ticket_id, limit=limit)
        return await self._read("Your schedule", self._api.get("/tickets/schedules", params=params or None))

    @logged_method()
    async def end_schedule(self, schedule_id: str) -> SkillResult:
        """End a schedule: it wakes nothing any more and stays readable."""
        return await self._stored(
            f"The end of schedule {schedule_id}", self._api.post(f"/tickets/schedules/{schedule_id}/end", data={}),
        )

    # ── Sprints ──────────────────────────────────────────────────────────────

    @logged_method()
    async def create_sprint(
        self, name: str, starts_on: str | None = None, ends_on: str | None = None,
        capacity: int | None = None, note: str | None = None,
    ) -> SkillResult:
        """Store a sprint: a name with dates and a capacity. Tickets carry the name."""
        body = _sent(name=name, starts_on=starts_on, ends_on=ends_on, capacity=capacity, note=note)
        return await self._stored(f"Sprint '{name}'", self._api.post("/tickets/sprints", data=body))

    @logged_method()
    async def plan_sprint(self, sprint: str, ticket_ids: list[str]) -> SkillResult:
        """Put tickets into a sprint: each of them carries its name."""
        answer = await self._each(f"The sprint '{sprint}'", ticket_ids, lambda _position: {"sprint": sprint})
        answer.data = {"sprint": sprint, **answer.data}
        return answer

    @logged_method()
    async def order_tickets(self, ticket_ids: list[str]) -> SkillResult:
        """Set the holder's order: the first ticket named gets rank 1, the next rank 2."""
        return await self._each("The new rank", ticket_ids, lambda position: {"rank": position + 1})
