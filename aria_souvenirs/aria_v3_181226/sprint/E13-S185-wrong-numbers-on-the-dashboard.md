# S-185: The dashboard shows the numbers the API gives
**Epic:** E13 — Sprint 12 | **Priority:** P1 | **Points:** 3 | **Phase:** 4 (deploy batch 4, `aria-web`)
**Status:** Implemented in clone `b4-c`, branch `s12/b4-c`, commit `4c05557` (written and built 2026-12-18); not integrated, not deployed

## What this changes for Aria
- None of her tools, arguments, answers or prompts change. Her skills read `GET /sessions/stats` and `GET /model-usage/stats` (`aria_skills/api_client/__init__.py:1217, 1269`, `aria_skills/agent_manager/__init__.py:246`, `aria_skills/session_manager/__init__.py:243`); both answers stay as they are. One optional field is added to `GET /engine/sessions/stats`, a route none of her tools calls.
- When she opens her dashboard with the browser tool (`aria_mind/TOOLS.md:94-95`), the figures on seven pages are the ones the API gives, each with a label that says what it is, or the words "not available". Page titles and main headings are the same.
- Nothing is withdrawn: no page, route, button or column goes away. A figure that was invented, or read from the wrong field, is replaced by the real one or by "not available".

Baseline for every line number and BEFORE text: commit `da8e25b` of branch `s12/b4-c` (it holds S-287, S-187 and S-182). Source: review 5 (UX), findings 7, 9, 10, 12, 22 and 30 and its proposed ticket 16, and the known case of the model-usage page. Every row was re-read on 2026-12-18 in the template, its script and the route. Where the review and the source differ, the source is followed and the difference is stated.

## Problem
| # | Page, number | Shown at | Value comes from | Why it is wrong | Correct source |
|---|---|---|---|---|---|
| 1 | `/operations` "Models" | `operations.html:337` | `memories_count` of `GET /stats` (`:578`) | rows of the key-value memory table (`src/api/routers/health.py:291`) | `GET /models/available`: length of `models` |
| 2 | "Skills" | `:344` | `thoughts_count` (`:579`) | the number of thoughts | `GET /skills/health/dashboard`: `overall.skills_monitored`, for its `hours` |
| 3 | "Messages Today" | `:353-354` | `activities_count` (`:565`) | activity rows of all time | `GET /engine/sessions/stats`: `total_messages`, named as what it is; no route counts messages per day |
| 4 | "Cron Runs Today" | `:357-358` | `thoughts_count` (`:566`) | the number of thoughts | none: `/schedule` and `/jobs` count the runs since a job exists |
| 5 | "DB Size" | `:373-374` | `memories_count` (`:570`) | a row count | none: no route answers a size |
| 6 | "Errors (24h)", "Tokens Used", "Avg Latency" | `:361-370` | `null` (`:567-569`) | never filled | `overall.total_failures` of the skill dashboard; `total_tokens`, `avg_latency_ms`, `period_hours` of `GET /model-usage/stats` |
| 7 | "Sessions", "Active jobs", "Agents", "Uptime" | `:309-330` | `sessions`, `cron_jobs`, `agents`, `uptime` of `GET /health` (`:547-550`) | the route answers `status`, `uptime_seconds`, `database`, `version` (`health.py:110-114`): never filled | `total_sessions` of `/engine/sessions/stats`; `jobs_total` of `/schedule`; `total_agents` of `/engine/agents`; `uptime_seconds` of `/health` |
| 8 | "11 focus-specific agents" | `:394` | a literal | shown until, and whenever, the API does not answer | `total_agents` (`:477` sets it) |
| 9 | `/sessions` "Total Cost" | `sessions.html:136-137`, `:396` | `total_cost` of `GET /sessions/stats` | one sum over two ledgers: the cost stored on the sessions that pass the page's filters, and `SUM(spend)` of every row of the proxy's log, unfiltered (`src/api/routers/sessions.py:310-313, 356`) | `sources.engine.cost`; the proxy's figure beside it, named |
| 10 | "Total Tokens", "Skills DB: 0" | `:131-133`, `:393-395` | `total_tokens` (the same sum, `sessions.py:355`); `sources.skills` (`:381`) | the key is `sources.engine` (`sessions.py:361-363`): the first part is always 0 | `sources.engine.tokens`, `sources.litellm.tokens` |
| 11 | "Errors 0", "0.0% error rate" | `:140-142`, `:399-404` | the row `error` of `by_status` | no code gives a chat session that status: `active` (`aria_engine/chat_engine.py:224`, `streaming.py:548, 1641`) and `ended` are all that is written | none |
| 12 | "Ghost Sessions" | `:144-147`, `:409` | `GET /engine/sessions?limit=0&message_count_max=0` | `limit` is `ge=1` (422) and the route has no such filter (`src/api/routers/engine_sessions.py:163`): never filled | `ghost_sessions`: `NativeSessionManager.get_stats()` counts it (`aria_engine/session_manager.py:859-873`), `SessionStatsResponse` drops it (`engine_sessions.py:91-98`) |
| 13 | hourly chart | `:153`, `:567` | 24 buckets, always | the select asks the route for 6 to 720 hours: hours outside the answer are drawn as zero, or days are left out; the hours are UTC and no label says so | `hours` of `GET /sessions/hourly` (`sessions.py:153`) |
| 14 | "Total Sessions" note | `:391-392` | the literal "DB sessions (auto-synced + runtime events)" | runtime sessions are left out (`sessions.py:256-257`); the period select does not apply to the cards | a note that says what is counted |
| 15 | `/chat/` message times | `engine_chat.html:2973`, `:2992` | `new Date().toLocaleTimeString()` when a row is drawn | the moment the page was loaded, on every stored message | `created_at` of each row of `GET /engine/sessions/{id}/messages` (`:3139`; `aria_engine/session_manager.py:616`) |
| 16 | `/memory-cache` "Total Memories", "memory store contains N memories", the six cards of the Memory Store tab | `memory_cache.html:369-370`, `:897`, `:937-938`, `:709-714` | `memory_totals` of `GET /memory-cache/analytics` | rows created in the period asked for (`src/api/routers/memories.py:1662-1676`), not what the stores hold | the same numbers, with `period_hours` of the answer (`memories.py:1798`) |
| 17 | "Cache uptime … since 10:45:00 AM" | `:866-867` | `started_at`, time only | the cache had started 90 hours before | the date with the time when it is not today |
| 18 | `/model-usage` "Avg Skill Latency" | `model_usage.html:227-228`, `:503` | `avg_latency_ms` of `GET /model-usage/stats` | the average of the model calls (`src/api/routers/model_usage.py:150`) | `summary.avg_duration_ms` of `GET /skills/insights` (`src/api/routers/skills.py:757`), already fetched (`:435`) |
| 19 | skill table "Min", "Max" | `:724-725` | `avg * 0.5` (at least 10) and `avg * 1.8` | invented | none: `by_skill` has no such fields (`skills.py:604-612`) |
| 20 | "Success Rate" | `:674` | `summary.success_rate \|\| 100` | 0 % is shown as 100 % | `success_rate`, when there was a call |
| 21 | `/` recent thoughts, activities, memories | `index.html:509`, `:504`, `:528` | `i.created_at \|\| Date.now()` | a thought has `timestamp`, not `created_at` (`src/api/routers/thoughts.py:36`): the clock of the page load is printed, as 13 digits | `timestamp`; never the clock |
| 22 | "Last Activity" | `:586-589` | `last_activity`, time only | reads as today | the date with the time when it is not today |
| 23 | `/memories` "Total Memories", "Categories" | `memories.html:130`, `:134`, `:180-182` | `total` of `GET /memories`; the categories of the 25 loaded rows | the key-value store alone, under "Aria's Memories"; a count of one page | the same numbers, named |

Where the review and the source differ:
- **Session cost (finding 10: "which value is right is a HYPOTHESIS").** The source decides it: the amount is a sum of two ledgers. The review's own screenshot lists $0.00 for every agent in the Agent Summary of the same page, which is the first ledger by agent; the whole amount is therefore the proxy's log. "Errors 0" on the same card row is not a count of zero errors: the status it counts is never written.
- **Ghost card (finding 30: "requests `limit=0` and gets 422").** True, and `limit=1` would not repair it: the route ignores `message_count_max`, so it would show the number of all sessions.
- **Chat times (finding 9)** are at `:2973` since S-182, not `:2966`. **Operations hub (finding 7)** names five numbers; the same two routes leave seven more empty (rows 6 and 7).
- **Totals (finding 12)**: of the three totals, the one of `/memory-explorer` is right and is not touched.

## Root Cause
- Pages were written against answers that do not exist. `operations.html` reads four fields `/health` never had and puts six labels on the three counters of `/stats`; `sessions.html` reads `sources.skills` and a list filter that was never built; `index.html` reads `created_at` on a thought. A missing field is `undefined` in the browser, and each page hides it: a `!= null` guard, `|| 0`, `|| 100`, `|| Date.now()`.
- Where a value was missing a stand-in was written: 24 buckets, `avg * 0.5`, "11 agents", the clock.
- Labels do not carry the period or the source: "Total" over a 24-hour window, a time without its date, one sum over two ledgers.
- No test opened these pages with a known API answer, so nothing compared what is shown with what was answered.

## Fix
As built: commit `4c05557`; `git diff --shortstat da8e25b 4c05557 -- src` is 9 files, 197 insertions, 95 deletions. One rule for every number: it is read from the API answer; where the answer does not hold it the page says "not available"; the label says the period, taken from the answer where the answer states one.

### 1. `src/web/static/js/utils.js`: three helpers the pages share (inserted after `formatTime`, baseline line 80; lines 82-105 as built, blank lines left out here)
```js
// A moment in the viewer's local time: the time alone when it is today, the date with it
// otherwise. '' when the value is no date; the raw value is never returned.
function formatTimeOfDay(value) {
    const date = parseAriaDate(value);
    if (!date || Number.isNaN(date.getTime())) return '';
    const time = date.toLocaleTimeString();
    return date.toDateString() === new Date().toDateString() ? time : `${date.toLocaleDateString()} ${time}`;
}
// ── Values of an API answer ─────────────────────────────────────────────────
// The text for a value of an API answer: formatted, or the words "not available" when the
// answer does not hold it. Never a stand-in figure.
function apiValueText(value, format = String) {
    return value == null || Number.isNaN(value) ? 'not available' : format(value);
}
// The same, put into the element `id`. The class lets a page set the words smaller than a figure.
function showApiValue(id, value, format) {
    const el = document.getElementById(id);
    if (!el) return;
    el.textContent = apiValueText(value, format);
    el.classList.toggle('unavailable', value == null || Number.isNaN(value));
}
```

### 2. The pages and the one API line: every change, exact text
The second column is the line at the baseline, the third the line in commit `4c05557`; "—" in the second means inserted, in the third removed. Indentation and blank lines are left out; `\|` stands for `|`.

| File | Line at baseline | Line as built | BEFORE | AFTER |
|---|---|---|---|---|
| `operations.html` | — | 150-163 | — | `/* S-185: "not available" is words, not a figure. Same line height as a figure, so the labels`<br>`stay aligned; --text-secondary is readable on the card in both themes. */`<br>`.quick-stat-value.unavailable {`<br>`font-size: 0.85rem;`<br>`font-weight: 500;`<br>`line-height: 2.56rem;`<br>`color: var(--text-secondary);`<br>`}`<br>`.ops-card-stat strong.unavailable {`<br>`font-weight: 500;`<br>`color: var(--text-secondary);`<br>`}` |
|  | 316 | 330 | `<div class="ops-card-stat">Active jobs: <strong id="statCron">—</strong></div>` | `<div class="ops-card-stat">Jobs: <strong id="statCron">—</strong></div>` |
|  | 330 | 344 | `<div class="ops-card-stat">Uptime: <strong id="statUptime">—</strong></div>` | `<div class="ops-card-stat">API uptime: <strong id="statUptime">—</strong></div>` |
|  | 344 | 358 | `<div class="ops-card-stat">Skills: <strong id="statSkills">—</strong></div>` | `<div class="ops-card-stat">Skills used<span id="statSkillsPeriod"></span>: <strong id="statSkills">—</strong></div>` |
|  | 354 | 368 | `<div class="quick-stat-label">Messages Today</div>` | `<div class="quick-stat-label">Messages (all sessions)</div>` |
|  | 362 | 376 | `<div class="quick-stat-label">Errors (24h)</div>` | `<div class="quick-stat-label">Skill Errors<span id="qsErrorsPeriod"></span></div>` |
|  | 366 | 380 | `<div class="quick-stat-label">Tokens Used</div>` | `<div class="quick-stat-label">Tokens<span id="qsTokensPeriod"></span></div>` |
|  | 370 | 384 | `<div class="quick-stat-label">Avg Latency</div>` | `<div class="quick-stat-label">Avg Model Latency<span id="qsAvgLatencyPeriod"></span></div>` |
|  | 394 | 408 | in the line: `<div class="arch-node-sub" id="archAgentsSub">11 focus-specific agents</div>` | `<div class="arch-node-sub" id="archAgentsSub">Focus-specific agents</div>` |
|  | — | 441-444 | — | `// Period asked of the skill and model statistics; a label shows the period its answer reports.`<br>`const WINDOW_HOURS = 24;`<br>`// The JSON of a settled request, or {} when it failed: its fields then read "not available".`<br>`const answer = (result) => (result.status === 'fulfilled' && result.value) \|\| {};` |
|  | — | 458-461 | — | `// The period a number covers, as the answer it came from states it.`<br>`function showPeriod(id, hours) {`<br>`` document.getElementById(id).textContent = hours == null ? '' : ` (${hours} h)`; ``<br>`}` |
|  | 445 | 468 | `` fetch(`${API}/skills/health/dashboard?hours=24`).then(r => r.json()), `` | `` fetch(`${API}/skills/health/dashboard?hours=${WINDOW_HOURS}`).then(r => r.json()), `` |
|  | — | 471-479 | — | `// S-185: the cards read these answers. /health and /stats, which they read before, hold`<br>`// none of these numbers.`<br>`const skills = answer(skillsRes);`<br>`showApiValue('statCron', answer(scheduleRes).jobs_total);`<br>`showApiValue('statAgents', answer(agentsRes).total_agents);`<br>`showApiValue('statSkills', (skills.overall \|\| {}).skills_monitored);`<br>`showApiValue('qsErrors', (skills.overall \|\| {}).total_failures);`<br>`showPeriod('statSkillsPeriod', skills.hours);`<br>`showPeriod('qsErrorsPeriod', skills.hours);` |
|  | 546-550 | 578 | `// Populate card stats if available`<br>`if (data.sessions != null) document.getElementById('statSessions').textContent = data.sessions;`<br>`if (data.cron_jobs != null) document.getElementById('statCron').textContent = data.cron_jobs;`<br>`if (data.agents != null) document.getElementById('statAgents').textContent = data.agents;`<br>`if (data.uptime) document.getElementById('statUptime').textContent = data.uptime;` | `showApiValue('statUptime', data.uptime_seconds, formatUptime);` |
|  | — | 583 | — | `showApiValue('statUptime', null);` |
|  | 558-581 | 587-612 | `async function loadQuickStats() {`<br>`try {`<br>`` const resp = await fetch(`${API}/stats`); ``<br>`if (!resp.ok) return;`<br>`const data = await resp.json();`<br>`const mapping = {`<br>`qsTotalMessages: data.activities_count,`<br>`qsCronRuns: data.thoughts_count,`<br>`qsErrors: null,`<br>`qsTokens: null,`<br>`qsAvgLatency: null,`<br>`qsDbSize: data.memories_count,`<br>`};`<br>`for (const [id, value] of Object.entries(mapping)) {`<br>`if (value != null) document.getElementById(id).textContent = value;`<br>`}`<br>`// Also update card stats`<br>`if (data.memories_count != null) document.getElementById('statModels').textContent = data.memories_count;`<br>`if (data.thoughts_count != null) document.getElementById('statSkills').textContent = data.thoughts_count;`<br>`} catch(e) { /* ignore */ }`<br>`}` | `// S-185: each number from the route that holds it; "not available" where no route does.`<br>`async function loadQuickStats() {`<br>`const [sessionsRes, usageRes, modelsRes] = await Promise.allSettled([`<br>`` fetch(`${API}/engine/sessions/stats`).then(r => r.json()), ``<br>`` fetch(`${API}/model-usage/stats?hours=${WINDOW_HOURS}`).then(r => r.json()), ``<br>`` fetch(`${API}/models/available`).then(r => r.json()), ``<br>`]);`<br>`const sessions = answer(sessionsRes), usage = answer(usageRes), models = answer(modelsRes);`<br>`showApiValue('statSessions', sessions.total_sessions);`<br>`showApiValue('qsTotalMessages', sessions.total_messages);`<br>`showApiValue('statModels', Array.isArray(models.models) ? models.models.length : null);`<br>`showApiValue('qsTokens', usage.total_tokens, formatNumber);`<br>`// Without a call in the period the route answers 0 for the average: that is no latency.`<br>`` showApiValue('qsAvgLatency', usage.total_requests ? usage.avg_latency_ms : null, (ms) => `${ms} ms`); ``<br>`showPeriod('qsTokensPeriod', usage.period_hours);`<br>`showPeriod('qsAvgLatencyPeriod', usage.period_hours);`<br>`// No route counts cron runs per day or answers the size of the database.`<br>`showApiValue('qsCronRuns', null);`<br>`showApiValue('qsDbSize', null);`<br>`}`<br>`function formatUptime(seconds) {`<br>`const days = Math.floor(seconds / 86400), hours = Math.floor(seconds % 86400 / 3600);`<br>`` return days ? `${days}d ${hours}h` : `${hours}h ${Math.floor(seconds % 3600 / 60)}m`; ``<br>`}` |
| `sessions.html` | — | 29-31 | — | `/* S-185: label, figure and note under each other. In a row (the shared .stat-card rule) the note`<br>`of a card was clipped at six cards per row. */`<br>`.stats-grid .stat-card { flex-direction: column; align-items: flex-start; gap: 0; }` |
|  | — | 39-41 | — | `/* S-185: "not available" is words, not a figure; readable in both themes. !important because`<br>`the ghost card colours its value inline. */`<br>`.stat-card .value.unavailable { font-size: 13px; font-weight: 600; color: var(--text-secondary) !important; }` |
|  | 131 | 137 | `<h4>Total Tokens</h4>` | `<h4>Session Tokens</h4>` |
|  | 136-137 | 142-144 | `<h4>Total Cost</h4>`<br>`<div class="value" id="stat-cost">-</div>` | `<h4>Session Cost</h4>`<br>`<div class="value" id="stat-cost">-</div>`<br>`<div class="stats-sub" id="stat-cost-sub"></div>` |
|  | — | 243 | — | `let _hourlyHours = 0;      // the period the /sessions/hourly answer covers` |
|  | — | 361 | — | `_hourlyHours = Number(data.hours) \|\| 0;` |
|  | 379-381 | 388-389 | `const lit = s.litellm \|\| {};`<br>`const sources = s.sources \|\| {};`<br>`const skillSrc = sources.skills \|\| {};` | `const sources = s.sources \|\| {};`<br>`const engineSrc = sources.engine \|\| {};` |
|  | 388-396 | 396-406 | `// Stats cards`<br>`document.getElementById('stat-active').textContent = s.active_sessions \|\| 0;`<br>`document.getElementById('stat-total').textContent = formatNumber(s.total_sessions);`<br>`document.getElementById('stat-total-sub').textContent =`<br>`'DB sessions (auto-synced + runtime events)';`<br>`document.getElementById('stat-tokens').textContent = formatNumber(s.total_tokens);`<br>`document.getElementById('stat-tokens-sub').textContent =`<br>`` `Skills DB: ${formatNumber(skillSrc.tokens \|\| 0)} \| LiteLLM DB: ${formatNumber(litSrc.tokens \|\| lit.tokens \|\| 0)}`; ``<br>`document.getElementById('stat-cost').textContent = formatCost(s.total_cost);` | `// Stats cards. S-185: one card, one ledger. The counters stored on the sessions follow the`<br>`// filters above; the proxy's log is every call it ever recorded: shown beside, never added.`<br>`document.getElementById('stat-active').textContent = s.active_sessions \|\| 0;`<br>`document.getElementById('stat-total').textContent = formatNumber(s.total_sessions);`<br>`document.getElementById('stat-total-sub').textContent = 'not archived, any age';`<br>`showApiValue('stat-tokens', engineSrc.tokens, formatNumber);`<br>`document.getElementById('stat-tokens-sub').textContent =`<br>`` `LiteLLM log, all time: ${apiValueText(litSrc.tokens, formatNumber)}`; ``<br>`showApiValue('stat-cost', engineSrc.cost, formatCost);`<br>`document.getElementById('stat-cost-sub').textContent =`<br>`` `LiteLLM log, all time: ${apiValueText(litSrc.cost, formatCost)}`; `` |
|  | 398-404 | 408-414 | `// Error count from by_status`<br>`const byStatus = s.by_status \|\| [];`<br>`const errorCount = byStatus.find(x => x.status === 'error')?.count \|\| 0;`<br>`const total = s.total_sessions \|\| 1;`<br>`const errorRate = (errorCount / total * 100).toFixed(1);`<br>`document.getElementById('stat-errors').textContent = errorCount;`<br>`` document.getElementById('stat-errors-sub').textContent = `${errorRate}% error rate`; `` | `// Sessions in error, from by_status. The engine writes "active" and "ended" only: without`<br>`// such a row the count is not known, and 0 would say that nothing failed (S-185).`<br>`const errorRow = (s.by_status \|\| []).find(x => x.status === 'error');`<br>`showApiValue('stat-errors', errorRow && errorRow.count);`<br>`document.getElementById('stat-errors-sub').textContent = errorRow && s.total_sessions`<br>`` ? `${(errorRow.count / s.total_sessions * 100).toFixed(1)}% of sessions` ``<br>`: 'no session has the status "error"';` |
|  | 406-419 | 416-424 | `// Ghost sessions count (0-message sessions)`<br>`const ghostCount = (s.by_status \|\| []).reduce((acc, x) => acc, 0);`<br>`// Fetch ghost count from engine sessions API`<br>`fetch('/api/engine/sessions?limit=0&message_count_max=0')`<br>`.then(r => r.ok ? r.json() : null)`<br>`.then(d => {`<br>`if (d && typeof d.total === 'number') {`<br>`const gc = document.getElementById('stat-ghosts');`<br>`if (gc) gc.textContent = d.total;`<br>`const card = document.getElementById('ghost-stat-card');`<br>`if (card) card.style.opacity = d.total > 0 ? '1' : '0.5';`<br>`}`<br>`})`<br>`.catch(() => {});` | `// Ghost sessions (0 messages), counted by the engine's session statistics. The list route`<br>`// refuses limit=0 and has no message filter, so the card never filled (S-185).`<br>`` fetch(`${API_BASE_URL}/engine/sessions/stats`) ``<br>`.then(r => r.ok ? r.json() : {})`<br>`.catch(() => ({}))`<br>`.then(d => {`<br>`showApiValue('stat-ghosts', d.ghost_sessions);`<br>`document.getElementById('ghost-stat-card').style.opacity = d.ghost_sessions === 0 ? '0.5' : '1';`<br>`});` |
|  | 551 | 556-557 | `if (!_hourly \|\| _hourly.length === 0) return;` | `// No session in the period is drawn as an empty chart: the last one must not stay on screen.`<br>`if (!_hourlyHours) return;` |
|  | 565-567 | 571-574 | `// Build 24 UTC hourly buckets from now backwards`<br>`const hours = [];`<br>`for (let i = 23; i >= 0; i--) {` | `// One UTC bucket per hour of the period the route answered for, from now backwards.`<br>`// S-185: it was always 24, whatever period was selected; past a day a label carries its date.`<br>`const hours = [];`<br>`for (let i = _hourlyHours - 1; i >= 0; i--) {` |
|  | 571 | 578 | `` label: `${String(h.getUTCHours()).padStart(2, '0')}:00`, `` | `` label: (_hourlyHours > 24 ? `${h.toISOString().slice(5, 10)} ` : '') + `${String(h.getUTCHours()).padStart(2, '0')}:00`, `` |
|  | — | 581-582 | — | `document.getElementById('hourly-chart-title').textContent =`<br>`` `📊 Activity by Agent — sessions started per hour, last ${_hourlyHours} h (UTC)`; `` |
|  | 611-612 | — | `const gc = document.getElementById('stat-ghosts');`<br>`if (gc) gc.textContent = '0';` | — |
| `engine_sessions.py` | — | 97 | — | `ghost_sessions: int \| None = None  # sessions without a message; the manager counts them` |
| `engine_chat.html` | — | 2804-2807 | — | `// The row of this answer is stored now, and stream_end carries no time of its own:`<br>`// the message takes this moment, so that a reload shows the same time (S-185).`<br>`const stamp = streamingMessageEl.querySelector('.message-header .message-time');`<br>`if (stamp) stamp.textContent = formatTimeOfDay(new Date());` |
|  | 2973 | 2978-2980 | `const time = new Date().toLocaleTimeString();` | `// S-185: a stored message shows the time of its own row (created_at). A message made in`<br>`// this page, just sent or streaming, has no row yet: it shows the moment it appears.`<br>`const time = formatTimeOfDay(opts.created_at \|\| new Date());` |
|  | 2992 | 2999 | `<span class="message-time">${time}</span>` | `<span class="message-time">${escapeHtml(time)}</span>` |
|  | — | 3224-3225 | — | `// The time of the turn's last row: when the answer was stored`<br>`prev.created_at = m.created_at;` |
|  | 3235 | 3244 | `mergedMessages.push({ role: m.role, _content: content, model: m.model });` | `mergedMessages.push({ role: m.role, _content: content, model: m.model, created_at: m.created_at });` |
|  | — | 3261 | — | `created_at: m.created_at,` |
| `memory_cache.html` | — | 84-89 | — | `/* S-185: the period the numbers of a tab cover; --text-secondary is readable in both themes. */`<br>`.period-note {`<br>`font-size: 12px;`<br>`color: var(--text-secondary);`<br>`margin: 0 0 12px;`<br>`}` |
|  | 369-370 | 375-377 | `<h4>Total Memories</h4>`<br>`<div class="value" id="stat-total-memories">-</div>` | `<h4>Memories Created</h4>`<br>`<div class="value" id="stat-total-memories">-</div>`<br>`<div class="sub" id="stat-total-memories-sub"></div>` |
|  | — | 715 | — | `<p class="period-note" id="store-period"></p>` |
|  | — | 796-800 | — | `// The period the answer covers, in words. S-185: memory_totals and the distributions count the`<br>`// rows created in that period, not what the stores hold.`<br>`function periodText(d) {`<br>`` return d.period_hours == null ? 'the period asked for' : `the last ${d.period_hours} h`; ``<br>`}` |
|  | 867 | 880 | `` `Cache uptime: ${formatUptime(cs.uptime_seconds)} — since ${new Date(cs.started_at).toLocaleTimeString()}`; `` | `` `Cache uptime: ${formatUptime(cs.uptime_seconds)} — since ${formatTimeOfDay(cs.started_at)}`; `` |
|  | — | 911 | — | `` document.getElementById('stat-total-memories-sub').textContent = `in ${periodText(d)}`; `` |
|  | 937-938 | 951-952 | `Aria's memory store contains <strong style="color:var(--text-primary)">${fmt(mt.total)} memories</strong>`<br>`across ${cats.length} categories.<br>` | `<strong style="color:var(--text-primary)">${fmt(mt.total)} memories</strong> were created in ${esc(periodText(d))}, all stores together;`<br>`the semantic ones fall into ${cats.length} categories.<br>` |
|  | — | 1229 | — | `` document.getElementById('store-period').textContent = `Rows created in ${periodText(d)}, by store.`; `` |
| `model_usage.html` | — | 77-78 | — | `/* S-185: "not available" is words, not a figure; readable in both themes. */`<br>`.stat-card .value.unavailable { font-size: 13px; font-weight: 600; color: var(--text-secondary); }` |
|  | — | 231 | — | `<div class="stats-sub" id="stat-latency-sub"></div>` |
|  | 503 | 506-511 | `` document.getElementById('stat-latency').textContent = `${s.avg_latency_ms \|\| 0}ms`; `` | `// S-185: the card is named after the skills, so it shows their average (/skills/insights). The`<br>`// average of the model calls (model_usage) was shown here; it stays under it, by name.`<br>`// Without a call in the period there is no average.`<br>`` showApiValue('stat-latency', skillTotal ? _skillInsights.summary.avg_duration_ms : null, (ms) => `${Math.round(ms)}ms`); ``<br>`document.getElementById('stat-latency-sub').textContent =`<br>`` `LLM calls: ${apiValueText(s.total_requests ? s.avg_latency_ms : null, (ms) => `${ms}ms`)}`; `` |
|  | 674 | 682-683 | `` document.getElementById('skill-stat-success').textContent = `${summary.success_rate \|\| 100}%`; `` | `` // S-185: a rate of 0 was shown as 100 (`\|\| 100`); without a call there is no rate. ``<br>`` showApiValue('skill-stat-success', summary.total_invocations ? summary.success_rate : null, (rate) => `${rate}%`); `` |
|  | 724-725 | 735-736 | `<td>${lat > 0 ? Math.max(Math.round(lat * 0.5), 10) + 'ms' : '-'}</td>`<br>`<td>${lat > 0 ? Math.round(lat * 1.8) + 'ms' : '-'}</td>` | `<td>not available</td>`<br>`<td>not available</td>` |
| `index.html` | 504 | 504 | `` return `${subtitle} • ${toLocalTimeText(i.created_at \|\| Date.now())}`; `` | `` return `${subtitle} • ${toLocalTimeText(i.created_at)}`; `` |
|  | 509 | 509-511 | `` renderMiniList('home-recent-thoughts', items, 'content', (i) => `${i.category \|\| 'general'} • ${toLocalTimeText(i.created_at \|\| Date.now())}`); `` | `` // S-185: a thought carries `timestamp`. With `created_at` the fallback, the clock of the ``<br>`// page load, was printed as a 13-digit number; no row gets the clock as its time any more.`<br>`` renderMiniList('home-recent-thoughts', items, 'content', (i) => `${i.category \|\| 'general'} • ${toLocalTimeText(i.timestamp)}`); `` |
|  | 528 | 530 | `` renderMiniList('home-recent-memories', items, 'key', (i) => `${i.category \|\| 'general'} • ${toLocalTimeText(i.updated_at \|\| i.created_at \|\| Date.now())}`); `` | `` renderMiniList('home-recent-memories', items, 'key', (i) => `${i.category \|\| 'general'} • ${toLocalTimeText(i.updated_at \|\| i.created_at)}`); `` |
|  | 587-588 | 589-590 | `const d = new Date(data.last_activity);`<br>`document.getElementById('stat-last').textContent = d.toLocaleTimeString();` | `// S-185: with its date when it is not today; a time alone reads as today.`<br>`document.getElementById('stat-last').textContent = formatTimeOfDay(data.last_activity) \|\| '-';` |
| `memories.html` | 130 | 130 | `<span class="stat-label">Total Memories</span>` | `<span class="stat-label">Key-Value Memories</span>` |
|  | 134 | 134 | `<span class="stat-label">Categories</span>` | `<span class="stat-label">Categories on This Page</span>` |

Two comments in `sessions.html` lose "24h" (421 → 426, 548 → 553). What the changes do, by row of Problem: 1-8 `operations.html` (the card and quick-stat ids keep their names; `/stats` is no longer requested by the hub); 9-14 `sessions.html` and `engine_sessions.py` (the six cards stack label, figure and note: in the row form of the shared `.stat-card` rule the note was cut off at six cards per row, the old note too; the ghost card is dimmed for 0 only); 15 `engine_chat.html` (a message made in the page has no row yet and takes the browser's clock, at sending and again when its answer is complete, which is when the row is stored); 16-17 `memory_cache.html`; 18-20 `model_usage.html` (the model average stays, under the card, by name); 21-22 `index.html`; 23 `memories.html`.

### 3. Tests
- **`tests/unit/test_dashboard_numbers.py`** (new, 37 cases, starts with `pytest.importorskip("flask")`). Flask's test client renders each page; a headless browser of the module's own opens it (the module-scoped `browser` fixture of `tests/unit/test_soul_and_swarm_pages.py`: opened and closed for this module, skipped where Playwright is not installed); every `/api` call of the page goes through the dashboard's proxy and is answered by the test; Chart.js is a stand-in that keeps what is drawn. The viewer's clock stands still at 15 June 2026, 22:00 in Auckland (10:00 UTC), so "today" and the time zone are part of the test.
  - 18 cases in the browser: the hub shows each figure of the answers and "not available" for cron runs and size, and "not available" everywhere when the routes answer nothing (dark and light, contrast of the words at least 4.5:1); `/sessions` keeps the two ledgers apart ($0.00 with the proxy's $1234.50 beside it), counts errors only from an `error` row and ghosts only from `ghost_sessions`, and draws 6 and 168 buckets (both themes); `/chat/` shows `14/06/2026 21:30:00` for yesterday and `00:30:00` for a row that is today only in the viewer's zone, the same after a reload five minutes later, `22:05:00` for a message sent then and `22:07:30` when its answer is complete; `/memory-cache` says "Memories Created … in the last 24 h", then 72 (both themes); `/model-usage` shows the skills' 46 ms with the model calls' 4200 ms under it, "not available" for minimum and maximum, 0 % as 0 %, and no average without calls (both themes); `/` shows a thought at its `timestamp`, "-" for a row without a time and the date of a last activity that was not today; markup put into the new fields of five pages is shown as text and runs nothing.
  - 19 cases without a browser, which also run under the web container's versions: the seven pages answer 200 with their title and heading unchanged and without the admin key; the two labels of `/memories`; eleven routes the pages read leave the proxy as GET with the standard key and no operator key.
- **`tests/unit/test_session_stats_ghost_count.py`** (new, 2 cases, `pytest.importorskip("fastapi")`): the route answers the six keys of the manager, `ghost_sessions` among them, and `null` when the manager gives none.
- With the nine source files of the baseline, 19 of the 39 cases fail; with the fix all pass. Removing the `esc()` of `memory_cache.html:951` makes the markup case fail (checked once, by hand).

### Not changed, on purpose (each needs the API; named here as follow-ups)
- **`GET /sessions/stats` keeps `total_cost` and `total_tokens`**, the sum of the two ledgers: her tools read that answer (`session_manager__get_session_stats`, the reports of `agent_manager`), so changing it needs a ticket of its own with "what this changes for Aria". The same route answers zeros for the proxy's log when it cannot be read (`sessions.py:308-316`).
- **Fields no route answers**: cron runs per day (`/schedule`); the size of the database (`/health/db`); messages per day and sessions in error (`/engine/sessions/stats`, `/sessions/stats`); `min_duration_ms` and `max_duration_ms` in `by_skill` of `/skills/insights` (the skill dashboard has them, `skills.py:1523-1524`); `created_at` in the `stream_end` frame (`aria_engine/streaming.py:1475`), so that a streamed answer need not take the browser's clock.
- **`/swarm-recap`** (handed over by S-187): a swarm read back from the database is answered with fixed values (`src/api/routers/engine_roundtable.py:1081-1083, 1098-1100`: vote "extend", confidence 0.5, 0 ms, score 0.0, not converged). The page already shows "—" for `null` (`engine_swarm_recap.html:157-158, 200-201`): the route should answer `null`.
- **`/memory-cache`, figures typed into the template** (`memory_cache.html:449-468`, `:500-501`, `:595-601`, `:645-652`, `:941-943`): they equal the code today (`aria_engine/memory_cache.py:133-135`), so they are not wrong numbers; the model named at `:645` is not the catalog's (`aria_models/models.yaml:112-127`). They need the analytics answer to carry the configuration (track 11).
- **`/`**: the two doughnuts count the newest 30 rows under titles that name no limit (`index.html:265, 275`); the status card is the literal ONLINE (`:175`). Both belong to the home rework (S-183, review ticket 4). **`/memory-graph`**: "200 nodes" is a limit per store (`memory_graph.html:249`): with the memory pages.
- **Why the proxy's log sums to thousands of dollars** on free and local models is the proxy's price list, not a page: with S-210.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | The pages stay clients of the API: page → `/api` proxy → FastAPI route. No data access in Flask; no skill touched. One optional field in one response model of the API layer. |
| 2 | .env for secrets | ✅ | No key, token, host name or URL is typed into a template or script; no env file is read or changed. The tests use dummy keys and assert that the admin key is in none of the seven pages. |
| 3 | models.yaml single source of truth | ❌ | No model name is added. |
| 4 | Docker-first | ✅ | Templates and `static/` are bind-mounted into `aria-web` and read from disk; no compose file changes. Tests in the host venv and under the three container environments, explicit paths. |
| 5 | aria_memories only writable path | ❌ | Nothing is written. |
| 6 | No soul modification | ❌ | No file under `aria_mind/` is touched. |

Conditions of the wave for pages (RESOLUTION section 7, condition 3):
- **No new `innerHTML` with server data.** Every new value is set with `textContent`. Three places add text to markup that existed: `memory_cache.html:951` (through `esc()`), `engine_chat.html:2999` (through `escapeHtml()`; the text is a formatted date) and two fixed words at `model_usage.html:735-736`. The markup test is the guard.
- **No new path for which the proxy sends the admin or operator key.** `src/web/app.py` is not touched. The pages add three GET requests (`engine/sessions/stats`, `model-usage/stats`, `models/available`) and drop two (`/stats` from the hub, the refused list request of `/sessions`).
- **Both themes.** The four new CSS rules take their colour from `--text-secondary`; the contrast is measured in dark and light.
- Decision 0: additive, nothing withdrawn; her prompts and tools are untouched.

## Dependencies
- None blocks this ticket. S-287 and S-187 (`src/web/app.py`) and S-182 (the CSS of `engine_chat.html`) are in the baseline and are not touched; S-182's test passes.
- **S-183** works on the same pages: the quota indicator (`operations.html:498-522` at the baseline) and the home status card (`index.html:175`) are not touched here, so the two tickets meet in no line.
- **The field `ghost_sessions`** is live when `aria-api` restarts; batch 4 restarts `aria-web`. Until then the ghost card says "not available", which is what it is.
- The follow-ups under "Not changed" each need a ticket that restarts `aria-api`.

## Verification
Run from the root of the clone; the interpreter is the host venv of the live checkout.
```bash
# 1. The two new files, then with the tests of every file this ticket edits.
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest \
  tests/unit/test_dashboard_numbers.py tests/unit/test_session_stats_ghost_count.py -o addopts="" -q -p no:cacheprovider
# EXPECTED last line contains: 39 passed
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest \
  tests/unit/test_dashboard_numbers.py tests/unit/test_session_stats_ghost_count.py tests/unit/test_chat_phone_layout.py \
  tests/unit/test_soul_and_swarm_pages.py tests/unit/test_web_proxy_keys.py tests/test_memory_library.py -o addopts="" -q -p no:cacheprovider
# EXPECTED last line contains: 84 passed   (the two phone cases of S-182 are among them)

# 2. Under the web container's versions (Flask 3.1.3, Werkzeug 3.1.8; no browser is installed there).
env -i PATH=/usr/bin:/bin HOME="$HOME" PYTHONDONTWRITEBYTECODE=1 ~/.aria_clones/_py313_web/bin/python -m pytest \
  tests/unit/test_dashboard_numbers.py tests/unit/test_web_proxy_keys.py tests/unit/test_soul_and_swarm_pages.py \
  tests/test_memory_library.py -o addopts="" -q -p no:cacheprovider
# EXPECTED last line contains: 57 passed, 23 skipped

# 3. The whole host suite, the architecture check, and production's versions.
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest tests/unit tests/skills \
  tests/test_streaming_activity.py tests/test_chat_activity_dom.py tests/test_backup_delivery.py -o addopts="" -q -p no:cacheprovider
# EXPECTED last line contains: 1491 passed, 2 skipped
~/aria/.venv/bin/python tests/check_architecture.py | grep Summary
# EXPECTED: 📊 Summary: 0 errors, 207 warnings
~/.aria_clones/run_suite.sh engine "$PWD" s185; ~/.aria_clones/run_suite.sh api "$PWD" s185
# EXPECTED, twice: a line containing "1408 passed, 7 skipped", then "failing ids: 0"

# 4. What is gone, and what was not touched (each prints 0).
grep -c "_count\b\|11 focus-specific" src/web/templates/operations.html
grep -c "?limit=0\|sources\.skills\|formatCost(s\.total_cost)" src/web/templates/sessions.html
grep -c "new Date().toLocaleTimeString()" src/web/templates/engine_chat.html
grep -c "Date.now()" src/web/templates/index.html
grep -c "avg_latency_ms || 0\|success_rate || 100\|lat \* 0.5" src/web/templates/model_usage.html
git diff da8e25b HEAD -- src/web | grep "^+" | grep -c "innerHTML\|insertAdjacentHTML\|outerHTML\|document.write"
git diff --stat da8e25b HEAD -- src/web/app.py | wc -l
# EXPECTED: 0, seven times

# 5. AFTER THE OWNER'S RESTART of aria-web (owner's step): the three routes the hub now reads, through the proxy.
docker exec aria-web python -c "
import json, os, urllib.request
port = os.environ.get('WEB_INTERNAL_PORT', '5000')
for path in ('/api/engine/sessions/stats', '/api/model-usage/stats?hours=24', '/api/models/available'):
    print(path, sorted(json.load(urllib.request.urlopen(f'http://localhost:{port}{path}')))[:4])"
# EXPECTED: three lines of field names and no HTTPError. The first holds ghost_sessions only once aria-api has restarted too.
```
Step 5 is the only one that touches production, and it only reads. The implementing agent runs steps 1 to 4.

## Rollback
Revert this ticket's commit. Templates and `utils.js` are read from disk at once (`src/web/app.py:22-24`; static files are answered with `Cache-Control: no-cache`); the field of `engine_sessions.py` goes with the next restart of `aria-api`. Nothing is stored and no data changes.

## Prompt for Agent
You implement S-185 in your clone of the Aria repository (a copy without a remote). Change nine files under `src/` and add two test files. Restart nothing, make no HTTP request to the API or the dashboard, run no model call.

**Read first**
- `src/web/static/js/utils.js` (the shared helpers; `parseAriaDate` at lines 16-29).
- Markup and script of the numbers: `operations.html` 300-380 and 420-590; `sessions.html` 120-150, 230-420, 545-620; `engine_chat.html` 2780-2810, 2965-3000, 3135-3260; `memory_cache.html` 365-372, 705-715, 855-945, 1205-1215; `model_usage.html` 225-230, 480-505, 665-730; `index.html` 495-530, 580-592; `memories.html` 125-136.
- The answers the pages read: `src/api/routers/health.py` 110-122 and 287-298; `sessions.py` 153 and 273-366; `engine_sessions.py` 91-98 and 235-240; `model_usage.py` 130-216; `skills.py` 531-560, 748-767, 1466-1609; `memories.py` 1570-1800; `thoughts.py` 22-39; `models_config.py` 99-171; `operations.py` 586-608; `aria_engine/session_manager.py` 842-884.
- `tests/unit/test_soul_and_swarm_pages.py` (the `dashboard` and `browser` fixtures the new test imports) and `tests/test_chat_activity_dom.py` (the chat page's stand-ins).

**Steps**
1. Add the three helpers of Fix 1 to `utils.js`, after `formatTime`.
2. Apply every row of the table of Fix 2 by exact text. If a line has moved, apply the row where the BEFORE text is now. If a BEFORE text is not there, stop and report what the line holds.
3. Write the two test files of Fix 3: the cases, the periods and the texts expected are listed there; commit `4c05557` holds them as built.
4. Run Verification 1 to 4 and compare with the expected output. Report the diff and the outputs. Verification 5 is the owner's.

**Do not** change `src/web/app.py`, any other template, the answer of `GET /sessions/stats` or of any other route, a page title or a main heading; do not add a route; do not put a value into the page with `innerHTML` without the page's escaping helper; do not type a key, token, host name or URL.

**Constraints that apply:** (1) web tier, plus one optional field in one response model. (2) Never print, log or write a key; never read `stacks/brain/.env`. (4) Tests in the host venv and under the three container environments with the explicit paths above; never `pytest tests/`; do not start the web application, do not open the live dashboard, no request to `localhost:5050` or `localhost:8000`; no docker command. (6) No file under `aria_mind/`.

**Deploy (owner's action):** the templates and `utils.js` are live when the live tree is fast-forwarded; batch 4 restarts `aria-web` once (never a bare `docker compose up -d`). The field `ghost_sessions` waits for the next named restart of `aria-api`. Then Verification 5.
