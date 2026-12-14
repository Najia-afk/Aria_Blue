"""History replay must produce a transcript providers accept."""
from aria_engine.transcript import normalize_tool_transcript


def _call(call_id):
    return {"id": call_id, "type": "function", "function": {"name": "t", "arguments": "{}"}}


def _shape(messages):
    return [
        (m["role"], [c["id"] for c in m.get("tool_calls", [])] or m.get("tool_call_id") or m.get("content"))
        for m in messages
    ]


def test_final_row_repeating_intermediate_calls_is_replayed_once():
    # Exact shape the engine stores for one turn with two tool iterations.
    stored = [
        {"role": "user", "content": "q"},
        {"role": "assistant", "content": "", "tool_calls": [_call("a")]},
        {"role": "tool", "content": "ra", "tool_call_id": "a"},
        {"role": "assistant", "content": "", "tool_calls": [_call("b")]},
        {"role": "tool", "content": "rb", "tool_call_id": "b"},
        {"role": "assistant", "content": "answer", "tool_calls": [_call("a"), _call("b")]},
        {"role": "user", "content": "next"},
    ]

    assert _shape(normalize_tool_transcript(stored)) == [
        ("user", "q"),
        ("assistant", ["a"]), ("tool", "a"),
        ("assistant", ["b"]), ("tool", "b"),
        ("assistant", "answer"),
        ("user", "next"),
    ]


def test_calls_and_results_separated_by_eviction_are_removed():
    evicted = [
        {"role": "system", "content": "s"},
        {"role": "tool", "content": "orphan result", "tool_call_id": "gone"},
        {"role": "assistant", "content": "", "tool_calls": [_call("lost")]},
        {"role": "tool", "content": "stored before its request", "tool_call_id": "kept"},
        {"role": "assistant", "content": "partly", "tool_calls": [_call("kept"), _call("lost2")]},
        {"role": "user", "content": "u"},
    ]

    assert _shape(normalize_tool_transcript(evicted)) == [
        ("system", "s"),
        ("assistant", ["kept"]), ("tool", "kept"),
        ("user", "u"),
    ]


def test_call_ids_reused_in_a_later_turn_keep_their_own_results():
    # Some models number calls from 0 every turn.
    history = [
        {"role": "user", "content": "first"},
        {"role": "assistant", "content": "", "tool_calls": [_call("get_goals:0")]},
        {"role": "tool", "content": "old result", "tool_call_id": "get_goals:0"},
        {"role": "assistant", "content": "old answer"},
        {"role": "user", "content": "second"},
        {"role": "assistant", "content": "", "tool_calls": [_call("get_goals:0")]},
        {"role": "tool", "content": "new result", "tool_call_id": "get_goals:0"},
        {"role": "assistant", "content": "new answer"},
    ]

    assert [(m["role"], m["content"]) for m in normalize_tool_transcript(history)] == [
        (m["role"], m["content"]) for m in history
    ]


def test_well_formed_transcript_is_unchanged():
    ok = [
        {"role": "system", "content": "s"},
        {"role": "user", "content": "q"},
        {"role": "assistant", "content": "", "tool_calls": [_call("a"), _call("b")]},
        {"role": "tool", "content": "ra", "tool_call_id": "a"},
        {"role": "tool", "content": "rb", "tool_call_id": "b"},
        {"role": "assistant", "content": "done"},
    ]

    assert normalize_tool_transcript(ok) == ok
