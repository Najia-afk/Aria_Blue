"""Memory v2: what becomes a snippet, and what never does."""
import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, Mock

import pytest

from aria_engine import memory_v2
from aria_engine.memory_v2 import SNIPPET_CHARS, ROUTINE, TEST_CHAT, clean, clip, conclusion, sections


def test_a_log_that_only_narrates_steps_has_no_conclusion():
    assert conclusion("[work_cycle] Now let me check HEARTBEAT.md. I'll call api_client__get_goals next.") == ""


def test_a_conclusion_keeps_the_outcome_and_drops_the_steps():
    said = conclusion("Let me read the file first.\n\n**Root cause:** the index was missing.\n- Rebuilt it, search returns 5 results. Fixed.")
    assert "Root cause: the index was missing." in said and "Let me read" not in said


def test_clean_removes_code_tables_and_stage_directions():
    assert clean("*crackles with energy* Done.\n```python\nsecret()\n```\n|---|---|\n| Step | Fixed |") == "Done. Step: Fixed."


def test_clip_ends_at_a_sentence():
    assert clip("One sentence here. Another one that is far too long to fit", 30) == "One sentence here."


def test_every_section_fits_and_keeps_its_heading():
    pieces = sections("# Plan\n" + "A useful sentence about memory. " * 100)
    assert len(pieces) > 1 and all(len(piece) <= SNIPPET_CHARS and piece.startswith("Plan") for piece in pieces)


def test_routine_tickets_and_test_chats_are_recognised():
    assert ROUTINE.search("System Maintenance - Work Cycle 23:18") and not ROUTINE.search("Review and optimize knowledge graph")
    assert TEST_CHAT.search("Say hello in one sentence.") and not TEST_CHAT.search("in my cv there is no architect stuff ? read all")


AT = datetime(2026, 1, 2, tzinfo=timezone.utc)


def ticket(key, title, private):
    return {"ticket_id": key, "kind": "task", "state": "done", "title": title,
            "description": "Completed.", "private": private, "created_at": AT,
            "updated_at": AT, "completed_at": AT}


def test_a_day_with_a_private_ticket_is_personal_and_agent_work_is_not(monkeypatch):
    async def rows(*args, **kwargs):
        return [ticket("goal-12345678", "A personal appointment", True),
                ticket("goal-87654321", "A work task completed", False)]

    monkeypatch.setattr(memory_v2, "_rows", rows)
    tickets = asyncio.run(memory_v2._tickets(None, {}))
    day = asyncio.run(memory_v2._days(None, tickets, []))[0]
    assert day.sensitivity == "personal"
    assert "A personal appointment" in day.text

    thought = {"content": "The search index was rebuilt and verified today.", "category": "reflection", "created_at": AT}
    work = [t for t in tickets if t.sensitivity == "internal"]
    assert asyncio.run(memory_v2._days(None, work, [thought]))[0].sensitivity == "internal"
    assert asyncio.run(memory_v2._days(None, work, []))[0].sensitivity == "internal"


def test_only_a_job_s_thought_is_quoted_and_a_private_duplicate_raises_the_class(monkeypatch):
    async def rows(*args, **kwargs):
        return [ticket("goal-12345678", "A duplicate work ticket", True),
                ticket("goal-87654321", "A duplicate work ticket", False),
                ticket("goal-abcdef12", "Another distinct ticket", False)]

    owner = {"content": "The owner decided a sensitive result for this ticket.", "category": "general"}
    job = {"content": "The index was rebuilt and the search verified.", "category": "work_cycle"}
    monkeypatch.setattr(memory_v2, "_rows", rows)
    found = asyncio.run(memory_v2._tickets(None, {"goal-abcdef12": [job, owner]}))
    assert [s.sensitivity for s in found] == ["personal", "internal"]
    assert "index was rebuilt" in found[1].text and "sensitive result" not in found[1].text


def test_refresh_raises_class_even_when_content_is_unchanged(monkeypatch):
    snippet = memory_v2._snippet("ticket", "one", "Same text.", 0.6, AT, sensitivity="personal")
    monkeypatch.setattr(memory_v2, "build", AsyncMock(return_value=([snippet], {})))

    async def rows(db, statement, **values):
        if "SELECT id, content" in statement:
            return [{"id": snippet.id, "content": snippet.text, "category": "ticket", "sensitivity": "internal"}]
        return []

    monkeypatch.setattr(memory_v2, "_rows", rows)
    db = type("DB", (), {})()
    db.execute = AsyncMock()
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    embed = AsyncMock(return_value=[])
    asyncio.run(memory_v2.refresh(db, embed, {"embedding_dimensions": 2}))
    assert db.commit.await_count == 1
    statement, values = db.execute.await_args_list[0].args
    assert "array_position" in str(statement) and "source = :source" in str(statement)
    assert values[0]["sensitivity"] == "personal"
    embed.assert_not_awaited()


def test_refresh_preserves_stricter_class_and_quarantines_missing_sources(monkeypatch):
    snippet = memory_v2._snippet("ticket", "one", "Updated text.", 0.6, AT, sensitivity="internal")
    missing = memory_v2._snippet("ticket", "missing", "Formerly visible.", 0.6, AT)
    monkeypatch.setattr(memory_v2, "build", AsyncMock(return_value=([snippet], {})))

    async def rows(db, statement, **values):
        if "SELECT id, content" in statement:
            return [{"id": snippet.id, "content": "Old text.", "category": "ticket", "sensitivity": "personal"},
                    {"id": missing.id, "content": missing.text, "category": "ticket", "sensitivity": "internal"}]
        return []

    monkeypatch.setattr(memory_v2, "_rows", rows)
    db = type("DB", (), {})()
    db.execute, db.commit, db.rollback = AsyncMock(), AsyncMock(), AsyncMock()
    embed = AsyncMock(return_value=[[0.1, 0.2]])
    report = asyncio.run(memory_v2.refresh(db, embed, {"embedding_dimensions": 2}))
    upsert, updates, retired, raised = db.execute.await_args_list
    assert "created_at = EXCLUDED.created_at, importance = EXCLUDED.importance" in str(upsert.args[0])
    # The ticket that is gone leaves the search; a retired row is never of a lower class than its snippet.
    assert [row["id"] for row in retired.args[1]] == [missing.id] and report["retired"] == 1
    assert "old.superseded_by = new.id" in str(raised.args[0])
    assert "array_position" in str(upsert.args[0]) and "ELSE semantic_memories.sensitivity" in str(upsert.args[0])
    assert updates.args[1][0]["id"] == missing.id
    assert updates.args[1][0]["sensitivity"] == "personal"
    assert report["reclassified"] == 1


def test_invalid_or_secret_source_class_is_not_embedded():
    for sensitivity in ("secret", "unknown", None):
        with pytest.raises(ValueError):
            memory_v2._snippet("conversation", "one", "Private text.", 0.6, AT, sensitivity=sensitivity)


def test_scoped_conversation_is_not_agent_readable(monkeypatch):
    messages = [
        {"session_id": "session", "session_type": "scoped", "sensitivity": "internal",
         "role": "user", "content": "Please review my personal appointment.", "created_at": AT},
        {"session_id": "session", "session_type": "scoped", "sensitivity": "internal",
         "role": "assistant", "content": "The appointment was completed and a detailed result was recorded for the owner.",
         "created_at": AT},
    ]

    async def rows(db, statement, **values):
        return messages if "chat_messages m" in statement else []

    monkeypatch.setattr(memory_v2, "_rows", rows)
    result = asyncio.run(memory_v2._conversations(None))
    assert len(result) == 1 and result[0].sensitivity == "personal"


@pytest.mark.parametrize("source,category", [
    ("memory_consolidation", "decision"),
    ("aria_souvenirs_file", "souvenir"),
])
def test_duplicate_legacy_sources_keep_the_strictest_class(monkeypatch, source, category):
    content = "A meaningful decision about the same private subject, with enough detail to retain it."
    old = [{"id": name, "content": content, "category": category, "source": source, "created_at": AT,
            "sensitivity": sensitivity, "metadata": {"file_path": "/notes/example.md"}}
           for name, sensitivity in [("work", "internal"), ("owner", "personal")]]

    async def rows(db, statement, **values):
        return old if "FROM aria_data.semantic_memories" in statement else []

    monkeypatch.setattr(memory_v2, "_rows", rows)
    monkeypatch.setattr(memory_v2, "_tickets", AsyncMock(return_value=[]))
    monkeypatch.setattr(memory_v2, "_conversations", AsyncMock(return_value=[]))
    monkeypatch.setattr(memory_v2, "_days", AsyncMock(return_value=[]))
    snippets, replaced = asyncio.run(memory_v2.build(None))
    assert len(snippets) == 1 and snippets[0].sensitivity == "personal"
    assert replaced["work"][0] == replaced["owner"][0] == snippets[0].id


def _refresh(monkeypatch, *builds, stored=(), legacy=()):
    """Run a refresh whose sources read as ``builds`` in turn; returns the report and the rows of each write."""
    monkeypatch.setattr(memory_v2, "build", AsyncMock(side_effect=builds))

    async def rows(db, statement, **values):
        if "ANY(:sources)" in statement:
            return [{"id": row} for row in legacy]
        return list(stored) if "SELECT id, content" in statement else []

    async def embed(texts):
        return [[0.5] for _ in texts]

    monkeypatch.setattr(memory_v2, "_rows", rows)
    db = type("DB", (), {})()
    db.execute, db.commit, db.rollback = AsyncMock(), AsyncMock(), AsyncMock()
    report = asyncio.run(memory_v2.refresh(db, embed, {"embedding_dimensions": 1}))
    writes = {"inserted": [], "retired": []}
    for call in db.execute.await_args_list:
        name = "inserted" if "INSERT INTO" in str(call.args[0]) else "retired" if "retired_space" in str(call.args[0]) else None
        if name:
            writes[name] = [row["id"] for row in call.args[1]]
    return report, writes


def test_a_source_erased_while_the_vectors_were_made_is_not_stored(monkeypatch):
    kept = memory_v2._snippet("ticket", "kept", "Same text.", 0.6, AT)
    erased = memory_v2._snippet("conversation", "erased", "Erased meanwhile.", 0.6, AT)
    report, writes = _refresh(
        monkeypatch,
        ([kept, erased], {"old": (erased.id, "its conversation"), "log": (None, "tool-call log")}),
        ([kept], {"log": (None, "tool-call log")}), legacy=("old", "log"))
    assert writes == {"inserted": [kept.id], "retired": ["log"]} and report["stored"] == 1


@pytest.mark.parametrize("already_stored", [True, False])
def test_an_older_row_stays_in_search_until_its_changed_replacement_has_a_vector(monkeypatch, already_stored):
    first = memory_v2._snippet("ticket", "one", "Text A.", 0.6, AT)
    second = memory_v2._snippet("ticket", "one", "Text B.", 0.6, AT)
    stored = [{"id": first.id, "content": "Older text.", "category": "ticket", "sensitivity": "internal"}] if already_stored else []
    report, writes = _refresh(monkeypatch, ([first], {"old": (first.id, "its ticket")}), ([second], {"old": (second.id, "its ticket")}),
                              stored=stored, legacy=("old",))
    assert writes == {"inserted": [], "retired": []}
    assert (report["changed_meanwhile"], report["stored"], report["retired"]) == (1, 0, 0)


def test_the_second_reading_decides_what_an_older_row_is_replaced_by(monkeypatch):
    one = memory_v2._snippet("ticket", "one", "Text one.", 0.6, AT)
    report, writes = _refresh(
        monkeypatch,
        ([one], {"kept now": (None, "tool-call log"), "log": (None, "tool-call log")}),
        ([one], {"log": (None, "tool-call log")}), legacy=("kept now", "log"))
    assert writes == {"inserted": [one.id], "retired": ["log"]} and report["without_replacement"] == 1


def test_a_retired_snippet_comes_back_when_its_ticket_is_the_newest_again(monkeypatch):
    snippet = memory_v2._snippet("ticket", "one", "The same text.", 0.6, AT)
    report, _ = _refresh(monkeypatch, ([snippet], {}), ([snippet], {}), stored=[
        {"id": snippet.id, "content": snippet.text, "category": "ticket", "sensitivity": "internal",
         "space": memory_v2.RETIRED_SPACE}])
    assert report["stored"] == 1 and report["retired"] == 0
