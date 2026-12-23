"""An answer that is none: how it is told, and that both engines ask once more and then say so."""
import asyncio

import pytest

from aria_engine import turn_outcome
from aria_engine.llm_gateway import LLMResponse, _worth_asking_again
from aria_engine.seed_text import is_tool_call_text
from aria_skills.agent_manager import AgentManagerSkill
from tests.test_streaming_activity import _run_turn, _tool_delta, streaming  # noqa: F401
from tests.unit.test_delegated_turn_budget import _calls_a_tool, turn  # noqa: F401

SEEN = """<tool_call>
<function=browser__snapshot>
<parameter=url>
https://www.bk.admin.ch/de/chronologie-volksabstimmungen
</parameter>
</function>"""
LONG = "The page was read in three steps and each step was checked against the source before the next one began, so the date is safe. "


@pytest.mark.parametrize("text", [
    SEEN, SEEN + "\n</tool_call>", SEEN[:45], "[work_cycle] " + SEEN, "Let me look at the page:\n" + SEEN, "```xml\n" + SEEN + "\n```",
    "<parameter=url>\nhttps://example.org", '{"name": "browser__snapshot", "arguments": {"url": "https://exa', '[{"name": "x", "parameters": {}}]',
    'browser__snapshot({"url": "https://example.org"})', 'browser__snapshot({"url": "https://exa', "```\nbrowser__snapshot(url='x')\n```",
])
def test_a_printed_call_is_known_in_every_form_also_cut_off(text):
    assert is_tool_call_text(text)


@pytest.mark.parametrize("text", [
    "", "The next vote is on 8 March 2027.", LONG + "The model had printed this:\n" + SEEN,
    "Use `browser__snapshot({\"url\": \"x\"})` for it.", LONG + "I called browser__snapshot(url) for that.",
    '{"status": "idle", "reason": "no_goals"}', '{"name": "Aria", "mood": "calm"}', "Is a < b (or b > c)?",
])
def test_an_answer_that_quotes_a_call_or_is_data_is_an_answer(text):
    assert not is_tool_call_text(text)


def test_a_greeting_counts_as_no_answer_only_where_a_tool_was_needed_and_none_was_called():
    skill = AgentManagerSkill.__new__(AgentManagerSkill)

    def status(content, **more):
        return skill._delegate_outcome({"content": content, "tools_expected": True, **more})["status"]

    hello = "Hello! I'm the creator. How can I help you today?"
    assert status(hello) == "failed"
    assert status(hello, tools_expected=False) == "done" and status(hello, tool_calls=[{"id": "1"}]) == "done"
    assert status("Hello! The date is 8 March 2027, from the page of the Chancellery.") == "done"
    assert status("How can I help is the title of the page.") == "done"
    assert status(SEEN) == "failed" and status("x", finish_reason=turn_outcome.UNANSWERED) == "failed"


def test_the_grammar_error_of_one_provider_and_a_timeout_are_asked_again_and_a_refusal_is_not():
    assert _worth_asking_again(RuntimeError("guided_decoding.structural_tag grammar is over 65536 bytes"))
    assert _worth_asking_again(asyncio.TimeoutError()) and not _worth_asking_again(RuntimeError("HTTP 401 invalid key"))


# ── The engine of the messages route ─────────────────────────────────────────

@pytest.mark.parametrize("first", ["", SEEN])
def test_the_engine_asks_once_more_and_says_what_was_wrong(turn, first):  # noqa: F811
    response, gateway = _turn(turn, [LLMResponse(content=first), LLMResponse(content="The date is 8 March 2027.", finish_reason="stop")])
    assert (response.content, response.finish_reason) == ("The date is 8 March 2027.", "stop")
    assert len(gateway) == 2 and any(item["content"] in turn_outcome.ASK_AGAIN.values() for item in gateway[1] if item["role"] == "user")


@pytest.mark.parametrize("nothing", ["", SEEN])
def test_the_engine_never_calls_a_turn_without_an_answer_done(turn, nothing):  # noqa: F811
    response, gateway = _turn(turn, [LLMResponse(content=nothing)] * 4)
    assert response.finish_reason == turn_outcome.UNANSWERED and response.content.startswith("There is no answer")
    assert "<function" not in response.content and len(gateway) == 2


def test_a_turn_cut_at_its_budget_has_a_last_round_and_one_more_try(turn):  # noqa: F811
    answers = [_calls_a_tool("", "notes__read"), LLMResponse(content=SEEN), LLMResponse(content="Found nothing; the date is missing.")]
    response, gateway = _turn(turn, answers, {"max_iterations": 1})
    assert (response.content, response.finish_reason) == ("Found nothing; the date is missing.", turn_outcome.TURN_CUT)
    assert gateway[1][-1]["content"] == turn_outcome.LAST_ROUND and len(gateway) == 3


def _turn(turn, answers, budget=None):  # noqa: F811
    asked = []
    response, _ = turn(answers, budget, asked=asked)
    return response, asked


# ── The engine of the chat page ──────────────────────────────────────────────

def test_the_stream_asks_once_more_and_then_says_that_there_is_no_answer(streaming):  # noqa: F811
    chunk = streaming.StreamChunk
    said = lambda text: [chunk(content=text), chunk(finish_reason="stop")]  # noqa: E731
    frames, row = _run_turn(streaming, [said(SEEN), said("The date is 8 March 2027.")])
    assert row.content == "The date is 8 March 2027."
    frames, row = _run_turn(streaming, [said(SEEN), said(SEEN)])
    assert row.content.startswith("There is no answer") and row.metadata_json["turn_completion"]["finish_reason"] == "no_answer"


def test_a_used_up_day_is_named_with_its_end():
    from aria_engine.turn_outcome import model_failed

    for error in ("All configured LLM candidates are in quota cooldown", "RateLimitError: Rate limit exceeded: free-models-per-day"):
        assert "used up" in model_failed(error) and "midnight UTC" in model_failed(error)
    assert "used up" not in model_failed("RateLimitError: 20 requests a minute")
