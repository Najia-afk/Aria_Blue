# Review 6 — Documentation modularity (2026-12-18)

Verdict:
1. 114 Markdown files outside the archive and Aria's memory, 1.1 MB. No map exists: `README.md:94-108` has 13 rows, one pointing at a missing file and one repeated; 17 documents are linked from nowhere.
2. The same facts are restated in 4 to 10 places and the copies disagree. Skill layers are stated seven times, counts (services, skills, routers, tables) have up to five, and none matches the code.
3. Documents whose facts have one owner are accurate (backups: `DEPLOYMENT.md:666-697`; schedules: `aria_mind/cron_jobs.yaml`). Documents that copy facts from code are stale. This is the argument for generated reference pages.
4. The sprint prompt points at 11 files that do not exist and tells the agent to run commands that have no route. Its content is sound; its references are dated.
5. Runtime documents (`aria_mind/*.md`, per-skill `SKILL.md`) contradict the Sprint 11 decisions in places (model priority, layers, service table). They are prompt input, so each fix changes model behaviour and needs its own ticket.
6. Nothing guards any of this: the existing tests check tool names and model ids in four mind files only. Proposed: one index, generated reference, small single-owner modules, four cheap checks.

Method: read-only. Counts come from the files named in each row. Paths were extracted with a throwaway inline script (backticked paths and Markdown link targets, resolved against the file's directory and the repository root, false positives removed by hand); the script was not kept. Nothing was executed against the API; no test was run.

## Inventory

Status keys: CUR current, PART partly stale, STALE, DUP duplicate, ORPH nothing links to it, GEN should be generated from code. Sizes in KB; date is the last commit touching the file.

**Root**

| Path | KB | Last commit | Audience | Type | Status |
|---|---:|---|---|---|---|
| `README.md` | 6.9 | 2026-03-06 | contributor | overview | PART: PostgreSQL 16, Traefik v3.1, two dead links, MLX model, "local MLX" routing |
| `STRUCTURE.md` | 42.1 | 2026-12-13 | contributor | reference | PART, GEN: 25 tree entries missing on disk, 14 present items unlisted, four count tables that disagree |
| `ARCHITECTURE.md` | 29.3 | 2026-03-07 | contributor | explanation | PART: layer diagram, PostgreSQL 16, table counts, no publisher / egress proxy / tool naming |
| `API.md` | 3.9 | 2026-12-13 | contributor | reference | PART: two contradictory totals (lines 11 and 37), `src/api/alembic/` gone |
| `SKILLS.md` | 5.4 | 2026-09-26 | contributor | explanation | PART: dead link, wrong list command, fallback model name |
| `MODELS.md` | 2.9 | 2026-09-26 | operator | explanation | PART: backup model is not "Qwen 3.8"; `sentiment_tiny` unlisted |
| `DEPLOYMENT.md` | 26.8 | 2026-12-14 | operator | how-to + reference | PART: lines 666-711 current; service table, ports, SSH target, "16 services", pg16 block stale; two H1 |
| `CONTRIBUTING.md` | 9.1 | 2026-03-07 | contributor | how-to | PART: layer diagram wrong, counts, "CI checks" (no CI), full-suite command hits production |
| `CHANGELOG.md` | 31.9 | 2026-12-14 | all | record | PART: two `[Unreleased]`, one block without heading (line 80) |
| `RELEASE_NOTES.md` | 1.9 | 2026-02-28 | operator | record | STALE as a live file: describes tag `golden-v3` only |

**aria_mind/ (runtime input; `IDENTITY.md`, `SOUL.md`, `soul/` immutable)**

| Path | KB | Last commit | Loaded by | Status |
|---|---:|---|---|---|
| `IDENTITY.md`, `SOUL.md` | 2.8, 3.2 | 03-08, 02-28 | every agent (`AGENTS.md` `mind_files`) | not reviewed for content (immutable) |
| `AGENTS.md` | 12.8 | 2026-12-14 | `aria`; parsed by `aria_agents/loader.py` and `src/api/agents_sync.py` | PART: line 6 "Local → Free Cloud → Paid"; names `prompts/rpg/*.md` as system prompts that nothing loads |
| `TOOLS.md` | 10.6 | 2026-12-14 | aria, devops, analyst, creator, aria_talk, aria-local | PART: "All 40 Active Skills" (line 158), "local → free → paid" (207), cheatsheet repeated at 7 and 100 |
| `SKILLS.md` | 13.6 | 2026-12-14 | aria, creator, aria_talk, aria-local | PART: layer table (22-32) contradicts manifests; three sections appear twice |
| `GOALS.md` | 8.0 | 2026-12-14 | aria, aria_talk | PART: two documents in one file (H1 at lines 1 and 41) |
| `SECURITY.md` | 15.8 | 2026-12-14 | aria, devops | PART: two H1 (1, 34); 400 lines of module documentation for developers inside a prompt |
| `MEMORY.md` | 8.9 | 2026-03-08 | aria, analyst, memory, aria_talk | PART: example paths dated 2026-02-27 |
| `RPG.md` | 11.8 | 2026-12-14 | rpg agents | PART: two H1 (1, 41); overlaps `docs/RPG_SYSTEM.md` |
| `HEARTBEAT.md` | 13.1 | 2026-12-14 | cron jobs, through the `aria_memories` copy | CUR (restored 2026-12-14); not covered by the drift test |
| `ORCHESTRATION.md` | 12.6 | 2026-12-14 | no agent; required to exist at boot (`aria_mind/startup.py:76`) | STALE: 28 lines of mojibake, service table, cron table, `database` skill |
| `ARIA.md` | 3.6 | 2026-12-14 | no agent | PART: line 51 vs lines 68-69 on model priority; broken link line 49 |
| `AWAKENING.md` | 3.0 | 2026-02-28 | no agent; boot check (`startup.py:68`) | STALE: tor-proxy, "3-tier memory" directories |
| `USER.md`, `SOUL_EVIL.md` | 0.8, 0.4 | 02-15, 02-02 | no agent (dashboard file list, `src/api/routers/admin.py:108-111`) | ORPH at runtime |

**aria_skills/, aria_models/, src/api/db/ (inside Aria's read-only source roots)**

| Path | KB | Last commit | Audience | Type | Status |
|---|---:|---|---|---|---|
| `aria_skills/HOW_TO_ADD_A_SKILL.md` | 5.0 | 2026-03-12 | contributor | how-to | CUR, ORPH (the only guide matching auto-wiring) |
| `aria_skills/SKILL_CREATION_GUIDE.md` | 14.9 | 2026-02-21 | contributor | tutorial | PART: step 4 (line 180) predates auto-wiring |
| `aria_skills/SKILL_STANDARD.md` | 6.1 | 2026-02-21 | contributor | reference | PART: names a `database` skill; layer examples |
| `aria_skills/SKILL_AUTO_WIRING_SPEC.md` | 19.0 | 2026-03-12 | contributor | record | ORPH: implemented spec with its implementation log |
| `aria_skills/_template/README.md`, `SKILL.md` | 1.1, 1.7 | 02-10, 03-12 | contributor | template | README STALE (config in `TOOLS.md`) |
| 13 `SKILL.md`: goals, health, hourly_goals, knowledge_graph, litellm, market_data, moltbook, performance, portfolio, pytest_runner, research, schedule, security_scan | 0.9-3.0 | 2026-12-13 | agent at runtime (`skill_guide__read`) | reference | PART, GEN: 50 sections describe functions marked "no registered tool" |
| 18 `SKILL.md`: api_client, browser, ci_cd, data_pipeline, focus, input_guard, llm, memeothy, memory_compression, pattern_recognition, rpg_campaign, rpg_pathfinder, sentiment_analysis, session_manager, skill_guide, social, unified_search, x | 0.9-6.9 | 2026-12-13/14 | agent at runtime | reference | CUR by name check; `browser/SKILL.md:33-34` and `llm/SKILL.md:50` still show the non-callable `aria-x.y()` form |
| 14 `SKILL.md`: agent_manager, brainstorm, community, conversation_summary, experiment, fact_check, model_switcher, moonshot, ollama, pipeline_skill, sandbox, sprint_manager, telegram, working_memory | 0.2-1.4 | 2026-02 | agent at runtime | reference | STALE stubs (10-34 lines, no callable tool name), GEN |
| `aria_skills/pipelines/SKILL.md` | 0.3 | 2026-02-12 | agent at runtime | reference | ORPH: directory has no `skill.json` |
| `aria_models/README.md` | 1.1 | 2026-09-26 | contributor, Aria | reference | PART: backup model name; DUP of `MODELS.md:27-33` |
| `src/api/db/MODELS.md` | 6.5 | 2026-02-21 | contributor, Aria | reference | STALE, GEN: 37 models documented, 44 exist |

**docs/, plans/, deploy/, stacks/, tasks/, articles/**

| Path | KB | Last commit | Audience | Type | Status |
|---|---:|---|---|---|---|
| `docs/API_ENDPOINT_INVENTORY.md` | 42.8 | 2026-02-26 | contributor | reference | STALE, GEN: 222 endpoints / 31 routers, five routers absent |
| `docs/PRODUCTION_REVIEW_2026-10-18.md` | 61.2 | 2026-10-18 | historical | record | ORPH: dated record outside the archive |
| `docs/article_llm_self_awareness_experiment.md` | 50.1 | 2026-03-07 | public | article | DUP: identical to the `articles/` copy after its 3-line banner |
| `docs/archive/AUDIT_REPORT.md` | 37.2 | 2026-02-25 | historical | record | CUR as record (flagged historical in line 3) |
| `docs/ANALYSIS_SYSTEM.md`, `docs/RPG_SYSTEM.md` | 10.5, 11.2 | 02-25, 03-07 | contributor | explanation | not verified line by line; RPG overlaps `aria_mind/RPG.md` |
| `docs/RUNBOOK.md` | 1.5 | 2026-10-18 | operator | how-to | PART: web health on port 5000 (host port is 5050); "Start stack" (line 4) is the bare `compose up -d` that `DEPLOYMENT.md:703` forbids |
| `docs/benchmarks.md` | 1.1 | 2026-03-07 | contributor | record | CUR as record (2026-02-19 snapshot) |
| `plans/STREAMING_TOOL_PIPELINE_PROJECT.md` | 7.5 | 2026-03-03 | historical | record | ORPH: last file in `plans/` |
| `deploy/README.md` | 1.3 | 2026-02-25 | operator | how-to | STALE: root compose file, `./deploy.sh`, "14 services", ports |
| `deploy/mac/MLX_SETUP.md` | 7.4 | 2026-03-10 | operator | how-to | PART, ORPH: model differs from the installed plist |
| `stacks/brain/ENV.md` | 22.2 | 2026-12-14 | operator | reference | PART, ORPH, GEN: 196 names against 165 in `.env.example`; `OLLAMA_MODEL` still listed |
| `stacks/sandbox/README.md` | 1.3 | 2026-02-09 | operator | how-to | STALE: `aria-net`, writable `aria_memories` mount, "no internet" |
| `stacks/brain/identity_seed.default/*.md` (3) | 1.9 | 2026-03-02 | agent at runtime (seed) | runtime input | CUR; not documentation, leave in place |
| `stacks/brain/locks/*.txt` (5) | 5.1 | 2026-12-13 | operator | generated | CUR (`pip freeze` locks; not documentation) |
| `tasks/lessons.md` | 41.6 | 2026-12-14 | session prompt | record + rules | PART: 21 sections by date, standing rules mixed with bug narratives, some superseded (line 20 "9 skills bypass api_client") |
| `articles/article_llm_self_awareness_experiment.md`, `linkedin_article_llm_self_awareness.md` (+6 `.html`) | 49.8, 14.4 | 02-19, 02-15 | public | article | CUR as published text |

**prompts/**

| Path | KB | Last commit | Type | Status |
|---|---:|---|---|---|
| `PO_SCRUM_SPRINT.md` | 11.2 | 2026-03-07 | session prompt, in use | PART: see Session prompts |
| `agent-workflow.md` | 5.8 | 2026-03-07 | session prompt, in use | PART: `POST /api/engine/chat`, `status=in_progress`, CI assumptions |
| `ARIA_PROJECT_REVIEW_SWARM.md` | 12.6 | 2026-03-07 | review prompt | PART, ORPH: three missing paths, embedded March facts |
| `ARIA_AAA_SYSTEM_REVIEW_SWARM.md` | 25.0 | 2026-03-10 | review prompt | PART: "14 services", Kimi in routing |
| `ARIA_P0_ARCHITECTURE_REVIEW_COMPLETE.md` | 45.1 | 2026-03-14 | review prompt | PART, ORPH: "34 routers, 43 skills, 14 services", fallback `qwen3.5_mlx → trinity → kimi` |
| `SKILL_AUDIT_SPRINT.md` | 18.2 | 2026-03-07 | audit prompt | PART, ORPH: "43 skills", `qwen3-mlx`, `aria_skills/AUDIT.md` |
| `PO_DOC_IMPLEMENTATION_GAP_ANALYSIS.md` | 86.3 | 2026-03-07 | prompt pack | usable, ORPH; writes seven `tasks/gap_analysis_*.md` files |
| `PO_MEGA_REPO_CLEANUP_PROMPT_V2.md` | 26.2 | 2026-03-07 | prompt pack | usable, ORPH |
| `MODEL_CENTRALISATION_SPRINT.md` | 49.0 | 2026-03-07 | one-off sprint prompt | STALE, ORPH: header says PLANNED; the work is done and tested |
| `P0_SANDBOX_AND_SKILL_LOADING_AUDIT.md` | 16.3 | 2026-03-12 | record, not a prompt | ORPH: "all P0 actions executed" |
| `ARIA_COMPLETE_REFERENCE.md` | 29.5 | 2026-03-07 | reference, not a prompt | STALE, DUP of the root documents: "7 personas", "35+ skills", `stacks/brain/entrypoint.sh` |
| `rpg/*.md` (5) | 30.0 | 2026-02-22 | agent persona prompts | ORPH at runtime: named in `aria_mind/AGENTS.md:293-347`, read by no code, not in the image |
| `system_prompt.txt` | 1.1 | 2026-02-10 | prompt | ORPH, STALE: points at `aria_memories/memory/*.json` |

## Accuracy

| Claim | Where stated | Actual | Evidence |
|---|---|---|---|
| "16 services" | `DEPLOYMENT.md:393,721,745`; `prompts/PO_SCRUM_SPRINT.md:270` | 17 defined: 12 default, 5 behind profiles (tor, monitoring ×3, tracing) | `stacks/brain/docker-compose.yml` services; `sandbox-egress` (line 704) is in no document's table |
| "14 services defined, 9 auto-start" | `aria_mind/ORCHESTRATION.md:31`; `deploy/README.md:22` | 17 and 12; 11 running today (the twelfth, `certs-init`, is one-shot) | compose file; `docker ps` on 2026-12-18 |
| aria-sandbox behind a `sandbox` profile | `DEPLOYMENT.md:721,756` | no profile; default service | compose lines 658-698; `DEPLOYMENT.md:393` says default, so the file contradicts itself |
| PostgreSQL 16 | `README.md:7,27`; `ARCHITECTURE.md:158`; `CONTRIBUTING.md:15`; `DEPLOYMENT.md:746`; `ORCHESTRATION.md:36`; `PO_SCRUM_SPRINT.md:272` | 17 (`pgvector/pgvector:0.8.2-pg17`) | compose `aria-db` image; `DEPLOYMENT.md:376` is right |
| Traefik v3.1, browserless v2.42.0 | `README.md:31`; `DEPLOYMENT.md:377,381`; `ORCHESTRATION.md:41` | v3.8.2 and v2.66.0, pinned by digest | compose images; `CHANGELOG.md:30` |
| LiteLLM on host port 18793, engine on 8100, browser on 3000 | `DEPLOYMENT.md:377,382,574,657-658,771`; `STRUCTURE.md:553,607-608`; `ORCHESTRATION.md:35,39` | none is published; host ports are 5050 (web), 8000 (API), 8080/8443/8081 (Traefik) | compose `ports:` entries |
| Networks: 5 | `DEPLOYMENT.md:399` | 7 (`sandbox-egress`, `docker-api` added) | compose `networks:` |
| Skills: 40 / 41 / 43 / 44 / "35+" | `CONTRIBUTING.md:242`; `aria_mind/TOOLS.md:158`; `STRUCTURE.md:620`; `SKILL_AUDIT_SPRINT.md:22`; `STRUCTURE.md:82`; `ARIA_COMPLETE_REFERENCE.md:73` | 45 manifests plus `_template`; 316 tools | `aria_skills/*/skill.json` |
| Skill layers | `SKILLS.md:15-21` (right); `CONTRIBUTING.md:62-74`, `ARCHITECTURE.md:127-139`, `aria_mind/SKILLS.md:22-32` (wrong) | L0 input_guard; L1 api_client; L2 nine skills incl. health, litellm, llm, browser, skill_guide; L3 twenty-nine (plus the template) incl. goals, sandbox, working_memory, agent_manager; L4 schedule, hourly_goals, performance, pipeline_skill | `layer` in each `skill.json`; `focus/skill.json` has no layer |
| A `database` skill exists | `ARCHITECTURE.md:136`; `SKILL_STANDARD.md:10`; `ORCHESTRATION.md:97`; `ARIA.md:37,77` | no such directory | `aria_skills/` listing |
| Agents | `aria_mind/AGENTS.md:12-21` lists 8 | 12 declared (adds `aria-local`, `rpg_npc`, `rpg_boss`, `rpg_paladin`); cron names an undeclared `aria-memeothy` (job disabled) | `AGENTS.md` yaml blocks; `cron_jobs.yaml` |
| Agent names `main`, `aria-talk` | `ORCHESTRATION.md:306-330` | `aria`, `aria_talk` | `AGENTS.md:103,234` |
| Routers and endpoints: 36/263, 34/240+, 32/235, 31/222, 31 | `API.md:11`; `API.md:37`; `STRUCTURE.md:622-623`; `docs/API_ENDPOINT_INVENTORY.md:10-14`; `CONTRIBUTING.md:247` | 36 router files, 279 REST decorators, 2 WebSocket, plus `/api/metrics` in `src/api/main.py:554` | decorator count over `src/api/routers/*.py` |
| Routers documented | `docs/API_ENDPOINT_INVENTORY.md`; `STRUCTURE.md:260-291` | inventory lacks engine_focus, sentiment, source, sources, telegram; STRUCTURE lacks telegram, sources, engine_focus, source | file names searched in each document |
| ORM models: 37 (26+11), 42, 26+15 | `src/api/db/MODELS.md:3-6`; `API.md:60`, `STRUCTURE.md:251`; `ARCHITECTURE.md:312-313` | 44 tables: 28 `aria_data`, 16 `aria_engine`; 7 missing from MODELS.md (cache_metric_snapshots, chat_messages_archive, chat_sessions_archive, circuit_breaker_state, focus_profiles, rate_limit_windows, website_sources) | `__tablename__` and `schema` in `src/api/db/models.py` |
| Migrations in `src/api/alembic/` | `API.md:63`; `STRUCTURE.md` tree | directory does not exist (removed 2026-03-12, commit `fd391fd`) | `ls`, `git log --diff-filter=D` |
| `trinity_backup` is "Qwen 3.8 27B" | `MODELS.md:16,32,44`; `aria_models/README.md:19`; `SKILLS.md:78`; `DEPLOYMENT.md:175`; `ORCHESTRATION.md:327` | Nemotron 3.5 Lightning | `aria_models/models.yaml:185-187`; `stacks/brain/litellm-config.yaml:48` |
| Active models: 5 | `MODELS.md:29-33` | 6 (`sentiment_tiny` missing) | `models.yaml` |
| Model priority "local → free → paid" | `aria_mind/AGENTS.md:6`; `TOOLS.md:207`; `ARIA.md:51` | free models for all reasoning; local for embeddings and sentiment only | `ARIA.md:68-69`; `CHANGELOG.md:49`; SOUVENIR "Local models" |
| MLX model | `README.md:76`, `DEPLOYMENT.md:130` (Qwen3-VLTO-8B); `deploy/mac/MLX_SETUP.md:47` (Qwen3-4B-2507) | `mlx-community/Qwen3.5-4B-MLX-4bit` | `models.yaml`; `deploy/mac/com.aria.mlx-server.plist:15` |
| Cron jobs | `ORCHESTRATION.md:302-317`: 12 jobs, agent `main`, `moltbook_post`, `morning_checkin` at 16:00, injected by `entrypoint.sh` | 21 jobs, 17 enabled, agents aria / devops / memory / creator / publisher; `morning_checkin` at 06:00; no `moltbook_post` | `aria_mind/cron_jobs.yaml` |
| Sprint tickets live in `plans/sprint/` | `aria_mind/cron_jobs.yaml:214,249` (job text sent to the model) | directory does not exist | `ls plans` |
| Python 3.13 | README, CONTRIBUTING, prompt | correct | `pyproject.toml:6`; `Dockerfile:3,25` |
| `python -m aria_mind --list-skills` | `SKILLS.md:101`; `DEPLOYMENT.md:523` | no `aria_mind/__main__.py`; the flag is in `aria_mind/cli.py:168` (console script `aria`, `pyproject.toml:109`) | file listing; not executed |
| `make test`, `make up` | `README.md:142`; `CHANGELOG.md:96` | targets exist, but `COMPOSE = docker compose` has no compose file at the root since commit `057d0a6` (2026-03-08) | `Makefile:4,13-14,40-41`; `git ls-files` shows only `stacks/brain/docker-compose.yml` |
| "Full suite: `pytest tests/ -v`" | `README.md:133`; `CONTRIBUTING.md:47,125,133,172`; `DEPLOYMENT.md:44` | root-level tests call `http://localhost:8000`, which on this host is production; Sprint 11 used `tests/unit`, `tests/skills` and named files on the host venv. `--timeout=60` needs a plugin that is not installed | `tests/conftest.py:26-31`; INDEX_131226 "Verification"; `.venv` site-packages |
| Architecture rules enforced "and CI checks" | `CONTRIBUTING.md:58` | no CI configuration in the repository; the pre-commit hook runs `tests/check_architecture.py` | no `.github/`; `scripts/pre-commit-hook.sh:13` |
| The architecture check covers "soul/ directory integrity" | `tests/check_architecture.py:11` | `SOUL_DIR` is defined (line 26) and never used; no such check | functions at lines 69-194 |
| Test files 79, functions 948 | `STRUCTURE.md:627-628` | 131 `test_*.py`; 1,130 passed in the host suite on 2026-12-14 | `find tests`; INDEX_131226 |
| Templates 43 / 44 / 55 | `STRUCTURE.md:626`; `STRUCTURE.md:683`, `CONTRIBUTING.md:248`; `API.md:69` | 55 | `src/web/templates/*.html` |
| Engine modules 25 | `STRUCTURE.md:621`; `CONTRIBUTING.md:241` | 31 | `aria_engine/*.py` |
| `tests/unit/test_no_openclaw.py` | `DEPLOYMENT.md:71` | does not exist | `ls` |
| Run skills with `aria_mind/skills/run_skill.py` | `DEPLOYMENT.md:505-542` | file exists; the cron guard treats it as legacy and Aria has no script runner | `tests/unit/test_cron_jobs_agents_hold_their_tools.py:24`; `aria_mind/HEARTBEAT.md:15` |
| Env variables | `stacks/brain/ENV.md` (196 names); `DEPLOYMENT.md:186-330` | `.env.example` has 165. ENV.md lacks `NAS_BACKUP_*`, `DB_POOL_SIZE`, `SANDBOX_EGRESS_PORTS`, `ARIA_BROWSER_LAN_CIDRS`, `ARIA_SKILL_AUTO_WIRE`; still lists `OLLAMA_MODEL` (line 85), which nothing reads | name sets compared; `git grep OLLAMA_MODEL` |
| Deploy target reached over SSH | `DEPLOYMENT.md:23,32,87-93`; `PO_SCRUM_SPRINT.md:269` | development and production are the same machine (`PO_SCRUM_SPRINT.md:268` already says so). Both files carry the LAN address and key path, which belong in `.env` (`ENV.md:400`) | files cited |
| OpenClaw / clawdbot | tracked docs are clean except `DEPLOYMENT.md:71` and `PO_SCRUM_SPRINT.md:37` | gateway removed 2026-12-14; `src/web/app.py:148-150` keeps a `/clawdbot/` redirect | `git grep`; SOUVENIR "Legacy OpenClaw" |

Paths that do not exist, per document (43 in total): `STRUCTURE.md` 25 (`ROLLBACK.md`, `aria_mind/aria_analytics`, `aria_skills/AUDIT.md`, `stacks/brain/aria-entrypoint.sh`, `aria-config.json`, `aria-auth-profiles.json`, three `init-scripts/*` names, `src/api/schema.py`, `src/api/alembic` and three children, `src/database/` and `models.py`, `scripts/benchmark_models.py`, `check_architecture.py`, `guardrail_web_api_path.py`, `rpg_chat.py`, `rpg_roundtable.py`, `rpg_session.py`, `run-load-test.sh`, `runtime_smoke_check.py`, `docs/TEST_COVERAGE_AUDIT.md`); `PO_SCRUM_SPRINT.md` 12 (below); `README.md` 2; `DEPLOYMENT.md` 2; `SKILLS.md` 1; `API.md` 1; `CONTRIBUTING.md`, `MODELS.md`, `ARCHITECTURE.md` 0. `STRUCTURE.md` also omits five skills (llm, focus, browser, skill_guide, x) and five engine modules (memory_cache, tracing, session_titles, circuit_breaker, memory_file_ingest).

## Duplication map

| Fact | Stated in | Proposed single owner |
|---|---|---|
| Skill layers and which skill is in which | `SKILLS.md:15-21`, `ARCHITECTURE.md:127-139`, `CONTRIBUTING.md:62-74`, `SKILL_STANDARD.md:5-11`, `SKILL_CREATION_GUIDE.md:37-43`, `HOW_TO_ADD_A_SKILL.md:117-123`, `aria_mind/SKILLS.md:22-32`, three prompts | `skill.json` (`layer`). Prose keeps the rule only; membership is a generated table |
| The six hard constraints | `PO_SCRUM_SPRINT.md:63-78`, `agent-workflow.md:75-84` (same six, other order), `CONTRIBUTING.md:76-83` (a different six), `SKILL_AUDIT_SPRINT.md:67`, `MODEL_CENTRALISATION_SPRINT.md:98`, two review prompts, `tasks/lessons.md:18-23` | `docs/architecture/constraints.md`, numbered once. Prompts and the ticket template link to it |
| Data path (DB ↔ ORM ↔ API ↔ api_client ↔ skills ↔ agents) | 17 files name the 5-layer rule | same file |
| Skill creation steps | four guides plus `CONTRIBUTING.md:93-117`, `SKILLS.md:27-59`, `STRUCTURE.md:496-541`, `ARIA_COMPLETE_REFERENCE.md` §4. They disagree: `SKILL_CREATION_GUIDE.md:180-186` requires an import line, `HOW_TO_ADD_A_SKILL.md:100-111` says restart only; `SKILLS.md:35` calls `SKILL.md` optional while `skill_guide` serves it to Aria | one how-to in `aria_skills/` |
| Env variables | `.env.example` (165), `ENV.md` (196), `DEPLOYMENT.md:186-330`, `README.md:53-60` | `.env.example` for names and defaults; `ENV.md` generated from it plus a source scan (its line 4 says this is how it was made; no script exists) |
| Service list, images, ports | `DEPLOYMENT.md:372-399,741-781`, `STRUCTURE.md:544-610`, `ARCHITECTURE.md:324-354`, `ORCHESTRATION.md:29-47`, `deploy/README.md:22-37`, `README.md:18-32` | compose file; one generated table |
| Deployment steps | `DEPLOYMENT.md:40-160` (remote host, February) and `:699-711` (current rules), `README.md:36-88`, `CONTRIBUTING.md:18-48`, `docs/RUNBOOK.md`, `deploy/README.md`, `STRUCTURE.md:585-599` | `docs/operations/deploy.md`; README keeps a five-line quick start |
| Model routing | `MODELS.md`, `aria_models/README.md`, `SKILLS.md:76-82`, `DEPLOYMENT.md:164-184,566-581`, `README.md:14`, `ARIA.md:47-72`, `AGENTS.md:6`, `TOOLS.md:204-207`, `ORCHESTRATION.md:326-330` | `models.yaml` for the catalog; one ADR for the policy; mind files state the policy in one file only |
| Backup procedure | `DEPLOYMENT.md:666-697` only (`CHANGELOG.md:14` and lessons summarise it) | already single-owner; move as one block |
| Tool-naming rule (`skill__tool`, declared in `skill.json`) | `aria_mind/HEARTBEAT.md:14-15`, `TOOLS.md`, `aria_mind/SKILLS.md`, `SKILL_AUTO_WIRING_SPEC.md`, `aria_skills/skill_guide/__init__.py:17-20`; absent from `ARCHITECTURE.md`, `SKILLS.md`, `SKILL_STANDARD.md`, `CONTRIBUTING.md` | `docs/architecture/engine-and-tools.md` for developers; `TOOLS.md` for agents |
| Cron schedule | `cron_jobs.yaml`; `ORCHESTRATION.md:302-317`; `HEARTBEAT.md:243-263` (disabled jobs only, and it names the YAML as source) | `cron_jobs.yaml`; generated table for humans |
| Ticket template (AA+) | `PO_SCRUM_SPRINT.md:142-229`; applied in every souvenir `sprint/` folder | `docs/process/ticket-template.md` |

Where the mind files repeat or contradict developer documents:
- Repeat: `aria_mind/SECURITY.md:34-439` is module documentation for `aria_mind/security.py` with Python examples; `RPG.md:93-160` is a rules reference also in `docs/RPG_SYSTEM.md`; `ORCHESTRATION.md:29-47` is the service table; `MEMORY.md:98-160` is the artifact API reference.
- Contradict: layers (`aria_mind/SKILLS.md:22-32` against the manifests and root `SKILLS.md`); model priority (three files against `ARIA.md:68-69` and S-141); `TOOLS.md:158` "40 skills"; `ORCHESTRATION.md:112-128` says she may "query and update PostgreSQL" and "post to Moltbook", while only the isolated `publisher` holds `moltbook` (`AGENTS.md:199-200`).
- Inside one file: `GOALS.md`, `SECURITY.md` and `RPG.md` are each a short version followed by the long version; `aria_mind/SKILLS.md` has "Focus → Skill Mapping" at 7 and 188, "Rate Limits" at 34 and 203, "Low-Token Patterns" at 46 and 263. Moltbook limits differ: 4 posts a day (`SKILLS.md:38`) and 1 per 30 minutes (`TOOLS.md:213`).
- Cost: `aria` loads eight files, 74 KB, on every turn; `aria_talk` 46 KB; `devops` 32 KB; `publisher` 6 KB (sizes of the files in each agent's `mind_files`, `AGENTS.md:109-343`).

## Broken links and orphans

Relative Markdown links that do not resolve (8):

| File:line | Target | Note |
|---|---|---|
| `README.md:104`, `DEPLOYMENT.md:26,98` | `ROLLBACK.md` | deleted 2026-03-08 (`6ee9d0f`) |
| `README.md:120` | `docker-compose.yml` | root compose file removed 2026-03-08 (`057d0a6`) |
| `SKILLS.md:111` | `aria_skills/AUDIT.md` | deleted 2026-03-07 (`38fcabd`) |
| `aria_mind/ARIA.md:49` | `aria_models/models.yaml` | relative to `aria_mind/`; should be `../aria_models/models.yaml` |
| `prompts/ARIA_COMPLETE_REFERENCE.md:578` | `aria_models/models.yaml` | same cause |
| `prompts/PO_DOC_IMPLEMENTATION_GAP_ANALYSIS.md:728` | `AUDIT_REPORT.md` | now `docs/archive/` |

Orphans (17; no other document names the path or the file name):
`aria_skills/HOW_TO_ADD_A_SKILL.md`, `aria_skills/SKILL_AUTO_WIRING_SPEC.md`, `aria_skills/_template/README.md`, `deploy/README.md`, `deploy/mac/MLX_SETUP.md`, `docs/PRODUCTION_REVIEW_2026-10-18.md`, `plans/STREAMING_TOOL_PIPELINE_PROJECT.md`, `stacks/brain/ENV.md`, `stacks/sandbox/README.md`, `stacks/brain/identity_seed.default/identity_index.md`, and seven prompts (`ARIA_P0_ARCHITECTURE_REVIEW_COMPLETE`, `ARIA_PROJECT_REVIEW_SWARM`, `MODEL_CENTRALISATION_SPRINT`, `P0_SANDBOX_AND_SKILL_LOADING_AUDIT`, `PO_DOC_IMPLEMENTATION_GAP_ANALYSIS`, `PO_MEGA_REPO_CLEANUP_PROMPT_V2`, `SKILL_AUDIT_SPRINT`). Four more are named only in `STRUCTURE.md`'s tree: `aria_mind/AWAKENING.md`, `aria_mind/SOUL_EVIL.md`, `docs/benchmarks.md`, `articles/linkedin_article_llm_self_awareness.md`.

Archive indexing: `aria_souvenirs/` has 21 dated folders and 51 loose Markdown files, and no top-level index. Five folders have an `INDEX.md` (070326, 100326, 120326, 250926, 131226). The only links into the archive from live documents are `CHANGELOG.md:9,11,53`.

## Session prompts

**`PO_SCRUM_SPRINT.md`: what is stale**

| Line | Says | Actual |
|---|---|---|
| 27-59 | 21 rows to read first | 11 do not resolve: `AUDIT_REPORT.md` (now `docs/archive/`), the two `ARIA_PROJECT_REVIEW_*_2026-03-07` files, six `plans/*.md`, `plans/SPRINT_OVERVIEW.md` (copies only in souvenirs of 2026-02-16/18), `plans/sprint/E*-S*.md` |
| 29 | "Latest skill/route audit (2026-03-03)" | the file is the v1.1 audit, marked historical |
| 43-44, 92-93, 118, 281 | sprint state in `plans/`, "9 epics, 44 tickets", "35 files" | the record is in dated souvenir folders; Sprint 11 has 43 tickets in `aria_v3_131226/INDEX.md` |
| 46-52 | `GOALS.md` and `SECURITY.md` under "DO NOT MODIFY" | both were edited on 2026-12-14 after validation; the immutable set is `SOUL.md`, `IDENTITY.md`, `aria_mind/soul/` |
| 68 | ORM models in `src/database/` | `src/api/db/` |
| 74 | "before deployment to Mac Mini" | development happens on that machine; a saved file is live at the next restart (`DEPLOYMENT.md:701`) |
| 78 | `aria_mind/soul/` is immutable | the directory exists (four Python modules); the statement omits `SOUL.md` and `IDENTITY.md` |
| 120, 284 | `POST /api/engine/chat`, `GET /api/engine/chat` | no such routes; the routes are `/engine/chat/sessions` and `/sessions/{id}/messages` (`src/api/routers/engine_chat.py:183,371`) |
| 120, 125, 284 | ask Aria by chat before and after each ticket | every question spends requests from the account-wide free quota (`DEPLOYMENT.md:177`: 1,000 a day). The work cycle alone runs 96 times a day (`cron_jobs.yaml`, `every: 15m`) and one observed cycle made 11 tool calls (SOUVENIR "What's still open"); the quota is reported exhausted by early afternoon UTC. A chat turn for `aria` also carries 74 KB of prompt |
| 235-245 | sub-agent delegation: one ticket each | none of the rules learned on 2026-12-13 (`tasks/lessons.md:457-470,510-512`) |
| 262 | `python tests/check_architecture.py` | correct |
| 269 | LAN address and SSH key path | same machine; host details should not be in a prompt |
| 270-272 | "16 services", "PostgreSQL 16", "Prometheus, Grafana" as key services | 17 services, PostgreSQL 17, monitoring is an optional profile; "Python 3.13", "Traefik v3", `.venv/` are correct |

**The other prompts**

| File | Verdict |
|---|---|
| `agent-workflow.md` | keep the method (plan, verify, lessons loop); remove the copied constraints, the chat-first rule and the CI section; it becomes a process module |
| `ARIA_PROJECT_REVIEW_SWARM.md`, `ARIA_AAA_SYSTEM_REVIEW_SWARM.md`, `ARIA_P0_ARCHITECTURE_REVIEW_COMPLETE.md` | three overlapping review prompts (83 KB). Keep one, with the embedded project facts replaced by "read `docs/index.md`"; archive the other two |
| `SKILL_AUDIT_SPRINT.md` | usable method; inventory section (lines 80-110) must come from the generated catalog |
| `PO_DOC_IMPLEMENTATION_GAP_ANALYSIS.md`, `PO_MEGA_REPO_CLEANUP_PROMPT_V2.md` | usable generic packs; keep, list in `prompts/README.md`; they share 5% of their lines, so no merge |
| `MODEL_CENTRALISATION_SPRINT.md`, `P0_SANDBOX_AND_SKILL_LOADING_AUDIT.md` | records of finished work; archive |
| `ARIA_COMPLETE_REFERENCE.md` | a stale copy of the root documents; archive after checking nothing unique remains |
| `rpg/*.md`, `system_prompt.txt` | not session prompts. Either wire `rpg/*.md` into the agents or stop naming them in `AGENTS.md` (question 6); delete `system_prompt.txt` |

**Latest souvenir by rule.** Folder names are `aria_v<N>_DDMMYY`. Sorted by name, the last one is `aria_v3_280226` (28 February); by date it is `aria_v3_181226`. Two folders share 2026-02-21. Renaming to ISO dates would break `aria_engine/memory_file_ingest.py:60` (regex on DDMMYY, used for age decay), the stored memory paths, five `INDEX.md` files and the CHANGELOG links. An index file fixes it without touching history: `aria_souvenirs/INDEX.md`, newest first, one row per folder (ISO date, folder, sprint number, one line, link to its `INDEX.md` or main file). Rule for the prompt: "the latest souvenir is the first row of `aria_souvenirs/INDEX.md`; if a folder is newer than that row, parse DDMMYY and take the latest". A check keeps the index complete (Guards).

**Proposed outline: `prompts/PO_SCRUM_SPRINT.md` (core, about 60 lines, same file name)**
1. *Role.* Product Owner, Scrum Master, Tech Lead for Najia; three lines.
2. *Orient, in this order.* `docs/index.md`; the top section of `CHANGELOG.md`; the latest souvenir by the rule above (its INDEX, then "What's still open"); the standing rules at the top of `tasks/lessons.md`. No dated file names.
3. *Constraints.* The six titles on one line each, with "full text and tests: `docs/architecture/constraints.md`". A check compares the titles.
4. *Facts come from the repository, not from this prompt.* Counts and versions: `docs/reference/` (generated). No numbers in the prompt.
5. *This machine is production.* Link to `docs/operations/deploy.md`; the three rules that hurt when broken: a saved file is live, no bare `compose up`, no containers beside production.
6. *Aria.* Read her state without a model call first (goals, cycle logs, cron results); chat only as `docs/process/working-with-aria.md` allows.
7. *Commands.* plan, execute S-N, review, souvenir, standup: each loads one module below.
8. *Start and end checklists.* Five lines each; the end checklist is the souvenir module.

**Modules (in `docs/process/`, loaded on demand, each under 80 lines)**
- `planning.md`: backlog sources (latest "still open", Najia's request, the board), ticket numbering continues from the last S-number, tickets written into the new souvenir folder's `sprint/`.
- `ticket-template.md`: the AA+ template and quality criteria, moved unchanged from prompt lines 142-229.
- `definition-of-done.md`: verified on the running system, tests named, as-applied section written, documents with an owner updated.
- `execution.md`: the per-ticket loop; host venv tests; deploy by named restart; evidence recorded in the ticket.
- `persona-review.md`: two personas review tickets before implementation (Sprint 11 used SRE + Product Owner, and security/reliability + product/Aria advocate); bug review and security review of the whole change set before the last deploy; output `REVIEW-n-*.md`.
- `sub-agents.md`: one owner per file; no `git checkout`, `restore`, `stash` or `reset`; no containers beside production; tests never load the production `.env`; no API restart while a job is running, batch engine restarts; read-only unless the ticket says otherwise; diff the tree before commit; bounded runs.
- `working-with-aria.md`: when a chat question is worth its quota, how to batch questions into one turn, what to read instead (logs, goals, proposals page), never write approvals in the operator's name.
- `souvenir.md`: folder name, required files (`INDEX.md`, `SOUVENIR_DDMMYY.md`, `SPRINT_N_BOARD.md`, `sprint/`), final state only, add the row to `aria_souvenirs/INDEX.md`, CHANGELOG entry, lessons.
- `review.md`: standup and retrospective; what goes to lessons, what to an ADR.

## Target structure

Changes to the suggested starting point:
- `README.md` stays at the root: `Dockerfile:12` copies it and `pyproject.toml:5` names it. `CHANGELOG.md`, `CONTRIBUTING.md`, `LICENSE` stay by convention; CONTRIBUTING becomes a pointer.
- The skill guide stays in `aria_skills/`, not `docs/development/`: `aria_skills` is one of Aria's readable source roots (`src/api/routers/source.py:56-63`) and `docs/` is not.
- `docs/operations/incident log` would duplicate the souvenirs. Make it an index of incidents with links, one line each.
- `docs/reference/` holds generated files only, each with a "generated, do not edit" header. Hand-written reference (env descriptions) stays next to its source.
- Add `docs/architecture/runtime-documents.md` or `aria_mind/README.md` (one of them, not both): which file reaches which agent. `aria_mind/README.md` is preferred; no loader reads a file of that name.
- ADRs: add "tools are declared in `skill.json` and named `skill__tool`" and "scheduled jobs run as the owning agent" to the five suggested; both are standing decisions of Sprint 11.

```
README.md  CHANGELOG.md  CONTRIBUTING.md  LICENSE
docs/
  index.md                      the map: every module, one line, grouped as below
  architecture/                 explanation, hand-written, each under 200 lines
    overview.md  constraints.md  memory.md  agents-and-orchestration.md
    engine-and-tools.md  security-and-guardrails.md  data-model.md
  operations/                   how-to for the operator
    deploy.md  backups-and-restore.md  runbook.md  models-and-quota.md
    host-services.md  monitoring.md  incidents.md
  development/                  how-to for the contributor
    setup.md  testing.md  coding-rules.md  architecture-check.md
  reference/                    GENERATED by scripts/generate_reference_docs.py
    services.md  skills.md  api.md  data-model.md  cron-jobs.md  models.md  env.md
  process/                      sprint method (modules listed above) + lessons/
  decisions/                    0001 ... 0007, one page each
  features/                     rpg.md  analysis.md
  archive/                      retired documents that are not sprint records
prompts/                        README.md, PO_SCRUM_SPRINT.md, review and audit packs
tasks/lessons.md                standing rules + index into docs/process/lessons/
aria_mind/                      runtime input, unchanged paths, plus README.md
aria_skills/                    HOW_TO_ADD_A_SKILL.md, SKILL_STANDARD.md, <skill>/SKILL.md
aria_souvenirs/INDEX.md         new; dated folders untouched
articles/                       published texts
```

Generators. Existing: `scripts/generate_litellm_config.py` (config, keep); `scripts/generate_skill_audit.py` (a Markdown skill report, can seed `skills.md`); `scripts/generate_endpoint_matrix.py` writes into `aria_souvenirs/docs/` under a fixed 2026-02-26 file name (line 259-262) and must not be reused as it is. Needed: `scripts/generate_reference_docs.py` with one function per page, reading the compose file, `skill.json` manifests, router decorators (AST, no import), `src/api/db/models.py`, `cron_jobs.yaml`, `models.yaml`, `.env.example`; and a `--check` mode that fails when a page is out of date.

**Destination of every existing file**

| File | Action | Destination |
|---|---|---|
| `README.md` | KEEP, shorten | quick start, link to `docs/index.md`; tech-stack versions removed |
| `STRUCTURE.md` | SPLIT, then DELETE | top-level directory table → `docs/architecture/overview.md`; counts, router, engine and template lists → GENERATE; tree dropped |
| `ARCHITECTURE.md` | SPLIT | `docs/architecture/{overview,constraints,memory,agents-and-orchestration,engine-and-tools,data-model}.md` |
| `API.md` | SPLIT | prose → `engine-and-tools.md` and `security-and-guardrails.md`; lists → `docs/reference/api.md` (GENERATE) |
| `SKILLS.md` | SPLIT | layer rule → `constraints.md`; self-healing (63-90) → `engine-and-tools.md`; catalog → GENERATE |
| `MODELS.md` | MERGE | policy → `docs/decisions/0002`; operation → `docs/operations/models-and-quota.md`; list → GENERATE |
| `DEPLOYMENT.md` | SPLIT | 666-697 → `backups-and-restore.md`; 699-711 and 105-160 → `deploy.md`; 585-662 → `runbook.md`; 164-184, 566-581 → `models-and-quota.md`; 237-300 → `host-services.md`; 372-399 → GENERATE; 20-103 and 741-781 → ARCHIVE; 1-18 → `development/testing.md` |
| `CONTRIBUTING.md` | KEEP as pointer | content → `docs/development/{setup,testing,coding-rules}.md` |
| `CHANGELOG.md` | KEEP, fix headings | see migration step 2 |
| `RELEASE_NOTES.md` | MERGE | one CHANGELOG entry (2026-02-28, tag `golden-v3`), then delete |
| `aria_mind/IDENTITY.md`, `SOUL.md`, `soul/` | KEEP | untouched |
| `aria_mind/AGENTS.md`, `TOOLS.md`, `SKILLS.md`, `GOALS.md`, `SECURITY.md`, `MEMORY.md`, `RPG.md`, `HEARTBEAT.md` | KEEP path; deduplicate later, one ticket each | behaviour change: needs Najia's validation and the drift tests |
| `aria_mind/ORCHESTRATION.md`, `AWAKENING.md` | KEEP path (boot check, `startup.py:67-77`); correct or reduce | decision needed (question 5) |
| `aria_mind/ARIA.md`, `USER.md`, `SOUL_EVIL.md` | KEEP | listed in `aria_mind/README.md` as "not loaded into any prompt" |
| `aria_skills/HOW_TO_ADD_A_SKILL.md` | KEEP as the one guide | absorbs the tutorial and patterns |
| `aria_skills/SKILL_CREATION_GUIDE.md` | MERGE into the guide | templates stay in `_template/` |
| `aria_skills/SKILL_STANDARD.md` | KEEP as manifest reference | layer table replaced by a link to the generated catalog |
| `aria_skills/SKILL_AUTO_WIRING_SPEC.md` | ARCHIVE | decision → `docs/decisions/0006`; file → souvenirs |
| `aria_skills/_template/README.md` | DELETE | `SKILL.md` in the template is the model |
| 46 per-skill `SKILL.md` | KEEP path; GENERATE the tools section | `skill_guide` reads them by path; `pipelines/SKILL.md` DELETE with its directory if the skill is dead |
| `aria_models/README.md` | KEEP, cut to the loader usage | model list → GENERATE |
| `src/api/db/MODELS.md` | GENERATE | `docs/reference/data-model.md`; leave a two-line pointer |
| `docs/API_ENDPOINT_INVENTORY.md` | GENERATE | `docs/reference/api.md`; old file ARCHIVE |
| `docs/PRODUCTION_REVIEW_2026-10-18.md` | ARCHIVE | souvenirs (question 2) |
| `docs/article_llm_self_awareness_experiment.md` | DELETE | duplicate of `articles/` |
| `docs/archive/AUDIT_REPORT.md`, `docs/benchmarks.md` | KEEP | `docs/archive/` |
| `docs/RUNBOOK.md` | MERGE | `docs/operations/runbook.md` |
| `docs/RPG_SYSTEM.md`, `docs/ANALYSIS_SYSTEM.md` | MOVE | `docs/features/` |
| `plans/STREAMING_TOOL_PIPELINE_PROJECT.md` | ARCHIVE | souvenirs; remove `plans/` |
| `deploy/README.md` | DELETE | superseded by `docs/operations/deploy.md` |
| `deploy/mac/MLX_SETUP.md` | MERGE | `docs/operations/host-services.md` |
| `stacks/brain/ENV.md` | GENERATE names and defaults, keep descriptions | linked from `docs/reference/env.md` |
| `stacks/sandbox/README.md` | KEEP path, rewrite to ten lines | service definition is in the compose file |
| `stacks/brain/identity_seed.default/*`, `locks/*` | KEEP | not documentation |
| `tasks/lessons.md` | SPLIT | standing rules stay; themes → `docs/process/lessons/` |
| `prompts/PO_SCRUM_SPRINT.md` | KEEP name, rewrite | core + `docs/process/` modules |
| `prompts/agent-workflow.md` | MERGE | `docs/process/execution.md`, `sub-agents.md` |
| `prompts/ARIA_AAA_SYSTEM_REVIEW_SWARM.md` | KEEP as the one review prompt | facts replaced by links |
| `prompts/ARIA_PROJECT_REVIEW_SWARM.md`, `ARIA_P0_ARCHITECTURE_REVIEW_COMPLETE.md` | ARCHIVE | after moving anything unique into the kept one |
| `prompts/SKILL_AUDIT_SPRINT.md`, `PO_DOC_IMPLEMENTATION_GAP_ANALYSIS.md`, `PO_MEGA_REPO_CLEANUP_PROMPT_V2.md` | KEEP | listed in `prompts/README.md` |
| `prompts/MODEL_CENTRALISATION_SPRINT.md`, `P0_SANDBOX_AND_SKILL_LOADING_AUDIT.md`, `ARIA_COMPLETE_REFERENCE.md` | ARCHIVE | souvenirs or `docs/archive/` (question 2) |
| `prompts/rpg/*.md` | MOVE or wire | question 6 |
| `prompts/system_prompt.txt` | DELETE | nothing reads it |
| `articles/*` | KEEP | |

## Guards

Exist today:
- `tests/unit/test_prompt_docs_registered_tools.py`: `TOOLS.md`, `SKILLS.md`, `AGENTS.md`, `GOALS.md` name only registered tools and skills (line 20); agent models exist in `models.yaml` (line 149). It does not read `SECURITY.md`, `HEARTBEAT.md`, `MEMORY.md`, `RPG.md`, `ORCHESTRATION.md`, `ARIA.md` or any `SKILL.md`.
- `tests/unit/test_cron_jobs_agents_hold_their_tools.py`: each enabled job's agent holds the tools the job names.
- `tests/unit/test_isolated_agent_and_drafts.py:35`: `publisher` is declared isolated. `tests/unit/test_prompt_file_cache.py`: prompt files reload.
- `aria_mind/startup.py:67-77`: nine mind files must exist at boot. `tests/test_architecture.py:94-111`: eleven code files exist.
- `tests/check_architecture.py`: six code checks, none on documents; run by `scripts/pre-commit-hook.sh:13` when the hook is installed.

Proposed, cheapest first:
1. **Link check**: every relative Markdown link in tracked files outside `aria_souvenirs/` and `aria_memories/` resolves. Fails on 8 links today.
2. **Paths exist**: backticked repository paths in `README.md`, `CONTRIBUTING.md`, `docs/**`, `prompts/PO_SCRUM_SPRINT.md` exist, with an allowlist file for examples (`aria_skills/my_skill/`).
3. **Generated reference is current**: `scripts/generate_reference_docs.py --check`.
4. **Size cap**: 300 lines for `docs/**` except `reference/` and `archive/`; a byte budget per agent for `aria_mind` (sum of its `mind_files`), so prompt growth is a visible decision.
5. **One owner per fact**: outside `docs/reference/`, no "N services / skills / routers / endpoints / tables / templates" pattern and no image version strings (`PostgreSQL 1\d`, `Traefik v3\.\d`); the six constraint titles appear in full only in `constraints.md`.
6. **Archive index**: every `aria_souvenirs/aria_v*` folder has a row in `aria_souvenirs/INDEX.md`.
7. **Encoding**: no mojibake sequences in `aria_mind/*.md` (catches `ORCHESTRATION.md` today).
8. **Extend the drift test** to `HEARTBEAT.md`, `SECURITY.md` and per-skill `SKILL.md` (the `aria-x.y()` form in `browser` and `llm`).

Where to run them: the nightly job runs `tests/unit` inside `aria-engine`, where only `tests/`, `pyproject.toml` and the `aria_*` packages are mounted (compose lines 82-99). A check on root documents placed in `tests/unit` would fail there every night. Put checks 1-6 in `tests/docs/` (host suite and pre-commit), or make them skip when `README.md` is absent; checks 7-8 can stay in `tests/unit`.

## Migration plan

Each step leaves the documents consistent and can ship alone.

| # | Step | Size | Risk |
|---|---|---|---|
| 1 | Add `aria_souvenirs/INDEX.md` (ISO dates, newest first). Additive; it will be embedded as a standalone memory at the next ingest | S | low |
| 2 | Correct facts in place, no moves: the 8 links; PostgreSQL / Traefik / browserless versions; `DEPLOYMENT.md` service table (add `sandbox-egress`, remove unpublished ports); test commands (name the host suite, warn that `pytest tests/` calls the live API); backup model name; `--list-skills` command. CHANGELOG: one empty `## [Unreleased]`, then `## 2026-12-14 — Sprint 11 (aria_v3_131226)`, `## 2026-09-25 — Sprints 8-10 (aria_v3_250926)`, and restore `## 2026-02-27 — aria_v3_270226` above line 80 (the heading was dropped by commit `2ed4c75`) | S | low |
| 3 | Delete or retire what is certainly dead: `docs/article_*` copy, `deploy/README.md`, `prompts/system_prompt.txt`, `aria_skills/_template/README.md`; rewrite `stacks/sandbox/README.md` | S | low |
| 4 | Sprint prompt: write `docs/process/*` modules from the existing text, then rewrite `prompts/PO_SCRUM_SPRINT.md` as the core; add `prompts/README.md` | M | low; test it by starting one planning session |
| 5 | `docs/index.md` listing the documents as they are today; README table replaced by a link. Add guards 1, 2 and 6 | S | low |
| 6 | `scripts/generate_reference_docs.py` and `docs/reference/*`; replace counts and lists in prose by links; guards 3 and 5 | M | low; the script must not import the API (no `.env` loading) |
| 7 | Split `DEPLOYMENT.md` into `docs/operations/*`. `DEPLOYMENT.md` stays one sprint as a pointer file, then goes | M | medium: the only correct copy of the backup and deploy rules; move those two blocks byte for byte |
| 8 | Split `ARCHITECTURE.md`, `API.md`, `SKILLS.md`, `MODELS.md`, `STRUCTURE.md` into `docs/architecture/*`; write `constraints.md` and the ADRs | M | low |
| 9 | One skill guide; `SKILL_STANDARD.md` reduced to the manifest | S | low; files stay under `aria_skills/` |
| 10 | Lessons: standing rules at the top of `tasks/lessons.md` (under 80 lines), themes in `docs/process/lessons/` (operations, testing, agents-and-prompts, external-apis, planning, architecture); dated narratives (lines 126-442) to an archive page | S | low |
| 11 | Archive retired prompts and dated records; remove `plans/` | S | low once question 2 is settled |
| 12 | `aria_mind/README.md`: the table "file → agents → size → guarded by which test" | S | low; additive, no loader reads it |
| 13 | Mind files, one ticket per file: remove the duplicated halves, fix model priority and layers, repair or retire `ORCHESTRATION.md`, fix `cron_jobs.yaml:214,249`; generate the tools section of `SKILL.md` | L | high: changes what the model is told |

Not to be done in one move:
- Do not move or rename anything under `aria_mind/`. Readers by path: `aria_engine/prompts.py:124-133`, `aria_agents/base.py:51-71`, `aria_mind/startup.py:67-77` and `:167,257`, `aria_mind/soul/{identity,values,boundaries}.py`, `src/api/routers/admin.py:108-111`, `src/api/routers/proposals.py:27`, the HEARTBEAT seeding described in `DEPLOYMENT.md:478`, the tests listed under Guards, and five bind mounts (compose lines 83, 93, 373, 379, 563).
- Do not move per-skill `SKILL.md` (`aria_skills/skill_guide/__init__.py:76`; `scripts/generate_skill_audit.py:21`).
- Do not move `README.md` (`Dockerfile:12`, `pyproject.toml:5`) or `stacks/brain/identity_seed.default/` (first-run seeding, `DEPLOYMENT.md:479`).
- Do not rename souvenir folders (`aria_engine/memory_file_ingest.py:60`; mount at compose line 575; `src/api/routers/admin.py:191`).
- Do not combine step 13 with any other step. A document reorganisation should be verifiable by links and tests alone; a mind-file change needs an observed work cycle and the patch kept for reversal, as S-105 to S-107 did.
- Do not edit documents while sub-agents work on the same files; `DEPLOYMENT.md` was reverted once that way (SOUVENIR "Incidents").
- `prompts/`, `docs/`, `tasks/`, `plans/`, `articles/` and the root documents other than README have no reader in code (`git grep` over non-Markdown files): they can move freely once links are updated. They are also outside Aria's source roots and outside every image.

## Proposed tickets

| Title | Problem | Change | Files | Risk | Size | Depends on |
|---|---|---|---|---|---|---|
| D-1 Souvenir index | "latest souvenir" cannot be resolved by name | add `aria_souvenirs/INDEX.md`; check that it is complete | new file, `tests/docs/` | low | S | none |
| D-2 Facts in place | wrong versions, ports, links, commands in root documents | corrections listed in step 2 | README, DEPLOYMENT, CONTRIBUTING, SKILLS, MODELS, API, `aria_models/README.md` | low | S | none |
| D-3 CHANGELOG headings | two `[Unreleased]`, one block without heading | dated headings; restore the 2026-02-27 heading; fold in RELEASE_NOTES | CHANGELOG, RELEASE_NOTES | low | S | none |
| D-4 Test command is unsafe on this host | `pytest tests/ -v` reaches the production API; `make test` has no compose file | document the host suite; fix or remove the Makefile compose targets | README, CONTRIBUTING, DEPLOYMENT, Makefile | low | S | none |
| D-5 Sprint prompt | 11 dead references, no route for "ask Aria", no sub-agent rules | core prompt + `docs/process/` modules | `prompts/`, `docs/process/` | low | M | D-1 |
| D-6 Ask-Aria rule and quota | each chat question spends the daily free quota | `working-with-aria.md`; read state first | `docs/process/` | low | S | D-5 |
| D-7 Documentation map and link guard | no index; 17 orphans; 8 dead links | `docs/index.md`; guards 1-2 | `docs/index.md`, `tests/docs/` | low | S | D-2 |
| D-8 Generated reference | counts and lists drift within weeks | generator, seven pages, `--check` | `scripts/`, `docs/reference/` | low | M | D-7 |
| D-9 Operations split | 791-line DEPLOYMENT mixes current rules with a February remote deploy | `docs/operations/*` | DEPLOYMENT, RUNBOOK, MLX_SETUP, `deploy/README.md` | medium | M | D-8 |
| D-10 Architecture split and ADRs | layers stated six ways; decisions only in souvenirs | `docs/architecture/*`, `docs/decisions/0001-0007` | ARCHITECTURE, STRUCTURE, API, SKILLS, MODELS | low | M | D-8 |
| D-11 One skill guide | four guides, two procedures | merge into `HOW_TO_ADD_A_SKILL.md` | `aria_skills/*.md` | low | S | D-10 |
| D-12 Lessons by theme | 523 lines read at every session start | standing rules + themed files | `tasks/lessons.md`, `docs/process/lessons/` | low | S | D-5 |
| D-13 Retire dated documents | records and finished prompts sit among live documents | archive as decided in question 2 | `prompts/`, `docs/`, `plans/` | low | S | D-7 |
| D-14 Mind files: which is loaded where | 6 of 15 mind files are in no agent's `mind_files`; nobody can tell | `aria_mind/README.md`; byte budget check | `aria_mind/README.md`, `tests/unit/` | low | S | none |
| D-15 Mind files: contradictions | model priority, layers, "40 skills", stale job text | one ticket per file, validated, with a reverse patch | `aria_mind/*.md`, `cron_jobs.yaml` | high | L | D-14 |
| D-16 SKILL.md tools section | 50 sections describe functions that are not tools; 14 stubs | generate the tools section from `skill.json`; extend the drift test | `aria_skills/*/SKILL.md` | medium | M | D-8 |
| D-17 Soul integrity check | `check_architecture.py` announces a check it does not run | implement it or correct the docstring | `tests/check_architecture.py` | low | S | none |

## Open questions for Najia

1. Is the quota figure in the brief (free requests gone by early afternoon UTC) measured, and should "ask Aria" become "read her state; one batched question per session at most"? The prompt cannot be right until this is decided.
2. Retired documents: into the souvenir folder of the sprint that retires them (then Aria's memory ingest embeds the first 6,000 characters of each, old instructions included, unless the folder name is added to `IGNORE_DIR_NAMES` in `aria_engine/memory_file_ingest.py:45`), or into `docs/archive/`, which is neither mounted nor ingested? Recommendation: records of what happened go to souvenirs, old prompts go to `docs/archive/`.
3. `docs/PRODUCTION_REVIEW_2026-10-18.md` has no souvenir folder for its date. Create `aria_v3_181026/` for it, or file it with this sprint?
4. One skill guide in a single file, or how-to plus manifest reference (two files, two purposes)? This plan assumes two.
5. `ORCHESTRATION.md` and `AWAKENING.md` are required at boot but loaded into no agent's prompt, and both are stale. Correct them, reduce them to a few lines, or drop them from the boot check? `ARIA.md`, `USER.md` and `SOUL_EVIL.md` are also unused at runtime: keep as they are?
6. `prompts/rpg/*.md` are declared as the RPG agents' system prompts and are read by nothing. Should the RPG agents get them (move under `aria_mind/` and add to `mind_files`, a behaviour change), or should `AGENTS.md` stop naming them?
7. `aria_mind/HEARTBEAT.md` is the restored authoritative text. May it be covered by the drift test, which would block a commit if it names an unregistered tool?
8. The LAN address and SSH key path are in two tracked files. Remove them from documents and keep them in `.env` only?
9. `com.aria.daily-backup` is described in `DEPLOYMENT.md:672` but only the NAS plist is tracked in `deploy/mac/`. Should the daily plist be tracked too, so that the backup page describes a host that can be rebuilt from the repository?
10. The Makefile's compose targets have had no compose file since March. Fix them to use `-f stacks/brain/docker-compose.yml`, or remove the targets that would recreate containers on production (`make up`)?
11. `tests/unit/test_sandbox_egress_proxy.py` showed as modified in the working tree during this review; it was not touched by this review.
