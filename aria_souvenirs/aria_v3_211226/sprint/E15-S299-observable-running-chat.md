# E15-S299: Make running chat observable without inventing live steps
**Epic:** E15 — Chat UX | **Priority:** P1 | **Points:** 5 | **Phase:** implementation
**Status:** Implemented and browser-verified in isolation; not deployed. Docker acceptance remains open.

## What this changes for Aria
Her running work can be discovered in the chat list and its open conversation explains why its persisted transcript may still be empty. Once the turn finishes, the stored transcript is refreshed. Her tools, prompts, quotas, models and autonomy stay the same; nothing is withdrawn.

## Problem
At baseline `70eb621`, `src/web/templates/engine_chat.html:2301-2309` stops polling when the list has no known running turn, so a later run need not appear. Lines 2250-2290 only reload the sidebar. Lines 3558-3599 fetch a transcript once; a running work log can consequently remain blank after completion. `tests/unit/test_chat_phone_layout.py:153-174` proves zero-message running sessions are intentionally listable. An Execution Graph count alone does not establish a bad loop.

## Root Cause
`watchRunningSessions` starts `pollWhenVisible(loadSessions, ...)` only when `allSessions.some(...turn_running...)`; it stops otherwise. `loadSession` appends messages but has no completion-driven reload or stale-request check. `aria_engine/streaming.py:978-981,1420-1424,1439-1460` records iteration boundaries and commits the final assistant row at the end; this is not a live event subscription. `engine_chat.html:3385-3400,3448-3465` already interleaves valid `activity_steps` and falls back to grouped output without valid boundaries; `tests/test_chat_activity_dom.py:314-345` tests both. `aria_engine/chat_engine.py:621,936-947` retains the last nonempty thinking for the non-stream path and stores it in the final row; it does not persist streaming-style boundaries. E15-S302 addresses that distinct backend limitation. Older rows without boundaries cannot be reliably reordered. A timeout or disconnect alone does not establish a loop.

## Fix
The following exact replacements are relative to the baseline cited above. All changes are in `src/web/templates/engine_chat.html`.

### State and initial poll (lines 1883-1884, 2058-2059)
BEFORE:
```js
    let isStreaming = false;
    let streamingMessageEl = null;
```
AFTER:
```js
    let isStreaming = false;
    let sessionEpoch = 0;
    let chatRevision = 0;
    let historyRequest = 0;
    let historySnapshot = null;
    let initialHistoryRequest = 0;
    let listRequest = 0;
    let observedRunningSession = '';
    let runRevision = 0;
    let pendingTranscriptRefresh = '';
    let refreshingTranscript = false;
    let streamingMessageEl = null;
```
BEFORE:
```js
        await loadSessions();  // await so allSessions is populated before auto-select
```
AFTER:
```js
        watchRunningSessions();
        await loadSessions();  // await so allSessions is populated before auto-select
```

### Sidebar and completion refresh (lines 2250, 2262, 2287-2309)
BEFORE:
```js
    async function loadSessions() {
        const loading = document.getElementById('sessionListLoading');
```
AFTER:
```js
    async function loadSessions() {
        const request = ++listRequest;
        const loading = document.getElementById('sessionListLoading');
```
BEFORE:
```js
            const liveData = await liveResp.json();
            hiddenByApi = showAgent ? 0 : (typeof liveData.hidden_count === 'number' ? liveData.hidden_count : null);
            const archivedData = archivedResp.ok ? await archivedResp.json() : { sessions: [] };
```
AFTER:
```js
            if (!liveResp.ok) throw new Error(`Sessions load returned ${liveResp.status}`);
            const liveData = await liveResp.json();
            const archivedData = archivedResp.ok ? await archivedResp.json() : { sessions: [] };
```
BEFORE:
```js
            const merged = [...liveSessions, ...archivedSessions];
```
AFTER:
```js
            if (request !== listRequest) return;
            hiddenByApi = showAgent ? 0 : (typeof liveData.hidden_count === 'number' ? liveData.hidden_count : null);
            const merged = [...liveSessions, ...archivedSessions];
```
BEFORE:
```js
            allSessions = Array.from(deduped.values());
            subSessionsAsked.clear();
            filterSessions();
            watchRunningSessions();
```
AFTER:
```js
            allSessions = Array.from(deduped.values());
            subSessionsAsked.clear();
            filterSessions();
            const selected = allSessions.find(s => s.id === sessionId);
            if (selected?.turn_running === true) {
                if (observedRunningSession !== sessionId) runRevision++;
                observedRunningSession = sessionId;
                if (pendingTranscriptRefresh === sessionId) pendingTranscriptRefresh = '';
            } else if (selected?.turn_running === false && observedRunningSession === sessionId) {
                observedRunningSession = '';
                if (!isStreaming && !streamingMessageEl) pendingTranscriptRefresh = sessionId;
            }
            showRunningNotice();
            refreshFinishedTranscript();
```
BEFORE:
```js
    // A turn ends without an event on this page: while a listed session is running, the list is read again.
    const RUNNING_SESSIONS_POLL_MS = 20000;
    let runningSessionsPoll = null;

    function watchRunningSessions() {
        const running = allSessions.some(s => s.turn_running === true);
        if (running && !runningSessionsPoll) {
            runningSessionsPoll = pollWhenVisible(loadSessions, RUNNING_SESSIONS_POLL_MS);
        } else if (!running && runningSessionsPoll) {
            stopPolling(runningSessionsPoll);
            runningSessionsPoll = null;
        }
    }
```
AFTER:
```js
    // Discover new runs as well as their completion, with the shared visibility-aware poller.
    const RUNNING_SESSIONS_POLL_MS = 20000;
    let runningSessionsPoll = null;
    let pollingSessions = false;

    function watchRunningSessions() {
        if (!runningSessionsPoll) runningSessionsPoll = pollWhenVisible(async () => {
            if (pollingSessions) return;
            pollingSessions = true;
            try {
                await loadSessions();
            } finally {
                pollingSessions = false;
            }
        }, RUNNING_SESSIONS_POLL_MS);
    }

    function showRunningNotice() {
        const messages = document.getElementById('chatMessages');
        let notice = document.getElementById('runningTurnNotice');
        if (!notice) {
            notice = document.createElement('div');
            notice.id = 'runningTurnNotice';
            notice.setAttribute('role', 'status');
            notice.style.cssText = 'padding:6px 16px;color:var(--text-muted,#888);font-size:11px;text-align:center;border-bottom:1px solid var(--border-color,#333);';
            messages.parentNode.insertBefore(notice, messages);
        }
        notice.textContent = 'Turn running — live steps from other sessions are not available here. Stored messages may appear when the turn ends.';
        notice.hidden = !allSessions.some(s => s.id === sessionId && s.turn_running === true);
    }

    async function refreshFinishedTranscript() {
        const sid = pendingTranscriptRefresh;
        if (!sid || sid !== sessionId || refreshingTranscript || initialHistoryRequest || isStreaming || streamingMessageEl) return;
        refreshingTranscript = true;
        try {
            if (await loadSession(sid, { refresh: true }) && pendingTranscriptRefresh === sid) pendingTranscriptRefresh = '';
        } finally {
            refreshingTranscript = false;
        }
    }
```
BEFORE:
```js
        } catch(e) {
            console.error('Failed to load sessions:', e);
```
AFTER:
```js
        } catch(e) {
            if (request !== listRequest) return;
            console.error('Failed to load sessions:', e);
```

### Invalidate stale asynchronous work (lines 2746-2748, 2764-2766, 2791-2794, 2800, 3145-3146, 3487-3488)
BEFORE:
```js
        closeWsIntentional();

        sessionId = sid;
```
AFTER:
```js
        closeWsIntentional();

        sessionEpoch++;
        isStreaming = false;
        streamingMessageEl = null;
        streamingMessageId = '';
        streamContent = '';
        streamThinking = '';
        pendingMessage = null;
        chatRevision++;
        historySnapshot = null;
        initialHistoryRequest = 0;
        pendingTranscriptRefresh = '';
        sessionId = sid;
        observedRunningSession = allSessions.some(s => s.id === sid && s.turn_running === true) ? sid : '';
        const revision = chatRevision;
        showRunningNotice();
```
BEFORE:
```js
            if (detailResp.ok) {
                const detail = await detailResp.json();
```
AFTER:
```js
            if (sid !== sessionId || revision !== chatRevision) return;
            if (detailResp.ok) {
                const detail = await detailResp.json();
                if (sid !== sessionId || revision !== chatRevision) return;
```
BEFORE:
```js
        } catch(e) {
            console.warn('Failed to load session detail:', e);
```
AFTER:
```js
        } catch(e) {
            if (sid !== sessionId || revision !== chatRevision) return;
            console.warn('Failed to load session detail:', e);
```
BEFORE:
```js
        await loadSession(sid);
        graphPath._load();  // restore persisted graph path for this session
```
AFTER:
```js
        await loadSession(sid);
        if (sid === sessionId && revision === chatRevision) graphPath._load();  // restore persisted graph path for this session
```
BEFORE:
```js
        closeWsIntentional();
        sessionId = '';
        currentAgentId = 'aria';  // reset for new session
```
AFTER:
```js
        closeWsIntentional();
        sessionEpoch++;
        chatRevision++;
        historySnapshot = null;
        initialHistoryRequest = 0;
        pendingTranscriptRefresh = '';
        observedRunningSession = '';
        sessionId = '';
        showRunningNotice();
        currentAgentId = 'aria';  // reset for new session
```
BEFORE:
```js
    function startStreamingMessage() {
        isStreaming = true;
```
AFTER:
```js
    function startStreamingMessage() {
        chatRevision++;
        pendingTranscriptRefresh = '';
        isStreaming = true;
```
BEFORE:
```js
        if (!text || isStreaming) return;

        // Feed user input to graph path context tracker
```
AFTER:
```js
        if (!text || isStreaming) return;
        chatRevision++;
        pendingTranscriptRefresh = '';

        // Feed user input to graph path context tracker
```

### Ignore old socket work after switching (lines 3011-3087)
BEFORE:
```js
    async function connectWS() {
        if (ws && ws.readyState <= 1) return;
        if (!sessionId) return;
```
AFTER:
```js
    async function connectWS() {
        if (ws && ws.readyState <= 1) return;
        if (!sessionId) return;
        const targetSession = sessionId;
        const epoch = sessionEpoch;
```
BEFORE:
```js
        } catch (e) {
            console.debug('Could not issue WebSocket token:', e);
        }
        if (!token) {
```
AFTER:
```js
        } catch (e) {
            console.debug('Could not issue WebSocket token:', e);
        }
        if (sessionId !== targetSession || sessionEpoch !== epoch || (ws && ws.readyState <= 1)) return;
        if (!token) {
```
BEFORE:
```js
        ws = new WebSocket(url);

        ws.onopen = () => {
```
AFTER:
```js
        ws = new WebSocket(url);
        const socket = ws;

        ws.onopen = () => {
            if (ws !== socket) return;
```
BEFORE:
```js
        ws.onmessage = (event) => {
            const msg = JSON.parse(event.data);
```
AFTER:
```js
        ws.onmessage = (event) => {
            if (ws !== socket) return;
            const msg = JSON.parse(event.data);
```
BEFORE:
```js
        ws.onclose = (e) => {
            console.log('WebSocket closed:', e.code, e.reason);
```
AFTER:
```js
        ws.onclose = (e) => {
            if (ws !== socket) return;
            console.log('WebSocket closed:', e.code, e.reason);
```
BEFORE:
```js
        ws.onerror = (e) => {
            console.error('WebSocket error:', e);
```
AFTER:
```js
        ws.onerror = (e) => {
            if (ws !== socket) return;
            console.error('WebSocket error:', e);
```

### Safe transcript refresh (lines 3558-3559, 3595-3600, 3779-3780, 3800-3801)
BEFORE:
```js
    async function loadSession(sid) {
        // Determine session type from allSessions cache (avoid extra fetch)
```
AFTER:
```js
    async function loadSession(sid, { refresh = false } = {}) {
        const request = ++historyRequest;
        const revision = chatRevision;
        const run = runRevision;
        if (sid !== sessionId) return false;
        if (!refresh) initialHistoryRequest = request;
        showRunningNotice();
        // Determine session type from allSessions cache (avoid extra fetch)
```
BEFORE:
```js
                const messages = Array.isArray(data) ? data : (data.messages || []);
                if (messages.length) {
```
AFTER:
```js
                const messages = Array.isArray(data) ? data : (data.messages || []);
                if (sid !== sessionId || request !== historyRequest || revision !== chatRevision || isStreaming || streamingMessageEl
                    || (refresh && (run !== runRevision || pendingTranscriptRefresh !== sid))) return false;
                const snapshot = JSON.stringify(messages);
                if (refresh && historySnapshot === snapshot) return true;
                const container = document.getElementById('chatMessages');
                const oldScrollTop = container.scrollTop;
                if (refresh) container.querySelectorAll('.message').forEach(el => el.remove());
                if (messages.length) {
```
BEFORE:
```js
                RecallSources.ofHistory(sid, answers, messages.length >= HISTORY_ROWS ? messages[0].created_at : null);
```
AFTER:
```js
                if (refresh) container.scrollTop = oldScrollTop;
                historySnapshot = snapshot;
                RecallSources.ofHistory(sid, answers, messages.length >= HISTORY_ROWS ? messages[0].created_at : null);
```
BEFORE:
```js
            // Only open a live WebSocket for writable interactive sessions.
```
AFTER:
```js
            if (sid !== sessionId || request !== historyRequest || revision !== chatRevision) return false;
            if (refresh) return resp.ok;
            // Only open a live WebSocket for writable interactive sessions.
```
BEFORE:
```js
        } catch(e) {
            console.error('Failed to load session:', e);
```
AFTER:
```js
        } catch(e) {
            if (sid !== sessionId || request !== historyRequest || revision !== chatRevision) return false;
            console.error('Failed to load session:', e);
            if (refresh) return false;
```
BEFORE:
```js
                connectWS();
            }
        }
    }

    // ── Input handling ──────────────────────────────────────────
```
AFTER:
```js
                connectWS();
            }
        } finally {
            if (initialHistoryRequest === request) initialHistoryRequest = 0;
        }
    }

    // ── Input handling ──────────────────────────────────────────
```
Add focused Playwright behavioral tests in `tests/unit/test_chat_running_activity.py` for discovery, pending notice, completion, unchanged history, scroll preservation, switching and active streaming. Run them against the baseline before implementing, then against the fix. Do not change chronological rendering or engine storage. Follow up separately on a retained, authorized live activity feed and on loop indicators only after distinguishing normal multi-call work from demonstrated failure; neither is implemented by this ticket.

## Constraints
| # | Constraint | Applies | Notes |
|---|---|---|---|
| 0 | Autonomy | ✅ | Additive observation; no veto or withdrawal. |
| 1 | Architecture | ✅ | Existing sessions API only, no bypass. |
| 2 | Secrets | ✅ | No secrets or environment reads. |
| 3 | models.yaml | ❌ | No model selection or catalog change. |
| 4 | Docker-first | Yes; pending | Compose acceptance remains open. The original implementer was restricted to isolated host/browser tests and did not run Docker. |
| 5 | Writable path | ❌ | No runtime writes or new store. |
| 6 | Soul | ✅ | No soul changes. |
| 7 | Open source | ✅ | Existing dependencies only. |
| 8 | Modular / no hardcoding | ✅ | Existing polling helper and API; no agent/model catalog. |
| 9 | Retention | ❌ | No store introduced. |
| 10 | LiteLLM | ❌ | No model calls introduced. |

## Dependencies
None blocking. E15-S302 (separate backend ticket) is a prerequisite for ordered non-stream history going forward; it does not restore missing legacy boundaries. Rich live activity and evidence-based loop indicators are separate follow-ups, not prerequisites.

## Verification
This portable command is adapted from the historical isolated run, not a
verbatim execution record. Select the appropriate test interpreter in the
isolated environment.
```bash
env -i HOME="$HOME" PATH="$PATH" PYTHONPATH="$PWD/src/api:$PWD" python -m pytest tests/unit/test_chat_running_activity.py tests/test_chat_activity_dom.py -q
# EXPECTED: all tests pass, no browser skips when Chromium is installed.
git diff --check
# EXPECTED: no output, exit 0.
```

## Prompt for Agent
Work only in the isolated remote-free clone on `sprint/s299-activity`; do not query production, use Docker, read `.env` or runtime memories, push, deploy, edit soul, add dependencies, or change engine events, stores, loop caps or catalogs. Read `src/web/templates/engine_chat.html` lines 1870-1905, 2045-2070, 2250-2310, 2743-2805, 3140-3155, 3318-3330, 3448-3465, 3485-3500, 3556-3810; `aria_engine/streaming.py` lines 970-982 and 1415-1460; and `tests/test_chat_activity_dom.py` lines 1-160 and 275-345. Apply the exact replacements above. Add behavioral browser tests in the separate file named above, establish their baseline failure, then run the verification commands. Preserve scroll, avoid duplicate renders and stale responses, never overwrite active streams, and do not claim legacy boundaries exist. Constraints 0, 1, 2, 4, 6, 7 and 8 apply; the integrator owns constraint 4's Compose gate. Rows 3, 5, 9 and 10 introduce no runtime changes here for the reasons in the table.

## Final integration evidence

The preceding replacements record the original isolated implementation.
Historical integration at `5b72b06` recorded the renderer changes below; it
does not validate a later candidate:

- Shared `sessionEpoch`/`chatRevision`/history guards subsume E15-S297's separate
  navigation counter; the explicit filter fix is retained.
- At `engine_chat.html:3714-3715,3833-3845,3892`, unchanged merged turns are
  fingerprinted and their existing DOM prefix is retained rather than removing
  every message. The fingerprint includes the render options and execution
  trace, so changed data rebuilds the affected suffix.
- `src/web/static/js/recall-sources.js:102-108` preserves an open Sources drawer
  while refreshing its content. A new browser case failed before this
  integration and now preserves both thinking and source expansion.
- An obsolete request is discarded; a current refresh failure is logged before
  returning false, and the next poll can retry. Refresh errors are not silently
  swallowed.
- Native Chromium scroll anchoring was isolated from JS setters and measured at
  0-2px when the notice collapses. The scroll regression uses that explicit
  tolerance and disables unrelated animation; it still rejects actual jumps.

The exact additional applied diff is available with:
```bash
git show 5b72b06 -- src/web/templates/engine_chat.html \
  src/web/static/js/recall-sources.js tests/unit/test_chat_running_activity.py
# EXPECTED: unchanged-turn reuse, preserved drawer state and its regression.
```

The historical explicit-path host and Python 3.14 service-lock runs were
reported for the four-fix baseline, each with 3432 tests passed and three
non-browser skips. The exact revision and working-tree state used for those
commands are not independently established; these runs do not prove a later
candidate or Compose acceptance. Constraint 4 still applies.
