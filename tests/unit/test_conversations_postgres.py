"""Roundtables and the Telegram conversation as the pages read them, on the disposable PostgreSQL (scripts/test_real_postgres.sh)."""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone

from tests.unit.test_chat_delegation_real_postgres import real_database  # noqa: F401
from tests.unit.test_memory_refresh_postgres import factory  # noqa: F401

NOW = datetime.now(timezone.utc)


def test_a_roundtable_counts_its_turns_and_a_job_is_not_a_roundtable(factory, monkeypatch):  # noqa: F811
    from aria_engine.roundtable import Roundtable
    from db.models import EngineChatSession, EngineChatSessionArchive
    from routers import engine_roundtable as router

    async def scenario():
        table = Roundtable.__new__(Roundtable)
        table._async_session = factory
        run = str(uuid.uuid4())
        await table._create_session(run, "What next?", ["devops", "memory"])
        for role in ("round-1", "round-1", "synthesis"):
            await table._persist_message(run, "devops", "words", role)
        async with factory() as db:
            for model in (EngineChatSession, EngineChatSessionArchive):
                db.add(model(id=uuid.uuid4(), agent_id="aria", session_type="cron", created_at=NOW - timedelta(days=1),
                             title="⏱ Roundtable Architecture Review · 03:00", metadata_json={}, status="ended", updated_at=NOW))
            await db.commit()
        monkeypatch.setattr(router, "_db_session", factory)
        return await router.list_roundtables(page=1, page_size=50, roundtable=table)

    answer = asyncio.run(scenario())
    assert (answer.total, answer.total_turns, answer.counts) == (3, 2, {"roundtable": 1, "swarm": 0, "job": 2})
    assert [(item.kind, item.message_count) for item in answer.items] == [("roundtable", 3), ("job", 0), ("job", 0)]


def test_the_telegram_page_reads_both_stores_and_only_that_conversation(factory):  # noqa: F811
    from db.models import EngineChatMessage, EngineChatMessageArchive, EngineChatSession, EngineChatSessionArchive
    from routers.social import get_telegram_conversation

    async def scenario():
        async with factory() as db:
            def talk(session, message, title, metadata, *turns):
                chat = uuid.uuid4()
                db.add(session(id=chat, agent_id="aria", session_type="interactive", title=title, metadata_json=metadata,
                               status="active", created_at=NOW, updated_at=NOW))
                return [message(id=uuid.uuid4(), session_id=chat, role=role, content=content, created_at=NOW - timedelta(minutes=age))
                        for role, content, age in turns]

            rows = [
                *talk(EngineChatSessionArchive, EngineChatMessageArchive, "Telegram", {}, ("user", "old question", 90)),
                *talk(EngineChatSession, EngineChatMessage, "Renamed since", {"channel": "telegram"},
                      ("user", "new question", 9), ("tool", "{}", 8), ("assistant", "", 7), ("assistant", "new answer", 6)),
                *talk(EngineChatSession, EngineChatMessage, "About Telegram", {}, ("user", "another chat", 1)),
            ]
            await db.flush()
            db.add_all(rows)
            await db.commit()
        async with factory() as db:
            return await get_telegram_conversation(page=1, limit=2, db=db), await get_telegram_conversation(page=2, limit=2, db=db)

    first, second = asyncio.run(scenario())
    assert first["total"] == 3
    assert [(i["author"], i["content"]) for i in first["items"] + second["items"]] == [
        ("Aria", "new answer"), ("you", "new question"), ("you", "old question")]
    assert {i["visibility"] for i in first["items"]} == {"private"}


def test_a_letter_is_claimed_once_stored_in_the_chat_and_kept_for_the_answer(factory, monkeypatch):  # noqa: F811
    from sqlalchemy import select

    from aria_engine.scheduler import EngineScheduler
    from aria_engine.session_manager import NativeSessionManager
    from db.models import EngineChatSession, EngineCronJob
    from routers.social import get_telegram_conversation

    async def scenario():
        database = factory.kw["bind"]
        chat, other, quiet = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            db.add(EngineCronJob(id="morning_letter", name="Morning Letter", payload="",
                                 schedule="CRON_TZ=Europe/Zurich 0 30 7 * * *",
                                 metadata_json={"deliver_to": "owner_telegram"}))
            for session, metadata, age in ((chat, {"channel": "telegram"}, 13), (other, {}, 13), (quiet, {"channel": "telegram"}, 80)):
                db.add(EngineChatSession(id=session, agent_id="aria", session_type="interactive", title="Chat",
                                         metadata_json=metadata, status="active", updated_at=NOW - timedelta(hours=age)))
            await db.commit()
        scheduler = EngineScheduler.__new__(EngineScheduler)
        scheduler._db_engine, scheduler._session_factory = database, factory
        monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:x")
        monkeypatch.setenv("TELEGRAM_CHAT_ID", "456")
        plan, reason = await scheduler._delivery_plan("morning_letter", manual=True)
        assert plan["day"] and not reason and await scheduler._delivery_plan("another", manual=True) == (None, "")
        claims = [await scheduler._claim_delivery("morning_letter", "2026-12-22") for _ in range(2)]
        await scheduler._release_delivery("morning_letter", "2026-12-22")
        claims += [await scheduler._claim_delivery("morning_letter", day) for day in ("2026-12-22", "2026-12-23")]

        manager = NativeSessionManager(database)
        pruned = await manager.prune_old_sessions(max_age_hours=12)
        await manager.add_message(str(chat), "assistant", "Good morning. Shall I?", agent_id="aria", metadata={"job": "morning_letter"})
        async with factory() as db:
            left = set((await db.execute(select(EngineChatSession.id))).scalars())
            row = (await db.execute(select(EngineCronJob.metadata_json))).scalar_one()
            page = await get_telegram_conversation(page=1, limit=5, db=db)
        return claims, row, pruned["pruned_count"], left == {chat}, page["items"]

    claims, row, pruned, only_the_chat_is_left, items = asyncio.run(scenario())
    assert claims == [True, False, True, True]
    assert row == {"deliver_to": "owner_telegram", "delivered_day": "2026-12-23"}
    assert (pruned, only_the_chat_is_left) == (2, True)
    assert [(item["author"], item["content"]) for item in items] == [("Aria", "Good morning. Shall I?")]


def test_a_refusal_names_the_specialist_that_has_the_skill_and_never_the_isolated_one(factory):  # noqa: F811
    from aria_engine.tool_registry import capability_refusal
    from db.models import EngineAgentState

    async def scenario():
        async with factory() as db:
            for agent_id, skills in (("aria", ["agent_manager"]), ("creator", ["social"]), ("publisher", ["social", "x"])):
                db.add(EngineAgentState(agent_id=agent_id, display_name=agent_id, model="m", skills=skills, enabled=True))
            await db.commit()
        return await capability_refusal(factory, "aria", "social"), await capability_refusal(factory, "aria", "x")

    social, public = asyncio.run(scenario())
    assert "It belongs to: creator." in social and "start_background_delegation" in social and "publisher" not in social
    assert public.endswith("No specialist you can hand a task to has it.")


def test_the_figures_of_an_agent_come_from_its_answers_also_in_a_swarm_of_others(factory):  # noqa: F811
    from db.models import EngineChatMessage, EngineChatSession
    from routers.engine_agent_metrics import _msg_stats_for_agent

    async def scenario():
        own, swarm = uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            db.add_all([EngineChatSession(id=sid, agent_id=agent, session_type="interactive", metadata_json={}, status="active")
                        for sid, agent in ((own, "analyst"), (swarm, "aria"))])
            await db.flush()
            rows = [
                (own, "user", {}, {}),
                (own, "tool", {"latency_ms": 9}, {}),
                (own, "assistant", {"latency_ms": 2000, "tokens_input": 100, "tokens_output": 10}, {}),
                (own, "assistant", {"latency_ms": 4000, "tokens_input": 200}, {"turn_resolution": "interrupted"}),
                (swarm, "swarm-1", {}, {"agent_id": "analyst", "failed": True}),
            ]
            db.add_all([EngineChatMessage(session_id=sid, role=role, content="words", metadata_json=said, created_at=NOW, **figures)
                        for sid, role, figures, said in rows])
            await db.commit()
            return await _msg_stats_for_agent(db, "analyst")

    stats = asyncio.run(scenario())["analyst"]
    assert dict(stats) == {"agent_id": "analyst", "msg_count": 5, "total_tokens": 310, "avg_latency_ms": 3000,
                           "error_count": 2, "last_message_at": NOW}
