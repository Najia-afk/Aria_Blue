"""Work handed on, on the disposable PostgreSQL (scripts/test_real_postgres.sh): several at once, the way back,
the wake-up, how far a chain goes, a stop. The real worker, engine, routes and tables; only the model is a stand-in."""
import asyncio
import json
import uuid
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from tests.unit.test_chat_delegation_real_postgres import empty_database  # noqa: F401

SLOW = "slow"


class Model:
    """Answers a delegate with "Result of <task>", unless a script says otherwise; keeps what it was asked."""

    def __init__(self):
        self.asked, self.at_once, self.most, self.release = [], 0, 0, asyncio.Event()
        self.script = {}
        self.meet = 0

    def estimate_tokens_for_messages(self, **_):
        return 1

    def estimate_tokens_for_text(self, **_):
        return 1

    async def complete(self, *, messages, **_):
        from aria_engine.llm_gateway import LLMResponse

        self.asked.append(messages)
        last = next(item["content"] for item in reversed(messages) if item["role"] == "user")
        self.at_once += 1
        self.most = max(self.most, self.at_once)
        try:
            await asyncio.sleep(0.02)
            while self.most < self.meet:  # nobody leaves before that many were here together
                await asyncio.sleep(0.01)
            if SLOW in last:
                await self.release.wait()
        finally:
            self.at_once -= 1
        for words, answers in self.script.items():
            if words in last and answers:
                answer = answers.pop(0)
                if isinstance(answer, Exception):
                    raise answer
                if callable(answer):
                    answer = await answer()
                return answer if isinstance(answer, LLMResponse) else LLMResponse(content=answer, model="test", finish_reason="stop")
        text = f"Result of {last.rsplit('TASK: ', 1)[-1]}" if "TASK: " in last else "Understood."
        return LLMResponse(content=text, model="test", finish_reason="stop")

    def words(self, at=-1):
        return "\n".join(str(item["content"]) for item in self.asked[at])


class World:
    def __init__(self, factory, model, http, engine):
        from background_delegation import BackgroundDelegationWorker
        from delegation_wake import Waker

        self.factory, self.model, self.http, self.engine = factory, model, http, engine
        self.worker, self.waker = BackgroundDelegationWorker(engine, None), Waker(engine)

    async def session(self, agent="aria", kind="interactive", sensitivity=None, **fields):
        from db.models import EngineChatSession

        key = uuid.uuid4()
        async with self.factory() as db:
            db.add(EngineChatSession(id=key, agent_id=agent, session_type=kind, owner_id="owner", model="test", status="active",
                                     sensitivity=sensitivity or ("personal" if kind == "interactive" else "internal"), **fields))
            await db.commit()
        return key

    async def child(self, parent, agent):
        return await self.session(agent, "scoped", metadata_json={"started_by_session": str(parent)})

    async def call(self, method, path, session, by="aria", status=200, **body):
        from aria_skills import turn_identity
        import contextvars

        def signed():
            turn_identity.begin_turn(by, session)
            return turn_identity.turn_headers()

        headers = contextvars.copy_context().run(signed) if session else {}
        sent = {"params": body} if method == "GET" else {"json": body}
        answer = await self.http.request(method, path, headers=headers, **sent)
        assert answer.status_code == status, answer.text
        return answer.json()

    async def hand_on(self, session, task, agent="creator", status=202, by="aria", **body):
        return await self.call("POST", "/engine/chat/delegations", session, by=by, status=status, request_id=str(uuid.uuid4()),
                               task=task, focus="research", agent=agent, **body)

    async def entry(self, key):
        from db.models import TicketQueueEntry

        async with self.factory() as db:
            return await db.get(TicketQueueEntry, uuid.UUID(str(key)))

    async def messages(self, session, role=None):
        from db.models import EngineChatMessage

        async with self.factory() as db:
            rows = (await db.execute(select(EngineChatMessage).where(EngineChatMessage.session_id == session)
                                     .order_by(EngineChatMessage.created_at))).scalars().all()
        return [row for row in rows if role in (None, row.role)]

    async def work(self):
        """Start what there is a place for, until nothing waits and nothing runs."""
        while await self.worker.tick() or self.worker._running:
            await asyncio.gather(*(task for task, _ in self.worker._running.values()))

    async def look(self):
        await self.waker.look()
        await asyncio.gather(*self.waker._turns.values())


@pytest.fixture
def world(empty_database, monkeypatch, tmp_path):  # noqa: F811
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient

    import deps
    from aria_engine import orchestration, turn_signing
    from aria_engine.chat_engine import ChatEngine
    from aria_engine.config import EngineConfig
    from aria_skills import turn_identity
    from db import session as db_session
    from db.models import EngineAgentState
    from routers import engine_chat, ticket_queue, ticket_schedule, tickets

    monkeypatch.setenv("ARIA_MEMORIES_PATH", str(tmp_path))
    monkeypatch.setattr(turn_identity, "_signing_key", b"test-signing-key")
    monkeypatch.setattr(engine_chat, "_BACKGROUND_DELEGATION_ENABLED", True)
    settings = dict(orchestration.settings(), settle_seconds=0, quiet_hours={})
    monkeypatch.setattr(orchestration, "settings", lambda: settings)

    async def ready(*_):
        return True

    async def owner_class(request, **_):
        return "operator_chat"

    async def room(entry):
        return ""

    monkeypatch.setattr(turn_signing, "ensure_signing_key", ready)
    monkeypatch.setattr(deps, "calling_session_class", owner_class)
    monkeypatch.setattr(ticket_queue, "calling_session_class", owner_class)
    monkeypatch.setattr(ticket_queue, "_allowance_waits", room)

    def run(scenario):
        async def main():
            db_engine = create_async_engine(empty_database)
            monkeypatch.setattr(db_session, "async_engine", db_engine)
            await db_session.ensure_schema()
            assert db_session.schema_report()["failed"] == []
            factory = async_sessionmaker(db_engine, expire_on_commit=False)
            monkeypatch.setattr(deps, "AsyncSessionLocal", factory)
            async with factory() as db:
                for agent in ("aria", "creator", "analyst", "devops", "memory", "publisher"):
                    db.add(EngineAgentState(agent_id=agent, model="test", metadata_json={"isolated": True} if agent == "publisher" else {}))
                await db.commit()

            async def database():
                async with factory() as db:
                    yield db

            async def nothing(*_):
                return None

            tools = SimpleNamespace(get_allowed_skills=nothing, get_tools_for_llm=lambda **_: [], execute=None)
            model = Model()
            engine = ChatEngine(EngineConfig(default_model="test", default_max_tokens=1000), model, tools, factory)
            app = FastAPI()
            for module in (engine_chat, ticket_schedule, ticket_queue, tickets):
                app.include_router(module.router)
            app.dependency_overrides[deps.get_db] = database
            app.dependency_overrides[engine_chat._get_engine] = lambda: engine
            try:
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
                    await asyncio.wait_for(scenario(World(factory, model, http, engine)), 60)
            finally:
                await db_engine.dispose()

        asyncio.run(main())

    return SimpleNamespace(run=run, settings=settings)


# ── Several at once ──────────────────────────────────────────────────────────

def test_three_tasks_run_at_once_the_chats_take_turns_and_a_slow_one_holds_up_nobody(world):
    async def scenario(one):
        first, second = await one.session(), await one.session()
        mine = [(await one.hand_on(first, task))["entry"] for task in (f"{SLOW} one", "two", "three", "four")]
        theirs = (await one.hand_on(second, "five"))["entry"]
        one.model.meet = 3
        assert await one.worker.tick() and not await one.worker.tick()  # full
        running = {str(key) for key in one.worker._running}  # the third is one of the first chat: which one is a matter of milliseconds
        assert len(running) == 3 and {mine[0], theirs} < running
        slow = one.worker._running[uuid.UUID(mine[0])][0]
        while [key for key in (*mine[1:], theirs) if (await one.entry(key)).state != "closed"]:
            await one.worker.tick()
            await asyncio.sleep(0.02)
        assert not slow.done() and one.model.most == 3
        one.model.release.set()
        await slow
        assert (await one.entry(mine[0])).work_result["status"] == "done"
        entries = [await one.entry(key) for key in (*mine, theirs)]
        assert len({entry.session_id for entry in entries}) == 5  # never two turns of one session
    world.run(scenario)


# ── The way back ─────────────────────────────────────────────────────────────

def test_results_that_end_together_wake_the_chat_once_and_are_given_once(world):
    async def scenario(one):
        chat = await one.session()
        entries = [(await one.hand_on(chat, task))["entry"] for task in ("find the date", "find the place")]
        await one.work()
        await one.look()
        await one.look()
        said = await one.messages(chat)
        assert [(row.role, row.participant_kind) for row in said] == [("user", "server"), ("assistant", None)]
        assert said[0].content.startswith("[Server notice") and set(said[0].metadata_json["server_notice"]["entries"]) == set(entries)
        seen = one.model.words()
        assert "Result of find the date" in seen and "Result of find the place" in seen
        await one.engine.send_message(chat, "And now?")
        assert "Result of find" not in one.model.words()
    world.run(scenario)


def test_without_a_wake_up_the_next_turn_gets_the_result_and_a_turn_without_an_answer_gives_it_back(world):
    from aria_engine.exceptions import LLMError, SessionError

    async def scenario(one):
        chat = await one.session()
        key = (await one.hand_on(chat, "find the date", wake=False))["entry"]
        await one.work()
        await one.look()
        assert await one.messages(chat) == []
        one.model.script["first question"] = [LLMError("no answer")]
        with pytest.raises(SessionError):
            await one.engine.send_message(chat, "first question")
        assert "Result of find the date" in one.model.words() and "returned" not in (await one.entry(key)).work_state
        await one.engine.send_message(chat, "second question")
        assert "Result of find the date" in one.model.words() and (await one.entry(key)).work_state["returned"]["state"] == "closed"
    world.run(scenario)


def test_a_chain_of_wake_ups_ends_at_its_bound_and_a_word_of_the_owner_opens_it_again(world):
    world.settings["chain_max"] = 2

    async def scenario(one):
        chat = await one.session()

        async def notices():
            return [row for row in await one.messages(chat, "user") if row.participant_kind == "server"]

        for count in (1, 2, 2):
            key = (await one.hand_on(chat, f"task {count}"))["entry"]
            await one.work()
            await one.look()
            assert len(await notices()) == count
        assert "returned" not in (await one.entry(key)).work_state  # it waits for the owner's next word
        await one.engine.send_message(chat, "Go on")
        assert "Result of task 2" in one.model.words()
        await one.hand_on(chat, "another")
        await one.work()
        await one.look()
        assert len(await notices()) == 3
    world.run(scenario)


def test_a_chat_at_work_or_ended_or_in_quiet_hours_is_not_woken(world, monkeypatch):
    import delegation_wake
    from aria_engine import orchestration
    from db.models import EngineChatSession

    async def scenario(one):
        busy, over, night = await one.session(), await one.session(), await one.session(metadata_json={"channel": "telegram"})
        keys = [(await one.hand_on(chat, "find it"))["entry"] for chat in (busy, over, night)]
        await one.work()
        async with one.factory() as db:
            await db.execute(update(EngineChatSession).where(EngineChatSession.id == busy).values(active_turns={str(uuid.uuid4()): "running"}))
            await db.execute(update(EngineChatSession).where(EngineChatSession.id == over).values(status="ended"))
            await db.commit()
        monkeypatch.setattr(delegation_wake, "_telegram_goes_on", lambda _: True)
        monkeypatch.setattr(orchestration, "in_quiet_hours", lambda at=None: True)
        sent = []

        async def send(text):
            sent.append(text)

        from aria_engine import owner_delivery
        monkeypatch.setattr(owner_delivery, "send", send)
        await one.look()
        assert [await one.messages(chat) for chat in (busy, over, night)] == [[], [], []]
        assert (await one.entry(keys[1])).work_state["for_cycle"] is True
        monkeypatch.setattr(orchestration, "in_quiet_hours", lambda at=None: False)
        await one.look()
        assert len(await one.messages(night)) == 2 and sent == ["Understood."]  # her answer, as one message
    world.run(scenario)


def test_the_next_work_cycle_gets_what_a_job_handed_on_and_of_an_ended_owner_chat_only_that_it_ended(world):
    from db.models import EngineChatSession

    async def scenario(one):
        job, chat = await one.session(kind="cron", metadata_json={"cron_job_id": "social_brief"}), await one.session()
        await one.hand_on(job, "read the news")
        secret = (await one.hand_on(chat, "the owner's private question"))["entry"]
        await one.work()
        async with one.factory() as db:
            await db.execute(update(EngineChatSession).values(status="ended").where(EngineChatSession.id.in_([job, chat])))
            await db.commit()
        await one.look()
        cycle = await one.session(kind="cron", metadata_json={"cron_job_id": "work_cycle"})
        await one.engine.send_message(cycle, "WORK_CYCLE")
        seen = one.model.words()
        assert "Result of read the news" in seen and secret in seen and "withheld" in seen and "private question" not in seen
        shown = {item["entry"]: item for item in (await one.call("GET", "/engine/chat/delegations", cycle, scope="all"))["entries"]}
        assert set(shown[secret]) == {"entry", "state", "since", "withheld"} and shown[secret]["state"] == "done"
        again = await one.session(kind="cron", metadata_json={"cron_job_id": "work_cycle"})
        await one.engine.send_message(again, "WORK_CYCLE")
        assert secret not in one.model.words()
        # The words wait in the chat they belong to.
        async with one.factory() as db:
            await db.execute(update(EngineChatSession).values(status="active").where(EngineChatSession.id == chat))
            await db.commit()
        await one.engine.send_message(chat, "I am back")
        assert "Result of the owner's private question" in one.model.words()
    world.run(scenario)


def test_a_restart_in_the_middle_reports_the_work_as_not_done_and_wakes_the_chat(world):
    from aria_engine import durable_turns
    from db.models import TicketQueueEntry

    async def scenario(one):
        monkeypatch = pytest.MonkeyPatch()
        chat = await one.session()
        key = (await one.hand_on(chat, f"{SLOW} find it"))["entry"]
        await one.worker.tick()
        while (await one.entry(key)).reservation_adopted_at is None:
            await asyncio.sleep(0.01)
        running = one.worker._running[uuid.UUID(key)][0]
        monkeypatch.setattr(durable_turns, "settle_turn", _never)  # the process ends: nothing is written any more
        await one.worker.stop()
        await asyncio.gather(running, *one.worker._late_tasks, return_exceptions=True)
        monkeypatch.undo()
        assert (await one.entry(key)).state == "claimed"
        async with one.factory() as db:
            await db.execute(update(TicketQueueEntry).values(lease_expires_at=TicketQueueEntry.claimed_at - timedelta(minutes=5)))
            await db.commit()
        one.model.release.set()
        again = World(one.factory, one.model, one.http, one.engine)
        await again.worker.recover()
        assert await durable_turns.settle_abandoned_turns(one.factory) == 1
        assert (await one.entry(key)).work_result["status"] == "failed"
        await again.look()
        assert "failed" in one.model.words() and len(await one.messages(chat)) == 2
    world.run(scenario)


async def _never(*_):
    raise RuntimeError("the process is gone")


def test_a_goal_the_task_names_gets_the_result_as_one_event(world):
    from db.models import Ticket, TicketEvent

    async def scenario(one):
        ticket = await _ticket(one, "goal-votes")
        chat, job = await one.session(), await one.session(kind="cron", metadata_json={"cron_job_id": "work_cycle"})
        assert (await one.hand_on(chat, "For goal-votes: find the private date"))["tickets"] == ["goal-votes"]
        await one.hand_on(job, "find the public date", ticket_id="goal-votes")
        await one.work()
        await one.look()
        await one.look()
        async with one.factory() as db:
            told = (await db.execute(select(TicketEvent).where(TicketEvent.event == "delegation_result")
                                     .order_by(TicketEvent.created_at))).scalars().all()
            assert (await db.execute(select(Ticket))).scalars().all()[0].id == ticket
        assert [row.ticket_id for row in told] == [ticket] * 2
        answers = [row.details.get("answer") for row in told]
        assert sorted(answers, key=str) == ["None", "Result of find the public date"] or set(answers) == {None, "Result of find the public date"}
        assert "private date" not in json.dumps([row.details for row in told])
        page = await one.call("GET", "/tickets/goal-votes/work", None)  # the owner's page shows both
        assert {item["state"] for item in page["work"]} == {"done"} and len(page["work"]) == 2
        await one.call("GET", "/tickets/goal-votes/work", job, status=403)
    world.run(scenario)


async def _ticket(one, name, **fields):
    from db.models import Ticket

    key = uuid.uuid4()
    async with one.factory() as db:
        db.add(Ticket(id=key, ticket_id=name, title=f"Title of {name}", kind="goal", origin="api", state="ready", **fields))
        await db.commit()
    return key


# ── How far a chain goes ─────────────────────────────────────────────────────

def test_a_chain_is_counted_from_what_is_stored_and_goes_two_deep_and_never_back(world):
    from aria_engine import orchestration
    from db.models import EngineChatSession, EngineChatSessionArchive, TicketQueueEntry

    async def scenario(one):
        chat = await one.session()
        creator = await one.child(chat, "creator")
        analyst = await one.child(creator, "analyst")

        async def asks(session, target):
            async with one.factory() as db:
                return (await orchestration.refusal(db, session, target))[0]

        assert await asks(chat, "creator") == "" and await asks(chat, "aria") == "" and await asks(creator, "analyst") == ""
        assert "not handed back" in await asks(creator, "aria") and "isolated" in await asks(creator, "publisher")
        further = await asks(analyst, "memory")
        assert "handed on 2 times" in further and "answer creator with what is missing" in further
        # A session that is stored nowhere but in the archive still counts.
        async with one.factory() as db:
            row = await db.get(EngineChatSession, creator)
            db.add(EngineChatSessionArchive(id=row.id, agent_id=row.agent_id, session_type=row.session_type, status="ended",
                                            metadata_json=row.metadata_json, created_at=row.created_at, updated_at=row.updated_at))
            await db.delete(row)
            await db.commit()
        assert "handed on 2 times" in await asks(analyst, "memory")
        world.settings["max_depth"] = 1
        assert "the most is 1" in await asks(await one.child(chat, "creator"), "analyst")
        world.settings["max_depth"] = 2
        # A schedule of her own starts at depth 0 again; a job has no chain at all.
        woken = await one.child(chat, "aria")
        async with one.factory() as db:
            db.add(TicketQueueEntry(ticket_id=await _ticket(one, "goal-daily"), state="closed", queued_by="aria", queued_by_session=chat,
                                    agent_id="aria", move_to="review", session_id=woken, schedule_id=uuid.uuid4(), ended_at=orchestration.now()))
            await db.commit()
        assert await asks(woken, "creator") == "" and await asks(woken, "aria") == ""
    world.run(scenario)


def test_a_delegate_hands_a_ticket_to_one_other_agent_at_most_twice_and_the_class_goes_with_it(world):
    from db.models import TicketQueueEntry

    async def scenario(one):
        chat = await one.session()
        key = (await one.hand_on(chat, "write the report"))["entry"]
        await one.work()
        creator = (await one.entry(key)).session_id
        for name in ("goal-one", "goal-two", "goal-three"):
            await _ticket(one, name)
        part = await one.call("POST", "/tickets/goal-one/queue", creator, "creator", agent="analyst")
        stored = await one.entry(part["entry"]["id"])
        assert (stored.work_state["depth"], stored.work_state["class"], stored.request_class) == (2, "personal", "operator_chat")
        assert stored.work_state["top"] == str(chat) and "work_state" not in part["entry"]
        back = await one.call("POST", "/tickets/goal-two/queue", creator, "creator", status=403, agent="creator")
        assert "Nothing was started" in back["detail"]
        await one.call("POST", "/tickets/goal-two/schedule", creator, "creator", agent="analyst", every="day", at="06:00")
        third = await one.call("POST", "/tickets/goal-three/queue", creator, "creator", status=403, agent="analyst")
        assert "2 parts" in third["detail"]
        # She sees the whole tree from any session of hers that may read it.
        tree = await one.call("GET", "/engine/chat/delegations", await one.session(), scope="all")
        top = next(item for item in tree["entries"] if item["entry"] == key)
        assert top["asked_in"] == "another chat" and [item["entry"] for item in top["below"]] == [part["entry"]["id"]]
        # The part ends after the one who asked: its result goes up to her.
        async with one.factory() as db:
            await db.execute(update(TicketQueueEntry).where(TicketQueueEntry.id == stored.id).values(
                state="not_started", reason="No session.", ended_at=stored.created_at))
            await db.commit()
        await one.look()
        await one.look()
        assert (await one.entry(stored.id)).work_state["return_to"] == str(chat)
        assert "goal-one" in one.model.words() and "No session." in one.model.words()
    world.run(scenario)


def test_a_stop_at_the_top_stops_what_runs_and_what_waits_below_it(world):
    async def scenario(one):
        chat, stranger = await one.session(), await one.session("creator")
        key = (await one.hand_on(chat, f"{SLOW} write the report"))["entry"]
        await one.worker.tick()
        while (await one.entry(key)).reservation_adopted_at is None:
            await asyncio.sleep(0.01)
        creator = (await one.entry(key)).session_id
        await _ticket(one, "goal-part")
        part = (await one.call("POST", "/tickets/goal-part/queue", creator, "creator", agent="analyst"))["entry"]["id"]
        await one.call("POST", f"/engine/chat/delegations/{key}/cancel", stranger, "creator", status=404, stop=True)
        await one.call("POST", f"/engine/chat/delegations/{key}/stop", creator, "creator", status=403)
        told = await one.call("POST", f"/engine/chat/delegations/{key}/cancel", chat, stop=True)
        assert told["state"] == "stopping" and told["stopped_below"] == 1
        assert (await one.entry(part)).state == "withdrawn"
        refused = await one.call("POST", "/tickets/goal-part/queue", creator, "creator", status=403, agent="analyst")
        assert "was stopped" in refused["detail"]
        one.model.release.set()
        await one.work()
        entry = await one.entry(key)
        assert entry.state == "closed" and "stopped" in entry.work_result["error"] and entry.work_result["content"] == ""
        assert (await one.messages(creator))[-1].content.startswith("This work was stopped")
        await one.look()
        assert await one.messages(chat) == []  # she stopped it herself
        await one.call("POST", f"/engine/chat/delegations/{key}/stop", None, status=409)
        # The owner's stop on the page is told at her next turn, without a wake-up.
        waiting = (await one.hand_on(chat, "another"))["entry"]
        assert (await one.call("POST", f"/engine/chat/delegations/{waiting}/stop", None))["state"] == "withdrawn"
        await one.look()
        assert await one.messages(chat) == []
        await one.engine.send_message(chat, "What about it?")
        assert waiting in one.model.words() and '"state": "stopped"' in one.model.words()
    world.run(scenario)


def test_what_the_agents_do_is_shown_as_stored_with_steps_and_a_last_note(world):
    from aria_engine.llm_gateway import LLMResponse
    from aria_engine.tool_registry import ToolResult

    async def scenario(one):
        async def execute(*, tool_call_id, function_name, arguments):
            return ToolResult(tool_call_id=tool_call_id, name=function_name, content="{}", success=True)

        one.engine.tools.execute = execute
        one.model.script["count"] = [LLMResponse(content="Looking at the first page.", model="test", finish_reason="tool_calls", tool_calls=[
            {"id": "c1", "function": {"name": "web__read", "arguments": "{}"}}]), None]
        one.model.script["count"][1] = one.model.release.wait
        chat = await one.session()
        await one.hand_on(chat, "count the pages")
        waiting = (await one.hand_on(await one.session(privacy_mode="private"), "a private matter"))["entry"]
        await one.worker.tick()
        while len(one.model.asked) < 3:
            await asyncio.sleep(0.01)
        shown = (await one.call("GET", "/engine/chat/delegations", await one.session(), scope="all"))["entries"]
        assert [item["task"] for item in shown] == ["count the pages"] and waiting not in json.dumps(shown)
        assert (shown[0]["state"], shown[0]["steps"], shown[0]["tools"]) == ("running", 1, ["web__read"])
        assert shown[0]["last_note"] == "Looking at the first page." and shown[0]["last_sign_of_life"]
        one.model.script.clear()
        await one.worker.stop()
    world.run(scenario)


def test_a_printed_call_is_never_done_and_the_page_gets_the_reason_instead_of_the_call(world):
    from tests.unit.test_answers_that_are_none import SEEN

    async def scenario(one):
        chat = await one.session()
        one.model.script["find the vote"] = [SEEN]
        one.model.script["tool call written as text"] = [SEEN, SEEN]
        key = (await one.hand_on(chat, "find the vote"))["entry"]
        await one.work()
        entry = await one.entry(key)
        assert entry.work_result["status"] == "failed" and "as text" in entry.work_result["reason"]
        shown = await one.call("GET", f"/engine/chat/delegation-snapshot/{chat}", None)
        answer = shown["entries"][0]["completion"]
        assert answer["no_answer"] is True and answer["outcome"] == "failed" and "<function" not in json.dumps(shown)
        assert shown["details"][key]["task"] == "find the vote"
        await one.look()
        assert "failed" in one.model.words() and "not done" in (await one.messages(chat))[0].content
    world.run(scenario)


# ── Long work, a word to it, and its question ────────────────────────────────

async def _rounds(one, times=12):
    for _ in range(times):
        await one.work()
        await one.look()


def test_long_work_goes_on_in_rounds_of_one_session_until_it_says_done_and_wakes_her_once(world):
    async def scenario(one):
        chat = await one.session()
        one.model.script["map the lakes"] = ["CONTINUE: ten lakes read; next the other ten", "CONTINUE: all read; next the table", "DONE: table.md holds 20 lakes"]
        key = (await one.hand_on(chat, "map the lakes", effort="long"))["entry"]
        await one.work()
        await one.look()
        shown = (await one.call("GET", "/engine/chat/delegations", chat, scope="all"))["entries"]
        assert [(item["round"], item["rounds"], item["last_note"]) for item in shown] == [(2, 40, "ten lakes read; next the other ten")]
        assert await one.messages(chat) == []
        page = await one.call("GET", f"/engine/chat/delegation-snapshot/{chat}", None)
        assert len(page["entries"]) == 1 and page["details"][page["entries"][0]["entry_id"]]["round"] == 2
        await _rounds(one)
        first = await one.entry(key)
        said = await one.messages(first.session_id, "user")
        assert len(said) == 3 and "TASK: map the lakes" in said[0].content and said[1].content.startswith("Round 2 of at most 40")
        assert len(await one.messages(chat, "user")) == 1 and "table.md holds 20 lakes" in one.model.words() and '"rounds": 3' in one.model.words()
    world.run(scenario)


def test_long_work_ends_at_its_bound_and_after_two_failed_rounds_and_leaves_a_place_free(world):
    from aria_engine.exceptions import LLMError
    world.settings["long_rounds"] = 3

    async def scenario(one):
        chat = await one.session()
        one.model.script["endless"] = ["CONTINUE: more"] * 9
        one.model.script["broken"] = [LLMError("timed out")] * 9
        await one.hand_on(chat, "endless", effort="long", wake=False)
        await one.hand_on(chat, "broken", effort="long", wake=False)
        await _rounds(one)
        assert len(one.model.script["endless"]) == 6 and len(one.model.script["broken"]) == 6
        await one.engine.send_message(chat, "How far are they?")
        assert "bound of 3 rounds" in one.model.words() and "did not answer in time" in one.model.words()
        for task in "abc":
            await one.hand_on(chat, f"{SLOW} {task}", effort="long")
        quick = (await one.hand_on(chat, f"{SLOW} quick"))["entry"]
        await one.worker.tick()
        assert len(one.worker._running) == 3 and len(one.worker._long) == 2 and uuid.UUID(quick) in one.worker._running
        one.model.release.set()
        await one.worker.stop()
    world.run(scenario)


def test_a_question_wakes_her_like_a_result_and_her_answer_lets_it_go_on(world):
    from aria_engine.tickets.kept import sessions_not_held
    from db.models import EngineChatSession

    async def scenario(one):
        chat = await one.session()
        one.model.script["book the train"] = ["QUESTION: Morning or evening?", "DONE: booked for the morning"]
        key = (await one.hand_on(chat, "book the train"))["entry"]
        await one.work()
        await one.look()
        assert "has a question" in (await one.messages(chat))[0].content and "Morning or evening?" in one.model.words()
        entry = await one.entry(key)
        async with one.factory() as db:  # no clean-up takes the session that waits
            free = (await db.execute(select(EngineChatSession.id).where(sessions_not_held()))).scalars().all()
        assert entry.session_id not in free and chat not in free
        assert (await one.call("GET", "/engine/chat/delegations", chat, scope="all"))["entries"][0]["state"] == "asks"
        stranger = await one.session("creator")
        await one.call("POST", f"/engine/chat/delegations/{key}/message", stranger, "creator", status=404, message="x")
        await one.call("POST", f"/engine/chat/delegations/{key}/message", chat, message="In the morning.")
        await _rounds(one, 3)
        assert (await one.messages(entry.session_id, "user"))[-1].content.endswith("- In the morning.")
        assert "booked for the morning" in one.model.words()
        ended = await one.call("POST", f"/engine/chat/delegations/{key}/message", chat, status=409, message="thanks")
        assert "has ended" in ended["detail"]
    world.run(scenario)


def test_a_word_to_running_work_is_read_at_its_next_round_and_a_question_can_be_stopped(world):
    async def scenario(one):
        chat = await one.session()
        key = (await one.hand_on(chat, f"{SLOW} write the page"))["entry"]
        await one.worker.tick()
        while (await one.entry(key)).reservation_adopted_at is None:
            await asyncio.sleep(0.01)
        await one.call("POST", f"/engine/chat/delegations/{key}/message", chat, message="In French, please.")
        one.model.release.set()
        await _rounds(one, 3)
        session = (await one.entry(key)).session_id
        assert [("French" in row.content) for row in await one.messages(session, "user")] == [False, True]
        one.model.script["paint"] = ["QUESTION: Red or blue?"]
        asks = (await one.hand_on(chat, "paint the wall", wake=False))["entry"]
        await one.work()
        await one.look()
        assert (await one.call("POST", f"/engine/chat/delegations/{asks}/cancel", chat, stop=True))["state"] == "withdrawn"
        await one.call("POST", f"/engine/chat/delegations/{asks}/message", chat, status=409, message="Red")
    world.run(scenario)

# ── An agent only a model at home answers for ────────────────────────────────

def test_what_an_agent_at_home_answers_never_reaches_the_chat_that_asked_and_is_kept(world):
    async def scenario(one):
        from aria_engine.config import AT_HOME
        from db.models import EngineAgentState, EngineChatSession

        async with one.factory() as db:
            await db.execute(update(EngineAgentState).where(EngineAgentState.agent_id == "creator").values(fallback_model=AT_HOME))
            await db.commit()
        chat = await one.session()
        entry = (await one.hand_on(chat, "sort the letters"))["entry"]
        await one.work()
        done = await one.entry(entry)
        async with one.factory() as db:
            child = await db.get(EngineChatSession, done.session_id)
        assert child.sensitivity == AT_HOME and child.privacy_mode == "normal"
        assert [row.content for row in await one.messages(child.id, "assistant")] == ["Result of sort the letters"]
        for scope in ("chat", "all"):
            told = json.dumps(await one.call("GET", "/engine/chat/delegations", chat, scope=scope))
            assert "withheld" in told and "Result of" not in told, scope
        await one.look()
        assert "Result of sort the letters" not in one.model.words() and "withheld" in one.model.words()

        # The way that waits for the answer: created and asked on a turn of the chat.
        opened = await one.call("POST", "/engine/chat/sessions", chat, status=201, agent_id="creator", session_type="scoped")
        path = f"/engine/chat/sessions/{opened['id']}/messages"
        assert "stays at home" in (await one.call("POST", path, chat, content="TASK: count them"))["content"]
        assert (await one.call("POST", path, None, content="TASK: weigh them"))["content"] == "Result of weigh them"  # the owner

        # What it hands on itself stays at home too, and it reads the result.
        below = (await one.hand_on(child.id, "look closer", agent="analyst", by="creator"))["entry"]
        await one.work()
        async with one.factory() as db:
            assert (await db.get(EngineChatSession, (await one.entry(below)).session_id)).sensitivity == AT_HOME
        assert "Result of look closer" in json.dumps(await one.call("GET", "/engine/chat/delegations", child.id, by="creator"))

    world.run(scenario)
