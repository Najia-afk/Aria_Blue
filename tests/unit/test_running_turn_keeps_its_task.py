"""A turn whose tool results outgrow the model keeps the user message it answers, in both engines."""
import asyncio
import json
import re
from types import SimpleNamespace

import pytest

from aria_engine.chat_engine import ChatEngine
from aria_engine.context_manager import ContextManager, shorten_result, tool_result_cap
from aria_engine.streaming import StreamManager

TASK = {"role": "user", "content": "THE TASK: list every ticket that waits for a check."}
LIMIT = 120_000


def _tokens(model=None, messages=()):
    return sum(len(str(message.get("content") or "")) // 4 + 5 for message in messages)


def _round(number, size):
    call = {"id": f"call_{number}", "type": "function", "function": {"name": "tickets__list_tickets", "arguments": "{}"}}
    return [{"role": "assistant", "content": "", "tool_calls": [call]},
            {"role": "tool", "tool_call_id": f"call_{number}", "content": f"first-{number} " + "x" * size + f" last-{number}."}]


def _turn(*sizes, task=TASK):
    """The shape that lost its task: the prompt, the recalled memories, the task, then pages of results."""
    return [{"role": "system", "content": "PROMPT"}, {"role": "system", "content": "MEMORIES"}, task,
            *(message for number, size in enumerate(sizes) for message in _round(number, size))]


def _paired(messages):
    called = [call["id"] for message in messages for call in message.get("tool_calls") or ()]
    answered = [message["tool_call_id"] for message in messages if message["role"] == "tool"]
    return called == answered


def _shrink(engine_class, messages, hard_limit=LIMIT, **more):
    summaries = []

    async def summarize(**given):
        summaries.append(given)
        return given["messages"]

    engine = SimpleNamespace(
        config=SimpleNamespace(default_model="m", default_max_tokens=4096),
        gateway=SimpleNamespace(estimate_tokens_for_messages=_tokens), _maybe_compress_context=summarize,
    )
    shrunk, tokens = asyncio.run(engine_class._shrink_context_to_fit_hard_limit(
        engine, db=None, session=SimpleNamespace(model="m", max_tokens=4096), messages=messages,
        hard_limit=hard_limit, token_count=_tokens(messages=messages), **more))
    assert tokens == _tokens(messages=shrunk)
    return shrunk, tokens, summaries


@pytest.mark.parametrize("engine", [ChatEngine, StreamManager])
def test_huge_tool_results_are_shortened_and_the_task_and_every_round_stay(engine):
    before = _turn(200_000, 180_000, 2_000, 240_000)
    stored = json.dumps(before)

    shrunk, tokens, summaries = _shrink(engine, before)

    assert tokens <= LIMIT and summaries == []  # room was made without a model call
    assert shrunk[:3] == before[:3] and len(shrunk) == len(before) and _paired(shrunk)
    assert shrunk[8] == before[8]  # the small result is not touched
    last = shrunk[10]["content"]
    assert "first-3" in last and "last-3." in last
    assert "characters of this result are left out here" in last and "smaller limit" in last
    assert json.dumps(before) == stored


@pytest.mark.parametrize("engine", [ChatEngine, StreamManager])
def test_older_talk_goes_before_this_turn_and_the_task_goes_never(engine):
    older = [{"role": "user", "content": "an older question " + "o" * 9000}, {"role": "assistant", "content": "a" * 9000}]
    whole = _turn(*[4000] * 12)
    repair = {"role": "user", "content": "Execute the tool call now."}  # what the stream adds in mid-turn

    shrunk, tokens, summaries = _shrink(engine, [*whole[:2], *older, *whole[2:], repair], hard_limit=2_500, task=whole[2])

    assert tokens <= 2_500 and len(summaries) == 1
    assert older[0] not in shrunk and whole[2] in shrunk and repair in shrunk
    assert "last-11." in str(shrunk) and "last-0." not in str(shrunk) and _paired(shrunk)


@pytest.mark.parametrize("engine", [ChatEngine, StreamManager])
def test_a_task_that_does_not_fit_is_not_cut(engine):
    task = {"role": "user", "content": "T" * 40_000}
    shrunk, tokens, _ = _shrink(engine, _turn(9_000, task=task), hard_limit=3_000)
    assert task in shrunk and tokens > 3_000  # the engine then ends the turn and says why


@pytest.mark.parametrize("budget", [500, 5_000, 40_000])
def test_the_context_manager_pins_the_task_wherever_it_stands(budget, monkeypatch):
    manager = ContextManager(SimpleNamespace())
    monkeypatch.setattr(manager, "_count_tokens", lambda message, model: _tokens(messages=[message]))
    kept = manager.build_context(_turn(*[60_000] * 5), max_tokens=budget, model="m", reserve_tokens=1_000)
    assert TASK in kept and kept[0]["content"] == "PROMPT"


def test_one_result_takes_a_part_of_the_model_and_says_how_much_is_missing():
    cap = tool_result_cap(LIMIT)
    assert cap == 45_000
    once = shorten_result("a" * 100_000 + "END", cap)
    twice = shorten_result(once, 3_000)
    assert len(once) <= cap and len(twice) <= 3_000 and twice.endswith("END")
    head, missing, tail = re.fullmatch(r"(a+)\n\[… (\d+) characters .*…\]\n(a+END)", twice).groups()
    assert len(head) + int(missing) + len(tail) == 100_003  # the second cut knows of the first
    assert shorten_result("short", cap) == "short"
