# E15-S302: Preserve ordered activity in non-streamed chat history
**Epic:** E15 - Chat workspace | **Priority:** P1 | **Points:** 3 | **Phase:** 1
**Status:** Implemented and regression-verified in isolation; not deployed. Docker acceptance remains open.

## What this changes for Aria

Her scheduled and delegated turns retain all returned reasoning segments and
their positions among tool calls, just as streamed turns already do. The operator
can follow their stored sequence. Tools, provider requests, budgets and her
choice of work do not change. No new stop condition or veto is introduced.

## Problem

`aria_engine/chat_engine.py:623-626` keeps only the last nonempty
`llm_response.thinking`. The closing assistant row repeats all tools at
`:944-945` but carries no activity boundaries. The chat merges that closing row
with intermediate rows and keeps the longest thinking string
(`src/web/templates/engine_chat.html:3651-3657`), which cannot reconstruct chronology.
Its documented fallback at `:3395-3408` therefore groups thinking before all tools.
The Execution Graph and transcript describe the same turn differently.

## Root Cause

Only the streaming entrance records `metadata.activity_steps`
(`aria_engine/streaming.py:978-981,1419-1424`). The non-streamed entrance used by
jobs and delegations stores graph/tool data but no corresponding per-iteration
offsets. Missing chronology is a persistence gap, not evidence that repeated
calls are necessarily a harmful loop. Older rows cannot be repaired by guessing.

## Fix

Verified references are to the inspected pre-change source.

### `aria_engine/chat_engine.py:495-497`
BEFORE:
```python
            final_thinking = None
            final_finish_reason = ""
```
AFTER:
```python
            final_thinking = None
            thinking_parts: list[str] = []
            thinking_length = 0
            activity_steps: list[dict[str, int]] = []
            final_finish_reason = ""
```

### `aria_engine/chat_engine.py:625-626`
BEFORE:
```python
                final_thinking = llm_response.thinking or final_thinking
                final_finish_reason = llm_response.finish_reason
```
AFTER:
```python
                final_thinking = llm_response.thinking or final_thinking
                if llm_response.thinking:
                    thinking_parts.append(llm_response.thinking)
                    thinking_length += len(llm_response.thinking)
                activity_steps.append({
                    "end": thinking_length,
                    "first_call": len(accumulated_tool_calls),
                })
                final_finish_reason = llm_response.finish_reason
```
Keep the existing last-segment `final_thinking` value during the loop: provider
context construction at `:652-655` must not start receiving cumulative history
as the reasoning of one intermediate assistant message.

### `aria_engine/chat_engine.py:937-938`
BEFORE:
```python
            assistant_msg_id = uuid.uuid4()
            assistant_msg = EngineChatMessage(
```
AFTER:
```python
            final_thinking = "".join(thinking_parts) or None
            if activity_steps and (final_thinking or accumulated_tool_calls):
                _trace_meta["activity_steps"] = activity_steps

            assistant_msg_id = uuid.uuid4()
            assistant_msg = EngineChatMessage(
```

This reuses the existing code-point offsets and tool-call indexes. It introduces
no schema migration. Legacy rows keep the existing honest grouped fallback.
No inference of loops, rewritten reasoning, or model-based summarisation is added.

## Acceptance criteria

- Two tool iterations plus a final answer retain every reasoning segment,
  including a non-BMP character, and boundaries reference the concatenated text.
- A final answer without reasoning does not erase earlier segments.
- Tool-only rounds have valid zero-length thinking boundaries.
- A plain answer without tools or reasoning adds no activity metadata.
- Existing turn outcomes, delegation budgets and streaming tests still pass;
  no extra provider calls are made.

## Constraints

| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 0 | Aria stays autonomous | ✅ | Persistence only; no tool withdrawn, new cap or veto. |
| 1 | 5-layer architecture | ✅ | Existing engine ORM persistence only; no skill DB access. |
| 2 | Secrets in .env | ✅ | No .env access; test stand-ins only. |
| 3 | models.yaml source | ✅ | No runtime model names added. |
| 4 | Docker-first testing | ✅ | Compose acceptance remains open; host and lock-version suites do not replace it. |
| 5 | aria_memories writable path | ✅ | No new agent filesystem writes. |
| 6 | No soul modification | ✅ | No mind/identity changes. |
| 7 | Free/open dependencies | ✅ | No new dependency. |
| 8 | Modular, one source | ✅ | Reuse activity_steps consumed by the existing renderer. |
| 9 | Retention and cleanup | ✅ | Metadata follows existing message/session/archive/privacy retention; no independent store or backfill. |
| 10 | LiteLLM gateway | ✅ | Gateway calls and their count unchanged. |

## Dependencies

None. E15-S299 makes the open background transcript refresh after a run changes;
this ticket makes newly stored background transcripts ordered. The tickets
are complementary and independently testable.

## Verification

Use the development dependencies in a remote-free isolated clone:
```bash
python -m pytest tests/unit/test_delegated_turn_budget.py tests/test_streaming_activity.py tests/test_chat_activity_dom.py -q
# EXPECTED: exit 0; all selected tests pass, no browser skips.
git diff --check
# EXPECTED: exit 0, no output.
```
Add focused cases to the existing delegated-turn fake-database harness. Capture
the actual persisted closing assistant row, not just a source-code substring.
Prove missing/last-only reasoning fails against the old implementation.

## Prompt for Agent

1. Read `prompts/sprint/execution-and-deploy.md`, `docs/operations/deploy.md`,
   `aria_engine/chat_engine.py:480-680,880-1008`,
   `aria_engine/streaming.py:970-985,1415-1430`,
   `src/web/templates/engine_chat.html:3390-3470,3640-3670`, and
   `tests/unit/test_delegated_turn_budget.py:1-190`.
2. Use an isolated remote-free clone/branch; never run tests or save source in
   the production-sensitive checkout. Obey constraints 0-10 above.
3. Add failing persistence regressions using the existing scripted gateway and
   fake DB. Include Unicode and a final empty-reasoning response.
4. Apply the three exact replacements. Do not change provider context inside
   the loop, iteration limits, slash commands, tools or model selection.
5. Run both verification commands and the integrated host/locked-version gates.
   Record skips/failures explicitly. Never claim legacy rows have gained order.
6. Commit only scoped files with the Copilot co-author trailer. Do not deploy.
