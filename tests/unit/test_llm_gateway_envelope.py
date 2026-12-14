"""Tests for unwrap_json_message_envelope, shared by LLMGateway.complete()
and the WebSocket streaming path in aria_engine/streaming.py.

Some free-tier models (observed on nvidia/nemotron-3.5-lightning:free) leak a
stray {"message": "...", "user_name": "..."} JSON envelope as their entire
reply instead of plain text, under heavy tool-calling context. This was first
fixed for the non-streaming complete() path; streaming() had no equivalent
cleanup, so the raw JSON was displayed (and persisted) verbatim in the live
chat UI. This suite locks down the shared unwrap function's behavior so
regressions in either call site are caught.
"""
from aria_engine.llm_gateway import unwrap_json_message_envelope


def test_unwraps_simple_message_envelope():
    raw = '{"message": "Hello! How can I assist you today?", "user_name": "user"}'
    assert unwrap_json_message_envelope(raw) == "Hello! How can I assist you today?"


def test_unwraps_envelope_with_surrounding_whitespace():
    raw = '  \n{"message": "All good"}\n  '
    assert unwrap_json_message_envelope(raw) == "All good"


def test_plain_text_passes_through_unchanged():
    raw = "Hello"
    assert unwrap_json_message_envelope(raw) == raw


def test_json_without_message_field_passes_through_unchanged():
    raw = '{"result": "ok", "count": 3}'
    assert unwrap_json_message_envelope(raw) == raw


def test_message_field_not_a_string_passes_through_unchanged():
    raw = '{"message": {"nested": true}}'
    assert unwrap_json_message_envelope(raw) == raw


def test_invalid_json_passes_through_unchanged():
    raw = '{"message": "unterminated'
    assert unwrap_json_message_envelope(raw) == raw


def test_embedded_json_inside_prose_is_not_touched():
    raw = 'Here is the config: {"message": "hi"} — hope that helps.'
    assert unwrap_json_message_envelope(raw) == raw


def test_empty_string_passes_through_unchanged():
    assert unwrap_json_message_envelope("") == ""


def test_outbound_tool_calls_always_carry_type_function():
    """Strict providers drop a tool call without "type" and then reject its result."""
    from aria_engine.llm_gateway import LLMGateway

    stored = [
        {"role": "user", "content": "q"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "call-1", "function": {"name": "t", "arguments": "{}"}},
            {"id": "call-2", "type": "function", "function": {"name": "t", "arguments": "{}"}},
        ]},
        {"role": "tool", "tool_call_id": "call-1", "content": "r1"},
        {"role": "tool", "tool_call_id": "call-2", "content": "r2"},
    ]

    sent = LLMGateway._normalize_messages_for_provider(stored, enable_thinking=False)

    assert [call["type"] for call in sent[1]["tool_calls"]] == ["function", "function"]
    assert "type" not in stored[1]["tool_calls"][0]  # caller's history is not mutated


def test_truncated_tool_arguments_are_made_valid_before_replay():
    """One call cut off mid-JSON made providers reject every later turn of the session."""
    import json

    from aria_engine.llm_gateway import LLMGateway

    stored = [
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "a", "type": "function", "function": {"name": "t", "arguments": '{"goal_id": "goal-1", "descr'}},
            {"id": "b", "type": "function", "function": {"name": "t", "arguments": '{"ok": true}'}},
            {"id": "c", "type": "function", "function": {"name": "t", "arguments": {"already": "a dict"}}},
            {"id": "d", "type": "function", "function": {"name": "t", "arguments": "[1, 2]"}},
        ]},
    ]

    sent = LLMGateway._normalize_messages_for_provider(stored, enable_thinking=False)[0]["tool_calls"]

    parsed = [json.loads(call["function"]["arguments"]) for call in sent]
    assert all(isinstance(arguments, dict) for arguments in parsed)
    assert parsed[0] == {"_unparseable_arguments": '{"goal_id": "goal-1", "descr'}
    assert parsed[1] == {"ok": True} and sent[1] is stored[0]["tool_calls"][1]
    assert parsed[2] == {"already": "a dict"}
    assert stored[0]["tool_calls"][0]["function"]["arguments"] == '{"goal_id": "goal-1", "descr'
