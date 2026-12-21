# E15-S297: Keep the chat agent filter independent of the selected session
**Status:** Implemented and browser-verified in isolation; not deployed. Docker acceptance remains open.

## What this changes for Aria
Opening a devops conversation no longer changes “All” to “devops” or hides other agents on the next sidebar refresh. An explicitly chosen filter stays chosen. New chats still use the chosen agent, or `main` for All. The opened conversation still restores its own title, owner labels and model. Older requests cannot replace a newer conversation. No tool, autonomy, model, soul or permission changes.

**Epic:** E15 — Chat UX | **Priority:** P1 | **Points:** 2 | **Phase:** 1

## Problem
Verified against the isolated clone's original source:
- `src/web/templates/engine_chat.html:1122` labels `agentSelector` “Filter sessions by agent”; its change handler is `filterSessions()`.
- `filterSessions()` reads that selection at line 2695 and filters agents at lines 2718–2720.
- `switchSession(sid)` at line 2743 writes the session's agent into this same selector at lines 2770–2774.
- `createSession()` at lines 3524–3535 also reads the selector to choose the new conversation's owner.
- Session detail and history requests have no navigation-generation check at lines 2764–2795 and 3589–3593. A late previous request can replace the selected session's title, model, owner labels or history.

## Root Cause
The sidebar filter and loaded-session owner are conflated: `agentSel.value = detail.agent_id` mutates a user-owned filter even though `currentAgentId = detail.agent_id || 'aria'` already tracks the conversation owner separately. A later `loadSessions()` applies the accidentally narrowed filter. `await fetch(...)` / `await resp.json()` also let older `switchSession` and `loadSession` continuations mutate the current view after navigation.

## Fix
All line references below describe the verified BEFORE source in `src/web/templates/engine_chat.html`. Apply these exact replacements, preserving all other behavior.

### State, line 1874
BEFORE:
```javascript
    let sessionId = '{{ session_id or "" }}';
```
AFTER:
```javascript
    let sessionId = '{{ session_id or "" }}';
    let sessionLoadVersion = 0;
```

### Start a session switch, lines 2743–2746
BEFORE:
```javascript
    async function switchSession(sid) {
        if (sid === sessionId) return;

        closeWsIntentional();
```
AFTER:
```javascript
    async function switchSession(sid) {
        if (sid === sessionId) return;

        const loadVersion = ++sessionLoadVersion;
        closeWsIntentional();
```

### Detail response and agent restoration, lines 2762–2775
BEFORE:
```javascript
        // Load session detail to restore agent + model + title
        try {
            const detailResp = await fetch(`/api/engine/sessions/${sid}`);
            if (detailResp.ok) {
                const detail = await detailResp.json();
                document.getElementById('chatTitle').textContent = detail.title || 'Untitled';
                // Track agent_id for message labels
                currentAgentId = detail.agent_id || 'aria';
                // Restore agent selector
                const agentSel = document.getElementById('agentSelector');
                if (detail.agent_id && agentSel.querySelector(`option[value="${detail.agent_id}"]`)) {
                    agentSel.value = detail.agent_id;
                }
                // Restore model selector
```
AFTER:
```javascript
        // Restore the conversation owner, model and title, not the sidebar filter.
        try {
            const detailResp = await fetch(`/api/engine/sessions/${sid}`);
            if (loadVersion !== sessionLoadVersion) return;
            if (detailResp.ok) {
                const detail = await detailResp.json();
                if (loadVersion !== sessionLoadVersion) return;
                document.getElementById('chatTitle').textContent = detail.title || 'Untitled';
                // Track agent_id for message labels
                currentAgentId = detail.agent_id || 'aria';
                // Restore model selector
```

### Detail failure and continuation, lines 2788–2796
BEFORE:
```javascript
        } catch(e) {
            console.warn('Failed to load session detail:', e);
            const item = document.querySelector(`.session-item[data-id="${sid}"]`);
            document.getElementById('chatTitle').textContent = (item && item.dataset.title) || 'Chat';
        }

        await loadSession(sid);
        graphPath._load();  // restore persisted graph path for this session
```
AFTER:
```javascript
        } catch(e) {
            if (loadVersion !== sessionLoadVersion) return;
            console.warn('Failed to load session detail:', e);
            const item = document.querySelector(`.session-item[data-id="${sid}"]`);
            document.getElementById('chatTitle').textContent = (item && item.dataset.title) || 'Chat';
        }

        if (loadVersion !== sessionLoadVersion) return;
        await loadSession(sid);
        if (loadVersion === sessionLoadVersion) {
            graphPath._load();  // restore persisted graph path for this session
        }
```

### Invalidate when opening an empty chat, lines 2798–2799
BEFORE:
```javascript
    async function createNewSession() {
        closeWsIntentional();
```
AFTER:
```javascript
    async function createNewSession() {
        ++sessionLoadVersion;
        closeWsIntentional();
```

### Capture history generation, lines 3558–3559
BEFORE:
```javascript
    async function loadSession(sid) {
        // Determine session type from allSessions cache (avoid extra fetch)
```
AFTER:
```javascript
    async function loadSession(sid) {
        const loadVersion = sessionLoadVersion;
        // Determine session type from allSessions cache (avoid extra fetch)
```

### History response, lines 3589–3592
BEFORE:
```javascript
            const resp = await fetch(`/api/engine/sessions/${sid}/messages?limit=${HISTORY_ROWS}`);
            if (resp.ok) {
                const data = await resp.json();
                // engine_sessions returns list directly, engine_chat wraps in {messages:[]}
```
AFTER:
```javascript
            const resp = await fetch(`/api/engine/sessions/${sid}/messages?limit=${HISTORY_ROWS}`);
            if (loadVersion !== sessionLoadVersion) return;
            if (resp.ok) {
                const data = await resp.json();
                if (loadVersion !== sessionLoadVersion) return;
                // engine_sessions returns list directly, engine_chat wraps in {messages:[]}
```

### History failure, lines 3801–3803
BEFORE:
```javascript
        } catch(e) {
            console.error('Failed to load session:', e);
            if (!isReadOnlySession) {
```
AFTER:
```javascript
        } catch(e) {
            if (loadVersion !== sessionLoadVersion) return;
            console.error('Failed to load session:', e);
            if (!isReadOnlySession) {
```

The generation, rather than only the session ID, also distinguishes A→B→A navigation. It is page-local state, not persistent storage. Do not change `createSession()`'s existing selected-agent/default-main contract.

Add `tests/unit/test_chat_agent_filter.py` (BEFORE: absent), using the existing real Chromium/Jinja/static-file harness and the module-owned browser fixture from `tests/unit/test_chat_phone_layout.py`. Stub every network route and WebSocket; never contact services. Cover All and explicit devops filters through session selection and refresh, new-session POST ownership (`main`/`devops`), restored owner/model, stale successful/HTTP-error/network-error details, stale history, pending navigation cancelled by New Chat, and A→B→A. No dependencies added.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 0 | Aria stays autonomous | ✅ | Presentation-only; no tools, permissions or decisions withdrawn. |
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | Existing browser API routes unchanged; no new DB access or cross-layer coupling. |
| 2 | .env for secrets (zero in code) | ✅ | No secrets or .env reads; scrubbed test environment and fake origin. |
| 3 | models.yaml single source of truth | ✅ | Restore API-provided model unchanged; fixture model names are test-only. |
| 4 | Docker-first testing | Yes; pending | Compose acceptance remains open. The original implementer was restricted to isolated host/browser tests and did not run Docker. |
| 5 | aria_memories only writable path | ❌ | Runtime memory untouched; only authorized ticket, source and test files in the remote-free clone are written. |
| 6 | No soul modification | ✅ | No soul, identity or prompt edits. |
| 7 | Open source and free, commercial use possible | ✅ | Reuse existing open-source tooling; no dependency or license changes. |
| 8 | Modular, one source of truth, nothing hardcoded | ✅ | Filter stays in its control, owner stays in currentAgentId; integrated E15-S299 revision guards invalidate obsolete work. |
| 9 | Every store states retention and clean-up | ❌ | No new store. Generation lives only until page unload; existing history/graph storage unchanged. |
| 10 | Every model call through LiteLLM proxy | ❌ | No model calls, including no production Aria chat or query. |

## Dependencies
None. E15-S297 is independently implementable. Parent integrates other E15 tickets; this ticket must not edit the index, board, changelog, lessons or phone-layout test module.

## Verification
Use a remote-free isolated clone and an appropriate test interpreter. The
portable commands below are adapted from the historical run, not verbatim
execution evidence.
```bash
# Original template, after adding the dedicated behavioral regression:
env -i HOME="$HOME" PATH="$PATH" PYTHONPATH="$PWD/src/api:$PWD" \
  python \
  -m pytest -o addopts= tests/unit/test_chat_agent_filter.py -q -rs
# EXPECTED BEFORE: nonzero exit; filter and obsolete-response assertions fail in real Chromium.
# Run the same command after applying the fix.
# EXPECTED AFTER: 8 passed; zero browser skips.

env -i HOME="$HOME" PATH="$PATH" PYTHONPATH="$PWD/src/api:$PWD" \
  python \
  -m pytest -o addopts= tests/unit/test_chat_agent_filter.py tests/unit/test_chat_phone_layout.py tests/test_chat_activity_dom.py -q -rs
# EXPECTED: 14 passed; zero browser skips.

git diff --check
# EXPECTED: exit 0, no output.
```

Acceptance: All remains All after opening devops and refreshing; explicit devops remains selected. Selecting a different filter while detail is pending also persists. The correct conversation's title, model, owner labels and history load. New Chat still creates the selected agent, defaulting to `main` for All. Late old-session success/failure/history results cannot overwrite a newer session or a fresh composer.

### Execution evidence
- In the historical isolated host/browser run before the source fix, the
  dedicated regression produced seven failures and one pass. After the fix it
  produced eight passes; the combined selection produced `14 passed in 5.02s`,
  with no skips. These results do not validate the current release SHA.
- The same scrubbed environment with `python -m ruff check tests/unit/test_chat_agent_filter.py --output-format concise` produced `All checks passed!`.
- Runtime `ast.parse` accepted the new test file. The rendered page's inline scripts passed `node --check` over stdin. All eight BEFORE/AFTER blocks above were checked verbatim against the original template at ticket commit `b7a31f6` and the corrected source.
- No dependencies were installed by this ticket. The parent-provided isolated test environment supplied Playwright/Chromium. No Docker, production service calls, model calls, runtime-memory or .env reads, push or deploy occurred. Full-suite/container-version integration is not claimed.

## Prompt for Agent
Implement only E15-S297 autonomously in the specified isolated, remote-free clone on `sprint/s297-filter`.
1. Read `prompts/sprint/ticket-format.md`, `execution-and-deploy.md`, `working-with-aria.md` fully. Read this ticket; `src/web/templates/engine_chat.html:1867–1910,2040–2072,2233–2275,2690–2835,3490–3810`; `tests/test_chat_activity_dom.py` and `tests/unit/test_chat_phone_layout.py` fully. Load the Python fact-grounded coding skill before editing Python tests.
2. Earlier observations do not establish a UI loop. Do not query or message production Aria, read runtime memory or .env files, invoke models, run Docker, install dependencies, edit the live tree, push or deploy.
3. Add the separate regression file using the existing browser fixture without leaking an event loop; run the first verification command BEFORE the source fix and record actual failure evidence. The parent provides the isolated browser-test environment and Chromium.
4. Apply exactly the source replacements above, preserving selected-agent new-session behavior, tools, autonomy, models and soul. Evaluate constraints 0–10 as documented; no new stores or dependencies. Keep all manual edits in apply_patch.
5. Run both verification commands and `git diff --check`. Report failures/skips honestly and resolve introduced regressions. Use `node --check` if checking extracted JavaScript syntax.
6. Commit only this ticket, source and dedicated test file, with trailer `Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>`. Return commit hashes, source root-cause references, exact commands/results and remaining limitations to the parent. Stop after this ticket.
