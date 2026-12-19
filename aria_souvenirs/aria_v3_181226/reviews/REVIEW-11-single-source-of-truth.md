# Review 11 — Modularity and single source of truth (2026-12-18)

**Verdict.** The rule "one source per fact, nothing hardcoded" holds for the model catalog as read by Python logic (0 model ids in branches), for tool schemas (315 tools from 45 manifests, discovered), for the cron schedule (YAML and table agree on 21 of 21 jobs) and for prices in the dashboard (loaded from the catalog).
It does not hold where a registry is copied into a second store that can win: `llm_models` and `agent_state` carry an `app_managed` flag that freezes rows against their source file, and both disagree with their source today.
It does not hold for API paths: 28 call sites in the client, the skills and the mind package address a path or method no router serves, three of them behind registered tools; no test compares callers with routes.
It does not hold for limits: 103 numeric constants under 93 names in runtime modules, 64 literal `timeout=` arguments, and a config class of 19 fields of which 7 have no reader.
Vocabularies have no registry at all: focus types are defined in 9 Python modules, goal states in 6 maps inside one router plus the skill, the manifest and the board.
Twenty live inconsistencies are listed below (0 P0, 4 P1). The guards proposed here need no new dependency and the first five tickets are size S.

## Method and limits

Read-only. Nothing was executed against the API, the dashboard or a model. Eleven database SELECTs through the read-only wrapper, none on message tables. Probes (each count below names its probe):

| Probe | What it does | Result |
|---|---|---|
| P1 | grep of the six model ids of `aria_models/models.yaml`, their provider strings and older ids over `.py`, `.js`, `.html`, `.yaml`, `.md` separately; excludes tests, souvenirs, memories, locks, minified files | per-tree counts in section 1 |
| P2 | AST over runtime Python: `os.environ.get`, `os.getenv`, `os.environ[...]` with name and literal default | 271 reads, 137 names, 68 files |
| P3 | AST over `src/api/routers/*.py`: `APIRouter(prefix=)` and route decorators, without importing the app | 36 router files, 281 decorators (151 GET, 82 POST, 26 DELETE, 16 PATCH, 4 PUT, 2 WebSocket), 219 distinct paths, 43 with `response_model=`; plus `/api/metrics` at `src/api/main.py:555` |
| P4 | AST over `aria_skills/api_client/__init__.py`: path argument of every request call, matched to P3 after replacing `{...}` | 146 methods (139 public), 108 path call sites |
| P5 | AST over `aria_skills`, `aria_mind`, `aria_agents`, `aria_engine` (not `api_client`): generic `api.get/post/put/patch/delete("/...")` calls matched to P3 | 104 call sites in 21 files |
| P6 | regex over `src/web/templates` and `static/js`: `${API…}/path` and `"/api/path"` literals matched to P3 | 195 literals in 47 files (lower bound) |
| P7 | AST: module- and class-level `UPPER_CASE = number`, literal `timeout=` and `max_tokens=` keyword arguments | 103 constants, 93 names, 185 files scanned; 64 `timeout=` sites, 16 distinct values |
| P8 | AST: agent ids in comparisons, parameter defaults and dict literals; grep of quoted ids | section 3 |
| P9 | JSON parse of `aria_skills/*/skill.json`; `skill__tool` tokens in Python, templates, mind files | 45 skills, 315 tools, layers 0:1, 1:1, 2:9, 3:29, 4:4, unset:1 |
| P10 | SELECTs: row counts, vector column types, `llm_models`, `agent_state`, `focus_profiles`, `cron_jobs` (no secret columns) | sections 1, 3, 4, 6 |
| P11 | regex over `src/api/db/models.py` and `stacks/brain/init-scripts/*.sql`: table and index names | 44 ORM tables, 43 in init SQL |
| P12 | YAML parse of `stacks/brain/docker-compose.yml` | 17 services |

Limits. `.env` files were not read, so the effective value of an environment variable is known only where `docker inspect` shows a consequence. P6 is a regex and misses paths built by concatenation. P4 and P5 match paths and methods, not response keys. Response-key mismatches were not re-measured; Review 1 finding 10 stands. Behaviour claims derived from code only are marked HYPOTHESIS where a runtime check would be needed. Reviews 6 and 7 are built on, not repeated. `aria_memories/` and `aria_mind/soul/` were not reviewed.

## Registry map

| Fact or list | Single source | Consumers must read it through | Bypasses today (probe) | Guard that fails on a new bypass |
|---|---|---|---|---|
| Model ids, provider strings, context sizes, prices, task routing | `aria_models/models.yaml` | `aria_models.loader` accessors; `GET /models/config`, `/models/pricing` | 0 ids in Python logic; 3 other readers of the file (`models_config.py:25-52`, `models_sync.py:37-39`, `scripts/generate_litellm_config.py:28`); table `llm_models` with 3 frozen rows; 5 documents (Review 6) | G2 no model literal; G10 generated config current |
| Model call path, timeout, retries | `models.yaml` `providers`, `routing` | one gateway function | gateway uses the SDK and a constant (`llm_gateway.py:441, 504, 661`); 10 HTTP call sites to the proxy in 8 modules; 1 skill direct to the provider (`moonshot/__init__.py:122`) | G3 every catalog key has a reader |
| Embedding dimension | `models.yaml:122` | a loader accessor (missing) | 11 literals in 6 Python files, 3 in init SQL, 4 in one template | G8 |
| Tools and their schemas | `aria_skills/<skill>/skill.json` | `ToolRegistry.discover_from_manifests` | 3 hand lists: `aria_skills/__init__.py` (39 imports), `aria_mind/skills/_skill_registry.py:23` (42 entries), 6 unread `skill.yaml` | existing `test_prompt_docs_registered_tools.py`, `test_tool_contracts.py:10` |
| Agents: id, parent, focus, model, mind files, isolation | `aria_mind/AGENTS.md` yaml blocks | `agents_sync` → `agent_state` → `GET /engine/agents` | 9 of 12 rows `app_managed` (P10); second parser `aria_agents/loader.py`; 4 name-keyed maps in code | G6 agent ids exist |
| Agent skills (effective) | manifests (`layer`, `focus_affinity`, `exclusive`) + `agent_state.skills` | `ToolRegistry.build_agent_skill_map` (`tool_registry.py:582`) | `skills:` lines in `AGENTS.md` are a seed only and are sent to the model | generated block in `AGENTS.md` (D-15) |
| Focus types | none | proposed: `focus_profiles` served by `GET /engine/focus` | 9 Python modules, 1 template select, `models.yaml` `focus_for`, manifests | G7 |
| Scheduled jobs | `aria_mind/cron_jobs.yaml` | `cron_sync` → `cron_jobs` → `GET /engine/cron` | 3 name-keyed sets in code, 2 lists in one template, 2 mind documents | existing `test_cron_jobs_agents_hold_their_tools.py`; G11 |
| API paths | route decorators | proposed: a generated path table used by a contract test | 28 call sites without a route or method (P4, P5); 195+ literals in templates | G1, G12 |
| Response shapes | none for 238 of 281 routes | `response_model` or a recorded contract | 128 key reads in 28 skill files; 23 `a || b` key fallbacks in 20 templates | G13 (with S-160) |
| Tables, columns, indexes | `src/api/db/models.py` | `ensure_schema()` | init SQL (43 tables, 153 indexes), `_column_migrations` (11 entries), live column type differs on 2 tables | G9; S7-12 |
| Limits and tunables | none | proposed: one limits group in `aria_engine/config.py` + `GET /engine/limits` | 103 constants; 10 names defined in two modules, 1 with two values | G4 |
| Environment variables | `aria_engine/config.py`, `src/api/config.py` | settings objects | 232 of 271 reads outside them; 16 names with more than one default | G5 |
| Services, images, ports | `stacks/brain/docker-compose.yml` | generated table; `GET /status` | 12 typed entries in `src/web/app.py:233-358`; 9 in `src/api/config.py:57-66`; 6 documents (Review 6) | G10 |
| Work states and columns | none | proposed catalog served by the API (work-tracking redesign) | 6 maps in `routers/goals.py`, skill, manifest, board template, `prompts.py:301` | G14 |
| Pages and navigation | none | proposed page list in `src/web` | 80 routes in `app.py`, 49 links in `base.html`, typed separately | G11 |
| Counts and lists in documents | the registries above | `scripts/generate_reference_docs.py --check` (Review 6 D-8) | Review 6 Accuracy table | Review 6 guards 3 and 5 |

## 1. Models — SPLIT, disagreement exists today

- **What holds.** P1 finds no model id in Python logic outside `aria_models`. Callers resolve by task: `get_embedding_model()` (`routers/memories.py:279`, `sentiment.py:72`, `analysis.py:54`, `memory_file_ingest.py:125`), `get_task_model()` (`memories.py:581-582`, `conversation_summary/__init__.py:214`), `get_primary_model()` (`aria_engine/config.py:24`). The ids found in `aria_engine` are in docstrings (`context_manager.py:64,73`, `llm_gateway.py:101,104`, `routing.py:323-324`, `chat_engine.py:93`). Retry and quota policy is read from the catalog (`llm_gateway.py:277-309`).
- **Dead configuration.** No reader exists for `providers.litellm.baseUrl` (`models.yaml:10`), `dimensions` (`:122`), `model_priority_order` (`:4`); `routing.timeout` and `routing.retries` (`:20-21`) are returned by `get_routing_config` (`loader.py:439-440`) and never used by the gateway. Six loader functions have no caller outside the package: `build_litellm_config_yaml`, `build_litellm_config_entries`, `get_timeout_seconds`, `build_agent_routing`, `build_agent_aliases`, `build_litellm_models` (grep). `EngineConfig.litellm_base_url` (`config.py:42`) has 0 readers.
- **Timeout stated three ways.** 300 (`models.yaml:20`), 600 as the loader default (`loader.py:439`, `:546`), 120.0 as the constant in force (`llm_gateway.py:441`).
- **Three call paths.** SDK direct in the gateway (`llm_gateway.py:504, 661`); HTTP to the proxy for embeddings at 5 sites (`memories.py:278`, `sentiment.py:71`, `analysis.py:53`, `memory_file_ingest.py:132`, `sentiment_analysis/__init__.py:249`) and for chat at 5 sites (`memories.py:601`, `sentiment_analysis/__init__.py:388`, `memory_compression/__init__.py:262`, `litellm/__init__.py:140`, `llm/__init__.py:201`); one skill direct to the provider (`moonshot/__init__.py:122`). The proxy URL is read with three variable names and two defaults: `LITELLM_URL` 14 times with one default and once with a `/v1` suffix (`llm/__init__.py:116`), `LITELLM_PROXY_URL` (`litellm/__init__.py:48`), `LITELLM_BASE_URL` (`config.py:44`, unread) (P2).
- **Second store.** `sync_models_from_yaml` skips rows flagged `app_managed` (`models_sync.py:98`). P10: `trinity` is `app_managed`, `enabled = false`, provider string `openrouter/arcee-ai/trinity-large-preview:free`, context 131,072, last updated 2026-05-13; the catalog says `openrouter/openrouter/free`, 262,144 (`models.yaml:152-158`). `kimi` and `qwen3.5_mlx` are frozen too. `GET /models/available` reads the table first and filters on `enabled` (`models_config.py:103-143`); `/models/config` and `/models/pricing` in the same file read the YAML (`:63-98`, `:174-203`). The gateway reads the YAML (`llm_gateway.py:151-152`), so calls work while the chat selector is built from a list without the primary model (selector content: HYPOTHESIS, page not loaded).
- **Generated proxy config.** `stacks/brain/litellm-config.yaml:3` records source hash `94ba55c3…`; the catalog's hash today is `8f08c001…` (`shasum`), the catalog having changed on 2026-12-14 (`git log`). The six model lines still match. The generator writes the catalog price, which is per million tokens (`pricing.js:61`), as `input_cost_per_token` (`generate_litellm_config.py:138-139`; result `litellm-config.yaml` kimi block: 0.56 and 2.94) and the context window as `max_tokens` (`:137`), while the unused second generator in the loader says "max_tokens = output token cap, NOT context window" (`loader.py:520-521`). The script has no check mode (`:247-257`). This matters once every call goes through the proxy; it may also explain the $8,743.60 on `/sessions` (Review 5 finding 10): HYPOTHESIS.
- **Other leaks.** `focus_profiles.model_override` holds `qwen3-coder-free` and `qwen3-mlx` (P10), neither in the catalog; the pool detects it and falls back (`agent_pool.py:165-171`). Provider families are inferred by substring in `telemetry.py:105-111` and `pricing.js:102-108`; an unknown model is priced 0.50 / 1.00 (`pricing.js:83`). `models.html:455-485` and `aria-common.js:175-176` read a `kimi` key by name. `tests/check_architecture.py:100-117` checks model literals in `src/` only.
- Markdown (P1): mind files name `trinity` 18 times in 4 files and `trinity_backup` 13 times in 2; other documents 27 and 4. Review 6 lists the five documents that describe `trinity_backup` as another model.

## 2. Tools and skills — MOSTLY

- The manifests are read by `tool_registry.py:266-347`, `aria_skills/registry.py:203-215` and `catalog.py:7-33`. P9: every `skill__tool` token in `cron_jobs.yaml` (76 references, 36 distinct), `TOOLS.md` (68), `SKILLS.md` (44), `GOALS.md` (25), `HEARTBEAT.md` (10), `AGENTS.md` (6) is registered; the one stale name is `api_client__read_artifact_by_path` in `MEMORY.md` (Review 1 finding 16). Templates contain 0 tool names. Runtime Python holds 42 tool-name literals in 8 files, all registered (22 in `focus/__init__.py`, 8 in `tool_registry.py`).
- Leaks, all hand lists beside the manifests: `aria_skills/__init__.py` imports 39 of 45 skills by name; `aria_mind/skills/_skill_registry.py:23` lists 42, lacks `ollama`, `pytest_runner`, `skill_guide`, `x` and keeps `pytest`, and carries 70 environment reads of its own (P2); 6 `skill.yaml` files (`api_client`, `focus`, `goals`, `health`, `litellm`, `research`) have no Python reader (grep); `aria_skills/pipelines/` has no manifest.
- The layer of each skill is typed in seven documents (Review 6 duplication map); the `focus` manifest has no `layer` key (P9).
- Guards in place: prompt documents against the registry, cron jobs against agent tools, manifest parameters against handlers (`tests/unit/test_tool_contracts.py:10`).

## 3. Agents — SPLIT, disagreement exists today

- **Three stores.** `AGENTS.md` (12 blocks, parsed by `src/api/agents_sync.py:39-120` and again by `aria_agents/loader.py:205-225`), `agent_state` (12 rows), and the skill computation from manifests. With auto-wiring on, the `skills:` line of an existing agent is not written to the table (`agents_sync.py:180-181`); with `app_managed` the whole row is skipped (`:168`). P10: 9 of 12 rows are `app_managed`.
- **What the model is told and what runs.** `AGENTS.md` lists 11 skills for `aria`, 6 for `memory`, 3 for `publisher`; the table holds 25, 18 and 4. `schedule` is declared for `aria` and absent from its row. The file is a mind file, so the shorter list is prompt input. `tool_registry.py:580` caps an agent at 25 skills.
- **Name-keyed code.** `AGENT_RATE_LIMITS` is keyed on `main`, `aria-talk`, `aria-analyst`, `aria-devops`, `aria-creator`, `aria-memeothy` (`session_protection.py:37-44`); no agent has one of these ids (P10), so the lookups at `:388` and `:610` always return the default. `agent_state.rate_limit` and the `rate_limit` keys in `AGENTS.md` are the other two sources. `DELEGATE_AGENTS = ("devops", "analyst", "creator", "memory")` and `FOCUS_TO_AGENT` (`agent_manager/__init__.py:372, 385-391`); display names per id (`agents_sync.py:93-99`); a roundtable with three typed ids (`aria_mind/heartbeat.py:770`). P8: 5 comparisons on an agent id in 4 files, 11 parameter defaults in 7 files, 4 dict literals with two or more ids; a quoted `aria` or `main` used as an agent id in 24 files (grep).
- **Focus vocabulary has no source.** Defined or enumerated in `aria_mind/soul/focus.py:41` (identity, not to be changed), `aria_agents/base.py:24-66`, `aria_agents/loader.py:214-224`, `tool_registry.py:566-574`, `routing.py:41-52`, `routers/engine_focus.py:100-260` (seed of 8), `agent_manager/__init__.py:385-391, 447-454`, `graph_sync.py:29-39` and `scripts/generate_skill_graph.py:29` (same table twice), plus `models.yaml` `focus_for` and each manifest's `focus_affinity`. The sets differ: `focus_profiles` has 8 rows (P10: creative, data, devsecops, journalist, orchestrator, research, rpg_master, social; the planner estimate of 0 was wrong); agents use `memory` and `conversational`, which have no profile; `models.yaml:147` names `trader`, which has none.
- **Mind files per agent** are defined in `AGENTS.md` (`mind_files`), in `aria_agents/base.py:50-66` (`ROLE_DEFAULT_MIND_FILES`) and as a load-all default in `prompts.py:134-135`.
- UI: templates hold no agent id except one option (`engine_agents_mgmt.html:352`); agent pages read `/engine/agents` (5 templates).

## 4. Scheduled jobs — MOSTLY

- `sync_cron_jobs_from_yaml` runs at API start (`src/api/main.py:296-299`; `cron_sync.py`): inserts and updates, never deletes. P10 against the file: 21 and 21 jobs, 17 enabled, 0 differences in schedule, agent, enabled or maximum duration.
- Policy differs from models and agents: here the file always wins, so an edit made through the cron routes is overwritten at the next start (possible, not observed).
- Name-keyed code: duration by job name (`cron_sync.py:58-69`) although 10 jobs already carry `max_duration_seconds`; "productive" jobs (`scheduler.py:809-811`); cron activity names (`routers/analysis.py:566-567`).
- UI: `heartbeat.html:103-114` offers 11 job names in a filter, 5 of which are not jobs (`hourly_goal_check`, `moltbook_post`, `subagent_delegation`, `social_presence`, `subagent_management`); an icon map by job name (`:1013-1022`); "next job" computed from a 5-minute tick (`:1264-1266`) while `work_cycle` runs every 15 minutes and the API returns `next_run_at`.
- Documents: job lists in `HEARTBEAT.md` and `ORCHESTRATION.md` (10 job names each, P1 method); one job names the undeclared agent `aria-memeothy` (disabled).
- Job text carries 9 prose caps ("max 5 tool calls" … "Max 16 tool calls", `cron_jobs.yaml:13, 91, 134, 306, 329, 338, 353, 395`). The engine enforces a cap only when session metadata holds `tool_budget` (`chat_engine.py:106-123`), which only the delegation tool sets (`agent_manager/__init__.py:472`); the scheduler does not (grep).

## 5. API routes — SPLIT for paths (broken today), NO SOURCE for response shapes

- Routers are registered by a list typed three times: 35 relative imports (`main.py:565-599`), 36 absolute imports (`:601-636`), 36 `include_router` calls and two register functions (`:638-700`). The relative block lacks `sources`; `main.py:653` would raise `NameError` if the relative imports succeeded. Production starts `uvicorn main:app` (`src/api/entrypoint.sh:21`), which uses the second block.
- **Client against routes (P4).** 9 of 108 call sites have no route or the wrong method: `GET /agents`, `GET /agents/{id}`, `POST /agents`, `DELETE /agents/{id}` (`api_client/__init__.py:1979-2015`; the routes are under `/agents/db` and `/engine/agents`), `POST /schedule`, `GET|PUT|DELETE /schedule/{id}` (`:2092-2133`; only `GET /schedule` and `POST /schedule/tick` exist, `operations.py:587, 612`), `PUT /social/{id}` (`:2244`; the route is `PATCH`, `social.py:393`).
- **Skills against routes (P5).** 19 of 104 raw-path calls fail the same test. Behind registered tools: `goals__add_subtask` and `goals__complete_subtask` (`goals/__init__.py:398, 415`, no `/goals/{id}/subtasks` route), `sprint_manager` `sprint_create` (`sprint_manager/__init__.py:126`, no `POST /goals/sprints`). Others: six calls in `schedule/__init__.py:96-240`; `agent_manager._validate_model` reads `GET /models` (`:79`); `social/__init__.py:322`; the latency decorator posts every measurement to `/skill-latency` (`latency.py:68`); seven maintenance calls in `aria_mind/heartbeat.py:414-509` address `/api/agent-manager/...`, `/api/admin/maintenance`, `/api/engine/sessions/cleanup` through a client whose base already ends in `/api` (`api_client/__init__.py:62-65`), and no `agent-manager` route exists.
- **Coverage.** 71 of 219 route paths are reached by the client; 148 are not (dashboard-only or unused). 104 call sites in 21 files type a path in a skill instead of using a client method.
- **Templates (P6).** 195 path literals; the 7 unmatched are partial strings, none confirmed broken. The API base is defined at least 27 times in 12 forms under five names (`API`, `API_BASE`, `API_BASE_URL`, `API_URL`, `window.ARIA_API_BASE_URL`); Review 5 finding 3 is one consequence.
- **Response shapes.** 43 of 281 routes declare `response_model` (P3). Skills read response keys at 128 sites in 28 files; 20 templates try two key names (`data.items || data.posts`, `sources.html:314`).
- **Contract tests.** None compares client paths with routes: a grep of `tests/` for `include_router`, `.routes` and `openapi` finds router unit tests and `tests/integration/` checks that need the live API, nothing that reads the client. `scripts/generate_endpoint_matrix.py` and `generate_endpoint_call_matrix.py` already extract both sides by AST but write dated files (`:284`, `:250-251`) and have no check mode. `docs/API_ENDPOINT_INVENTORY.md:10-14` says 222 endpoints in 31 routers.

## 6. Data model — SPLIT, disagreement exists today

- Mechanism (`src/api/db/session.py:133-195`): create schemas and extensions, `CreateTable(if_not_exists=True)` per ORM table, `ADD COLUMN IF NOT EXISTS` from a list of 11 entries (`:166-181`), then indexes. Nothing alters a type or drops anything. No Alembic (Review 6); `scripts/deploy_production.sh:208` still calls it (Review 7).
- Four descriptions of the schema: ORM (44 tables), init SQL (43; lacks `cache_metric_snapshots`), the column list, `src/api/db/MODELS.md` (37 tables, Review 6), against the live database (28 + 16 = 44 tables, 223 indexes, P10).
- Live difference: `chat_messages.embedding` and its archive twin are `vector(1536)` (P10), `Vector(768)` in the ORM (`models.py:918, 995`) and in init SQL (`02-aria-engine.sql:53, 334`). Named indexes: 161 in the ORM, 153 in init SQL, 11 only in the ORM, 3 only in SQL (`idx_ecm_agent`, `idx_heartbeat_job_name`, `uq_ecm_session_client_message_id_user`) (P11).
- The dimension 768 is typed at `models.py:739, 918, 995`, `memories.py:285`, `sentiment.py:437, 632, 833, 980`, `memory_file_ingest.py:189`, `memory_cache.py:332, 334` and `memory_cache.html:595, 602, 646, 1114`.

## 7. Configuration and limits — SPLIT for environment variables, NO SOURCE for limits

- **Environment (P2).** 39 of 271 reads are in the two config modules; 232 are elsewhere (aria_mind 90, src/api 75, aria_skills 57, aria_engine 25, src/web 13). 35 names are read in more than one file; 16 have more than one default, 9 with two different values:

| Variable | Defaults | Where |
|---|---|---|
| `ARIA_ENV` | `production`, `dev`, `development` | `tracing.py:55`, `aria_engine/config.py:89`, `src/api/auth.py:32`; compose never passes it (Review 7 E) |
| `ARIA_VERSION` | `2.0.0`, `3.0.0` | `metrics.py:373`, `tracing.py:54`; also `entrypoint.py:162` (2.0.0), `src/api/config.py:115` and `pyproject.toml:3` (3.0.0) |
| `ARIA_API_URL` | with and without `/api` | 13 sites and `base.py:562`, `sentiment_analysis/__init__.py:221` |
| `ENGINE_API_BASE_URL` | service name, localhost, none | `heartbeat.py:291`, `startup.py:500`; `routers/telegram.py:87, 108`; `scheduler.py:102` |
| `ARIA_MEMORIES_PATH` | `/app/aria_memories`, `/aria_memories`, computed | 5 sites; 4 sites; `aria_engine/config.py:160` |
| `LITELLM_URL` | with and without `/v1` | section 1 |
| `LITELLM_MASTER_KEY` | empty at 11 sites, a literal at one | `aria_skills/llm/__init__.py:119` |
| `TELEGRAM_CHAT_ID` | `0`, empty, none | `social/telegram.py:178`, `telegram/__init__.py:48` |
| `ARIA_AGENT_ID` | `main`, none | `aria_mind/skills/_tracking.py:113` |

- **The config class is typed twice** in one file (pydantic class `config.py:30-119`, dataclass fallback `:126-187`, every default twice). 7 of its 19 fields have no attribute reader (grep): `litellm_base_url`, `max_concurrent_agents`, `agent_context_limit`, `scheduler_enabled`, `heartbeat_interval_seconds`, `models_yaml_path`, `ws_ping_timeout`. The concurrency limit in force is the constant `agent_pool.py:31`, repeated at `aria_agents/coordinator.py:48`.
- **Limits (P7).** 10 names are defined in two modules; one differs: `DEFAULT_TOTAL_TIMEOUT` 600 (`swarm.py:38`) and 300 (`roundtable.py:37`). Same value twice: `SEMANTIC_MEMORY_LIMIT` and `SEMANTIC_MEMORY_MIN_SIMILARITY` (`memory_cache.py:392-393`, `streaming.py:1783-1784`), `MAX_MESSAGE_LENGTH` (`session_protection.py:48`, `session_manager.py:41`), `MAX_DELEGATION_FAILURES` (`chat_engine.py:130`, `streaming.py:138`), `DECAY_FACTOR`, `COLD_START_SCORE`, `MAX_RECORDS_PER_AGENT` (`routing.py:28-30`, `aria_agents/scoring.py:39-112`), `DEFAULT_AGENT_TIMEOUT`, `MAX_CONCURRENT_AGENTS`.
- Known values: tool iterations 50 (`chat_engine.py:106`) and 20 on the WebSocket path (`streaming.py:696`); delegate 10 iterations and 150 s as a dict and again as prose in the same class (`agent_manager/__init__.py:375-378`); cache sizes and TTLs as arguments (`memory_cache.py:127-135`); recall 5 items at similarity 0.3, 500 and 400 characters (`memory_cache.py:392-393, 497, 546`); model timeout 120 s; quota cooldown 21,600 s in the catalog (`models.yaml:164, 209`); daily spend cap default in the gateway (`llm_gateway.py:261`).
- Literal `timeout=` arguments: 64 sites, values 5 (20 sites in 19 files), 30 (11), 10 (10), 15 (6), 120 (5) and eleven others.
- Container memory for aria-api: `1g` as compose default (`docker-compose.yml:594`), `512m` in `stacks/brain/.env.example:294`, 536,870,912 bytes live (`docker inspect`).
- `tests/check_architecture.py:146-168` flags ports in `src/` only, and only on lines without `getenv`.

## 8. Services — SPLIT, cosmetic disagreement today

- Compose defines 17 services (P12). The services page is a list of 12 typed in `src/web/app.py:233-358` with ports as strings; the health map has 9 ids (`src/api/config.py:57-66`). Not on the page: aria-brain, aria-browser, aria-sandbox, sandbox-egress, docker-socket-proxy, certs-init, tor-proxy, jaeger.
- The page labels PgAdmin `:5050` (`app.py:354`); compose publishes it on 5051 and 5050 is the dashboard (`docker-compose.yml:419, 466`). It shows a LiteLLM port from `LITELLM_PORT`, default 18793 (`app.py:49`, `:256`), which compose does not publish.
- Service host names as defaults: `http://litellm:4000` on 19 lines in 12 Python files, `http://aria-api:8000` on 23 lines in 9, 15 of these 42 in `_skill_registry.py` (grep); `memory_cache.html:648` prints the embedding endpoint as text.
- Documents: Review 6 Accuracy (16, 14 and 17 services; ports that are not published).

## 9. UI — MOSTLY for models, agents and skills; SPLIT for states, focus, jobs, API base, navigation

- **Built from API metadata.** Prices and provider data (`static/js/pricing.js:24-57` reads `/models/pricing` and `/models/config`; no price table in the file), the chat model selector (`/models/available`), skill pages (`/skills`, 8 templates), agent pages (`/engine/agents`, 5), the focus page (`/engine/focus`), cron pages (`/engine/cron`, 3), service status (`/status`, 6). Templates contain 0 tool names, 1 agent id, no typed counts of skills, tools or endpoints (grep).
- **Typed.** 288 `<option value>` entries in 37 templates. Focus select with `general, research, devops, creative, security, social, analysis, sprint` (`engine_agents_mgmt.html:350-358`): only three are profile ids, and a value without a profile gives an agent no overlay (`focus_overlay.py:20-32`) and no affinity skills (`tool_registry.py:617`). Board columns and status colours (`sprint_board.html:18-21, 252, 374-376, 435`). Job names (section 4). Provider order and labels (`engine_chat.html:2008-2013`). 42 colour maps in 11 templates. Home status is the literal ONLINE (`index.html:175`, Review 5 finding 8). The embedding dimension (section 6).
- **Navigation.** 80 `@app.route` functions in `src/web/app.py` and 49 links in `base.html` are maintained separately; Review 5 finding 6 lists pages without a link.

## 10. Documentation — SPLIT, disagreement exists today (Review 6)

Not redone. Each duplicated fact of Review 6 has a registry in this review and can be generated:

| Fact typed in documents | Registry | Generator input |
|---|---|---|
| service table, images, ports, networks | compose file | P12 parse |
| skill, tool and layer lists and counts | manifests | P9 parse |
| agents, their focus and mind files | `AGENTS.md` blocks | `agents_sync._parse_agents_md` |
| models and routing | `models.yaml` | loader |
| cron schedule | `cron_jobs.yaml` | YAML parse |
| routers, endpoints, client coverage | route decorators, client | P3, P4 (the two existing matrix scripts) |
| tables and columns (`MODELS.md`) | ORM metadata | `Base.metadata` |
| environment variables (`ENV.md`) | `.env.example` + P2 scan | P2 |

## 11. Prompts as code — SPLIT

- The six hard constraints are in eight documents in two versions (Review 6 duplication map). The work-cycle procedure is written four times (Review 3 section 2): the prompt copies cannot be generated without changing model input.
- Limits written as prose and not derived from the value: delegate budget (`agent_manager/__init__.py:376-378`), tool-call caps per job (section 4), the cadence "Every 15 minutes" (`GOALS.md:49, 55`) against `cron_jobs.yaml` (`work_cycle` 15m: equal today), Moltbook limits stated two ways (Review 6).
- Agent descriptions and skill lists in `AGENTS.md` are typed, not generated (section 3). Tool sections of 50 `SKILL.md` files describe functions that are not tools (Review 6 D-16).
- Any change to `aria_mind/*.md` or to job text changes model behaviour and needs Najia's validation; `SOUL.md`, `IDENTITY.md` and `aria_mind/soul/` are out of scope.

## 12. Tests and scripts — MOSTLY

- Tests name model ids at 51 places in 10 files as fixtures; five files under `tests/` read the loader instead. `http://localhost:8000` appears 14 times in 10 test files and 11 times in 9 scripts; on this host that address is production (Review 6 D-4).
- `tests/check_architecture.py:44-48` keeps a fallback list of nine model ids from other providers.
- `scripts/talk_to_aria.py:90, 160` embeds model names in question text. `scripts/generate_skill_graph.py:29` duplicates the focus table of `src/api/graph_sync.py:29`.
- Generators exist for the proxy config, the endpoint matrix, the skill audit and the skill graph; none has a check mode and two write file names that contain a date.

## Live inconsistencies today

P0 none. P1 wrong behaviour in production; P2 misleading information to the operator or the model; P3 latent or cosmetic.

1. **P1 — Registered tools call routes that do not exist.** `goals__add_subtask`, `goals__complete_subtask`, `sprint_manager` `sprint_create`; in total 28 call sites (9 client, 12 skills, 7 mind) without route or method. Section 5. VERIFIED statically.
2. **P1 — The model path is not the configured one.** Catalog: proxy, timeout 300, 2 retries; gateway: SDK direct, 120 s, no retries; three paths in all. Section 1. VERIFIED. Najia decided today for the proxy.
3. **P1 — `llm_models` disagrees with the catalog.** Primary model row disabled and pointing at another provider model since 2026-05-13; three rows frozen. Section 1. VERIFIED (P10).
4. **P1 — The latency decorator and the mind maintenance cycle post to absent routes** (`latency.py:68`; `aria_mind/heartbeat.py:414-509`), so skill latency and four maintenance steps record nothing. VERIFIED statically; runtime log not read.
5. **P2 — Generated proxy config is stale and uses the wrong unit.** Hash differs from the catalog; price per million written as price per token; context window written as `max_tokens`. Section 1. VERIFIED in files; effect on recorded spend HYPOTHESIS. It becomes P1 when paid calls go through the proxy.
6. **P2 — `ARIA_ENV` has three defaults and is not passed.** One reader assumes production, two assume development, so traces are labelled production while the production-only checks at `aria_engine/config.py:89` and `src/api/auth.py:32-45` are off. VERIFIED in code; no effect while the keys are set (Review 4 finding 12, Review 7 E).
7. **P2 — Per-agent rate limits never match an agent.** `session_protection.py:37-44`. VERIFIED.
8. **P2 — `AGENTS.md` tells each agent a skill list that is not the one it holds** (11 against 25 for `aria`). Section 3. VERIFIED.
9. **P2 — The focus select of the agent page offers five values that are not profiles.** Section 9. VERIFIED in code; effect on a real agent not observed.
10. **P2 — Cron filter lists five jobs that do not exist and omits 15 that do; "next job" assumes 5 minutes.** Section 4. VERIFIED.
11. **P2 — `trinity_backup` and the model priority are described wrongly in documents and three mind files.** Review 6. VERIFIED there.
12. **P2 — Embedding columns of the chat tables are 1536 wide in the database and 768 in the ORM.** Section 6. VERIFIED (P10). No writer exists (Review 1 finding 16).
13. **P3 — Two focus profiles name models that are not in the catalog.** Guarded at run time. VERIFIED.
14. **P3 — Version is 2.0.0 in two places and 3.0.0 in three.** Section 7. VERIFIED.
15. **P3 — Services page: wrong PgAdmin port, an unpublished LiteLLM port, 12 of 17 services.** Section 8. VERIFIED.
16. **P3 — Router list typed three times; the first copy lacks one router.** Section 5. VERIFIED; unreachable in production.
17. **P3 — aria-api memory limit: three stated values.** Section 7. VERIFIED.
18. **P3 — Seven config fields with no reader; the same limit as a field and as two constants.** Section 7. VERIFIED.
19. **P3 — `DEFAULT_TOTAL_TIMEOUT` is 600 in one module and 300 in another.** May be intended; the shared name hides it. VERIFIED.
20. **P3 — A cron job names an undeclared agent; the `focus` manifest lacks `layer`; six `skill.yaml` files are read by nothing.** VERIFIED.

## Missing registries and metadata

Her method in each case: catalog file or ORM table → API route → `api_client` method → skill and page. "Worth it" is judged for one operator: a registry is justified when the fact is typed in three or more places or when a copy has already drifted.

| Registry | Form | Served by | Replaces | Worth it? |
|---|---|---|---|---|
| Work states: kinds, states, transitions, state → column, labels, colours | catalog file in the style of `models.yaml` | one metadata route; each item response names its allowed next states | 6 maps in `goals.py:134-138, 205-210, 375, 442, 500, 538-544`, `goals/__init__.py:239`, `goals/skill.json:22-35`, `sprint_manager/skill.json:35, 52`, `sprint_board.html`, `prompts.py:301` | Yes, once, inside the work-tracking redesign (Reviews 8a-8d). Not for the current goals code |
| Focus types | the existing table `focus_profiles`, seeded from one list | existing `GET /engine/focus` | 9 Python modules, one select, catalog and manifest vocabularies | Yes: the table and route exist; the work is deleting copies and one guard |
| Agent metadata: id, display name, focus, colour or emoji, delegable, isolated, effective skills, rate limit | `AGENTS.md` blocks → `agent_state` | extend `GET /engine/agents` | `DELEGATE_AGENTS`, `FOCUS_TO_AGENT`, `AGENT_RATE_LIMITS`, display-name map, roundtable id lists | Yes: four maps already drifted from the ids |
| Engine limits: iteration caps, delegate budget, model timeout, recall budgets, cache sizes and TTLs, message limits, retention periods, alert thresholds | one `limits` group in `aria_engine/config.py` (single class), optionally loaded from a YAML next to it | `GET /engine/limits`, read-only | about 25 of the 103 constants; prose copies in prompts built from the values | Yes for values the operator tunes, a prompt states or a page shows. No for the 20 five-second HTTP timeouts in skills: one named default in `aria_skills/base.py` is enough |
| Settings | the two config modules | accessor functions | 232 scattered reads | Yes for the 16 names with two defaults; the rest by attrition under a baseline guard |
| Cron job attributes: duration, category, tool budget, tool profile, mind files | keys in `cron_jobs.yaml` | existing `GET /engine/cron` | three name sets in code, the template lists | Yes: the keys are needed by S-169 and S-170 anyway |
| Router list | one list in `src/api/routers/__init__.py`: module, auth level | — | three typed copies | Yes: removes about 70 lines and the latent error |
| Pages and navigation | one list in `src/web`: path, template, title, group | Jinja context | 80 route functions and 49 links | Only together with the navigation rework of Review 5 ticket 5; not as a separate project |
| Services | compose file | generated table for documents; page reads `GET /status` plus generated labels | `app.py:233-358`, six documents | As part of Review 6 D-8. A run-time service registry would be over-engineering |
| Prices | already `models.yaml` → `/models/pricing` | — | `pricing.js:83` default price and `:102-108` family guesses | No new registry: add `provider_label` to the pricing response and delete the guesses |
| Embedding dimension | `models.yaml:122` | `get_embedding_dimensions()`; `/models/config` | 18 literals | Yes, inside S-164 |
| Version | `pyproject.toml:3` | `importlib.metadata` | four literals | Yes, three lines |

Not worth a registry: colours per page (a CSS token pass, Review 5 ticket 13); HTTP status strings; per-skill external URLs that have exactly one user.

## Module boundaries

**Adding a feature today** (router, tables, client section, skill, page) touches these places: a router file plus two import lines and one `include_router` line in `main.py`; classes in the single `src/api/db/models.py` (1,328 lines, 44 classes); optionally init SQL and the column list; methods in the single `aria_skills/api_client/__init__.py` (2,269 lines, 139 public methods, 49 of them tools) and its manifest; a skill directory (discovered: `tool_registry.py:313-347`); a template, a route function in `app.py` and a link in `base.html`; then the typed lists in `API.md`, `STRUCTURE.md`, `MODELS.md` and the endpoint inventory. Before the documents that is eleven edit points in nine files. Removing a feature is the same list in reverse with no check that finds leftovers.

**What is already modular.** Skills (manifest discovery, auto-wiring by layer and affinity, isolation and exclusivity flags), mind files per agent, focus overlays read from the table per turn, cron jobs from one file, models from one file.

**Smallest changes, in order.**
1. Router list in one place (`ROUTERS` in `src/api/routers/__init__.py`), imported once, looped in `main.py`. Explicit list, not directory scanning: the auth level per router is a decision that should stay visible.
2. `api_client` becomes additive: the first new module (work tracking) adds `aria_skills/api_client/<domain>.py` as a mixin of `AriaAPIClient`; the 139 existing methods are not moved. The import path `aria_skills.api_client` and the class name stay.
3. ORM likewise: a new module's classes in `src/api/db/<domain>_models.py`, imported by `models.py` so `Base.metadata` and every `from db.models import …` keep working. Do not split the existing file.
4. Page list for `src/web` when the navigation is reworked.
5. One generated reference (Review 6 D-8) so that documents are not an edit point.
After 1 to 5 a module is one router file, one models file, one client file, one skill directory, one template and four one-line registrations.

**What must not be moved or renamed.**
- `tests/check_architecture.py` matches on: directories `aria_skills`, `aria_mind`, `aria_agents` for the import rule (`:28, 75-79`); `src/` for model, secret and port scans (`:103, 123, 150`); `src/web/templates/*.html` as a flat glob (`:177`), so a template moved into a sub-folder leaves the duplicate-function check silently; `aria_skills/<skill>/…` with the allowed cross-imports `base`, `api_client`, `registry`, `pipeline`, `pipeline_executor`, `pipeline_skill`, `catalog`, `outbound_guard` (`:210-212`). A package split of `api_client` passes; a new shared module at the top of `aria_skills` needs a line there.
- Paths fixed by mounts or loaders: `aria_models/models.yaml` (`docker-compose.yml:84-86`; `/models/models.yaml` in `models_config.py:26`, `models_sync.py:37`), `aria_mind/AGENTS.md` (`agents_sync.py:26-29`), `aria_mind/cron_jobs.yaml` (`cron_sync.py:32-39`), `src/api/db` mounted as `/db` in aria-engine (`docker-compose.yml:99`), `tests/unit` (nightly job, `cron_jobs.yaml:317`).
- The five-layer rule itself: no SQL in skills, skills through `api_client`. Nothing proposed here crosses it.

## Guards

All use the standard library (`ast`, `re`, `json`, `tokenize`, `hashlib`) and PyYAML and pytest, which are already installed: no new dependency.

**Where they run.** The nightly job runs `tests/unit` in aria-engine. Mounted there: `tests/`, `pyproject.toml`, the `aria_*` packages and also `src/api` (`docker-compose.yml:82-99`). Not mounted: `src/web`, `stacks/`, `scripts/`, root documents. So guards on Python, manifests, mind files and routers go in `tests/unit`; guards on templates, compose, init SQL, generated files and documents go in a host-only directory (`tests/docs/` as Review 6 proposes, or `tests/host/`) run by the pre-commit hook, or they skip when the path is absent.

Each guard starts with a baseline file listing today's violations; the test fails on any entry not in the baseline and on any baseline entry that no longer occurs, so the list can only shrink.

| # | Guard, cheapest first | Location | Fails today on |
|---|---|---|---|
| G1 | Every path and method in `api_client` and in skill raw-path calls matches a route decorator (P3, P4, P5 as code) | `tests/unit` | 28 call sites |
| G2 | No model id or provider model string from the catalog as a code token (comments and docstrings excluded with `tokenize`) outside `aria_models` | `tests/unit`; template half on host | 0 in Python; `models.html`, `aria-common.js` |
| G3 | Every key of `models.yaml` `providers`, `routing` and each model block appears in a declared reader list that points at a loader function with a caller | `tests/unit` | `baseUrl`, `timeout`, `retries`, `dimensions`, `model_priority_order`, six uncalled functions |
| G4 | No numeric `UPPER_CASE` name defined in two runtime modules (P7 as code) | `tests/unit` | 10 names |
| G5 | Environment reads outside the config modules do not exceed the baseline; no variable has two literal defaults (P2 as code) | `tests/unit` | 232 reads; 16 names |
| G6 | Every agent id used as a dict key, a default or a cron `agent` exists in `AGENTS.md` | `tests/unit` (extend the cron guard) | `AGENT_RATE_LIMITS`, `aria-memeothy`, `aria-talk` defaults |
| G7 | Focus ids in `FOCUS_TYPE_TO_AFFINITIES`, `FOCUS_TO_AGENT`, `models.yaml` `focus_for`, manifests and the focus seed are one set, or declared aliases | `tests/unit` | section 3 |
| G8 | The integers 768 and 1536 appear as constants only where the accessor is defined | `tests/unit` | 11 sites |
| G9 | ORM table and index names equal init SQL names, if init SQL is kept | host | 1 table, 14 indexes |
| G10 | Generated files are current: `generate_litellm_config.py --check` (hash and body), reference documents `--check` | host | proxy config hash |
| G11 | Templates and static JS contain no agent id, model id, job name, focus id or state name from the registries, and define the API base in `base.html` only | host | sections 4, 9; 27 base definitions |
| G12 | Template API paths match routes (P6 as code) | host | 0 confirmed |
| G13 | Response contract: for routes with `response_model`, keys read by callers are fields of the model; for the others a recorded key list per route that changes only by a deliberate edit | `tests/unit`, with S-160 | 43 routes covered by a model today |
| G14 | After the state catalog exists: no state name literal outside it | `tests/unit` + host | — |

Also: extend `check_hardcoded_models` to `aria_engine`, `aria_skills`, `aria_agents`, or retire it in favour of G2; make its template glob recursive.

## What already holds and must be kept

- `models.yaml` as the one place for model ids, with accessors by task; the 300 s loader cache; retry and quota policy per model.
- Price and provider data served by `/models/pricing` and `/models/config`; `pricing.js` holds no price table.
- Manifest discovery and auto-wiring; the isolation and exclusivity rules; the three existing guards on prompt documents, cron tools and manifest parameters.
- `cron_jobs.yaml` → table at start, with the file winning: the simplest of the three sync policies and the only one without drift today.
- Focus overlay read from the table on each turn, without a cache (`focus_overlay.py:1-6`).
- The run-time check that a focus `model_override` exists in the catalog (`agent_pool.py:165-171`): the right behaviour for any stale reference.
- `tool_budget` in session metadata enforced by the engine (`chat_engine.py:106-123`): a limit as data, not prose.
- Templates free of tool names and of typed counts; agent, skill and cron pages built from API responses.
- `ensure_schema()` idempotent and isolated per statement; ORM in current declarative style (Review 7 C).
- The five-layer rule and its pre-commit check.

## Proposed tickets

Ids are local to this review (R11-n). Licence rule for anything added: open source, free of charge, licence permitting commercial use, because Aria's own licence reserves commercial use to Najia. No ticket below adds a library, service or model; guards use the standard library, PyYAML (MIT) and pytest (MIT), already present. D = Najia decides first.

| # | Title | Problem (evidence) | Change | Files | Risk | Size | Depends on / relation | Verification | D |
|---|---|---|---|---|---|---|---|---|---|
| R11-01 | Path contract guard and dead calls | 28 call sites without a route; 3 registered tools among them (section 5) | Add G1 with a baseline; remove the three tools from their manifests or point them at existing routes; delete the 9 dead client methods; fix `PUT` → `PATCH`; decide `/skill-latency` (add route or drop the post); correct the 7 mind paths | `tests/unit/`, `aria_skills/api_client/__init__.py`, `goals`, `sprint_manager`, `schedule`, `social`, `latency.py`, `aria_mind/heartbeat.py` | Low; a removed tool changes the tool list seen by the model | S | Extends S-160 (same test file family; S-160 keeps the response keys of memory methods). Subtasks and sprints are not rebuilt: the work-tracking redesign replaces them | G1 green with an empty baseline; `test_cron_jobs_agents_hold_their_tools` green | Tool removal |
| R11-02 | Proxy config generator: units, `--check`, one generator | Price per million written per token, context as `max_tokens`, stale hash, second unused generator (section 1) | Divide prices by 1e6; `max_tokens` from `maxTokens`; `--check` compares hash and body; delete the six uncalled loader functions | `scripts/generate_litellm_config.py`, `aria_models/loader.py`, `stacks/brain/litellm-config.yaml` (regenerated), host guard G10 | Low; the proxy reloads its config at restart only | S | Prerequisite of the "one model path through the LiteLLM proxy" ticket; supersedes Review 7 S7-16 (remove the proxy), which today's decision reverses | `--check` exits 0; kimi block shows 5.6e-07 | — |
| R11-03 | Catalog keys all have readers | `baseUrl`, `timeout`, `retries`, `dimensions` unread; three timeout values (section 1) | Gateway reads base URL, timeout and retries from `get_routing_config()`; one default; add G3 | `aria_engine/llm_gateway.py`, `aria_models/loader.py`, `tests/unit/` | Medium (timeout in force changes from 120 s) | S | Is the configuration half of the proxy ticket; S-171 covers reasoning and the per-model timeout; S-146 the cooldown policy. Do them as one change set | G3 green; unit test: a catalog timeout reaches the SDK call | Timeout value |
| R11-04 | `llm_models` is a projection of the catalog | Frozen stale rows; selector reads the table (section 1) | Remove `app_managed` for models: sync always overwrites; `/models/available` built by the loader; model edit in the UI becomes read-only or writes the YAML; validate `model_override` on write and clear the two stale values | `src/api/models_sync.py`, `routers/models_config.py`, `models_crud.py`, `engine_focus.py`, `models_manager.html` | Low | S | R11-03 | Table equals catalog after start; selector lists `trinity` | UI editing of models: keep or drop |
| R11-05 | One reader per environment variable | 16 names with two defaults; `ARIA_ENV` three; version in five places (section 7) | Pass `ARIA_ENV` in compose; accessors in the config modules for the 16 names; version from package metadata; delete the dataclass copy of `EngineConfig` and its 7 unread fields; add G5 | `aria_engine/config.py`, `src/api/config.py`, 20 call sites, `docker-compose.yml`, `tests/unit/` | Medium: `ARIA_ENV=production` switches the fail-closed checks on; rehearse first | S | Review 4 finding 12; Review 7 S7-17 (passes `ARIA_ENV`): keep one | G5 green; API starts with the production checks | Production checks on |
| R11-06 | Agents: one definition, served | Rate-limit map matches no agent; four name maps; UI focus list; `AGENTS.md` skills line (section 3) | Rate limits from `agent_state.rate_limit`; `GET /engine/agents` returns delegable, isolated, display name, emoji, effective skills; `agent_manager` reads delegable agents and the focus → agent map from it; focus select from `/engine/focus`; delete the maps; add G6, G7. The `skills:` lines in `AGENTS.md` become a generated block | `aria_engine/session_protection.py`, `aria_skills/agent_manager/__init__.py`, `routers/engine_agents.py`, `agents_sync.py`, `engine_agents_mgmt.html`, `aria_mind/AGENTS.md`, `tests/unit/` | Medium; the mind-file part changes model input | M | Agent metadata is also needed by the work-tracking redesign (assignable agents): build the route once here | G6, G7 green; a delegation to each of the four agents still resolves | `AGENTS.md` change; `app_managed` policy for agents |
| R11-07 | Cron attributes in the file, not in code | Three job-name sets; template lists; prose caps (section 4) | Keys `max_duration_seconds` on every job, `category`, `tool_budget`; `cron_sync` and scheduler read them; `heartbeat.html` builds filter, icons and next run from `/engine/cron` | `aria_mind/cron_jobs.yaml`, `src/api/cron_sync.py`, `aria_engine/scheduler.py`, `routers/analysis.py`, `heartbeat.html` | Medium (`tool_budget` limits live jobs) | S | Same keys family as S-169 (tool profile per job) and S-170 (mind files per job); Review 3 ticket 2 | Table equals file; no job name in `aria_engine`, `src/api`, templates (G11) | Budgets per job |
| R11-08 | Engine limits group | 103 constants, 10 double definitions, prose copies (section 7) | One `limits` group in the config class; about 25 values moved; `GET /engine/limits`; `DELEGATE_RULES` text built from the budget; `memory_cache.html` reads values; add G4 | `aria_engine/config.py`, `chat_engine.py`, `streaming.py`, `memory_cache.py`, `swarm.py`, `roundtable.py`, `agent_pool.py`, `agent_manager`, one router, `tests/unit/` | Low when values are unchanged | M | S-172 (guards count tool schemas, cache clean-up) and Review 10 thresholds use the same group; S-146 | G4 green; values equal before and after (unit test on the dump) | Which values are operator-tunable |
| R11-09 | Embedding dimension from the catalog | 18 literals; unread `dimensions` (section 6) | `get_embedding_dimensions()`; ORM, validation and UI read it; add G8 | `aria_models/loader.py`, `src/api/db/models.py`, `routers/memories.py`, `sentiment.py`, `memory_file_ingest.py`, `memory_cache.py`, `memory_cache.html` | Low | S | Fold into S-164 (one embedding function); the 1536 columns belong to S-181 | G8 green | — |
| R11-10 | Router list once | Three typed copies, one incomplete (section 5) | `ROUTERS` list with auth level; single import path; loop | `src/api/main.py`, `src/api/routers/__init__.py` | Low; the route set must be identical | S | Before any new module; Review 7 S7-13 (GraphQL removal) touches the same lines | P3 route set equal before and after | — |
| R11-11 | Skills: remove the parallel lists | 39 imports, 42-entry registry, 6 unread `skill.yaml` (section 2) | Delete the `skill.yaml` files; reduce `aria_skills/__init__.py` to the base exports; retire `_skill_registry.py` with `run_skill` or generate it from manifests | `aria_skills/__init__.py`, `aria_skills/*/skill.yaml`, `aria_mind/skills/` | Medium: aria-brain may still use `run_skill` (HYPOTHESIS) | S | Review 7 S7-18 (aria-brain duties) decides `run_skill` | Imports in `tests/test_imports.py`; registry discovery count 45 | With S7-18 |
| R11-12 | One schema description | ORM, init SQL, column list, live types (section 6) | Versioned steps as in S7-12; init scripts reduced to schemas and extensions, or generated from the ORM; add G9 | `src/api/db/session.py`, `stacks/brain/init-scripts/` | Medium | M | Is S7-12 plus S-181; no separate work, only the guard and the init-SQL decision | Fresh database from ORM equals live schema (names and types) | Keep or drop init SQL |
| R11-13 | Module seams for the first new module | One 2,269-line client, one 1,328-line models file (section C) | Domain file for the new module's client methods and models, re-exported; a line in `check_architecture.py` if a shared module is added | `aria_skills/api_client/`, `src/api/db/` | Low | S | Do with the work-tracking redesign, not before | Existing imports unchanged; architecture check green | — |
| R11-14 | Work-state catalog | Six maps and four other copies (section B) | As Review 8a line 353 and the synthesis: one catalog, one metadata route, router, skill and board read it; G14 | new catalog, router, skill, board | Medium | M | Part of the work-tracking redesign; not for the current goals code | G14 green | Within the redesign |
| R11-15 | Template registry literals | 288 options, 27 API base definitions, job, focus and provider lists (section 9) | API base in `base.html` only; selects built from `/engine/focus`, `/engine/cron`, the state route; services page from `/status` plus generated labels; fix the PgAdmin and LiteLLM port labels now; add G11, G12 | `src/web/templates/*`, `src/web/app.py`, host tests | Low | M | With Review 5 tickets 5, 6, 16; services table with Review 6 D-8 | G11, G12 green | — |
| R11-16 | Generated reference inputs | Counts and lists in documents (section 10) | Give D-8 the eight inputs of section 10; turn the two endpoint-matrix scripts into one generator with `--check`; generate the skills block of `AGENTS.md` and the tools section of `SKILL.md` | `scripts/`, `docs/reference/` | Low; mind-file blocks need validation | M | Is Review 6 D-8, D-15, D-16: this ticket only supplies the registry list | `--check` green | Mind-file blocks |

Order: R11-01, R11-02, R11-03, R11-04, R11-05 first (all S; together they close live items 1 to 6). Then R11-10 and R11-07 before S-169 and S-170; R11-06 and R11-08 before the work-tracking redesign; R11-09 with S-164; R11-12 with S7-12 and S-181; R11-13 and R11-14 inside the redesign; R11-11, R11-15, R11-16 with their partner tickets. S-145 and S-166 are unaffected; S-166 should record the model id as resolved by the loader, not a literal.

## Open questions for Najia

1. Which store wins when the dashboard edits a model or an agent: the file (as for cron jobs) or the table (as `app_managed` does today)? The review recommends the file for models and one explicit rule for agents.
2. May the three tools without a route (`add_subtask`, `complete_subtask`, `sprint_create`) be removed now, before the work-tracking redesign?
3. Model timeout once the gateway reads the catalog: 300 s as written, or the value Review 3 ticket 8 proposes to test?
4. `ARIA_ENV=production` in compose turns the fail-closed checks on. Is a rehearsal on a second machine wanted first?
5. May `AGENTS.md` carry a generated skills block (it is prompt input), and may job text lose its prose caps once `tool_budget` enforces them?
6. Which limits should be editable without a code change: only the group proposed in R11-08, or fewer?
7. Is init SQL still wanted, given that `ensure_schema()` creates every table?
8. Is `run_skill` with its own registry still used by aria-brain, or can it go with Review 7 S7-18?
9. Review 7 S7-16 proposed removing the LiteLLM proxy; today's decision keeps it as the only path. Confirm that S7-16 is closed in favour of the proxy ticket.
