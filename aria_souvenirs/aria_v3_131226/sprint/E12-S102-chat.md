# E12 · S-102 — Separate thinking blocks, individual tool cards and the final answer

**Phase 1 (chat correctness) · P1 · 5 SP · Owner: AI architect · IMPLEMENTED 2026-12-13 in the working tree (uncommitted); already live — see "Implementation status"; real-model turn NOT verified**
Baseline: `7267710`. Paths and line numbers in the design below refer to that checkout; the design is kept for reference and differs from what was built where "Implementation status" says so.

## Implementation status (2026-12-13)

**Built** (`aria_engine/streaming.py`, `src/web/templates/engine_chat.html`, `tests/test_streaming_activity.py`, `tests/test_chat_activity_dom.py`):

* Live: one thinking panel per LLM iteration, created on demand and inserted before the answer, so panels and tool cards sit in event order as separate, individually collapsible blocks directly in the message body. There is **no** "Thinking & tools" `<details>` wrapper and no container element (review gate 3). `iteration_start` clears the answer text, so a preamble streamed before a tool call no longer stays in front of the final answer. Plain answers get no panel.
* Engine: `metadata.activity_steps = [{end, first_call}, …]` is stored on the final assistant row (only when the turn had thinking or tools; dropped when a non-streaming fallback or summary replaced the thinking). It is recorded in a `finally`, so a provider error mid-stream keeps the boundaries.
* Engine: `stream_end.corrected_content` is now sent whenever the stored answer differs from the text streamed in the last iteration. This replaces the draft's flag list and covers review gate 1 (fallback answer with zero resolved calls) plus the summary answer when promise repair is disabled, which the draft missed. The UI accepts an empty string.
* Reload: results are scoped per exchange (no cross-turn reuse of an id); the row that closes a turn is authoritative for the answer and for calls + results, paired by position, so calls without ids stay distinct and are not duplicated (review gate 2); a call without a result shows "no result", a failed one "✗ error". With valid `activity_steps` the saved turn renders in the same order as live; without them, or when they do not match the stored thinking, the grouped fallback is used (thinking panel, then cards).
* No live de-duplication of tool cards was added (the engine never repeats a `tool_call`), so graph calls are untouched. `ExecutionGraphVisualizer`, `ThinkingDisplay` and `ToolVisualizer` are unchanged.

**Verified**

* `python3 -m py_compile aria_engine/streaming.py` — OK.
* `cd stacks/brain && docker compose run --rm --no-deps -T --entrypoint python aria-engine -B -m pytest -p no:cacheprovider -q tests/test_streaming_activity.py` — 6 passed (real `_handle_message` with fake gateway, tools, DB and WebSocket). 5 of the 6 fail against the baseline `streaming.py`.
* `.venv/bin/python -B -m pytest -p no:cacheprovider -q tests/test_streaming_activity.py tests/test_chat_activity_dom.py` — 9 passed. The DOM tests run the real template in headless Chromium (Playwright from `.venv`) with a fake WebSocket and a fake history payload; no services or network. All 3 fail against the baseline template.
* `node --check` on all inline scripts of the template, and of the page served by the running `aria-web` — OK.
* Graph: the same event sequence and history on the baseline and the new template gave identical `_execGraph` calls, nodes, edges, colours, saved snapshot and panel placement (one-off comparison, not kept as a test).

**Deployment state — read before assuming nothing is live**

* `aria-web` sets `TEMPLATES_AUTO_RELOAD`, so the template change has been live since it was saved (19:22 PST). To take it back: `git show HEAD:src/web/templates/engine_chat.html > src/web/templates/engine_chat.html`.
* At 19:22:43 PST `aria-api` was OOM-killed (exit 137) and restarted by its `unless-stopped` policy, 7 s after the disposable test container above started. Nobody issued a restart; the test container most likely caused the memory pressure (Docker VM: 1.9 GiB, `aria-api` limit 512 MiB). It came back healthy in about 2 s. Because it imports the bind-mounted `/aria_engine`, it now runs the working tree: this ticket's engine change **and the other uncommitted engine edits** (`_build_context` focus overlay, `focus_overlay.py`, `agent_pool.py`, `chat_engine.py`), which were not reviewed or tested here beyond importing. `aria-engine` (up since 2026-12-01) still runs the old code.

**Not verified**

* No real chat turn was run (no model call, no database write): the engine and the page were only exercised with fakes.
* Reload against real saved conversations (only the synthetic payload); sessions written by `ChatEngine` (cron/agent logs) keep the grouped layout by design.
* Only Chromium; no other browser, no mobile layout.
* Thinking returned by a non-streaming fallback is still not shown live and replaces the streamed thinking in the stored row (unchanged behaviour), so that turn reloads in the grouped layout.
* The verification gate further down (isolated CI stack, `tests/e2e/test_chat_flow.py -k activity`) was not run; the hermetic DOM test stands in for it.

Review gates: S-100 gates rollout only. SRE: a non-streaming fallback after an incomplete call must replace live text even with zero resolved calls (`aria_engine/streaming.py:944–970,1354–1367`). PO: preserve distinct anonymous calls, never skip graph updates on a duplicate, and never label missing results complete. Require independent toggles and identical nodes, edges and status on reload. All three gates are resolved in the implementation (see above); the draft below was not updated.

## Problem and acceptance contract

For one user turn, show **one assistant bubble, one collapsible “Thinking & tools” section, one final answer and at most one independent execution graph**. Concatenate activity in event order, not into a flat string: `think A → tool x + result → tool y + result → think B → answer`. Keep adjacent token fragments together without inserting spaces; never run reasoning or tool output through answer Markdown. Keep cards individually expandable. No empty section on plain answers. Live and reloaded completed turns must agree, including when the answer is shorter than a tool preamble.

## Trace and root cause

* **Live:** `src/api/routers/engine_chat.py:493–520` delegates to the stream manager. `aria_engine/streaming.py:543,797–802,890–906,1045–1051,1187–1199,1223–1225,1437–1449` emits start, iteration, separate thinking/content deltas, identified calls/results and end. The engine resets content after tools, not thinking. `src/web/templates/engine_chat.html:2622–2667,2684–2739` creates a single hidden panel per message, always appends thinking there (`1197–1206`), inserts cards separately before the answer (`1311–1318`), and sends iteration boundaries only to the graph. Thus B moves ahead of x/y and preambles remain in `streamContent`. `2749–2757` ordinarily receives no corrected answer. This is not a missing WS result-field bug.
* **Reload:** `streaming.py:966–981,1024–1040,1140–1146,1208–1221,1341–1379` persists intermediate assistant rows, linked tool rows and a final aggregate with repeated calls, thinking and `metadata.exec_trace`. Direct streamed calls can have empty intermediate thinking. `engine_chat.html:3067–3074` actually calls `/api/engine/sessions/{sid}/messages?limit=200`, not the chat router. `src/api/routers/engine_sessions.py:70–81,285–324` and `aria_engine/session_manager.py:596–615` already expose linkage and metadata. `engine_chat.html:3079–3164` uses a session-wide result dictionary, skips tool rows, deduplicates even absent IDs and picks the longest text/thinking. `2869–2918,2942–2945` then renders all thinking before all cards. Length is neither chronology nor finality. Reused IDs can even show another turn's result.
* **Boundary loss:** final `accumulator.thinking` alone cannot recover where a tool occurred; splitting on whitespace or guessing from graph nodes is incorrect. Record offsets, not another copy of reasoning. Old rows without boundaries get a deterministic grouped fallback, not invented chronology.

## Dependencies and constraints

No prerequisite ticket, migration, new service or package. Reuse the existing JSON metadata DTO, `ThinkingDisplay`, `ToolVisualizer`, S-34 graph and Playwright harness. Ship the optional writer before or with the reader; older clients ignore the new key. Reverting the reader/writer needs no data cleanup.

| Constraint | S-102 boundary |
|---|---|
| Layering | Respect L0–L4 (`ARCHITECTURE.md:122–158`); engine records offsets in existing metadata, UI consumes existing API. No new DB access or upward imports. |
| `.env` | No reads, output, edits, embedded credentials or new variables. Use provisioned CI configuration. |
| `models.yaml` | Sole model configuration source; no model IDs, gateway changes or new defaults. |
| Docker first | Run the brain stack in isolated CI, not a local replacement server. |
| Memories-only Aria writes | Aria filesystem output stays under `aria_memories/`; no new runtime file writes. Developer source/test edits are not agent memory. |
| Immutable soul | No identity, soul, prompt or persona changes. |

## Exact implementation blocks

Replace each **Before** once with its **After**, using baseline line numbers. The Python offsets count Unicode code points, not JS UTF-16 units. The metadata describes only streamed reasoning; discard offsets if a fallback replaces it.

### 1. `aria_engine/streaming.py` — preserve boundaries and authoritative answer

**Before 706**
```python
            intermediate_assistant_count = 0
```
**After**
```python
            intermediate_assistant_count = 0
            activity_steps = []
            fallback_replaced_answer = False
```

**Before 928**
```python
                iteration_generated = f"{iteration_stream_content}{iteration_stream_thinking}"
```
**After**
```python
                activity_steps.append({
                    "end": len(accumulator.thinking),
                    "first_call": len(accumulator.tool_calls),
                })
                iteration_generated = f"{iteration_stream_content}{iteration_stream_thinking}"
```

**Before 1347**
```python
            assistant_msg_id = uuid.uuid4()
```
**After**
```python
            if activity_steps and activity_steps[-1]["end"] == len(accumulator.thinking):
                _trace_meta["activity_steps"] = activity_steps
            assistant_msg_id = uuid.uuid4()
```

**Before 969**
```python
                            accumulator.thinking = llm_response.thinking or accumulator.thinking
```
**After**
```python
                            fallback_replaced_answer = True
                            if llm_response.thinking:
                                activity_steps.clear()
                                accumulator.thinking = llm_response.thinking
```

**Before 1296**
```python
                    accumulator.thinking = summary_response.thinking or accumulator.thinking
```
**After**
```python
                    if summary_response.thinking:
                        activity_steps.clear()
                        accumulator.thinking = summary_response.thinking
```

**Before 1445–1448**
```python
                # Only set when the streamed text needed the JSON-envelope fix
                # (see unwrap_json_message_envelope) — tells the frontend to
                # replace the just-streamed bubble text with the clean version.
                "corrected_content": accumulator.content if _content_was_corrected else None,
```
**After**
```python
                "corrected_content": (
                    accumulator.content
                    if (_content_was_corrected or accumulator.tool_calls
                        or promise_repair_triggered or fallback_replaced_answer)
                    else None
                ),
```

### 2. `src/web/templates/engine_chat.html` — one activity container, lazy panels

**Before 2696–2700**
```js
        // Insert thinking panel (hidden until thinking tokens arrive)
        const thinkingPanel = window._thinkingDisplay.createPanel(streamingMessageId, '', false);
        thinkingPanel.style.display = 'none';
        const body = msgEl.querySelector('.message-body');
        body.insertBefore(thinkingPanel, body.querySelector('.message-content'));
```
**After**
```js
        msgEl._activity = { step: 0, calls: new Set(), panels: [] };
```

**Before 2622**
```js
    function handleWSMessage(msg) {
```
**After**
```js
    function activityFor(body) {
        let section = body.querySelector(':scope > details.chat-activity');
        if (!section) {
            section = document.createElement('details');
            section.className = 'chat-activity';
            const summary = document.createElement('summary');
            summary.textContent = 'Thinking & tools';
            section.appendChild(summary);
            body.insertBefore(section, body.querySelector(':scope > .message-content'));
        }
        return section;
    }

    function handleWSMessage(msg) {
```

**Before 2641–2644**
```js
                if (streamingMessageEl) {
                    const body = streamingMessageEl.querySelector('.message-body');
                    window._toolVisualizer.createToolCard(body, _tc);
                }
```
**After**
```js
                if (streamingMessageEl) {
                    const state = streamingMessageEl._activity;
                    const sourceId = msg.id || msg.tool_call_id;
                    if (!sourceId || !state.calls.has(sourceId)) {
                        if (sourceId) state.calls.add(sourceId);
                        const body = streamingMessageEl.querySelector('.message-body');
                        window._toolVisualizer.createToolCard(activityFor(body), _tc);
                    }
                }
```

**Before 2662–2663**
```js
            case 'iteration_start':
                window._execGraph.addLLMCall(msg.iteration || 1);
```
**After**
```js
            case 'iteration_start':
                if (streamingMessageEl) {
                    streamingMessageEl._activity.step++;
                    streamContent = '';
                    renderStreamContent();
                }
                window._execGraph.addLLMCall(msg.iteration || 1);
```

**Before 2725–2729**
```js
        const panel = document.getElementById(`thinking-${streamingMessageId}`);
        if (panel && panel.style.display === 'none') {
            panel.style.display = '';
        }
        window._thinkingDisplay.appendThinking(streamingMessageId, text);
```
**After**
```js
        if (!text) return;
        const state = streamingMessageEl._activity;
        const id = `${streamingMessageId}-${state.step}`;
        if (state.panels.at(-1) !== id) {
            const body = streamingMessageEl.querySelector('.message-body');
            activityFor(body).appendChild(window._thinkingDisplay.createPanel(id));
            state.panels.push(id);
        }
        window._thinkingDisplay.appendThinking(id, text);
```

**Before 2752**
```js
        if (msg && msg.corrected_content) {
```
**After**
```js
        if (typeof msg?.corrected_content === 'string') {
```

**Before 2760–2763**
```js
        if (streamingMessageId) {
            const responseTokens = msg?.tokens_output || 0;
            window._thinkingDisplay.finalize(streamingMessageId, responseTokens);
        }
```
**After**
```js
        const panels = streamingMessageEl?._activity?.panels || [];
        panels.forEach((id, i) => window._thinkingDisplay.finalize(
            id, i === panels.length - 1 ? msg?.tokens_output || 0 : 0
        ));
```

### 3. Same template — scope results to each exchange; use the last authoritative row

**Before 3080–3087**
```js
                const toolResultMap = {};
                messages.forEach(m => {
                    if (m.role === 'tool' && m.tool_call_id) {
                        toolResultMap[m.tool_call_id] = typeof m.content === 'string'
                            ? m.content
                            : JSON.stringify(m.content || '');
                    }
                });
```
**After**
```js
                let toolResultMap = new Map();
                let turnRows = [];
                for (const row of messages) {
                    if (row.role !== 'assistant' && row.role !== 'tool') {
                        toolResultMap = new Map();
                        continue;
                    }
                    if (row.role === 'tool' && row.tool_call_id) {
                        toolResultMap.set(row.tool_call_id, { content: row.content });
                    }
                    if (Array.isArray(row.tool_results)) {
                        for (const result of row.tool_results) {
                            if (result.tool_call_id) toolResultMap.set(result.tool_call_id, result);
                        }
                    }
                    if (row.role === 'assistant') turnRows.push({ row, results: toolResultMap });
                }
                const resultsByRow = new Map(turnRows.map(({ row, results }) => [row, results]));
```

**Before 3102**
```js
                            if (seenToolCallIds.has(tc.id)) return false;
```
**After**
```js
                            if (!tc.id) return true;
                            if (seenToolCallIds.has(tc.id)) return false;
```

**Before 3109–3116**
```js
                            // Merge content (keep non-empty, prefer the one with actual response)
                            if (content && content.length > (prev._content || '').length) {
                                prev._content = content;
                            }
                            // Merge thinking (keep longest)
                            if (m.thinking && (!prev.thinking || m.thinking.length > prev.thinking.length)) {
                                prev.thinking = m.thinking;
                            }
```
**After**
```js
                            const finalRow = !!(m.metadata?.exec_trace || m.metadata?.turn_state);
                            if (content || finalRow) prev._content = content;
                            if (m.metadata?.activity_steps) {
                                prev._steps = m.metadata.activity_steps;
                                prev.thinking = m.thinking || '';
                            } else if (m.thinking) {
                                const earlier = prev.thinking || '';
                                prev.thinking = m.thinking.startsWith(earlier)
                                    ? m.thinking : [earlier, m.thinking].filter(Boolean).join('\n\n');
                            }
```

**Before 3133–3135**
```js
                            if (!content && !dedupedTcs.length) continue;  // skip empty
                            mergedMessages.push({
                                role: 'assistant',
```
**After**
```js
                            if (!content && !dedupedTcs.length && !m.thinking && !m.metadata?.exec_trace) continue;
                            mergedMessages.push({
                                role: 'assistant',
                                _results: resultsByRow.get(m),
                                _steps: m.metadata?.activity_steps,
```

**Before 3156**
```js
                            _result: toolResultMap[tc.id] ?? null
```
**After**
```js
                            _result: m._results.get(tc.id)?.content ?? null,
                            _failed: m._results.get(tc.id)?.success === false
```

**Before 3161**
```js
                        tool_calls: toolCallsWithResults,
```
**After**
```js
                        tool_calls: toolCallsWithResults,
                        activitySteps: m._steps,
```

**Before 2907**
```js
                        <span class="tool-call-status complete">✓ complete</span>
```
**After**
```js
                        <span class="tool-call-status ${tc._failed ? 'error' : 'complete'}">${tc._failed ? '✗ error' : '✓ complete'}</span>
```

### 4. Same template — reassemble history before graph attachment

**Before 2949**
```js
        msg.querySelectorAll('pre code').forEach(block => {
```
**After**
```js
        if (role === 'assistant' && (thinkingHTML || toolCallsHTML)) {
            const body = msg.querySelector('.message-body');
            const section = activityFor(body);
            const legacy = body.querySelector(':scope > .thinking-panel');
            const cards = [...body.querySelectorAll(':scope > .tool-call-card')];
            const points = Array.from(opts.thinking || '');
            const steps = opts.activitySteps;
            const valid = Array.isArray(steps) && steps.length > 0
                && steps.every((s, i) => Number.isInteger(s?.end) && Number.isInteger(s.first_call)
                    && s.end >= (i ? steps[i - 1].end : 0) && s.end <= points.length
                    && s.first_call >= (i ? steps[i - 1].first_call : 0)
                    && s.first_call <= cards.length)
                && steps[0].first_call === 0 && steps.at(-1).end === points.length;
            if (valid) {
                legacy?.remove();
                steps.forEach((s, i) => {
                    const text = points.slice(i ? steps[i - 1].end : 0, s.end).join('');
                    if (text) {
                        const panel = legacy.cloneNode(true);
                        panel.querySelector('.thinking-content').textContent = text;
                        panel.querySelector('.thinking-token-count').textContent =
                            `${text.split(/\s+/).length} tokens`;
                        section.appendChild(panel);
                    }
                    section.append(...cards.slice(s.first_call, steps[i + 1]?.first_call ?? cards.length));
                });
            } else {
                if (legacy) section.appendChild(legacy);
                section.append(...cards);
            }
        }
        msg.querySelectorAll('pre code').forEach(block => {
```

**Graph invariant:** do not rewrite the message body, move the graph inside `details`, or derive graph nodes from rendered text. Keep `addToolCall`, `completeToolCall`, `addLLMCall`, `graphPath` and the single `addFinalResponse`/`attachToMessage` before cleanup (`2645–2664,2756–2757,2803–2815`). Preserve `_execTrace` forwarding (`3127–3141`), DB graph first (`3166–3211`), path rebuild and localStorage fallback (`3212–3235`). The fallback searches descendants for `.tool-call-card` and skips existing panels (`1720–1728`); nesting still satisfies it.

## Verification gate (implementation CI, not run for this ticket)

Use isolated, configured Docker CI with the test suite available in `aria-api` and the project Playwright/Chromium runner pointed at `aria-web` via `ARIA_WEB_URL`. Do not call a real model. Add focused tests named `test_activity_*` to `tests/test_streaming.py` and `tests/e2e/test_chat_flow.py`; the former is currently a placeholder. Mock the gateway, intercept the history request and inject a fake WebSocket before navigation to `/chat/<session_id>` (`src/web/app.py:550–558`). Use the repository's test fixtures, not private chat data.

```bash
docker compose -f stacks/brain/docker-compose.yml up -d --build aria-api aria-web
docker compose -f stacks/brain/docker-compose.yml exec -T aria-api pytest -q tests/test_streaming.py -k activity
pytest -q tests/e2e/test_chat_flow.py -k activity --browser chromium
git diff --check
```

Expected: both pytest invocations collect and pass the new tests, exit 0, no skipped activity cases, no browser errors, empty diff check. A missing runner/service is blocked verification, not a pass.

1. Emit A as `["a", "🌟"]`, long preamble, x success and y failure, second iteration B, final `OK`. Assert metadata `[{end:2, first_call:0}, {end:3, first_call:2}]`, unchanged trace, answer exactly `OK`, one section ordered A/x/y/B with both results, no duplicate calls after reload. Repeat with an empty corrected answer.
2. Reload with intermediate rows, tool results, aggregate and matching cached graph. Assert one graph **outside** activity, still expandable with the same tool nodes/edges and status; remove DB trace to test cached fallback. Verify context path, badges, Markdown/copy and toggles still work.
3. Exercise plain text, thinking only, tools only, repeated ID across two user turns, missing IDs, malformed/legacy offsets, literal HTML in reasoning, abort then fresh stream. Assert no cross-turn results, fabricated delimiters, duplicated graph, stale panels or interpreted markup.

## Autonomous implementation prompt

1. Work only S-102. Read `ARCHITECTURE.md:122–158`, `src/web/app.py:550–558`, `src/api/routers/engine_chat.py:493–520`, `src/api/routers/engine_sessions.py:70–81,285–324`, `aria_engine/session_manager.py:580–617`. Check the six constraints and compare baseline anchors before editing.
2. Read `aria_engine/streaming.py:703–738,797–805,884–990,1023–1051,1140–1226,1288–1379,1431–1456`. Implement block 1 without changing model inputs, tool execution, trace contents or schema.
3. Read `src/web/templates/engine_chat.html:1158–1363,1525–1610,1718–1759,2622–2855,2857–2955,3040–3236`. Apply blocks 2–4; keep live and historical UI paths on the same section and preserve graph hooks.
4. Read `tests/test_streaming.py:1–21`, `tests/e2e/test_chat_flow.py:1–45`, `Makefile:1–17`. Add the listed regressions, run the four checks, inspect the diff and report evidence, limitations and exact files changed. Do not change unrelated files or deploy.
