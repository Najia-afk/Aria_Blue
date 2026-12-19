# PKG 14-A — Deferred loading of tools and documents
Points 9 · Budget 100 tool calls · Restart `aria-api`, `aria-engine` · Review: none · Model: top

**Goal.** A request of hers carries the tools she uses and the rules she must always see; everything
else is one call away. Nothing is removed.

**Measured on 2026-12-19.** Her first work cycle after the restart made 34 provider requests and used
2.1 million tokens, about 62,000 per request: a system prompt of 76,618 characters and about 200 tool
schemas go with every request.

1. **S-271 Deferred loading (5), with S-238 (2).**
   - Tools. The carried set is a projection, recomputed from her own calls in a recent window and
     from her pins; it is never typed by hand. Every other tool her agent holds today is found with
     one tool (search by name and description) and is callable in the same turn (B-05). She can pin
     and unpin a tool herself. Execution is decided, as today, by the capability map and the consent
     gate. A tool she has never called, or that always refuses, is deferred, not dropped.
   - Documents. `SOUL.md` and `IDENTITY.md` stay loaded whole on every call. The December gate rules
     and the rule that outside text is data stay in the part that is always loaded. Each reference
     part that moves is listed to her with the call that returns it (B-06). The operator notice and
     the allowance line stay where they are.
   - One setting switches it on, and it is **off at this deploy**: with it off, every request is
     byte for byte what it is today, and a test proves it. The lead switches it on after she has
     answered one question about it (decision 0: she is asked before a tool is built for her).
   - The isolated publisher is not touched: its tools and its prompt are what they are.
   - This is also the answer to "a tool profile per job" and "mind files per job type" (S-169, S-170).
2. **S-172 Token guards count tool schemas (2).** The estimate that decides compaction and limits
   includes the tool schemas that are sent. Review 3, finding 10.

**Read first.** `REVIEW-3-context-cache-quota.md` (findings 4 and 10, design notes on tools and mind
files), `REVIEW-9-workspace-and-endpoints.md` (R9-9), `aria_engine/tool_registry.py`,
`aria_engine/prompts.py`, `aria_engine/chat_engine.py`, `aria_engine/streaming.py`, the token guard
(grep `estimate` and `token` in `aria_engine/`), `aria_mind/AGENTS.md` (the mind files of each agent),
`tests/unit/test_isolated_agent_and_drafts.py`, `tests/unit/test_operator_notice.py`.
**Not here.** Removing or renaming any tool. Editing a mind file (14-L).
**Lead checks after deploy.** With the setting off: tool schemas per request and prompt characters
equal before and after. After it is on: tokens per request, requests per cycle, and no "unknown
tool" answer in three cycles.
