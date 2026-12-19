# Review 3 — Context, caches and model quota (2026-12-18)

**Verdict.** The daily quota is a count of requests (1,000), not tokens, and the present configuration asks for about 1,700 requests per day.
`work_cycle` and the specialists it delegates to consume 91% of what is used; nothing is reserved, so the quota ends at 13:00–15:00 UTC and every later job fails, including the social chain.
The fixed 6 h in-memory cooldown then keeps Aria blocked for 1.5 to 3 hours after the provider has already reset the quota.
8–9% of the quota is spent on requests that the usage table never records (120 s timeouts that are retried on the backup model, forced summary calls).
Each call carries 40.5k tokens of fixed overhead (18.6k of mind files, 21.9k of schemas for 200 tools); this costs latency and context headroom but no quota, so prompt work only helps the quota where it removes iterations.

Scope and method: read-only. Numbers come from the files named, from `SELECT` queries through the mandated wrapper (written `Q "..."` below), from `docker logs aria-api`, and from offline measurements with `.venv/bin/python` (tiktoken `cl100k_base`; provider counts differ per model). No LLM call, no POST. Window for data: 2026-12-15 00:00 to 2026-12-18 00:00 UTC unless stated.

Two deviations to report:
- I wrote one scratch file (`.r3_tools_used.tmp`, tool-usage counts) into this reviews directory with a shell redirect and deleted it one step later. Nothing else was created or modified.
- I did not call `GET /memory-cache/analytics` or `GET /knowledge-graph/cache-analytics`: both insert a row into `aria_data.cache_metric_snapshots` (`src/api/routers/memories.py:1605-1633`). I read the existing snapshots instead; someone had opened the pages at 13:41–13:46 UTC, so they are current.

## 1. Anatomy of one request

Assembly path, identical for cron, delegated and interactive REST sessions: `POST /engine/chat/sessions` calls `PromptAssembler.assemble_for_session()` once and stores the result in `chat_sessions.system_prompt` (`src/api/routers/engine_chat.py:197-222`). Each turn then builds: stored prompt + focus addon (`chat_engine.py:977-983`), semantic recall block (`:986-992`), archive recall block (`:997-1003`), DB history, and the gateway merges all system messages into one leading message (`llm_gateway.py:356-403`). Tools are sent as the separate `tools` parameter (`llm_gateway.py:493-495`); the "Available Tools" text section of the assembler (`prompts.py:196-232`) is never produced in production because `tools` is not passed at session creation.

### 1a. Agent `aria`, work cycle (first call, and average of 1,621 tool-loop calls)

| Component | Characters | Tokens (cl100k) | Note |
|---|---:|---:|---|
| IDENTITY.md | 2,709 | 681 | priority 100 |
| SOUL.md | 3,178 | 749 | 90 |
| SKILLS.md | 13,456 | 3,548 | 85 |
| TOOLS.md | 10,537 | 2,762 | 84 |
| MEMORY.md | 8,127 | 2,011 | 83 |
| GOALS.md | 7,921 | 2,112 | 82 |
| AGENTS.md | 12,726 | 3,373 | 81 |
| SECURITY.md | 13,240 | 3,287 | 80 |
| Separators + datetime section | 147 | 43 | datetime is last, minute resolution |
| Goals section (active goal titles) | 0–120 | 0–30 | stored prompt is 72,042–72,163 chars |
| **System prompt as stored** | **72,041** | **18,566** | offline assembly matches the DB minimum 72,042 |
| Focus overlay `orchestrator` | 262 | ~65 | re-read from DB each turn |
| Semantic recall block | ≤ 2,700 | ≤ 680 | 5 memories × ≤ 500 chars |
| Archive recall block | ≤ 2,400 | ≤ 600 | 5 excerpts × ≤ 400 chars |
| Tool schemas, 200 tools from 25 skills | 86,166 | 21,934 | `tools` parameter, every call |
| Cron prompt (4,889) + working-memory block | 6,524 | ~1,700 | the only user message |
| **First call, estimated** | **~170,100** | **~43,500** | provider-measured average 45,194 (40,946–48,897) |
| Prior tool results (average call) | 48,307 | ~13,800 | JSON tokenises at ~3.5 chars/token |
| Prior `thinking` re-sent as `reasoning_content` | 10,379 | ~2,400 | see section 2 |
| Prior assistant text + tool-call JSON | 2,974 | ~800 | |
| **Average call, estimated** | **~231,800** | **~60,500** | provider-measured average 63,825 |

Largest tool-schema groups for `aria`: `api_client` 49 tools / 22,711 chars; `rpg_campaign` 22 / 10,165; `rpg_pathfinder` 15 / 6,579; `agent_manager` 10 / 5,032; `input_guard` 8 / 3,785.

### 1b. Other agents

| Agent | Mind files (`agent_state.metadata.mind_files`) | System chars / tokens | Tools: n / chars / tokens | Overlay chars | First call, measured | Average call, measured | Prior tool chars | Prior thinking chars |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| aria | all eight | 72,041 / 18,566 | 200 / 86,166 / 21,934 | 262 | 45,194 | 63,825 | 48,307 | 10,379 |
| devops | IDENTITY, SOUL, TOOLS, SECURITY | 29,786 / 7,517 | 116 / 49,820 / 12,538 | 235 | 23,435 | 30,294 | 25,271 | 3,056 |
| analyst | IDENTITY, SOUL, TOOLS, MEMORY | 24,673 / 6,241 | 159 / 66,669 / 16,822 | 234 | 25,119 | 39,106 | 37,760 | 4,087 |
| creator | IDENTITY, SOUL, TOOLS, SKILLS | 30,002 / 7,778 | 151 / 66,092 / 16,739 | 208 | 27,800 | 36,971 | 29,236 | 4,212 |
| memory | IDENTITY, SOUL, MEMORY | 14,130 / 3,478 | 124 / 54,626 / 13,777 | none | 19,951 | 19,998 | 53 | 251 |
| publisher | IDENTITY, SOUL | 5,997 / 1,466 | 45 / 20,132 / 5,191 | 208 | 9,466–10,277 | 13,941 | 11,712 | 1,420 |

Tool schemas are the largest single component for every agent: 48% of the first call for `aria`, 53% for `devops`, 67% for `analyst`, 60% for `creator`, 69% for `memory`, 55% for `publisher`.

### 1c. Interactive chat turn

Same builder. REST example today (session created 13:40:45 UTC, user message of 515 characters): call 1 = 46,023 input tokens, two tool results of 14,573 and 15,728 characters, call 2 = 59,770; total 105,793 input tokens and 2 requests for one short question. On the WebSocket path the context is built the same way (`streaming.py:1633-1785`) but token figures are local estimates of the messages only (`streaming.py:808-811, 941`), without tool schemas: a 3-iteration turn on 12-14 is recorded as 57,224 tokens, about 22k per call below what the provider received.

Commands: `Q "SELECT agent_id, metadata->'mind_files', skills FROM aria_engine.agent_state"`; `Q "SELECT focus_id, length(system_prompt_addon) FROM aria_engine.focus_profiles"`; offline `PromptAssembler(EngineConfig()).assemble(agent_id=…, mind_files=…)` and `json.dumps` of the `get_tools_for_llm` shape built from `aria_skills/*/skill.json`; live log line `Discovered 316 tool definitions from 45 skill manifests` at the last start (12-14 17:47 UTC), while the manifests on disk today give 315; first-call and average figures from `chat_messages_archive.tokens_input` of rows with `tool_calls IS NOT NULL AND tool_results IS NULL`, joined to `chat_sessions_archive`.

## 2. Why about 10 calls per cycle and about 680k tokens

- **`tokens_input` is per call on intermediate rows and cumulative on the final row.** Intermediate rows store `llm_response.input_tokens` (`chat_engine.py:625`); the final row stores `total_input_tokens` (`:888`). Example, cycle of 13:09 UTC today: 41,061 → 53,173 → 58,390 → 59,100 → 59,591 → 51,108 → 56,547 → 65,324 → 65,808, final row 576,475 (sum of the nine plus a tenth call of 66,373). The 390,602 seen on one row is such a cumulative value. True per-call input over 2,628 calls: average 54,343, median 52,827, p90 85,472, p99 130,561, maximum 167,050.
- **Every iteration resends everything.** Fixed part for `aria`: 18,566 + 21,934 = 40,500 tokens × 9.9 calls = 401k of the 659k average cumulative input of a work cycle (61%).
- **Loop bounds.** REST and cron: `MAX_TOOL_ITERATIONS = 50` (`chat_engine.py:106`) plus one forced summary call (`:782-840`). Delegated sessions: `tool_budget` of 10 iterations / 150 s (`aria_skills/agent_manager/__init__.py:375`, applied in `chat_engine.py:108-125`). WebSocket: 20 (`streaming.py:696`). Per-tool failure cap 3, delegation failure cap 4. Scheduler: 600 s and one retry for `work_cycle`.
- **Shape of a work cycle** (182 cycles): 8.9 tool iterations + 1 final answer; 1.37 tool calls per iteration; 4.6 iterations only read context; the first delegation is at iteration 5.0; 5.3 iterations follow it (goal update, artifact, two memory writes, activity). 0.74 delegated sessions per cycle at 6.8 calls each. Distribution of calls per cycle: ≤5: 33, 6–10: 75, 11–15: 51, 16–25: 21, >25: 2 (maximum 28).
- **Tool results are not truncated.** `ToolRegistry.execute` returns the full JSON (`tool_registry.py:877-905`) and the loop appends it unchanged (`chat_engine.py:765-770`). Largest single result: 453,616 characters. `spawn_focused_agent` returns the delegate's answer together with all its `tool_calls` and `tool_results` (`agent_manager/__init__.py:537-550`): average 45,809 characters, 54% of all tool-result characters in work cycles.
- **Each cycle reads `HEARTBEAT.md` (13,759 characters) by tool call** (57 `read_artifact` calls for it on 12-17) because step 1 of the cron prompt asks for it, while the prompt also says it overrides that file. The result stays in context for the rest of the cycle. The work-cycle procedure is present four times: `GOALS.md` lines 1–40, `GOALS.md` lines 41 onward, the cron prompt, and `HEARTBEAT.md`.
- **Stored reasoning is re-sent.** In-turn: `chat_engine.py:611-612`; from the DB: `:1051-1054`. With other added text held under 1,500 characters, the median growth of the next call's input is 267 tokens when the previous reasoning was under 300 characters, 1,086 for 2–6k characters and 2,408 for ≥ 6k (average 9,448 characters): about 0.23 token per character. On the WebSocket path each assistant tool-call entry receives `accumulator.thinking`, the reasoning of all iterations so far (`streaming.py:1031-1034`), so reasoning is duplicated once per iteration there.

Commands: `Q "SELECT role, length(content), length(thinking), tokens_input, latency_ms FROM aria_engine.chat_messages WHERE session_id='<work cycle>' ORDER BY created_at"`; window-function aggregates over `chat_messages_archive` (`sum(length(thinking)) OVER (PARTITION BY session_id ORDER BY created_at ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING)`), `regr_slope(delta, th)`.

## 3. Context budget

| Limit | Value | Code | Applied where |
|---|---|---|---|
| Message window | `context_window` 50 → last 25 user/assistant + up to 25 tool messages | `chat_engine.py:1008-1028`, `streaming.py:1671+` | start of a turn only, REST and WS |
| `ContextManager.build_context` | `safe_prompt_tokens` 120,000 − reserve 4,096 = 115,904, messages only | `chat_engine.py:1073-1091`, `streaming.py:1736-1760` | start of a turn, REST and WS (log `Context budget applied … max_prompt=120000 reserve=4096`, 43 times in 6 h) |
| Auto-compression | above 70% of 120,000 = 84,000, needs more than 22 middle messages | `chat_engine.py:1098-1111, 1371-1430` | start of a turn; 0 events in 90 h |
| Soft notice `[CONTEXT MONITOR]` | above 80% = 96,000, only when `iteration == 0` | `chat_engine.py:526-542`, `streaming.py:858-878` | never fires inside a cron tool loop |
| Hard limit | above 120,000: compress, then `build_context`, then drop oldest; abort if still above | `chat_engine.py:487-525, 1432-1511` | every iteration, REST and WS; 3 shrinks and 0 aborts in 90 h |
| Roundtable / swarm path | last 50 messages, no token limit | `agent_pool.py:155-157` | `agent_pool.process` |

- Cron and delegated sessions use the REST path (`scheduler.py:778-786`, `agent_manager/__init__.py:493-501`), so all guards of that path apply. The February lesson's "95%" stop is implemented as 100% of `safe_prompt_tokens`.
- **Every guard counts messages only** (`estimate_tokens_for_messages`, `llm_gateway.py:406-419`). Tool schemas (21.9k for `aria`) are outside. At 12-17 05:58:35 the local estimate after a shrink was 24,631 while the provider counted 52,262 for that call.
- `trinity`: `contextWindow` 262,144, `safe_prompt_tokens` 120,000, `maxTokens` 8,192 (`models.yaml:152-155`); calls ask for `max_tokens` 4,096 (`config.py`, `default_max_tokens`). Provider-counted input exceeded 96k on 141 calls, 120k on 51 calls (1.9%), 140k on 13; the maximum, 167,050, is 64% of the window.
- **The hard-limit shrink drops whole messages.** When the pinned set (system, first user message, last four) exceeds the budget, `build_context` keeps what fits in order and stops (`context_manager.py:130-145`). On 12-17 05:58:35 a delegation result of 453,616 characters produced `Pinned messages (159701 tokens) exceed budget (115904)` and the context fell to 24,631 tokens: the delegate's whole answer was lost and the orchestrator's next call was `agent_manager__send_to_agent`.

## 4. Provider-side prompt caching

- **Prefix order is already cache-friendly.** Mind files are sorted by fixed priority, the goals section (70) and the datetime (60) come after them (`prompts.py:124-193, 233-238`), then the focus addon and the two recall blocks. The first 71,900 characters are identical between cycles; the whole system message is identical between the iterations of one turn, because the prompt is stored at session creation and recall runs once per turn. The tool list has a fixed order (sorted skill directories, `tool_registry.py:343`). No request id or timestamp precedes the static part.
- One exception: system messages added during the loop (context monitor, delegation guidance, budget notice) are merged into the leading system message by `_normalize_messages_for_provider`, which changes the prefix in the middle of a turn. These events are rare.
- **Nothing in the code uses or measures caching.** No `cache_control`, `session_id`, `prompt_cache_key` or `prompt_tokens_details` anywhere in `aria_engine`, `aria_models`, `aria_skills`, `src/api` (`grep`). The gateway reads only `prompt_tokens` and `completion_tokens` (`llm_gateway.py:563-565`) and stores the requested model string, not the model that answered.
- **A cache hit cannot save quota.** The limit is `free-models-per-day`, header `X-RateLimit-Limit: 1000`, counted per request. This is certain from the error text and from the reconciliation in section 6.
- HYPOTHESIS: `openrouter/openrouter/free` selects a model per request, so consecutive calls of one cycle often reach different models. Evidence: in 400 of 2,261 consecutive call pairs (17.7%) the provider's input count falls by more than 3,000 tokens although the message list only grows, which fits a different tokenizer. A prefix cache cannot be shared between models.
- HYPOTHESIS, from the provider documentation read today (`openrouter.ai/docs`, prompt-caching page): sticky routing "only activates when the provider's cache read pricing is cheaper than regular prompt pricing", which a model priced at 0 cannot satisfy; with an explicit `session_id` it "activates on any successful request"; for router models the resolved model is reused on a best-effort basis, stated for the Auto and Pareto routers and not for the free router. So sending the chat session id as `session_id` might pin the model within a cycle. It would change latency and consistency at most, not the request count. Not tested, because testing costs quota.

## 5. Local caches

| # | Cache | Where (process) | TTL / size | Invalidation | Observed | Assessment |
|---|---|---|---|---|---|---|
| 1 | `PromptAssembler._soul_cache` (`prompts.py:72, 317-351`) | aria-api | 60 s per file | `clear_cache()`, no caller | no counters | Decorative: assembly runs once per session creation (about 170 per day) and cycles are 900 s apart |
| 2 | `PromptAssembler._prompt_cache` (`prompts.py:75, 117-121, 250`) | aria-api | 60 s | same | used only when no goal is active | Decorative. Key `agent:include_tools:include_goals` omits `mind_files`, `agent_prompt` and `include_datetime` |
| 3 | Memory cache, embeddings (`memory_cache.py:127, 154-160`) | aria-api | 1,800 s / 2,000 | `invalidate_all` | 381 hits, 710 misses (34.9%), 588 entries | Partly effective. One entry is 25,368 bytes as `list[float]`: 14 MiB now, 48 MiB at full size |
| 4 | Memory cache, semantic results (`:128, 195-211`) | aria-api | 120 s / 500 | on memory writes (`memories.py:434, 454`) | 149 hits, 647 misses (18.7%), 18 entries | Weak: TTL is shorter than any cron period; the key is the full embedding plus limit and threshold |
| 5 | Memory cache, graph payload (`:129`) | aria-api | 60 s / 20 | with 4 | 0 hits, 3 misses | Dashboard only |
| 6 | KG cache, entity / traversal (`aria_skills/api_client/cache.py`) | aria-api; a second copy in aria-brain is likely (HYPOTHESIS) | 600 s / 1,000 and 300 s / 500 | `invalidate(name)` by substring | 1 hit, 89 misses (1.1%) | Decorative. The docstring claims an 85% hit rate |
| 7 | `aria_models.loader._cache` (`loader.py:12-14, 150-174`) | each process | 300 s | `reload_models()` | — | Fine |
| 8 | `LLMGateway._models_config` (`llm_gateway.py:149-153`) | aria-api | process lifetime | restart | — | Retry and quota policy edits in `models.yaml` need a restart, unlike 7 |
| 9 | `LLMGateway._spend_cache` (`:114, 219-243`) | aria-api | 300 s | — | — | Fine |
| 10 | `LLMGateway._quota_blocked_until` (`:115, 295-313`) | aria-api | 21,600 s, monotonic clock | lost on restart | see section 6 | Wrong duration, not persisted |
| 11 | `ToolRegistry._tools`, `_manifests` (`tool_registry.py:88-90, 311-470`) | aria-api | process lifetime | restart | 316 tools loaded at start, 315 on disk today | Schema list is rebuilt per turn from this (cheap, deterministic); a manifest edit is not seen until restart |
| 12 | `ToolRegistry._executed_cache` (`:95-96, 761-763, 908-912`) | aria-api | 200 results, FIFO, bytes unbounded | — | 3,706 distinct ids in 3,706 tool messages | Key is `tool_call_id` alone, without tool name or arguments; no collision in the window, so the risk is latent |
| 13 | `models_config._catalog_cache` (`src/api/routers/models_config.py:30-57`) | aria-api | process lifetime | explicit reset | — | Fine |
| 14 | Focus overlay (`focus_overlay.py`) | — | none, by design | — | 1 DB read per turn | Fine |
| 15 | `aria_data.cache_metric_snapshots` and `/memory-cache`, `/knowledge-cache` pages | DB, aria-web templates | — | — | 10 rows in total | Written only when someone opens the page (`memories.py:1605-1633`); with no live data the KG page shows an estimate computed from the query log (`knowledge.py:987-1058`) |

Unbounded structures in aria-api, all small: `LLMGateway._latency_samples` (`llm_gateway.py:113, 510`, one float per call, never trimmed), `EngineAgent._context` (`agent_pool.py:138`), `SessionProtection._locks` (`session_protection.py:557`), `StreamManager._session_locks` (`streaming.py:458`). None explains the memory level alone. aria-api was at 376 MiB (73%) at 13:38 UTC and 433 MiB (85%) at 13:53 UTC; the embedding cache (14 MiB, up to 48 MiB) is the largest structure found in this review. aria-engine (scheduler, 20 MiB) holds only cache 7. aria-web sends `Cache-Control: no-store` (`src/web/app.py:74`) and holds no data cache.

Commands: `Q "SELECT cache_type, created_at, total_hits, total_misses, details->'cache_stats' FROM aria_data.cache_metric_snapshots ORDER BY created_at DESC LIMIT 10"`; `sys.getsizeof` of a 768-float list; `Q "… count(DISTINCT tool_results->>'tool_call_id') …"`.

## 6. Quota budget

### 6a. What the cooldown does (mechanism verified)

- The provider error carries the reset time: `"X-RateLimit-Reset":"1797552000000"`, which is 2026-12-18 00:00:00 UTC. The gateway ignores it and blocks for `quota_cooldown_seconds: 21600` from the moment of the error (`llm_gateway.py:302-313`, `models.yaml:161-164`).
- 12-17: quota error at 14:55:31; cooldown ends 20:55:31; the next call at 21:00:05 reaches the provider, fails again and starts a new 6 h block; last cooldown failure 03:00:04 on 12-18; first success 03:09:50. Three hours and ten minutes of the new quota day were lost. 12-16: error 13:16:15, probe 19:24:46, blocked until 01:24:46 on 12-17.
- The state is a dict in the aria-api process (`llm_gateway.py:115`). A restart clears it; the next call then spends one request and starts a full 6 h block again.
- Correct parts: `trinity` and `trinity_backup` share one `quota_key`, and a quota error stops the fallback chain (`llm_gateway.py:574-600`). A `free-models-per-min` error (limit 20, seen at 06:39:01 today) does not match the markers and does not start the long cooldown.
- The scheduler retries each job once after 2 s (`cron_jobs.retry_count = 1`), so each blocked job produces two failed sessions; no request is spent.

### 6b. What counts against the 1,000

| Day | Window with quota | Logged successes (`model_usage`) | Forced summary calls (log) | Failed first attempts rotated to backup (log) | Sum |
|---|---|---:|---:|---:|---:|
| 12-16 | 00:00:07 – 13:16:15 | 918 | 41 | 45 (44 timeouts) | 1,004 |
| 12-17 | 01:24:54 – 14:55:31 | 927 | 31 | 36 (33 timeouts) | 994 |

- **A failed attempt on `trinity` followed by `trinity_backup` costs two requests, and a 120 s timeout counts.** The sums above reach the limit only if both are counted (without them: 959 and 958). VERIFIED by this reconciliation on two days, not by a provider statement.
- Neither kind is written to `aria_data.model_usage`: the forced summary call has no `log_model_usage` (`chat_engine.py:814-826`), and rotated attempts are only logged as text (`llm_gateway.py:582-588`). The table also stores the alias `trinity` for every row, so backup-model answers are not distinguishable.
- 37 of 42 forced summary calls in 30 h were triggered by an empty final answer (`content=''`), 4 by blocked delegation.
- The LiteLLM proxy path used by skills made 1 OpenRouter call in three days (`litellm."LiteLLM_SpendLogs"`); practically all quota goes through the gateway. Sentiment (MLX, 413–663 calls per day) and embeddings (Ollama, 707–960 per day) use no quota.

### 6c. Requests per job

| Job (agent) | Runs per day scheduled | Sessions in 3 days | Calls in 3 days | Calls per run | Share of logged calls | Demand per day if never blocked |
|---|---:|---:|---:|---:|---:|---:|
| work_cycle (aria) | 96 | 182 | 1,803 | 9.9 | 60.2% | 950 |
| Delegated sessions (devops 66, analyst 35, creator 30, memory 3) | ~71 | 134 | 915 | 6.8 | 30.5% | 485 |
| six_hour_review (aria) | 4 | 8 | 80 | 10.0 | 2.7% | 40 |
| memory_bridge (memory) | 8 | 15 | 40 | 2.7 | 1.3% | 21 |
| browser_research (creator) | 1 | 4 | 39 | 9.8 | 1.3% | 10 |
| morning_checkin (aria) | 1 | 3 | 38 | 12.7 | 1.3% | 13 |
| daily_reflection (aria) | 1 | 3 | 19 | 6.3 | 0.6% | 6 |
| maintenance_cycle, session_cleanup (devops) | 3 | 6 | 23 | 3.8 | 0.8% | 12 |
| Social chain: brief 10, post 5, publish 9, x 9 | 4 | 4 (12-15 only) | 33 | 8.3 | 1.1% | 33 |
| roundtable_architecture_review and other weekly jobs | ~0.6 | 1 | 7 | 7 | 0.2% | ~4 |
| **Total logged** | | **360** | **2,997** | | 100% | **~1,574** |
| Unlogged summary calls and failed attempts (+8.5%) | | | ~250 | | | ~134 |
| **Demand** | | | | | | **~1,700 against 1,000** |

- One work cycle with its delegation costs 9.9 + 0.74 × 6.83 = 14.9 logged calls, about 16.2 requests with the unlogged part. The quota therefore lasts about 54–62 cycles (13.3 h on 12-16, 13.5 h on 12-17).
- Left for interactive chat and the social chain after exhaustion: nothing. The social chain needs 33 requests between 17:40 and 18:45 UTC; an interactive turn needs 2–3.
- Projection for today (HYPOTHESIS): by 13:43 UTC 666 logged successes + 24 forced summaries + 36 rotations = about 726 requests since 03:10, about 69 per hour. The remaining 274 end at about 17:40 UTC (± 45 min), again during the social chain.
- A per-cycle cap, measured on the same 182 cycles: capping the orchestrator at 10 calls removes 352 of 1,803 calls (19.5%; 74 cycles reach the cap), at 12 calls 217; capping delegates at 8 removes 133 of 915.

### 6d. Three budget designs

| | Design A: cadence and caps | Design B: reserved allowances | Design C: lean cycle |
|---|---|---|---|
| Change | `work_cycle` every 30 min; `tool_budget` on cron sessions (10 orchestrator iterations), delegates 8 | Gateway counts requests per UTC day and per class and refuses a class that would eat another's reserve; scheduler puts the class into session metadata | Scheduler pre-fetches the cycle inputs; closing writes are batched; delegation returns the answer only |
| Arithmetic | Capped cycle: (1,803 − 352)/182 = 8.0 + 0.74 × (915 − 133)/134 = 4.3 → 12.3 logged, 13.3 requests. 48 × 13.3 = 640; other jobs 150; **total 790, 210 spare**. Without caps 48 × 16.2 + 150 = 928 (72 spare). At 60 min without caps: 24 × 16.2 + 150 = 539 (461 spare) | Reserves: interactive 100, social chain 50 (33 measured × 1.5), other scheduled jobs 150; work cycle and delegates 700. 700 / 16.2 = 43 cycles; pace it at 700/24 = 29 requests per hour, or combine with a 30-min cadence (48 × 16.2 = 778, about 5 cycles skipped late in the day) | Orchestrator 4.6 read-only iterations → ~1.5 and 5.3 closing iterations → ~2.5: about 5 calls + 0.74 × 5.8 = 9.3 logged, about 9.8 requests. At 30 min: 470 + 150 = **620, 380 spare**. At 20 min: 706 + 150 = 856. At 15 min: 941 + 150 = 1,091, still above the limit |
| Cost in autonomy | Scheduled cycles 96 → 48, but only 53–75 run today, all inside 13.5 h, followed by 9–11 dark hours; the real change is 48 cycles spread over 24 h. 41% of cycles reach the cap and continue in the next cycle | Work cycles can be refused while requests remain; release unused reserves on a timetable (social after 19:00 UTC, interactive after 22:00 UTC). Sizes are Najia's decision | The model no longer chooses what to read first in a cycle; less exploration per cycle |
| Size | S (configuration and one metadata field) | M (gateway, scheduler, persistence through the ORM) | M (scheduler, cron prompt, `agent_manager`) |

Useful with any design: (d) cooldown until the provider's reset time, persisted, which returns 1.5–3 hours per day and one request; reading `free_model_daily_requests {used, limit, remaining}`, which the provider documents for `GET /api/v1/key`; `src/api/routers/providers.py:41-66` already calls the key endpoint (`/api/v1/auth/key`) for the balance and does not read that field (HYPOTHESIS: the field is returned on that path and the GET is not counted as a free-model request); (c) moving daily jobs to just after 00:00 UTC protects them without code, but the hours of the social chain are a product decision and a reserve (design B) protects it at any hour.

## 7. Latency

- **The 83–152 s figure is not the duration of a call.** On the REST path `latency_ms` is the time since the start of the turn: `iter_latency = time.monotonic() - overall_start` (`chat_engine.py:571`, also `:628`). It includes all earlier calls, tool execution and the delegated session (`spawn_focused_agent` averages 78.9 s). The failed row of 12-16 13:16:15 has 390,103 ms for a call that returned an error at once.
- **True call time** (time from the previous message row to the assistant row, 2,628 calls): average 17.1 s, median 6.8 s, p90 43.0 s, p99 136.6 s, maximum 195 s. The recorded average for the same rows is 119.8 s. First calls of a work cycle (45k tokens in): median 6.2 s.
- **Prompt size explains a few seconds.** Correlation of call time with input tokens 0.118, with output tokens 0.385; about 12.3 s per 1,000 output tokens with an 8.4 s intercept. For calls with fewer than 200 output tokens the median is 2.9 s below 40k input, 4.2 s at 40–60k, 6.0 s at 100k and above.
- **Output, mostly reasoning, explains most.** A work cycle produces 24,963 characters of `thinking` on average. Cron and delegated turns pass `enable_thinking=False` (`scheduler.py:782`), which sends no reasoning parameter at all (`llm_gateway.py:496-499`), so the provider's default applies. The `thinking_params` of `models.yaml` are never sent: `build_thinking_params` is called with the provider string (`openrouter/openrouter/free`), which does not resolve to a catalog entry and returns `{}` (measured offline), and it is only called when thinking is enabled although the configured value is `reasoning: {enabled: false}`.
- **Timeouts.** `LLM_TIMEOUT = 120.0` is a class constant (`llm_gateway.py:441`); `routing.timeout: 300` and `retries: 2` in `models.yaml` are not read by the gateway. 77 calls (2.9%) took 120 s or more, which is a timeout on `trinity` followed by the backup; they account for about 21% of all call time (77 × ≥ 120 s of 44,900 s) and each costs a second request. `acompletion` is called without `num_retries`, so there is no hidden retry layer.
- Local time is small: the first call includes embedding, the archive `ILIKE` and token counting and still has a 6.2 s median.

Commands: `lag(created_at) OVER (PARTITION BY session_id ORDER BY created_at)`, `corr()`, `regr_slope()` over `chat_messages_archive`; `Q "SELECT tool_name, avg(duration_ms) FROM aria_data.skill_invocations …"`.

## 8. Quick wins and structural changes

Tools offered and used per agent, 12-15 to 12-17 (`skill_invocations` has no job column, so this is per agent):

| Agent | Tools offered | Distinct tools used | Tools covering 95% of calls | Schema of the used set | Schema of the 95% set |
|---|---:|---:|---:|---:|---:|
| aria | 200 (21,934 tokens) | 69 in 17 of 25 skills | 21 | 7,818 tokens | 3,336 tokens |
| devops | 116 | 32 | 15 | 3,087 | 2,200 |
| analyst | 159 | 38 | 24 | 4,050 | 3,135 |
| creator | 151 | 22 | 14 | 2,951 | 2,350 |
| memory | 124 | 19 | 16 | 2,532 | 2,351 |
| publisher | 45 | 9 | 9 | 1,191 | 1,191 |

- `aria` never used `rpg_campaign`, `rpg_pathfinder`, `input_guard`, `browser`, `hourly_goals`, `memory_compression`, `ollama` or `moonshot` in the window: 28,164 characters of schema per call (37 RPG tools are 16,744 of them). 24 of the 49 `api_client` tools were unused (8,913 characters). 84% of `aria`'s tool calls go to `api_client`.
- Mind files that could be loaded by job type (none is a soul or identity file; this is about where and when they load): `SECURITY.md` is 364 tokens of hard rules (lines 1–33) followed by 2,923 tokens of implementation documentation; `SKILLS.md` and `TOOLS.md` (6,310 tokens) repeat the `api_client` reference three times and duplicate the schemas; `GOALS.md` holds two versions of the work cycle (518 + 1,594 tokens); `AGENTS.md` has 1,114 tokens on RPG, `aria_talk` and `aria-local` agents. `RPG.md` is already loaded for RPG agents only; for `aria` the RPG cost is in the tools.
- **A lean work-cycle request**: IDENTITY 681 + SOUL 749 + AGENTS without the RPG part 2,259 + SECURITY hard rules 364 + GOALS head 518 + TOOLS "three rules" 840 = 5,400 tokens of system prompt; used-set tools 7,800; cron prompt 1,700; semantic recall 700; history about 7,800 once the delegation result is reduced to its answer and reasoning is not re-sent. About 15,600 tokens on the first call (today 45,200) and about 23,400 on an average call (today 63,800).

| Rank | Change | Requests saved per day | Tokens saved per call | Risk to behaviour |
|---|---|---|---|---|
| 1 | Cooldown until the provider reset, persisted | 1, plus 1.5–3 h of availability | 0 | None |
| 2 | `work_cycle` every 30 min | demand −770 | 0 | Fewer scheduled cycles; see design A |
| 3 | Cap of 10 orchestrator and 8 delegate iterations | ~130 at 48 cycles | 0 | 41% of cycles end at the cap |
| 4 | Reserve for interactive chat and the social chain | 0 (moves them) | 0 | Work cycle can be refused |
| 5 | Pre-fetch cycle inputs in the scheduler | ~3 per cycle: 144 at 48 cycles | −3,400 (`HEARTBEAT.md` no longer in history) | Less choice for the model |
| 6 | Delegation returns the answer and paths only; cap on any tool result | indirect (no lost delegations) | about −6,000 on the average work-cycle call | Orchestrator sees less of the delegate's evidence |
| 7 | No forced summary call for an empty final answer in cron sessions | 30–40 | 0 | Summary text taken from the last tool results |
| 8 | Timeout from `models.yaml`, tested at 180 s for cron | up to 35–45 (HYPOTHESIS) | 0 | Slower failure detection |
| 9 | Tool profile per job | 0 direct | −9,400 (drop unused skills and unused `api_client` tools) to −14,100 (used set) for `aria` | A missing tool gives an `UnknownToolError`; `skill_guide` stays available |
| 10 | Mind files per job type | 0 direct | −13,000 for the work cycle | Rules now read on every call are absent; needs a review of the hard rules that stay |
| 11 | Do not re-send reasoning to providers that do not need it; decide the reasoning setting for cron | 0 direct | −2,400; shorter calls if reasoning is reduced | Answer quality on free models unknown (HYPOTHESIS) |
| 12 | No archive recall for cron and delegated sessions | 0 | −600, and one `ILIKE` on an 830 MB table per turn | None found: it returns the cron prompt itself |

## Findings

1. **P0 — Demand is about 1,700 requests per day against 1,000, and nothing is reserved.** `work_cycle` and its delegates use 91% of the logged calls; the quota ended at 13:16 UTC on 12-16 and 14:55 UTC on 12-17; everything later failed. Section 6c. VERIFIED.
2. **P0 — The cooldown is a fixed 6 h in process memory and outlasts the provider reset.** The probe 6 h after the error still falls before 00:00 UTC and starts a second block: 1 h 25 lost on 12-17, 3 h 10 on 12-18. The reset time is in the error and unused. `llm_gateway.py:302-313`, `models.yaml:161-164`. VERIFIED.
3. **P1 — 8–9% of the quota is spent on requests that `model_usage` does not record.** Timeouts on `trinity` retried on the backup (44 and 33 per day) and forced summary calls (41 and 31). 918 + 41 + 45 = 1,004 and 927 + 31 + 36 = 994. Section 6b. VERIFIED by reconciliation.
4. **P1 — 200 tool schemas (86,166 characters, 21.9k tokens) are sent on every `aria` call**; 69 tools were used in three days and 21 cover 95% of the calls. No guard counts them. Sections 1 and 8. VERIFIED.
5. **P1 — A work cycle spends 4.6 of its 8.9 tool iterations collecting context it could be given**, re-reads `HEARTBEAT.md` (13.7 KB) each time, and uses 5.3 single-tool iterations for closing writes. Section 2. VERIFIED.
6. **P1 — A delegation returns the delegate's full tool results** (average 45.8 KB, maximum 453.6 KB). When the result exceeds the budget the whole message is dropped and the delegate's requests are wasted (12-17 05:58:35). `agent_manager/__init__.py:537-550`, `context_manager.py:130-145`. VERIFIED.
7. **P1 — Latency telemetry is cumulative.** `model_usage.latency_ms` and `chat_messages.latency_ms` hold the time since the turn started; the true average is 17.1 s (median 6.8 s), the recorded one 119.8 s. `chat_engine.py:571, 628`. VERIFIED.
8. **P2 — Reasoning is never switched off and is re-sent.** `thinking_params` is dead configuration (`thinking.py:55-68`, called with the provider string from `llm_gateway.py:498`); 25k characters of reasoning per cycle are generated, stored and sent again (about 2,400 tokens per call). Re-sending is VERIFIED; the effect of disabling reasoning is a HYPOTHESIS.
9. **P2 — The recall blocks carry no information in cron sessions.** Archive recall searches for the first 80 characters of the user message, which for a cron job is the cron prompt: all 182 work-cycle messages share them, so the block is five excerpts of the prompt itself (`memory_cache.py:517-535`; log `Archive conversation injection: 5 messages` on 42 of 43 turns). Semantic recall embeds the whole 6.5 KB prompt. Mechanism VERIFIED.
10. **P2 — Token guards ignore tool schemas and the soft notice fires only at iteration 0.** 51 calls (1.9%) exceeded `safe_prompt_tokens` as counted by the provider. Section 3. VERIFIED.
11. **P2 — WebSocket telemetry under-reports.** One `model_usage` row per turn instead of per call (`streaming.py:1447-1455`), local token estimates without tools, and cumulative reasoning attached to each tool-call entry (`streaming.py:1031-1034`). VERIFIED in code; not measured in production data (no WebSocket turn in the window, the last ones are from 12-14).
12. **P2 — Several caches are decorative.** KG cache 1.1% hits against a documented 85%; semantic-result cache 18.7% with a TTL shorter than any cron period; prompt caches of 60 s for an operation that runs every 15 minutes; snapshot history written only when a dashboard page is opened. Section 5. VERIFIED.
13. **P2 — The embedding cache stores vectors as Python float lists**: 25 KB per entry, 14 MiB now and 48 MiB at full size, in a container limited to 512 MiB and observed at 73–85%. Measured offline; its share of the live process is a HYPOTHESIS.
14. **P3 — The scheduler's 600 s limit does not stop the turn in aria-api.** 12 of 182 cycles ran longer and still completed; 4 quarter-hour slots hold a second session created by the retry. VERIFIED.
15. **P3 — Latent or small.** Idempotency cache keyed by `tool_call_id` alone (no collision observed); prompt-cache key omits `mind_files`; four unbounded in-memory structures; `routing.timeout` and `routing.retries` unused; gateway keeps `models.yaml` for the process lifetime. VERIFIED in code.
16. **P3 — Outside this review's scope:** aria-brain logs `LLM call failed: 'LiteLLMSkill' object has no attribute 'chat'` (12:53 UTC today). It consumes no quota. VERIFIED as a log line only; cause not analysed.

## What is good and should be kept

- The prompt order: static mind files first, goals and date last, recall after them; stored once per session, so the prefix is stable inside a turn.
- One shared `quota_key` for both free models, and no fallback attempt after a quota error. The per-minute limit is correctly not treated as daily exhaustion.
- Retry and quota policy declared in `models.yaml`, with model names nowhere else.
- Per-agent `mind_files` and skill lists: specialists already run at 20–37k tokens per call against 64k for the orchestrator; `publisher` is isolated with 4 skills.
- The delegate budget (10 iterations, 150 s), enforced by the engine and not only stated in the prompt.
- Token budget in both the REST and the WebSocket builder, the hard-limit shrink (0 aborted turns in 90 h) and the transcript normalisation after eviction.
- Local models for sentiment and embeddings: 1,100–1,600 calls per day at no quota. The LiteLLM proxy path is almost unused for OpenRouter.
- The scheduler's working-memory pre-fetch (`scheduler.py:703-738`): the same pattern is the basis of design C.
- The spend cap for paid fallbacks and the focus overlay read without a cache.

## Proposed tickets

In scheduling order. "Decision" marks tickets that need Najia.

| # | Title | Problem | Proposed change | Files | Expected saving | Risk | Size | Depends on |
|---|---|---|---|---|---|---|---|---|
| 1 | Cooldown until provider reset, persisted | Fixed 6 h block outlasts the reset; lost on restart | Parse `X-RateLimit-Reset` from the quota error, fall back to the next 00:00 UTC; store the wall-clock deadline through the ORM as the circuit breaker already does | `aria_engine/llm_gateway.py`, `aria_models/models.yaml`, `src/api/db/models.py` | 1.5–3 h per day, 1 request | Low | S | — |
| 2 | `work_cycle` cadence and iteration caps — **Decision** | 96 cycles × 16.2 requests exceed the quota alone | 30 min cadence; `tool_budget` in cron session metadata (10), delegates 8 | `aria_mind/cron_jobs.yaml`, `aria_engine/scheduler.py`, `aria_skills/agent_manager/__init__.py` | demand 1,700 → about 790 | Medium | S | — |
| 3 | Record every provider request | Summary calls, rotated attempts, real call time and answering model are not stored | Log each attempt with its own duration, the response model and cached tokens; log the summary call | `aria_engine/llm_gateway.py`, `chat_engine.py`, `streaming.py`, `telemetry.py` | none; makes tickets 4, 8, 9 and 15 measurable | Low | S | — |
| 4 | Daily request budget with reserves — **Decision** | No job class is protected | Per-class counter per UTC day in the gateway, class from session metadata, reserves 100 / 50 / 150 / 700, checked against the provider's `free_model_daily_requests` | `aria_engine/llm_gateway.py`, `scheduler.py`, `src/api/routers/providers.py`, `models.yaml` | social chain and chat always served | Medium | M | 1, 3 |
| 5 | Delegation returns the answer only; cap on tool results | 45.8 KB average, 453 KB maximum, whole result lost on overflow | Return `content` and written paths; truncate any tool result above a limit with a pointer to the artifact | `aria_skills/agent_manager/__init__.py`, `aria_engine/chat_engine.py`, `streaming.py` | about −6,000 tokens per call; no lost delegations | Low to medium | S | — |
| 6 | Pre-fetch work-cycle inputs | 4.6 read-only iterations per cycle | Scheduler adds the `HEARTBEAT.md` work-cycle section, the four memory keys and the goal candidates to the prompt through existing API GETs; the prompt asks for the closing writes in one message | `aria_engine/scheduler.py`, `aria_mind/cron_jobs.yaml` | about 3 requests per cycle | Medium | M | 2 |
| 7 | No extra request for an empty final answer | 30–40 forced summary calls per day | For cron and delegated sessions build the summary from the last tool results when the content is empty | `aria_engine/chat_engine.py`, `streaming.py` | 30–40 requests per day | Medium | S | 3 |
| 8 | Timeout policy from `models.yaml` | 120 s constant; each timeout costs a second request | Read the timeout per model; test 180 s for non-interactive sessions | `aria_engine/llm_gateway.py`, `aria_models/models.yaml` | up to 35–45 requests per day (HYPOTHESIS) | Low | S | 3 |
| 9 | Tool profile per job — **Decision** | 200 schemas per call, 69 used | Optional skill or tool list in cron job and session metadata, applied in `get_tools_for_llm`; remove RPG skills from `aria`'s scheduled sessions first | `aria_engine/tool_registry.py`, `chat_engine.py`, `scheduler.py`, `aria_mind/cron_jobs.yaml` | −9,400 to −14,100 tokens per call | Medium | M | 3 |
| 10 | Mind files per job type — **Decision** | 18.6k tokens of documents on every orchestrator call | `mind_files` override per cron job; split `SECURITY.md`, `GOALS.md`, `TOOLS.md` into a rules part and a reference part | `aria_engine/prompts.py`, `src/api/routers/engine_chat.py`, `scheduler.py`, `aria_mind/*.md` (not soul or identity) | −13,000 tokens per call | Medium | M | 9 |
| 11 | Reasoning handling — **Decision** | Reasoning never configured, always re-sent | Re-send `reasoning_content` only to models flagged as requiring it; resolve `thinking_params` by alias; choose the reasoning setting for cron | `aria_engine/llm_gateway.py`, `thinking.py`, `aria_models/models.yaml` | −2,400 tokens per call; shorter calls | Medium | S | 3 |
| 12 | Recall by session type | Archive recall returns the cron prompt | Skip archive recall for `cron` and `scoped`; embed the task part only | `aria_engine/chat_engine.py`, `streaming.py`, `memory_cache.py` | −600 tokens per call, one heavy query per turn | Low | S | — |
| 13 | Guards count tools | 1.9% of calls above the safe limit | Add the schema estimate to the pre-flight count; allow the soft notice at any iteration | `aria_engine/chat_engine.py`, `streaming.py`, `llm_gateway.py` | fewer oversized calls | Low | S | — |
| 14 | Cache clean-up | Decorative caches, float lists, snapshot written on GET | Store embeddings as compact arrays or lower the size; write snapshots from a scheduled job; correct the KG cache docstring; include tool name in the idempotency key | `aria_engine/memory_cache.py`, `src/api/routers/memories.py`, `knowledge.py`, `aria_skills/api_client/cache.py`, `tool_registry.py` | up to about 40 MiB | Low | S | — |
| 15 | `session_id` experiment | Model may change inside a cycle | Send the chat session id as `session_id`; compare response model and cached tokens | `aria_engine/llm_gateway.py` | unknown (HYPOTHESIS) | Low | S | 3 |

## Open questions for Najia

1. Which cadence for `work_cycle`: 30 minutes with caps (about 210 requests spare), 60 minutes (about 460 spare), or 20 minutes after the lean-cycle work?
2. Should a delegation stay the rule for every cycle? It is 30% of the quota (0.74 delegations per cycle at 6.8 calls).
3. How large should the reserves be for interactive chat and for the social chain, and may unused reserves be released to the work cycle late in the UTC day?
4. Should the social chain stay at 17:40–18:45 UTC behind a reserve, or move to just after the reset?
5. Is it acceptable that the work cycle no longer loads `SKILLS.md`, `TOOLS.md`, `MEMORY.md` and the documentation part of `SECURITY.md`, keeping the hard rules?
6. May `aria` lose the RPG skills in scheduled sessions and keep them in interactive ones?
7. Reasoning for scheduled work: leave the provider default, reduce it, or switch it off? This trades answer quality for call time and cannot be measured without spending quota.
8. `model_usage` shows 1,300 successes on 12-14 and 1,135 on 12-15, above the limit of 1,000. I did not find the reason (day boundary, enforcement, or another route). Do you know of a change on those days?
9. The live limit of aria-api is 512 MiB while `stacks/brain/docker-compose.yml:594` defaults to 1g. Is the lower value intended, given the 2 GiB Docker VM?
