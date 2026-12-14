"""Provider-safe tool transcripts."""
from __future__ import annotations

from typing import Any


def normalize_tool_transcript(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return *messages* as a transcript every provider accepts.

    Guarantees, within each exchange (a user message and everything up to the
    next one): each tool result directly follows the assistant message that
    requested it, each tool call id is used once, and no assistant message
    announces a call whose result is absent.

    Pairing is per exchange because call ids repeat across turns (some models
    number them from 0 every turn). Stored history breaks the rules in three
    ways: the final assistant row of a turn repeats the calls of its
    intermediate rows, a result can be stored before the message that requested
    it, and token-budget eviction drops messages one by one.
    """
    transcript: list[dict[str, Any]] = []
    exchange: list[dict[str, Any]] = []
    for message in messages:
        if message.get("role") == "user" and exchange:
            transcript.extend(_pair_exchange(exchange))
            exchange = []
        exchange.append(message)
    transcript.extend(_pair_exchange(exchange))
    return transcript


def _pair_exchange(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    for message in messages:
        call_id = message.get("tool_call_id")
        if message.get("role") == "tool" and call_id:
            results.setdefault(call_id, message)

    used: set[str] = set()
    paired: list[dict[str, Any]] = []
    for message in messages:
        if message.get("role") == "tool":
            continue  # re-attached to its assistant message below
        calls = message.get("tool_calls")
        if not calls:
            if message.get("role") == "assistant" and not message.get("content"):
                continue  # left over from a failed call
            paired.append(message)
            continue
        kept = [
            call for call in calls
            if call.get("id") in results and call["id"] not in used
        ]
        if not kept:
            answer = {k: v for k, v in message.items() if k != "tool_calls"}
            if answer.get("content"):
                paired.append(answer)
            continue
        paired.append(message if len(kept) == len(calls) else {**message, "tool_calls": kept})
        for call in kept:
            used.add(call["id"])
            paired.append(results[call["id"]])
    return paired
