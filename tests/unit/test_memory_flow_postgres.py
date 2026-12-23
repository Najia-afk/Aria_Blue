"""The figures of How memory works read from the disposable PostgreSQL (scripts/test_real_postgres.sh)."""
import asyncio
import uuid
from datetime import timedelta

from tests.unit.test_chat_delegation_real_postgres import real_database  # noqa: F401
from tests.unit.test_memory_refresh_postgres import NOW, factory, vector  # noqa: F401


def test_every_figure_is_read_and_private_chats_and_examples_are_not_counted(factory):  # noqa: F811
    from db.models import (
        ArtifactIndex, EngineChatMessageArchive, EngineChatSession, EngineChatSessionArchive, EngineCronJob, EngineRun,
        KnowledgeEntity, KnowledgeRelation, LessonLearned, Memory, RecallLog, RequestLog, SemanticMemory, WorkingMemory)
    from routers import memory_flow

    def memory(category, source, age=0):
        return SemanticMemory(content=str(uuid.uuid4()), category=category, source=source, embedding=vector(1), sensitivity="internal",
                              created_at=NOW - timedelta(days=age), metadata_json={})

    async def scenario():
        old, thing, other = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        async with factory() as db:
            db.add_all([
                memory("ticket", "memory_v2"), memory("ticket", "memory_v2", 9), memory("episodic", "conversation_summary"),
                memory("sentiment_reference", "seed_sentiment_references"),
                Memory(key="a", value="x"), WorkingMemory(category="w", key="a", value="x", ttl_hours=1, updated_at=NOW - timedelta(hours=5)),
                KnowledgeEntity(id=thing, name="a", type="t", properties={"source": "records"}), KnowledgeEntity(id=other, name="b", type="t", properties={}),
                LessonLearned(error_pattern="p", error_type="t", resolution="r", context={"derived": True}),
                ArtifactIndex(path="work/a.md", category="work", size_bytes=1, modified_at=NOW, sha256="0" * 64),
                EngineChatSession(session_type="interactive", updated_at=NOW), EngineChatSession(session_type="interactive", updated_at=NOW, privacy_mode="private"),
                EngineChatSessionArchive(id=old, agent_id="aria", session_type="interactive", status="ended", created_at=NOW, updated_at=NOW),
                EngineCronJob(id="memory_bridge", name="Memory Bridge", schedule="0 0 */3 * * *", payload="api_client__seed_memories({})", last_status="success", last_run_at=NOW),
                EngineRun(kind="cron", job_id="memory_bridge", agent_id="memory", outcome="success", started_at=NOW),
                RecallLog(session_type="cron", kind="semantic", outcome="sent"),
                *(RequestLog(method=method, route="/memories", status=status, duration_ms=1, caller="dashboard", tables_read=["aria_data.memories"])
                  for method, status in (("GET", 200), ("GET", 500), ("POST", 200))),
            ])
            await db.flush()
            db.add_all([KnowledgeRelation(from_entity=thing, to_entity=other, relation_type="r", properties={"source": "records"}),
                        EngineChatMessageArchive(id=uuid.uuid4(), session_id=old, role="user", content="x", created_at=NOW)])
            await db.commit()
        async with factory() as db:
            facts = await memory_flow._read(db, 1440)
        assert facts.unavailable == []
        measures = memory_flow._measures(facts)
        assert measures["written:refresh"] == {"Tickets": 1} and measures["written:compression"] == {"Episodes": 1} and measures["written:rules"] == {}
        assert measures["chats"] == {"interactive": 2} and measures["archived"] == 1
        assert measures["graph_records"] == {"things": 1, "links": 1} and measures["graph_own"] == {"things": 1, "links": 0}
        assert (measures["lessons_counted"], measures["lessons_own"], measures["kv"], measures["notes"]) == (1, 0, 1, 1)
        assert facts.working[0][0] == 1 and facts.working[0][3] == 0   # its hour is over: kept, not valid
        assert measures["sent:jobs"] == {"semantic": 1} and memory_flow._measured_reads(facts)["direct"][0]["store:kv"] == 1
        assert facts.runs == [("memory_bridge", "success", 1)] and [job["name"] for job in facts.jobs] == ["memory_bridge"]
        # A statement that takes longer than the catalog allows is a missing figure, and the next one is read.
        async with factory() as db:
            from sqlalchemy import func, select

            source = memory_flow._Bounded(db)
            memory_flow._MAP["statement_timeout_ms"], held = 50, memory_flow._MAP["statement_timeout_ms"]
            try:
                assert await source.rows("slow", select(func.pg_sleep(1))) is None and source.unavailable == ["slow"]
                assert await source.rows("quick", select(func.count()).select_from(Memory)) == [(1,)]
            finally:
                memory_flow._MAP["statement_timeout_ms"] = held

    asyncio.run(scenario())
