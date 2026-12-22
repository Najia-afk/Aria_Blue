"""The memory refresh and the knowledge graph against the disposable PostgreSQL (scripts/test_real_postgres.sh)."""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from tests.unit.test_chat_delegation_real_postgres import real_database  # noqa: F401

NOW = datetime.now(timezone.utc)
EMBEDDING = {"embedding_model": "m", "embedding_space": "now", "embedding_dimensions": 768}


@pytest.fixture
def factory(real_database):  # noqa: F811
    from db.models import Base

    sync = create_engine(real_database)
    with sync.begin() as conn:
        for table in ("tickets", "ticket_runs", "agent_sessions"):  # that fixture's stand-ins
            conn.execute(text(f"DROP TABLE aria_data.{table} CASCADE"))
        Base.metadata.create_all(conn)
    sync.dispose()
    return async_sessionmaker(create_async_engine(real_database), expire_on_commit=False)


def vector(position, tilt=0.0):
    values = [0.0] * 768
    values[position], values[767] = 1.0, tilt
    return values


async def embed(texts):
    return [vector(hash(value) % 700) for value in texts]


def test_a_refresh_deletes_what_it_replaces_and_keeps_what_is_the_only_copy(factory):
    from aria_engine import memory_v2
    from db.models import Memory, SemanticMemory, Ticket, WorkingMemory

    def row(content, category, source, position, age=0, **metadata):
        return SemanticMemory(id=uuid.uuid4(), content=content, summary=content[:100], category=category, source=source,
                              embedding=vector(position, age / 100), importance=0.5, created_at=NOW - timedelta(days=age),
                              sensitivity="internal", metadata_json={"embedding_space": "now", **metadata})

    async def scenario():
        letter = "# Hello\nA letter that tells how the first weeks went and what was learned from them, in enough words."
        async with factory() as db:
            db.add_all([
                Ticket(ticket_id="goal-12345678", kind="goal", origin="test", state="done", title="EXP-055: Rebuild the vector index",
                       description="So that search answers.", private=False, created_at=NOW, updated_at=NOW),
                row("[work_cycle] Now let me check goal-12345678.", "activity", "seed_thoughts", 1),
                row("hidden long ago", "ticket", memory_v2.SOURCE, 2, embedding_space=memory_v2.RETIRED_SPACE),
                row(letter, "souvenir", "aria_souvenirs_file", 3, file_path="aria_souvenirs/letter.md", file_hash="h1"),
                row("# Plan\n" + "A work order with many words in it. " * 5, "souvenir", "aria_souvenirs_file", 4, file_path="aria_souvenirs/plans/a.md"),
                row("Souvenir identity: the older copy", "souvenir", memory_v2.SOURCE, 5, age=9, file_path="a.md"),
                row("Souvenir identity: the newer copy", "souvenir", memory_v2.SOURCE, 5, age=1, file_path="b.md"),
                row("I am delighted", "sentiment_reference", "seed_sentiment_references", 6),
                row("The owner prefers short answers", "preference", "operator", 7),
                Memory(key="last_cycle_summary_goal-0a1b2c3d", value="x", updated_at=NOW - timedelta(days=20)),
                Memory(key="last_cycle_summary_goal-9f8e7d6c", value="x", updated_at=NOW),
                Memory(key="aria_identity", value="x", updated_at=NOW - timedelta(days=300)),
                WorkingMemory(category="work", key="progress_before_goal_0a1b2c3d", value="x", updated_at=NOW - timedelta(days=20)),
            ])
            await db.commit()
        async with factory() as db:
            dry = await memory_v2.refresh(db, embed, EMBEDDING, act=False)
        async with factory() as db:
            assert (await db.execute(select(func.count()).select_from(SemanticMemory))).scalar() == 8  # a report changes nothing
            report = await memory_v2.refresh(db, embed, EMBEDDING)
        assert dry["removed"] == report["removed"] == 4 and report["near_copies"] == 1 and report["old_cycle_notes"] == 2
        async with factory() as db:
            left = {r.content[:34]: r for r in (await db.execute(select(SemanticMemory))).scalars()}
            assert sorted(r.category for r in left.values()) == [
                "day", "preference", "sentiment_reference", "souvenir", "souvenir", "ticket"]
            assert "Souvenir identity: the newer copy" in left and "Souvenir identity: the older copy" not in left
            ticket = next(r for r in left.values() if r.category == "ticket")
            assert ticket.metadata_json["experiments"] == ["EXP-055"]
            assert await memory_v2.settled_files(db) == {"aria_souvenirs/letter.md": "h1"}
            assert (await db.execute(select(Memory.key).order_by(Memory.key))).scalars().all() == [
                "aria_identity", "last_cycle_summary_goal-9f8e7d6c"]
            counted = (await db.execute(select(func.count()).select_from(SemanticMemory).where(memory_v2.in_use(SemanticMemory)))).scalar()
            assert counted == 5
        async with factory() as db:
            again = await memory_v2.refresh(db, embed, EMBEDDING)
        assert [again[key] for key in ("stored", "removed", "relinked", "near_copies")] == [0, 0, 0, 0]

    asyncio.run(scenario())


def test_the_counted_graph_follows_the_records_and_leaves_what_was_added_by_hand(factory):
    from aria_engine import knowledge_sources
    from db.models import EngineAgentState, KnowledgeEntity, KnowledgeRelation, Ticket

    async def names(db):
        rows = (await db.execute(text(
            "SELECT a.name, r.relation_type, b.name FROM aria_data.knowledge_relations r JOIN aria_data.knowledge_entities a "
            "ON a.id = r.from_entity JOIN aria_data.knowledge_entities b ON b.id = r.to_entity"))).all()
        return sorted(map(tuple, rows))

    async def scenario():
        owner, aria, lost = (KnowledgeEntity(id=uuid.uuid4(), name=name, type=kind, properties=properties,
                                             created_at=NOW - timedelta(days=5)) for name, kind, properties in
                             (("Najia", "person", {}), ("Aria", "agent", {"note": "kept"}), ("typo", "concept", {"auto_created": True})))
        async with factory() as db:
            db.add_all([owner, aria, lost, EngineAgentState(agent_id="aria", display_name="Aria (Orchestrator)", model="m")])
            ticket = Ticket(ticket_id="goal-1", kind="goal", origin="test", state="done", title="EXP-055: Semantic search", private=False,
                            created_at=NOW, updated_at=NOW)
            db.add_all([ticket, Ticket(ticket_id="goal-2", kind="goal", origin="test", state="done", title="EXP-077: private semantic search",
                                       private=True, created_at=NOW, updated_at=NOW)])
            await db.flush()
            db.add_all([KnowledgeRelation(from_entity=owner.id, to_entity=aria.id, relation_type="created") for _ in range(2)])
            await db.commit()
        async with factory() as db:
            first = await knowledge_sources.refresh(db)
        async with factory() as db:
            assert first["nodes_removed"] == 1 and first["links_removed"] == 1
            assert await names(db) == [("Aria", "works_on", "Semantic search"), ("EXP-055", "about", "Semantic search"), ("Najia", "created", "Aria")]
            assert (await db.get(KnowledgeEntity, aria.id)).properties == {"note": "kept", "role": "Orchestrator", "aliases": ["aria"]}
            second = await knowledge_sources.refresh(db)
            assert (second["nodes_removed"], second["links_removed"]) == (0, 0)
            await db.execute(text("DELETE FROM aria_data.tickets"))
            await db.commit()
            await knowledge_sources.refresh(db)
            assert await names(db) == [("Najia", "created", "Aria")]
            assert (await db.execute(select(func.count()).select_from(KnowledgeEntity))).scalar() == 2

    asyncio.run(scenario())
