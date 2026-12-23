"""Directions on the disposable PostgreSQL (scripts/test_real_postgres.sh): the real routes with signed turns, and what a turn then reads."""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import func, select, update

from tests.unit.test_chat_delegation_real_postgres import real_database  # noqa: F401
from tests.unit.test_memory_refresh_postgres import factory  # noqa: F401

OPERATOR = {"X-Operator-Key": "operator-key-of-the-test"}
SECRET_TALK = "My neighbour told me a story nobody else should read"
WANT = "I want more posts about local models"


@pytest.fixture
def world(factory, monkeypatch):  # noqa: F811
    """The routes of the list on the real database, and sessions whose turns call them signed."""
    import auth
    import deps
    from aria_engine import guard_events
    from aria_skills import turn_identity
    from db.models import EngineAgentState, EngineChatMessage, EngineChatSession, EngineChatTurnOrigin
    from fastapi import FastAPI
    from routers import directions as router

    monkeypatch.setattr(deps, "AsyncSessionLocal", factory)
    monkeypatch.setattr(guard_events, "_session_factory", lambda: factory)
    monkeypatch.setattr(auth, "ARIA_ADMIN_KEY", OPERATOR["X-Operator-Key"])
    monkeypatch.setenv("ARIA_OPERATOR_NAME", "Grace")
    turn_identity.use_signing_key("signing-key-of-the-test")
    app = FastAPI()
    app.include_router(router.router)

    async def agents():
        async with factory() as db:
            db.add_all([EngineAgentState(agent_id="aria", model="m", metadata_json={}),
                        EngineAgentState(agent_id="publisher", model="m", metadata_json={"isolated": True})])
            await db.commit()

    async def session(kind="interactive", held="internal", agent="aria", asked_by="agent", peer=None, **columns):
        """A stored session with one turn under way; returns what its tools send and the row."""
        row = EngineChatSession(id=uuid.uuid4(), agent_id=agent, session_type=kind, sensitivity=held, title=SECRET_TALK,
                                status="active", metadata_json=columns.pop("metadata_json", {}), **columns)
        message, turn = uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            db.add(row)
            await db.flush()
            db.add(EngineChatMessage(id=message, session_id=row.id, role="user", content=SECRET_TALK, participant_kind=peer))
            await db.flush()
            db.add(EngineChatTurnOrigin(session_id=row.id, turn_id=turn, user_message_id=message, agent_id=agent,
                                        request_class=asked_by))
            await db.commit()

        def signed():
            turn_identity.begin_turn(agent, row.id)
            turn_identity.bind_turn_id(turn)
            headers = turn_identity.turn_headers()
            turn_identity.begin_turn("", "")
            return headers
        return SimpleNamespace(row=row, headers=signed)

    async def owner_chat(**columns):
        return await session(held="personal", asked_by="operator_chat", **columns)

    async def call(method, path="", who=None, **body):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
            headers = who.headers() if isinstance(who, SimpleNamespace) else (who or {})
            return await http.request(method, f"/directions{path}", headers=headers, **({"json": body} if body else {}))

    async def reads(who):
        from aria_engine import directions
        async with factory() as db:
            messages = await directions.context(db, who.row)
        return messages[0]["content"] if messages else ""

    yield SimpleNamespace(agents=agents, session=session, owner_chat=owner_chat, call=call, reads=reads, factory=factory)
    turn_identity.use_signing_key("")


def test_a_direction_of_the_owners_chat_reaches_every_session_but_the_isolated_one_and_nothing_else_does(world):
    from aria_engine.memory_scope import OWNER_CHAT, scope_of_session
    from db.models import EngineChatSession, Goal, Ticket

    async def scenario():
        await world.agents()
        chat = await world.owner_chat()
        noted = await world.call("POST", who=chat, text=WANT)
        assert noted.status_code == 200 and noted.json()["outcome"] == "noted"
        assert "tell Grace in this chat" in noted.json()["next"] and "from_session" not in noted.json()["line"]

        readers = {
            "cron": await world.session("cron"), "scoped": await world.session("scoped"),
            "chat": await world.owner_chat(), "private": await world.owner_chat(privacy_mode="private"),
            "publisher": await world.session("cron", agent="publisher"), "no agent": await world.session(agent=""),
        }
        blocks = {name: await world.reads(who) for name, who in readers.items()}
        for name in ("cron", "scoped", "chat", "private"):
            assert WANT in blocks[name] and "## Directions from Grace, newest first" in blocks[name], name
        assert blocks["publisher"] == blocks["no agent"] == ""
        assert (await world.call("GET", who=readers["publisher"])).status_code == 403
        listed = (await world.call("GET", who=readers["cron"])).json()
        assert [line["text"] for line in listed["directions"]] == [WANT] and listed["own"] == []
        for seen in (*blocks.values(), str(listed)):
            assert SECRET_TALK not in seen and str(chat.row.id) not in seen
        page = (await world.call("GET")).json()["directions"][0]
        assert page["from_session"] == str(chat.row.id) and SECRET_TALK not in str(page)

        async with world.factory() as db:
            stored = await db.get(EngineChatSession, chat.row.id)
            assert stored.sensitivity == "personal" and scope_of_session(stored).reader == OWNER_CHAT
            for started in (Goal, Ticket):
                assert (await db.execute(select(func.count()).select_from(started))).scalar() == 0

    asyncio.run(scenario())


def test_both_engines_put_the_list_into_the_context_of_a_turn(world):
    from aria_engine.chat_engine import ChatEngine
    from aria_engine.config import EngineConfig
    from aria_engine.streaming import StreamManager
    from db.models import EngineChatSession

    async def scenario():
        await world.agents()
        await world.call("POST", who=OPERATOR, text=WANT)
        job, public = await world.session("cron", model="test"), await world.session("cron", agent="publisher", model="test")
        config = EngineConfig(default_model="test", default_temperature=0.2, default_max_tokens=1000)
        gateway = SimpleNamespace(estimate_tokens_for_messages=lambda **_: 1)
        for kind in (ChatEngine, StreamManager):
            engine = kind(config, gateway, SimpleNamespace(), world.factory)
            async with world.factory() as db:
                for who, expected in ((job, 1), (public, 0)):
                    row = await db.get(EngineChatSession, who.row.id)
                    messages = await engine._build_context(db, row, "hi")
                    assert sum(WANT in str(m["content"]) for m in messages) == expected, (kind.__name__, who.row.agent_id)
                    assert messages[-1]["role"] == "user"

    asyncio.run(scenario())


def test_only_a_turn_the_owner_started_in_his_kept_chat_writes_a_direction(world, monkeypatch):
    from aria_engine import allowance
    from db.models import Direction, SecurityEvent

    async def scenario():
        await world.agents()
        refused = {
            "cron": await world.session("cron", asked_by="operator_jobs"),
            "scoped": await world.session("scoped"),
            "isolated": await world.owner_chat(agent="publisher"),
            "private": await world.owner_chat(privacy_mode="private"),
            "a job classed as his": await world.session("cron", held="personal", asked_by="operator_chat"),
            "a delegated session classed as his": await world.owner_chat(metadata_json={"started_by_session": str(uuid.uuid4())}),
            "a job that wrote into his chat": await world.session(held="personal", asked_by="operator_jobs"),
            "a peer that wrote into his chat": await world.owner_chat(peer="external_actor"),
        }
        for name, who in refused.items():
            answer = await world.call("POST", who=who, text=WANT)
            assert answer.status_code == 403, (name, answer.text)

        chat = await world.owner_chat()
        unsigned = {k: v for k, v in chat.headers().items() if "Sign" not in k}
        for name, headers in (("no signature", unsigned), ("only the API key", {}), ("both", {**OPERATOR, **unsigned})):
            assert (await world.call("POST", who=headers, text=WANT)).status_code == 403, name
        with allowance.turn_started_from(chat.row.id, allowance.OPERATOR_CHAT):  # another chat's turn drives this one
            assert (await world.call("POST", who=chat, text=WANT)).status_code == 403
        assert (await world.call("POST", who=chat, text=WANT)).status_code == 200

        from aria_engine import guard_events
        await asyncio.gather(*guard_events._tasks)
        async with world.factory() as db:
            assert (await db.execute(select(func.count()).select_from(Direction))).scalar() == 1
            events = (await db.execute(select(SecurityEvent).where(SecurityEvent.threat_type == "memory_scope"))).scalars().all()
            assert events and all(WANT not in str(event.to_dict()) for event in events)

    asyncio.run(scenario())


def test_her_own_line_keeps_the_class_of_its_session_and_is_never_shown_as_his(world):
    async def scenario():
        await world.agents()
        chat, job, other = await world.owner_chat(), await world.session("cron"), await world.session("scoped")
        in_chat = (await world.call("POST", who=chat, kind="own", text="Ask again how the garden went")).json()
        in_job = (await world.call("POST", who=job, kind="own", text="Which model writes the best haiku?")).json()
        assert "only your chats with Grace" in in_chat["next"] and "your other sessions too" in in_job["next"]

        work, talk = await world.reads(other), await world.reads(chat)
        assert "haiku" in work and "garden" not in work and "haiku" in talk and "garden" in talk
        assert "Directions from Grace" not in work and "not Grace's words" in work
        listed = (await world.call("GET", who=other)).json()
        assert listed["directions"] == [] and len(listed["own"]) == 1 and listed["withheld"] == {"personal": 1}
        hidden = f"/{in_chat['line']['id']}/withdraw"
        assert (await world.call("POST", hidden, who=other)).status_code == 404

        # New words from his chat raise the class of the line; the same words again change nothing about it.
        again = (await world.call("POST", who=chat, kind="own", text="which model writes the best haiku?")).json()
        assert again["outcome"] == "updated" and again["line"]["sensitivity"] == "internal"
        changed = await world.call("POST", who=chat, kind="own", text="Which haiku did he like?", replaces=[in_job["line"]["id"]])
        assert changed.json()["line"]["sensitivity"] == "personal" and "haiku" not in await world.reads(other)

        # The kinds do not cross: his line is not replaced by hers, and nobody writes hers for her.
        his = (await world.call("POST", who=chat, text=WANT)).json()["line"]["id"]
        assert (await world.call("POST", who=job, kind="own", text="Fewer posts", replaces=[his])).status_code == 404
        assert (await world.call("POST", f"/{his}/withdraw", who=job)).status_code == 403
        assert (await world.call("POST", who=OPERATOR, kind="own", text="I like this")).status_code == 403
        for closed in (await world.owner_chat(privacy_mode="private"), await world.session("cron", agent="publisher")):
            assert (await world.call("POST", who=closed, kind="own", text="A thought")).status_code == 403

    asyncio.run(scenario())


def test_a_line_is_renewed_merged_withdrawn_ended_and_really_deleted(world):
    from db.models import Direction

    async def scenario():
        await world.agents()
        chat, job = await world.owner_chat(), await world.session("cron")

        async def note(text, **more):
            answer = await world.call("POST", who=chat, text=text, **more)
            assert answer.status_code == 200, answer.text
            return answer.json()

        first = (await note("Write shorter posts"))["line"]["id"]
        second = (await note("Write posts in French"))["line"]["id"]
        renewed = await note("write shorter  posts.")
        assert (renewed["outcome"], renewed["line"]["id"]) == ("updated", first)
        block = await world.reads(job)
        assert block.index("write shorter posts.") < block.index("Write posts in French")  # said last, read first

        merged = await note("Write short posts in French", replaces=[first, second])
        assert merged["line"]["id"] == first
        block = await world.reads(job)
        assert "Write short posts in French" in block and block.count("\n- ") == 1

        assert (await world.call("POST", f"/{first}/withdraw", who=chat)).json()["line"]["state"] == "withdrawn"
        assert await world.reads(job) == ""
        assert (await world.call("DELETE", f"/{first}", who=chat)).status_code == 403
        assert (await world.call("DELETE", f"/{first}", who=OPERATOR)).status_code == 200
        async with world.factory() as db:
            assert await db.get(Direction, uuid.UUID(first)) is None

        today = datetime.now(timezone.utc).date()
        until = (await note("No posts this week", ends_on=today.isoformat()))["line"]["id"]
        assert "No posts this week" in await world.reads(job)
        assert (await world.call("POST", who=chat, text="Over", ends_on=(today - timedelta(days=1)).isoformat())).status_code == 422
        async with world.factory() as db:
            await db.execute(update(Direction).where(Direction.id == uuid.UUID(until)).values(ends_on=today - timedelta(days=1)))
            await db.execute(update(Direction).where(Direction.id == uuid.UUID(second)).values(
                updated_at=datetime.now(timezone.utc) - timedelta(days=31)))
            await db.commit()
        assert await world.reads(job) == ""
        page = (await world.call("GET", "?include_inactive=true")).json()["directions"]
        assert {line["id"]: line["state"] for line in page} == {until: "ended", second: "withdrawn"}
        await note("Something new")  # a write removes what was withdrawn 31 days ago
        page = (await world.call("GET", "?include_inactive=true")).json()["directions"]
        assert second not in {line["id"] for line in page} and until in {line["id"] for line in page}

    asyncio.run(scenario())


def test_the_list_is_bounded_also_for_writes_at_the_same_time_and_hers_leave_room_for_his(world):
    from aria_engine import directions
    from db.models import Direction

    async def scenario():
        await world.agents()
        chat, job = await world.owner_chat(), await world.session("cron")
        most, own = directions.limit("max_active"), directions.limit("max_own")
        for number in range(own):
            assert (await world.call("POST", who=job, kind="own", text=f"Question number {number}")).status_code == 200
        full = await world.call("POST", who=job, kind="own", text="One question more")
        assert full.status_code == 409 and "Merge lines" in full.json()["detail"]

        for number in range(most - own - 1):
            assert (await world.call("POST", who=chat, text=f"Wish number {number}")).status_code == 200
        together = await asyncio.gather(*(world.call("POST", who=chat, text=f"Late wish {n}") for n in range(4)))
        assert sorted(answer.status_code for answer in together) == [200, 409, 409, 409]
        same = await world.call("POST", who=chat, text="Wish number 0")
        assert same.status_code == 200 and same.json()["outcome"] == "updated"  # a renewal needs no room
        async with world.factory() as db:
            assert (await db.execute(select(func.count()).select_from(Direction))).scalar() == most

    asyncio.run(scenario())
