"""Her team and her clock on the disposable PostgreSQL (scripts/test_real_postgres.sh): a vote that was really cast decides."""
import asyncio
import hashlib
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select, update

from tests.unit.test_chat_delegation_real_postgres import real_database  # noqa: F401
from tests.unit.test_memory_refresh_postgres import factory  # noqa: F401

TEACHER = {"name": "Teacher", "description": "Explains hard things simply, in small steps with examples.", "agent": "creator",
           "how_it_works": "Begin with an example from daily life. One idea per sentence. End with a question to try.",
           "keywords": ["teach", "explain", "beginner"]}
MUSEUM = {"name": "Weekly Museum", "schedule": "0 0 9 * * 1", "agent": "creator",
          "text": "Find one exhibition in Zurich this week with at most six tool calls and save five sentences with the address."}
YES = (("creator", "Useful. VOTE: yes"), ("analyst", "**VOTE: yes**"), ("memory", "We have it. VOTE: no"))


@pytest.fixture
def world(factory, monkeypatch):  # noqa: F811
    import agents_sync
    import deps
    import graph_sync
    from aria_engine import guard_events
    from aria_skills import turn_identity
    from db.models import EngineAgentState, EngineChatMessage, EngineChatSession, EngineChatTurnOrigin, EngineCronJob, FocusProfileEntry
    from fastapi import FastAPI
    from routers import team
    from routers.engine_agents import get_pool

    async def embed(text, purpose="document"):
        """Two texts are alike when they begin with the same word."""
        place = int(hashlib.sha256(text.split()[0].lower().strip(":").encode()).hexdigest(), 16) % 4096
        return [1.0 if index == place else 0.0 for index in range(4096)]

    async def nothing(*_args):
        return {}

    async def database():
        async with factory() as db:
            yield db

    monkeypatch.setattr("aria_engine.embeddings.embed_text", embed)
    monkeypatch.setattr(deps, "AsyncSessionLocal", factory)
    monkeypatch.setattr(graph_sync, "sync_skill_graph", nothing)
    monkeypatch.setattr(guard_events, "_session_factory", lambda: factory)
    monkeypatch.setattr(agents_sync, "_added_agents", {})
    monkeypatch.setattr(agents_sync, "_added_focus", {})
    turn_identity.use_signing_key("signing-key-of-the-test")
    app = FastAPI()
    app.include_router(team.router)
    app.dependency_overrides[get_pool] = lambda: SimpleNamespace(load_agents=nothing)
    app.dependency_overrides[deps.get_db] = database

    async def start():
        held = {"aria": ["agent_manager", "api_client"], "creator": ["api_client", "browser", "social"],
                "analyst": ["api_client", "browser"], "devops": ["api_client", "sandbox"], "memory": ["api_client", "knowledge_graph"]}
        async with factory() as db:
            db.add_all([EngineAgentState(agent_id=name, display_name=name, model="m", metadata_json={}, skills=skills)
                        for name, skills in held.items()])
            db.add_all([
                FocusProfileEntry(focus_id="research", display_name="Researcher", description="Sources.", expertise_keywords=["paper"], enabled=True),
                EngineCronJob(id="work_cycle", name="work_cycle", schedule="15m", payload="Work on a goal", metadata_json={"core": "True"}),
                EngineCronJob(id="browser_research", name="browser_research", schedule="0 30 8 * * *", payload="Read the web", metadata_json={}),
            ])
            await db.commit()

    async def roundtable(topic, *said):
        row = EngineChatSession(id=uuid.uuid4(), agent_id="aria", session_type="roundtable", title=f"Roundtable: {topic}", metadata_json={})
        async with factory() as db:
            db.add(row)
            await db.flush()
            for agent, words in said:
                db.add(EngineChatMessage(id=uuid.uuid4(), session_id=row.id, role="round-1", content=words, metadata_json={"agent_id": agent}))
            await db.commit()
        return str(row.id)

    async def turn_of(agent):
        row = EngineChatSession(id=uuid.uuid4(), agent_id=agent, session_type="interactive", status="active", metadata_json={})
        message, turn = uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            db.add(row)
            await db.flush()
            db.add(EngineChatMessage(id=message, session_id=row.id, role="user", content="x"))
            await db.flush()
            db.add(EngineChatTurnOrigin(session_id=row.id, turn_id=turn, user_message_id=message, agent_id=agent, request_class="agent"))
            await db.commit()
        turn_identity.begin_turn(agent, row.id)
        turn_identity.bind_turn_id(turn)
        headers = turn_identity.turn_headers()
        turn_identity.begin_turn("", "")
        return headers

    async def call(method, path, body=None, agent="aria"):
        headers = await turn_of(agent)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
            return await http.request(method, f"/engine/team{path}", headers=headers, json=body)

    async def job(name):
        async with factory() as db:
            return (await db.execute(select(EngineCronJob).where(EngineCronJob.id == name))).scalar_one_or_none()

    return SimpleNamespace(start=start, roundtable=roundtable, call=call, job=job, factory=factory, team=agents_sync.declared_agents)


def test_a_persona_needs_a_vote_and_is_there_at_once(world):
    async def add(roundtable_id=None, agent="aria", **changed):
        answer = await world.call("POST", "/personas", dict(TEACHER, roundtable_id=roundtable_id, **changed), agent)
        return answer.status_code, answer.json()

    async def run():
        await world.start()
        code, told = await add()
        assert code == 409 and "New persona: Teacher" in told["detail"]
        lost = await world.roundtable("New persona: Teacher", ("creator", "VOTE: yes"), ("analyst", "VOTE: no"), ("memory", ""))
        assert "1 yes, 1 no" in (await add(lost))[1]["detail"]
        other = await world.roundtable("New persona: Gardener", *YES)
        assert "no roundtable about Teacher" in (await add(other))[1]["detail"]

        won = await world.roundtable("New persona: Teacher", *YES)
        assert (await add(won, agent="creator"))[0] == 403
        code, told = await add(won)
        assert code == 201 and told["yes"] == ["analyst", "creator"] and told["no"] == ["memory"]
        assert "teacher" in world.team()["creator"]["delegate_focus"]

        alike = dict(TEACHER, name="Researcher Two", roundtable_id=won)
        assert "research is almost the same" in (await world.call("POST", "/personas", alike)).json()["detail"]
        assert (await world.call("DELETE", "/teacher")).json() == {"retired": "teacher", "kind": "persona"}
        assert "teacher" not in world.team()["creator"]["delegate_focus"]
        assert (await world.call("DELETE", "/creator")).status_code == 404
    asyncio.run(run())


def test_an_agent_gets_no_skill_that_no_delegate_holds(world):
    async def run():
        await world.start()
        new = {"name": "Librarian", "good_for": "Keeps the reading list and finds a book for a question", "focus": "research",
               "roundtable_id": await world.roundtable("New agent: Librarian", *YES)}
        refused = await world.call("POST", "/agents", dict(new, skills=["agent_manager"]))
        assert refused.status_code == 422 and "not agent_manager" in refused.json()["detail"]
        assert (await world.call("POST", "/agents", dict(new, skills=["browser"]))).status_code == 201
        librarian = world.team()["librarian"]
        assert librarian["skills"] == ["api_client", "browser"] and librarian["delegate_focus"] == ["librarian"]
        assert (await world.call("DELETE", "/librarian")).status_code == 200 and "librarian" not in world.team()
    asyncio.run(run())


def test_an_agent_of_the_owner_is_handed_work_when_it_says_what_for_and_is_not_hers_to_retire(world, monkeypatch):
    from fastapi import HTTPException
    from routers import agents_crud

    async def database():
        async with world.factory() as db:
            yield db

    monkeypatch.setattr(agents_crud, "_get_db", database)

    async def run():
        await world.start()
        made = await agents_crud.create_agent_db(agents_crud.AgentCreate(agent_id="translator", model="m", good_for=" letters  in French "))
        assert (made.good_for, made.in_file) == ("letters in French", False)
        there = world.team()["translator"]
        assert there["delegate_focus"] == ["translator"] and there["mind_files"] and not there["added"]
        assert (await world.call("DELETE", "/translator")).status_code == 404

        await agents_crud.disable_agent("translator")
        assert "translator" not in world.team()
        await agents_crud.enable_agent("translator")
        assert "translator" in world.team()
        assert (await agents_crud.update_agent_db("translator", agents_crud.AgentUpdate(good_for=""))).good_for == ""
        assert "translator" not in world.team()

        with pytest.raises(HTTPException, match="409"):
            await agents_crud.update_agent_db("creator", agents_crud.AgentUpdate(good_for="something else"))
    asyncio.run(run())

def test_her_jobs_and_the_core_that_stays(world, monkeypatch):
    import cron_sync
    from db.models import EngineCronJob

    async def switch(name, on, reason):
        return await world.call("PATCH", f"/jobs/{name}", {"on": on, "reason": reason})

    async def run():
        await world.start()
        won = await world.roundtable("New job: Weekly Museum", *YES)
        assert (await world.call("POST", "/jobs", dict(MUSEUM, schedule="15m", roundtable_id=won))).status_code == 422
        assert (await world.call("POST", "/jobs", dict(MUSEUM, roundtable_id=won))).status_code == 201
        made = await world.job("weekly_museum")
        assert made.metadata_json["request_class"] == "agent" and made.enabled and made.max_duration_seconds == 300

        for core in (await switch("work_cycle", False, "I want to sleep"), await world.call("DELETE", "/jobs/work_cycle")):
            assert core.status_code == 403 and "core job" in core.json()["detail"]
        assert "can pause it" in (await world.call("DELETE", "/jobs/browser_research")).json()["detail"]
        assert (await switch("browser_research", False, "Brings nothing this week")).json()["enabled"] is False

        monkeypatch.setattr(cron_sync, "AsyncSessionLocal", world.factory)
        await cron_sync.sync_cron_jobs_from_yaml()  # what a restart does
        paused = await world.job("browser_research")
        assert paused.enabled is False and paused.metadata_json["paused"]["reason"] == "Brings nothing this week"
        assert (await world.job("work_cycle")).metadata_json["core"] == "True"

        async def start(name, agent="aria"):
            answer = await world.call("POST", f"/jobs/{name}/run", {}, agent)
            return answer.status_code, answer.json().get("detail", "")

        assert "switched off" in (await start("browser_research"))[1]
        assert (await switch("browser_research", True, "Curious again")).json()["enabled"] is True
        assert (await start("browser_research", agent="creator"))[0] == 403 and "core job" in (await start("work_cycle"))[1]
        assert (await start("browser_research"))[0] == 202
        assert (await world.job("browser_research")).metadata_json["run_requested"]
        assert "at work already" in (await start("browser_research"))[1]
        async with world.factory() as db:  # the scheduler took it and it ended
            await db.execute(update(EngineCronJob).where(EngineCronJob.id == "browser_research").values(
                metadata_json={}, last_run_at=datetime.now(timezone.utc), last_status="success"))
            await db.commit()
        assert "less than an hour ago" in (await start("browser_research"))[1]

        assert (await world.call("DELETE", "/jobs/weekly_museum")).status_code == 200
        assert await world.job("weekly_museum") is None
    asyncio.run(run())
