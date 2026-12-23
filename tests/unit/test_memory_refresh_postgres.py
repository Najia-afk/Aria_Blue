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


def test_an_analysed_ticket_has_one_more_snippet_that_follows_every_change_of_the_analysis(factory):
    from aria_engine import memory_v2
    from db.models import SemanticMemory, Ticket
    from memory_links import recorded

    analysis = {"should": ["Compare two"], "value": "low", "opportunities": ["A list for world_watch"],
                "risks": [{"risk": "Sites refuse robots", "likelihood": "high", "impact": "low", "response": "Take another"}],
                "references": [{"title": "Robots rules", "url": "https://example.org/robots", "why": "It says who may read"}]}
    embedded = []

    async def counted(texts):
        embedded.extend(texts)
        return await embed(texts)

    async def refresh():
        embedded.clear()
        async with factory() as db:
            report = await memory_v2.refresh(db, counted, EMBEDDING)
        async with factory() as db:
            rows = (await db.execute(select(SemanticMemory).where(SemanticMemory.category == "ticket"))).scalars().all()
        return report, {(row.metadata_json["ticket_id"], row.metadata_json.get("part")): row for row in rows}

    async def change(ticket_id, **values):
        async with factory() as db:
            ticket = (await db.execute(select(Ticket).where(Ticket.ticket_id == ticket_id))).scalar_one()
            for name, value in values.items():
                setattr(ticket, name, value)
            await db.commit()

    async def scenario():
        async with factory() as db:
            whole = Ticket(id=uuid.uuid4(), ticket_id="goal-0000000a", kind="goal", origin="test", state="ready", title="Review the sources of the watch",
                           description="Why.", private=False, details={"analysis": analysis}, created_at=NOW, updated_at=NOW)
            db.add(whole)
            await db.flush()
            for ticket_id, title, more in (
                    ("T-0000000001", "Rate every source in use", {"parent_id": whole.id}),
                    ("goal-0000000b", "Answer the long letter", {"details": {"analysis": {"not_needed": "One letter."}}}),
                    ("goal-0000000c", "Choose a present for a friend", {"private": True, "details": {"analysis": analysis}})):
                db.add(Ticket(**{"id": uuid.uuid4(), "ticket_id": ticket_id, "kind": "goal", "origin": "test", "state": "triage", "title": title,
                                 "description": "Why.", "private": False, "created_at": NOW, "updated_at": NOW, **more}))
            await db.commit()

        report, held = await refresh()
        assert report["stored"] == 6 and set(held) == {("goal-0000000a", None), ("goal-0000000a", "analysis"), ("T-0000000001", None),
                                                       ("goal-0000000b", None), ("goal-0000000c", None), ("goal-0000000c", "analysis")}
        said = held["goal-0000000a", "analysis"]
        assert said.content == (
            'Goal "Review the sources of the watch", its analysis: Risks: Sites refuse robots (likelihood high, impact low), answer: Take another. '
            "Opportunities: A list for world_watch. References: Robots rules (https://example.org/robots), It says who may read.")
        assert "robots" not in held["goal-0000000a", None].content  # the ticket's own snippet is as it was
        assert {key: row.sensitivity for key, row in held.items() if row.sensitivity != "internal"} == {
            ("goal-0000000c", None): "personal", ("goal-0000000c", "analysis"): "personal"}
        links = {(link["from"], link["to"]) for link in recorded(list(held.values())) if link["type"] == "about_ticket"}
        whole_id = held["goal-0000000a", None].id
        assert {(said.id, whole_id), (held["T-0000000001", None].id, whole_id)} <= links

        again, _ = await refresh()
        assert [again[key] for key in ("stored", "removed", "relinked")] == [0, 0, 0] and embedded == []

        # Closed: what was learned and which risk came true. Only the rows whose text changed get a new vector.
        learned = {**analysis, "learned": "Most of them refuse.", "risks": [{**analysis["risks"][0], "came_true": True}]}
        await change("goal-0000000a", details={"analysis": learned})
        report, held = await refresh()
        assert "Learned" not in held["goal-0000000a", "analysis"].content and embedded == []  # it is still open
        await change("goal-0000000a", state="done")
        report, held = await refresh()
        assert "Learned: Most of them refuse. Came true: Sites refuse robots. Risks:" in held["goal-0000000a", "analysis"].content
        assert held["goal-0000000a", "analysis"].id == said.id and len(embedded) == 3  # the ticket, its analysis, the day it was done

        # Too long for one: cut into capped parts, and the parts that are no longer needed go.
        await change("goal-0000000a", details={"analysis": {**learned, "opportunities": [f"Chance {at} " + "word " * 70 for at in range(4)]}})
        report, held = await refresh()
        parts = [row for (ticket_id, part), row in held.items() if ticket_id == "goal-0000000a" and part]
        assert len(parts) > 1 and all(len(row.content) <= memory_v2.SNIPPET_CHARS for row in parts)
        await change("goal-0000000a", details={})
        report, held = await refresh()
        assert [key for key in held if key[0] == "goal-0000000a"] == [("goal-0000000a", None)]
        assert report["removed"] == len(parts) == report["why"]["its analysis changed"] and embedded == []
        again, _ = await refresh()
        assert [again[key] for key in ("stored", "removed", "relinked")] == [0, 0, 0]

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
