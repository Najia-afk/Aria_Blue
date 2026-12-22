"""Memory v2: what becomes a snippet, and what never does."""
from aria_engine.memory_v2 import MAX_CHARS, ROUTINE, TEST_CHAT, clean, clip, conclusion, sections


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
    assert len(pieces) > 1 and all(len(piece) <= MAX_CHARS and piece.startswith("Plan") for piece in pieces)


def test_routine_tickets_and_test_chats_are_recognised():
    assert ROUTINE.search("System Maintenance - Work Cycle 23:18") and not ROUTINE.search("Review and optimize knowledge graph")
    assert TEST_CHAT.search("Say hello in one sentence.") and not TEST_CHAT.search("in my cv there is no architect stuff ? read all")
