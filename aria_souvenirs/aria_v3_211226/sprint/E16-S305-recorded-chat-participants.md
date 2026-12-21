# E16-S305: Preserve recorded participants when rendering conversation history
**Epic:** E16 - Conversations and actors | **Priority:** P1 | **Points:** 3 | **Phase:** 1
**Status:** Implemented and offline Chromium verified in isolation; not deployed. Baseline: `5b72b06`.

## Implementation evidence

All seven replacements below are applied, with an additional directly coupled
repair: participant boundaries reset tool-call deduplication and the result map.
Without that reset two participants reusing a provider's `call_1` identifier
can lose the second tool card or display the wrong result. The final six browser
cases cover distinct assistant/swarm contributors, same-agent and legacy merges,
unknown/known boundaries, literal markup labels and participant-local tool IDs.
The baseline browser run reproduced four failing identity/merge cases before
the repair. No model or live API was contacted.

## What this changes for Aria

Opening collaboration history will retain the recorded local participant on each
message. Different participants' adjacent assistant messages will not collapse
into one answer. Ordinary single-participant tool-loop merging and user/starter
labels remain. This is presentation of recorded IDs, not authentication, a new
external-actor adapter, or a new constraint on Aria.

## Problem

`aria_engine/swarm.py:840-862` and `aria_engine/roundtable.py:794-815` persist each
participant in message metadata. `aria_engine/session_manager.py:697-698`
exports it as `agent_id`; `src/api/routers/engine_sessions.py:80-96,330-367`
retains that field in the response.

The chat discards it while merging history at
`src/web/templates/engine_chat.html:3731-3810`. Its message label at
`engine_chat.html:3438-3443` uses only `currentAgentId`.

An offline Chromium reproduction with the real rendered template returned:

| Stored input | Rendered labels | Rendered content |
|---|---|---|
| Two `swarm-0` rows, IDs `devops` and `analyst` | `Aria`, `Aria` | Both contributions |
| Two adjacent `assistant` rows, those same distinct IDs | `Aria` | Only the second contribution |

No page errors occurred. The second case is a reader regression case supported
by the response schema, not a claim that today's swarm producer uses assistant
roles. Current swarm and roundtable use their own role strings.

The seven replacements below were checked against the exact template and
rendered in memory only. Five offline browser cases passed: both distinct-role
cases, same-agent merging, legacy missing IDs and literal markup in an ID.
No implementation source or test file was changed by that proposal check.

## Root Cause

The merge key checks assistant adjacency and closed-turn state, not the recorded
participant. The intermediate render object and `options` omit `agent_id`.
`createMessageElement` can therefore show only the session-level fallback.

## Fix

All replacements below are in `src/web/templates/engine_chat.html` at `5b72b06`.
Do not change API identity, session ownership, filter selection or persistence.

### Preserve participant boundaries, lines 3731-3732 and 3769-3773

BEFORE:
```js
                    const m = messages[i];
                    if (m.role === 'tool') {
```
AFTER:
```js
                    const m = messages[i];
                    const agentId = typeof m.agent_id === 'string' ? m.agent_id.trim() || null : null;
                    if (m.role === 'tool') {
```

BEFORE:
```js
                        if (!prev || prev.role !== 'assistant' || prev._closed) {
```
AFTER:
```js
                        if (!prev || prev.role !== 'assistant' || prev._closed || prev._agentId !== agentId) {
```

BEFORE:
```js
                            prev = { role: 'assistant', _content: '', _toolCalls: [], _results: toolResultMap, _execTrace: null };
```
AFTER:
```js
                            prev = { role: 'assistant', _agentId: agentId, _content: '', _toolCalls: [], _results: toolResultMap, _execTrace: null };
```

BEFORE:
```js
                        mergedMessages.push({ role: m.role, _content: content, model: m.model, created_at: m.created_at });
```
AFTER:
```js
                        mergedMessages.push({ role: m.role, _agentId: agentId, _content: content, model: m.model, created_at: m.created_at });
```

### Pass the recorded ID to the renderer, lines 3823-3825

BEFORE:
```js
                    const options = {
                        thinking: m.thinking,
```
AFTER:
```js
                    const options = {
                        agent_id: m._agentId,
                        thinking: m.thinking,
```

The existing E15-S299 render fingerprint includes `options`, so a changed ID will
also invalidate a reused row; no second fingerprint mechanism is needed.

### Use the recorded local-agent label safely, lines 3438-3443 and 3535

BEFORE:
```js
        const displayRole = role === 'user'
            ? userDisplayName
            : (currentAgentId && currentAgentId !== 'aria'
                ? `Aria · ${currentAgentId}`
                : 'Aria');
```
AFTER:
```js
        const recordedAgentId = typeof opts.agent_id === 'string' ? opts.agent_id.trim() : '';
        const displayAgentId = recordedAgentId || currentAgentId;
        const displayRole = role === 'user'
            ? userDisplayName
            : (displayAgentId && displayAgentId !== 'aria'
                ? `Aria · ${displayAgentId}`
                : 'Aria');
```

BEFORE:
```js
                    <span class="message-role">${displayRole}</span>
```
AFTER:
```js
                    <span class="message-role">${escapeHtml(displayRole)}</span>
```

Missing IDs keep the existing session-level display fallback, not a fabricated
historical identity. A known/unknown boundary is conservatively not merged.
The label is not a verified-identity badge. Independent external actors need
E16-S306's separate contract; do not make a Copilot ID an Aria focus or authority.

### Regression tests

New file `tests/unit/test_chat_participants.py`; BEFORE: absent. AFTER:
```python
import pytest

from tests.test_chat_activity_dom import open_chat, page as page


@pytest.mark.parametrize("role", ["assistant", "swarm-0"])
def test_recorded_participants_keep_their_own_contributions(page, role):
    errors = open_chat(page, [
        {"role": role, "agent_id": "devops", "content": "Operations view"},
        {"role": role, "agent_id": "analyst", "content": "Data view"},
    ])
    assert page.locator("#chatMessages .message-role").all_text_contents() == [
        "Aria · devops", "Aria · analyst",
    ]
    assert [text.strip() for text in page.locator(
        "#chatMessages .message-content"
    ).all_text_contents()] == ["Operations view", "Data view"]
    assert errors == []


def test_same_participant_keeps_existing_assistant_merge(page):
    errors = open_chat(page, [
        {"role": "assistant", "agent_id": "devops", "content": "Interim"},
        {"role": "assistant", "agent_id": "devops", "content": "Final"},
    ])
    assert page.locator("#chatMessages .message-content").all_text_contents() == ["Final\n"]
    assert page.locator("#chatMessages .message-role").all_text_contents() == ["Aria · devops"]
    assert errors == []
```

Also cover an absent-ID legacy pair and a recorded ID containing markup: keep
the current legacy merge and display literal text without inserting elements.
Use the existing same-turn tool/graph tests to ensure no tool results disappear.

## Constraints

| # | Constraint | Applies | Notes |
|---|---|---|---|
| 0 | Autonomy/additive change | ✅ | Retains contributions; no tool, choice or authority removed. |
| 1 | Five-layer architecture | ✅ | Existing response field only; no new DB access. |
| 2 | Secrets in .env | ✅ | No secrets or environment changes. |
| 3 | models.yaml | ❌ | No model change. |
| 4 | Docker-first | ✅ | Host/browser and service-lock checks first; local Compose acceptance remains a deployment gate. |
| 5 | aria_memories writable path | ✅ | No new agent filesystem writes. |
| 6 | Soul immutable | ✅ | No identity or soul edits. |
| 7 | Free/open/commercial | ✅ | Existing browser and test libraries only. |
| 8 | Single source/modularity | ✅ | Render API-provided participant; no copied agent catalog. |
| 9 | Retention/cleanup | ❌ | No new store or localStorage key; derived render state ends on navigation/unload. Existing row retention unchanged. |
| 10 | LiteLLM gateway | ❌ | No model call. |

## Dependencies

E15-S299's integrated renderer (`5b72b06`) must be present: the `options` and
fingerprint blocks above use it. E16-S303 and E16-S304 are independent. E16-S306 blocks
external-actor integration, not this correction for existing recorded agents.

## Verification

Use the repository's existing test environment with Chromium installed; never
use a live conversation as a regression fixture.
```bash
PYTHONPATH="$PWD/src/api:$PWD" LITELLM_LOCAL_MODEL_COST_MAP=True \
  python -m pytest tests/unit/test_chat_participants.py \
  tests/test_chat_activity_dom.py tests/unit/test_chat_agent_filter.py \
  tests/unit/test_chat_running_activity.py -q --tb=short
# EXPECTED after implementation: exit 0, no failures or browser skips.
# The two parametrized distinct-participant cases fail against 5b72b06.
git diff --check
# EXPECTED: exit 0, no output.
```

## Prompt for Agent

Read this ticket, the sprint execution module, `engine_chat.html:3424-3553,3670-3900`,
`session_manager.py:621-702`, `engine_sessions.py:80-96,330-367`,
and `tests/test_chat_activity_dom.py:1-160,260-345`. In a remote-free clone:
1. Establish the two baseline browser failures using the existing harness.
2. Apply the exact replacements above and focused regression cases, including
   legacy and literal-text cases. Preserve user/starter labels, tool chronology,
   graph restoration, scroll and refresh guards.
3. Run Verification; obey all constraints 0-10. Do not change auth, actor
   registration, API scope, session ownership, soul, models or memory retention.
4. Commit evidence with the Copilot trailer. Do not deploy or contact Aria.
