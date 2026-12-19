# S-195: The documents state facts that are true today (corrected in place)
**Epic:** E13 — Sprint 12 | **Priority:** P1 | **Points:** 3 | **Phase:** 4 (deploy batch 4, pages and documents; no restart)
**Status:** Implemented in clone `b4-d`, branch `s12/b4-d`, commits `81df39a` to `7c43cab` on top of `da8e25b` (written and built 2026-12-18)

## What this changes for Aria
- No tool, argument, answer, prompt, job text or manifest changes. No file under `aria_mind/`, `aria_souvenirs/`, `aria_memories/` or `prompts/` is edited. Nothing is withdrawn.
- If she reads her source roots: `aria_models/README.md` now lists six models instead of five and names the backup model by its role; the product behind an id is in `models.yaml`, next to it. No other file she can read changes.
- Her nightly check (`tests/unit` inside `aria-engine`) collects one more file, `tests/unit/test_document_guards.py`. The checkout is not mounted there, so it reports **1 more skipped**, like `test_first_run.py` and `test_souvenir_index.py`.
- For the operator and a reader of the repository: every documented test command names its paths; no tracked document outside the four folders above holds the host's address, account or key path; the README says in one sentence what state the project is in.

Baseline for every line number and BEFORE text: commit `da8e25b` (U-13 and S-277 included; their lines are kept). Sources: review 6 (findings D-2, D-3, D-4) and the adopter seat of the council (row S-195; steps 2, 7, 9, 14, 16, 23). Every line was re-read in the clone; where a review and the source differ, the source wins and the difference is named. This ticket does not spell the host's address, account or key name: it writes [address], [account], [key path].

## Problem
The owner's rule for documents: modular, one source of truth, nothing hardcoded. A fact is stated in ONE place and other pages point to it. Today:
1. **A test command that reaches the live API.** The tests directly under `tests/` send requests to `http://localhost:8000` unless told otherwise (`tests/conftest.py:30-35`); on the machine that runs the stack that is the live instance. pytest on the whole directory collects them. It is offered in 24 lines, not 11 as review 6 counted: `Makefile:14, 20, 26`; `README.md:133`; `DEPLOYMENT.md:44`; `CONTRIBUTING.md:47, 125, 133, 172, 178, 181`; and, not in the review, `plans/STREAMING_TOOL_PIPELINE_PROJECT.md:40, 54, 69, 86, 98, 116, 133, 145, 157, 188`, `tasks/lessons.md:559` (the warning itself spells the command), and two calls without any path, `README.md:139` and `docs/benchmarks.md:8`: `pyproject.toml:131` sets `testpaths = ["tests"]`, so a pytest call without a path is the same run. `DEPLOYMENT.md:36, 71` state the requirement again, one line naming `tests/unit/test_no_openclaw.py`, which never existed. `CONTRIBUTING.md:158` calls `tests/test_skills.py` "skill unit tests"; it posts to the API (`tests/test_skills.py:11-21`).
2. **Host details in tracked documents.** `DEPLOYMENT.md:23, 32, 87, 90, 93`: the LAN address five times, the account three times, a key path twice, two SSH command lines. Not in the review: `:94` and `:779` (home path with the account), `:242-299` (the account in a launchd label and in three paths, 11 lines), `:327` (the LAN prefix). `tasks/lessons.md:128`: the LAN address. `stacks/brain/ENV.md:394`: `172.17.0.1`, a Docker default and not a host fact, but a private address in a document.
3. **No status.** `README.md:1-16` says what the agent does and `:36-88` invites an install; nothing says that the dashboard has no login.
4. **Changelog headings.** `CHANGELOG.md:9` and `:53` are both `[Unreleased]` although both are deployed; the block at `:83-102` has had no heading since `2ed4c75` (2026-09-25) replaced `## [Unreleased] — aria_v3_270226 Sprint (2026-02-27)` instead of adding above it.
5. **Dead make targets.** `Makefile:4` is `COMPOSE = docker compose`, and the only compose file is `stacks/brain/docker-compose.yml` (`git ls-files`): `build`, `up`, `down`, `logs`, `restart` (`:34-50`) and the recipes of `test` and `test-coverage` (`:14, 26`) cannot find it. `README.md:141-145` documents `make test` as "Inside Docker".
6. **Facts of review 6, D-2, checked against the source.**
   | Fact | Stated in | Source says |
   |---|---|---|
   | PostgreSQL 16 | `README.md:7, 27`; `CONTRIBUTING.md:15`; `ARCHITECTURE.md:158`; `DEPLOYMENT.md:767` | `pgvector/pgvector:0.8.2-pg17` (`stacks/brain/docker-compose.yml`, `aria-db`) |
   | Traefik v3.1, browserless v2.42.0, alpine 3.20, socket proxy 0.2 | `README.md:31`; `DEPLOYMENT.md:377, 380, 381, 386` | `traefik:v3.8.2`, `chromium:v2.66.0`, `alpine:3.20.6`, `docker-socket-proxy:0.2.0` (same file) |
   | 16 services, 11 default, 5 networks; `aria-sandbox` behind a `sandbox` profile | `DEPLOYMENT.md:145, 393, 399, 742, 766, 777` | 17 services, 12 without a profile (`sandbox-egress` is in no table), 7 networks; no `sandbox` profile |
   | Host ports 18793 (LiteLLM), 3000 (browser), 8100 (engine), a database port | `DEPLOYMENT.md:377, 382, 574, 577, 621, 657-658, 792-793`; `STRUCTURE.md:553, 577, 607-608`; `stacks/brain/ENV.md:18, 263, 347, 350, 352` | no `ports:` entry on `litellm`, `aria-browser`, `aria-engine`, `aria-db`; the compose file reads neither `DB_PORT` nor `BROWSERLESS_PORT` (U-13 row 13) |
   | Links to `ROLLBACK.md`, root `docker-compose.yml`, `aria_skills/AUDIT.md` | `README.md:104, 120`; `DEPLOYMENT.md:26, 98`; `SKILLS.md:111` | deleted in `6ee9d0f`, `057d0a6`, `38fcabd` (March 2026) |
   | `trinity_backup` is Qwen 3.8; five active models | `MODELS.md:16, 29-33, 44`; `aria_models/README.md:16-20, 39`; `SKILLS.md:78`; `DEPLOYMENT.md:175` | Nemotron 3.5 Lightning (`aria_models/models.yaml:185-203`); six models (`sentiment_tiny`, `:93`) |
   | `python -m aria_mind --list-skills` | `SKILLS.md:101`; `DEPLOYMENT.md:523` | run in the clone: "No module named aria_mind.__main__". `python -m aria_mind.cli --list-skills` prints the catalog (`aria_mind/cli.py:168-175`) |
   | Two totals in one page; `src/api/alembic/` | `API.md:11, 37, 63` | 36 router files, 279 REST and 2 WebSocket decorators (AST count); the directory was removed in `fd391fd` |
7. **Added by the council (the newcomer path).**
   | Fact | Stated in | Source says |
   |---|---|---|
   | Engine health and metrics on host port 8081 | `DEPLOYMENT.md:87, 156, 159` | host port 8081 is the Traefik dashboard; the engine publishes no port and serves `/health` only (`aria_engine/entrypoint.py:153-175`); API metrics are `/api/metrics` (`src/api/main.py:555`) |
   | `aria-engine status`, `health --json`, `agents list` | `DEPLOYMENT.md:613-614, 640-641, 747` | `aria-engine` is `aria_engine.entrypoint:main` (`pyproject.toml:111`): it reads no argument and starts an engine (`entrypoint.py:195-231`) |
   | First run: `./scripts/first-run.sh`; seeding at first run | `DEPLOYMENT.md:112, 479-480` | mode 100644 (refused); neither script seeds, no code reads `ARIA_SEED_WORKING_MEMORY_ON_FIRST_RUN` (U-13 row 12) |
   | MLX model; MLX as "primary model route" and required | `README.md:76`; `DEPLOYMENT.md:130, 407, 740`; `deploy/mac/MLX_SETUP.md:47, 76, 103, 133, 234` | `mlx-community/Qwen3.5-4B-MLX-4bit`, sentiment only (`models.yaml:65-81`; `deploy/mac/com.aria.mlx-server.plist:15`); its port 8080 is also the default of `TRAEFIK_HTTP_PORT` (`stacks/brain/.env.example:138`) |
   | Grafana on port 3000 | `DEPLOYMENT.md:90` | `GRAFANA_PORT`, default 3001, `monitoring` profile |
   | "re-run with `pytest --benchmark-only`" | `docs/benchmarks.md:8` | the suite was added in `c5ec73f` and removed the next day in `1a905b8`; no plugin is declared |

## Root Cause
- **Documents copy facts from code and nothing ties a copy to its source.** Each wrong line was right when written. S-51 moved the database image to pg17 in February; `2ed4c75` corrected one table row seven months later (`DEPLOYMENT.md:376`) and not the five other statements; `6ee9d0f` deleted `ROLLBACK.md` and left its three links; `057d0a6` removed the root compose file and left `Makefile:4` and `README.md:120`; `2ed4c75` wrote the September heading over the February one.
- **The test command is older than the host.** `testpaths` dates from the first commit (`e3606d7`) and the default `http://localhost:8000` from `1a905b8` (2026-02-20), when a developer machine and the server were two machines; `DEPLOYMENT.md:23-36` (`f9dea38`, 2026-02-19) describes that remote deploy. Development moved onto the production host and the documents kept the command.
- **Nothing checks a document.** `tests/check_architecture.py` reads code; the document tests that exist check tool names and model ids in four mind files, the souvenir index and the first-run scripts.

## Fix (as built)
**Rule applied.** A wrong fact is corrected in the page that owns it; a copy becomes a pointer to that page or to the source file. Owners: test command → `CONTRIBUTING.md`, "Running Tests"; services, images, ports → the `Docker Stack` table of `DEPLOYMENT.md` (source: the compose file); models → `aria_models/models.yaml`, with the list of ids in `aria_models/README.md`; MLX setup → `deploy/mac/MLX_SETUP.md`; skill listing → `SKILLS.md`; host values → the untracked `stacks/brain/.env` (`MAC_HOST`, `MAC_USER`, `SSH_KEY_PATH`: `.env.example:335-337` and `scripts/deploy_production.sh:41-43` already define and read them). No file is named that does not exist, and none is created. A block is given by its lines: `git show da8e25b:<file> | sed -n 'a,bp'` prints its exact BEFORE.

### 1. `Makefile` — the three test recipes only; no compose target is touched
**BEFORE** (lines 13-14, 20, 25-26)
```make
test: ## Run all tests inside Docker
	$(COMPOSE) exec $(API_CONTAINER) pytest tests/ -v --tb=short
	pytest tests/ -v --tb=short -m integration
test-coverage: ## Run tests with coverage report
	$(COMPOSE) exec $(API_CONTAINER) pytest tests/ --cov=src/api --cov-report=term-missing
```
**AFTER** (the variable is new, above `test`; `test-integration` keeps its heading line)
```make
# Explicit paths only: the rest of tests/ sends requests to the API it finds on localhost.
HOST_SUITE = tests/unit tests/skills tests/test_streaming_activity.py tests/test_chat_activity_dom.py tests/test_backup_delivery.py

test: ## Run the host suite (explicit paths, no container)
	python -m pytest $(HOST_SUITE) -v --tb=short
	python -m pytest tests/integration -v --tb=short -m integration
test-coverage: ## Run the host suite with coverage report
	python -m pytest $(HOST_SUITE) --cov=src/api --cov-report=term-missing
```
`test-integration` names its own directory: with `-m integration` the host suite selects nothing (collected only, never run: "no tests collected (1484 deselected)"), `tests/integration` selects its 8 tests. `test` and `test-coverage` lose `$(COMPOSE) exec`, which cannot run, and their help text follows.

### 2. `CONTRIBUTING.md` — the page that owns the test command
| Line | BEFORE | AFTER |
|---|---|---|
| 15 | `\| **PostgreSQL** \| 16+ \| Via Docker (aria-db service) \|` | `\| **PostgreSQL** \| the `aria-db` image in `stacks/brain/docker-compose.yml` \| Via Docker (aria-db service) \|` |
| 46-47 | `# 5. Run tests` / `pytest tests/ -v` | `# 6. Run the host suite from the repository root: the command is under "Running Tests" below` |
| 125 | ``1. **Run the full test suite**: `pytest tests/ -v` `` | `1. **Run the host suite**: the command is under [Running Tests](#running-tests)` |
| 133 | ``- [ ] Tests pass locally (`pytest tests/ -v`)`` | `- [ ] The host suite passes locally ([Running Tests](#running-tests))` |
| 155-158 | four bullets: unit, integration "with DB fixtures", router tests, "Skill tests: `tests/test_skills.py`" | three bullets: `tests/unit/` — no database, no network; `tests/skills/` — skills against a mocked API client; **Live API tests**: most files directly under `tests/`, `tests/integration/` and `tests/e2e/` — they send requests to a running API (read "Running Tests" before running one) |
| 170-182 | the code block with `pytest tests/ -v`, `pytest tests/test_health.py -v`, `pytest tests/ --cov=src --cov-report=html`, `pytest tests/ -v -m "not slow"` | the text below |
```markdown
This section is the one place that states the test command; other pages point here. The host suite names its paths:
(code block) python -m pytest tests/unit tests/skills tests/test_streaming_activity.py tests/test_chat_activity_dom.py tests/test_backup_delivery.py
Never give pytest the whole `tests/` directory, and never run it without a path: `pyproject.toml` sets `testpaths` to that directory. The live API tests listed above find their API on `localhost`, and on the machine that runs the stack that is the live instance.
- **One file**: its path, for example `python -m pytest tests/unit/test_document_guards.py`. That test fails when a tracked document or a make recipe offers the whole directory again.
- **Shortcuts**: `make test` runs the host suite; `make test-coverage` runs it with a coverage report.
```

### 3. `README.md`
| Line | BEFORE | AFTER |
|---|---|---|
| 7 | badge `PostgreSQL-16-blue.svg` | `PostgreSQL-pgvector-blue.svg` |
| after 15 | (nothing) | `> **Status (2026-12-18):** Aria is one operator's running system and is not yet offered for installation by others: the dashboard has no login yet, so it must not be exposed beyond a machine you trust.` |
| 27, 31 | `[PostgreSQL 16](…)`, `[Traefik v3.1](…)` | `[PostgreSQL](…)`, `[Traefik](…)` |
| after 33 | (nothing) | ``Image versions are not repeated here: their source is the compose file, [`stacks/brain/docker-compose.yml`](stacks/brain/docker-compose.yml), and the [Docker Stack](DEPLOYMENT.md#docker-stack) table lists them.`` |
| 75-77 | `# Optional: Start MLX Server (Metal GPU, Apple Silicon)` and the two lines of `mlx_lm.server --model nightmedia/… --port 8080 &` | `# Optional (Apple Silicon): local MLX server, used for sentiment only.` / `# Model, port and launchd agent: deploy/mac/MLX_SETUP.md` |
| 104 | the table row of `ROLLBACK.md` | removed |
| 120 | ``[`docker-compose.yml`](docker-compose.yml) (includes [`stacks/brain/docker-compose.yml`](…))`` | ``[`stacks/brain/docker-compose.yml`](stacks/brain/docker-compose.yml)`` |
| 131-145 | the code block (`pytest tests/ -v`, `pytest tests/test_architecture.py -v`, `pytest --cov=aria_skills --cov=aria_agents --cov-report=html`, `make test` "Inside Docker") and "See Makefile for all shortcuts." | the two paragraphs below |
```markdown
The test command is stated once, in [CONTRIBUTING.md](CONTRIBUTING.md#running-tests): the host suite, with its explicit paths. Do not give pytest the whole `tests/` directory: part of it sends requests to a running API.

`make help` lists the [Makefile](Makefile) shortcuts; `make test` runs the host suite. The compose shortcuts (`make build`, `make up`, `make down`, `make logs`, `make restart`) do not work at present: they call `docker compose` from the repository root, and the compose file is in `stacks/brain/`. They are being repaired under a separate ticket.
```
U-13's sentence about seeding (`README.md:60-62`) is kept as it is: `DEPLOYMENT.md` now says the same.

### 4. `DEPLOYMENT.md` (812 → 746 lines; S-277's "Operator notice" and the "Backups" and "Deploying code changes" blocks are untouched)
| Line | BEFORE | AFTER |
|---|---|---|
| 23-24 | `> **Target**: Mac Mini — [account]@[address]`; `Last updated: 2026-02` | `> **Target**: a Mac with Apple Silicon that runs the stack`; `Last updated: 2026-12`; then, as a second paragraph of the same quote: ``> **Host values**: this page writes `<host>` for the address of that machine, `<user>` for its account and `<key>` for an SSH key file. The real values are not written in this page: the operator keeps them in the untracked `stacks/brain/.env` (`MAC_HOST`, `MAC_USER`, `SSH_KEY_PATH`; see [`stacks/brain/ENV.md`](stacks/brain/ENV.md)), where the deploy script reads them.`` |
| 26, 98 | `For rollback procedures see [ROLLBACK.md](ROLLBACK.md).`; `See [ROLLBACK.md](ROLLBACK.md) for detailed rollback procedures.` | `For rollback see [If Something Goes Wrong](#4-if-something-goes-wrong).`; removed |
| 32 | ``- SSH access: `ssh -i [key path] [account]@[address]` `` | ``- For a deploy from another machine: SSH access to the host, `ssh -i <key> <user>@<host>` `` |
| 36 | `- All Sprint 13 tests passing` | `- The host suite passes (command: [CONTRIBUTING.md](CONTRIBUTING.md#running-tests))` |
| 43-44 | `# 1. Run all tests first` / `pytest tests/ -v --timeout=60` | `# 1. Run the host suite first: the command is in CONTRIBUTING.md, "Running Tests"` |
| 71 | ``- [ ] No legacy gateway references: `pytest tests/unit/test_no_openclaw.py -v` `` | removed |
| 86-87 | `# Check metrics` / `curl http://[address]:8081/metrics \| grep aria_build_info` | `# Check metrics (served by the API; the engine publishes no port)` / `curl http://<host>:8000/api/metrics` |
| 89-90 | `# Check Grafana dashboard` / `open http://[address]:3000` | `# Check Grafana dashboard (monitoring profile)` / `open http://<host>:3001` |
| 92-94 | `# Tail logs` / `ssh -i [key path] [account]@[address] \` / `"cd /Users/[account]/aria/stacks/brain && docker compose logs -f aria-brain --tail=50"` | `# Tail logs (<ARIA_DEPLOY_DIR> is the remote project root of the table above)` / `ssh -i <key> <user>@<host> \` / `"cd <ARIA_DEPLOY_DIR>/stacks/brain && docker compose logs -f aria-brain --tail=50"` |
| 112 | `./scripts/first-run.sh` | `bash scripts/first-run.sh` |
| 126-134 | the sentence, the `pip install mlx-lm` / `mlx_lm.server --model nightmedia/…` block and "**Performance:** ~25-35 tokens/second" | ``Optional. On macOS with Apple Silicon a local MLX server classifies sentiment; nothing else is routed to it. The stack calls the model and the address that `qwen3.5_mlx` names in [`aria_models/models.yaml`](aria_models/models.yaml). Installation, start command and launchd agent: [deploy/mac/MLX_SETUP.md](deploy/mac/MLX_SETUP.md).`` |
| 145 | `docker compose --profile sandbox up -d      # Isolated code execution sandbox` | removed |
| 155-159 | `# aria_engine health` / `curl http://localhost:8081/health`; `# Prometheus metrics` / `curl http://localhost:8081/metrics \| grep aria_` | `# aria_engine health: the engine publishes no port, see "Health Checks" below`; `# Prometheus metrics of the API` / `curl http://localhost:8000/api/metrics` |
| 175 | ``- `trinity_backup` — Qwen 3.8 27B, static free fallback`` | ``- `trinity_backup` — static free fallback; the model behind it is named in `aria_models/models.yaml` `` |
| 242-299 | `com.[account].ollama` (8 times), `/Users/[account]` (3 times) | `com.<user>.ollama`, `/Users/<user>`; line 242 ends with "(replace `<user>` in the label and in the three paths):" |
| 327 | `SERVICE_HOST=[LAN prefix].x` | `SERVICE_HOST=<host>` |
| 377-390 | table rows: browser `…chromium:v2.42.0`, port `3000`; engine "(health on :8081)"; `alpine:3.20`; `traefik:v3.1`; litellm port `18793`; `…docker-socket-proxy:0.2`; no row for `sandbox-egress` | `…chromium:v2.66.0`, `— (internal)`; "(health on :8081 inside the container)"; `alpine:3.20.6`; `traefik:v3.8.2`; `— (internal)`; `…:0.2.0`; new row `\| **sandbox-egress** \| Custom (Python) \| — (internal) \| default \| Filtering proxy, the sandbox's only route to the internet \|` |
| 393 | `> **16 services total**: 11 default (incl. aria-sandbox) + 1 tor profile + 3 monitoring profile + 1 tracing profile.` | ``> **17 services**: 12 without a profile (`certs-init` runs once and exits) + 1 tor profile + 3 monitoring profile + 1 tracing profile. The source of this table is `stacks/brain/docker-compose.yml`; other pages point here.`` |
| 399 | five networks "(all bridge)" | the five, then `` · `sandbox-egress` · `docker-api` (all bridge; `sandbox-net` and `docker-api` are internal)`` |
| 407 | `MLX Server (host:8080) ◄── LiteLLM (primary model route)` | `MLX Server (host:8080) ◄── LiteLLM (sentiment only)` |
| 479-480 | the two bullets "On first-run setup, Aria seeds identity defaults…" and "Optional: first-run can also seed… `ARIA_SEED_WORKING_MEMORY_ON_FIRST_RUN=true`…" | ``- The first-run scripts seed nothing. Identity defaults (`stacks/brain/identity_seed.default/`, copied into `aria_memories/memory/` where a file is missing) and working-memory defaults are seeded by hand, with the commands below.`` |
| 520-524 | "See SKILLS.md… or run:" and the block `python -m aria_mind --list-skills` | ``See [SKILLS.md](SKILLS.md) for the skill system overview and, under "Source of Truth", the command that lists the skills. The live catalog is `aria_skills/*/skill.json`.`` |
| 572-581 | the block with two `curl http://localhost:18793/…` calls (model `qwen3-local`) | ``LiteLLM publishes no host port (see [Docker Stack](#docker-stack)); inside the compose network it answers at `http://litellm:4000`. The models it serves are listed in `stacks/brain/litellm-config.yaml`, which `scripts/generate_litellm_config.py` writes from `aria_models/models.yaml`.`` |
| 612-614, 621 | `docker logs aria-engine` + `docker exec aria-engine aria-engine status --all` + `… health --json`; `curl http://localhost:18793/models` | `docker logs aria-engine   # its health: see "Health Checks" below`; removed |
| 640-641 | `docker exec aria-engine aria-engine status` / `… status --deep` | `# The engine publishes no port: Docker runs its health check inside the container` / `docker inspect --format '{{.State.Health.Status}}' aria-engine` |
| 657-658 | rows "Aria Engine … `:8100`" and "LiteLLM … `:18793`" | removed |
| 740, 742, 747 | "MLX Server running on Apple Silicon host"; "All 16 services defined (11 default + 3 monitoring + 1 sandbox + 1 tracing)"; "`aria-engine agents list` — shows correct agent with model" | "… on the Apple Silicon host (optional: sentiment only)"; "Services defined as in the [Docker Stack](#docker-stack) table"; "The dashboard page `/agents` lists the agents with their models" |
| 764-800 | the tree (16 services, pg16, sandbox profile, the checkout under the account's home, 13 ports) | `One host runs the compose stack from a checkout of this repository. Services, images, profiles and published ports are stated once, in the [Docker Stack](#docker-stack) table above; the directory layout is in [STRUCTURE.md](STRUCTURE.md).` |
Kept: `:677` (`~/.ssh/authorized_keys`, the standard file; it names no key) and the repository address in `:108`.

### 5. `CHANGELOG.md` — headings only; no entry added or moved
| Line | BEFORE | AFTER |
|---|---|---|
| 9 | `## [Unreleased] — aria_v3_131226 Sprint 11 (2026-12-13)` | `## [Unreleased]`, a rule, then `## 2026-12-13 — Sprint 11 (aria_v3_131226)` |
| 53 | `## [Unreleased] — aria_v3_250926 Sprint 8/9/10 wrap-up (2026-09-25)` | `## 2026-09-25 — Sprint 8/9/10 wrap-up (aria_v3_250926)` |
| 79-82 | four empty lines | `## 2026-02-27 — Sprint (aria_v3_270226)` |
Review 6 proposes 2026-12-14 for Sprint 11; the heading, the folder name and `aria_souvenirs/INDEX.md` say 2026-12-13: kept.

### 6. The other pages
| File:line | BEFORE | AFTER |
|---|---|---|
| `SKILLS.md:78` | `… OpenRouter Free Models Router → Qwen 3.8 free; …` | ``… `trinity` (OpenRouter Free Models Router) → `trinity_backup` (static free fallback); …`` |
| `SKILLS.md:101`, `:111` | `python -m aria_mind --list-skills`; the link to `aria_skills/AUDIT.md` | `python -m aria_mind.cli --list-skills`; removed |
| `MODELS.md:16`, `:44` | `… + Qwen 3.8 fallback`; `└─► Qwen 3.8 free fallback` | ``… + a static free fallback (`trinity_backup`)``; `└─► static free fallback (trinity_backup)` |
| `MODELS.md:29-33` | the list of five models | ``The active models, with what each id is for, are listed once, in [`aria_models/README.md`](aria_models/README.md#active-catalog). The product behind an id is named in `models.yaml` only.`` |
| `aria_models/README.md:5, 14-20, 39` | `Last updated: 2026-09-26`; five bullets, `trinity_backup` "Qwen 3.8 27B free fallback", `kimi` "paid Moonshot K2.5 …"; `local: [qwen3.5_mlx, embedding]` | `2026-12-18`; the intro adds "This list says what each id is for; the product behind an id is named in `models.yaml` only:", a bullet ``- `sentiment_tiny` — local Ollama model kept for explicit use; not routed automatically``, `trinity_backup` "static free fallback", `kimi` "paid Moonshot model …"; `local: [qwen3.5_mlx, sentiment_tiny, embedding]` |
| `API.md:11`, `:37` | "— 36 router files containing 263 REST endpoints, 2 WebSocket endpoints, and 1 GraphQL schema."; "**Totals:** 34 router files, 240+ …" | ", one file per router: REST and WebSocket endpoints. The GraphQL schema is in `src/api/gql/`. Their numbers are not repeated here: the directory is the source."; removed |
| `API.md:63` | ``- Migrations: `src/api/alembic/` `` | ``- Schema changes: there is no migration directory; `ensure_schema()` in `src/api/db/session.py` creates missing tables, columns and indexes at API start`` |
| `ARCHITECTURE.md:158` | `PostgreSQL 16 + pgvector` | `PostgreSQL + pgvector` (box width kept) |
| `STRUCTURE.md:553, 577` | box labels `:8100`, `:18793`, `:3000` | `(internal)` three times (box width kept) |
| `STRUCTURE.md:603-612` | the copy of the Service URLs table | `The service URLs are stated once, in [DEPLOYMENT.md](DEPLOYMENT.md#service-urls); services, images and published ports in its [Docker Stack](DEPLOYMENT.md#docker-stack) table.` |
| `stacks/brain/ENV.md`, after 343 | (nothing) | ``Three names of this table open no host port: the compose file does not read `DB_PORT` (which the first-run scripts leave alone) or `BROWSERLESS_PORT`, and it hands `LITELLM_PORT` to `aria-web` only. The published ports are stated once, in the Docker Stack table of [DEPLOYMENT.md](../../DEPLOYMENT.md#docker-stack).`` |
| `stacks/brain/ENV.md:18`, `:263` | `Host-exposed Postgres port`; `Host-exposed Browserless port` | ``Port of the fallback DSN the API builds when `DATABASE_URL` is not set. The compose file does not read it: the database publishes no host port (see "Ports" below)``; `Not read by the compose file: the browser publishes no host port (see "Ports" below)` |
| `stacks/brain/ENV.md:394` | ``(override on Linux: `172.17.0.1`)`` | `(override on Linux: the gateway address of the Docker bridge network)` |
| `deploy/mac/MLX_SETUP.md:45` | `# Qwen3 4B Instruct — 4-bit, ~2.1 GB RAM` | `# The model the stack asks for: litellm.model of qwen3.5_mlx in aria_models/models.yaml, without "openai/"` |
| `deploy/mac/MLX_SETUP.md:47, 76, 103, 133, 234` | `mlx-community/Qwen3-4B-Instruct-2507-4bit` | `mlx-community/Qwen3.5-4B-MLX-4bit` |
| `deploy/mac/MLX_SETUP.md:312` | (after "Change the port in both …") | ``Port 8080 is also the default of `TRAEFIK_HTTP_PORT` (`stacks/brain/.env.example`): when both run on one host, give one of the two another port.`` |
| `docs/benchmarks.md:8` | ``… point-in-time snapshots; re-run with `pytest --benchmark-only` to compare.`` | ``… a point-in-time snapshot. The suite that produced them (`tests/benchmarks/`) was removed on 2026-02-20, so they cannot be re-run from this tree.`` |
| `tasks/lessons.md:128` | `… production Mac Mini ([address]) and ran …` | ``… production Mac Mini (`<host>`) and ran …`` |
| `tasks/lessons.md:559-560` | ``- **`pytest tests/` as a whole reaches the live API on this host.** Name the directories: `tests/unit tests/skills` and the three top-level files.`` | ``- **pytest on the whole `tests/` directory reaches the live API on this host.** Name the paths: the host suite is stated once, in `CONTRIBUTING.md` (Running Tests).`` |
| `plans/STREAMING_TOOL_PIPELINE_PROJECT.md`, ten lines | `pytest tests/ -k "…" -v` | `python -m pytest <host suite paths> -k "…" -v`, and after line 15: ``> **Verification commands.** `<host suite paths>` stands for the explicit paths of the host suite, stated once in [CONTRIBUTING.md](../CONTRIBUTING.md#running-tests). pytest is never given the whole `tests/` directory: part of it sends requests to a running API.`` A shell refuses the placeholder, so the line cannot run by accident. |

### 7. New test: `tests/unit/test_document_guards.py` (94 lines, no new dependency)
- Skips as a module unless `git` is installed and the tree holds `Makefile` and `.git` (the nightly job inside `aria-engine`). The documents are the files of `git ls-files -- '*.md'` outside `aria_mind/`, `aria_souvenirs/`, `aria_memories/`, `prompts/`: an untracked file with real values is never read.
- `test_no_document_offers_pytest_on_the_whole_tests_directory`: no document holds pytest, any options, then `tests` or `tests/` as the path, nor a pytest call with options and no path (alone on a line or in a code span).
- `test_every_make_recipe_that_runs_pytest_names_its_paths`: each recipe line of the `Makefile` that runs pytest, with the file's own variables expanded, names a path under `tests/` and never the directory.
- `test_no_document_holds_a_private_network_address`: no document holds `10.x.x.x`, `172.16-31.x.x` or `192.168.x.x`, also with masked parts.
- Three parametrized tests state what each pattern takes and what it leaves alone (27 cases): a pattern that stops matching fails here.
The patterns, as committed (the rest of the file is in the commit):
```python
# The agent's own files and the prompts are corrected by other tickets.
EXCLUDED = ("aria_mind/", "aria_souvenirs/", "aria_memories/", "prompts/")
# pytest, any options, then the directory itself: `pytest tests/ -v`, `python -m pytest -q tests`.
WHOLE_DIRECTORY = re.compile(
    r"pytest(?:[ \t]+-[^\s`]+)*[ \t]+tests(?:/(?![\w-]|\.\w)|(?=[ \t]+-|[ \t]*[`\"'|;&)]|[ \t]*$))", re.M)
# pytest with options and no path, alone on a line or in a code span: pyproject.toml sets testpaths to tests.
NO_PATH = re.compile(r"(?:^[ \t]*|`)(?:\S*python\S*[ \t]+-m[ \t]+)?pytest(?:[ \t]+-[^\s`]+)+[ \t]*(?:`|$)", re.M)
EXPLICIT_PATH = re.compile(r"pytest\b.*[ \t]tests/[\w.]")
# 10.x.x.x, 172.16-31.x.x and 192.168.x.x, also with the last parts masked (192.168.0.x).
PRIVATE_ADDRESS = re.compile(
    r"(?<![\w.])(?:10\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}|192\.168\.[\dx*]{1,3})"
    r"\.[\dx*]{1,3}(?!\d|\.\d)")
```
At `da8e25b` the three guards fail on 21 lines, 3 recipes and 8 addresses; after the change the file gives 30 passed.

### Found and not changed (owner in brackets)
- **Under the folders this ticket may not edit.** `prompts/`: the LAN address in 18 lines of 4 files (`ARIA_AAA_SYSTEM_REVIEW_SWARM.md` 15; `ARIA_PROJECT_REVIEW_SWARM.md`, `PO_SCRUM_SPRINT.md:269`, `SKILL_AUDIT_SPRINT.md` 1 each), a key path or SSH line in 2 (`PO_SCRUM_SPRINT.md:269`, `ARIA_COMPLETE_REFERENCE.md:715`), the whole-directory command in 6 lines of 5 files (`ARIA_AAA_SYSTEM_REVIEW_SWARM.md:465`, `ARIA_PROJECT_REVIEW_SWARM.md:72-73`, `MODEL_CENTRALISATION_SPRINT.md:1186`, `PO_DOC_IMPLEMENTATION_GAP_ANALYSIS.md:2339`, `PO_SCRUM_SPRINT.md:188`), 2 dead links (`ARIA_COMPLETE_REFERENCE.md:578`, `PO_DOC_IMPLEMENTATION_GAP_ANALYSIS.md:728`) [the prompt ticket]. `aria_souvenirs/`: private addresses in 54 lines of 14 files (most: `aria_v3_070326/ARIA_AAA_SYSTEM_REVIEW_SWARM.md` 15, `aria_v3_220226/SOUVENIR_2026-02-22.md` 13, `aria_v2_180226/plans/sprint/E8-S12-04-production-deploy.md` 8 and `E8-S12-05-rollback-docs.md` 7), key paths in 18 lines of those two sprint files, the whole-directory command in 90 lines of 39 files [the redaction pass before the first push]. `aria_mind/`: no address, key path or whole-directory command; 1 dead link (`ARIA.md:49`) [the mind-file tickets]. `aria_memories/` (19 tracked files): none.
- **Not Markdown.** `deploy/mac/com.aria.{host-stats,mlx-server,nas-backup}.plist`, `scripts/backup_db.sh`, `scripts/deploy_production.sh`: the account in a home path [U-7]. `aria_skills/ci_cd/__init__.py:303`: a workflow template the `ci_cd` skill writes, with the whole-directory command [no ticket yet; with U-10]. `stacks/brain/.env.example:127-135`: the same three unpublished ports under "host-exposed" [the adopter's ticket after U-13]. The dead compose targets `Makefile:34-50` [their own ticket].
- **In the pages edited, outside the decided list.** `DEPLOYMENT.md`: the remote-deploy block keeps `./scripts/deploy_production.sh` and `./scripts/health_check.sh` (mode 100644), `tests/load/run_load_test.sh` (the file is `run-load-test.sh`) and `tests/profiling/memory_profile.py` (missing): lines 48-84; "~65 variables" (`:188`), table counts and init-script names (`:340-352`), the `run_skill.py` section (`:505-543`), two start procedures beside the rule of `:703` [S-199, U-1]. `CONTRIBUTING.md:58` "and CI checks", `:241-248` counts; `STRUCTURE.md` tree entries `ROLLBACK.md` and `alembic/`, its counts; `API.md:60` "42 ORM models" [S-197, S-198]. `CHANGELOG.md:212` `[1.2.0] — 2026-02-XX`: the block entered the file on 2026-02-10 (`dee2b84`), the release day is not recorded. `RELEASE_NOTES.md` is not folded into the changelog: the decision is headings only [U-8]. `docs/RUNBOOK.md:18` (web health on port 5000) and `deploy/README.md` [S-199].
- **The guard's limit.** A pytest call without a path is recognised when it stands alone on a line or in a code span, not inside a longer shell line. What makes every form safe is U-10.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ❌ | No code of any layer; documents, three make recipes and one test that reads files. |
| 2 | .env for secrets | ✅ | No secret and no `.env` file is read or written. The documents now send host values to the untracked `stacks/brain/.env`; `.env.example` is unchanged. |
| 3 | models.yaml single source of truth | ✅ | The name of the backup model leaves four documents and stays in `models.yaml`; the MLX model id of `deploy/mac/MLX_SETUP.md` now equals the catalog's. No model name in Python. |
| 4 | Docker-first | ✅ | No compose file, Dockerfile, launchd file or lock file is edited; no compose command was run. The Makefile was checked with `make -n` only. |
| 5 | aria_memories only writable path | ❌ | Nothing is written there; the folder is excluded. |
| 6 | No soul modification | ❌ | No file under `aria_mind/` is touched. |

Decision 0: nothing she uses is withdrawn, no veto is added, no text enters a prompt, nothing is stored. No person's name is added: the roles are the operator and the agent.

## Dependencies
- None blocks this ticket. It follows S-194 and U-13 in the same clone and keeps U-13's sentence in `README.md` and its lines in `stacks/brain/ENV.md`, and S-277's section of `DEPLOYMENT.md` and row of `STRUCTURE.md`.
- **U-10** (integration tests refuse to run without an explicit URL) is the permanent protection; this ticket removes the command from the documents and guards that.
- **The ticket of the dead compose targets** edits `Makefile:4, 34-50` and then the paragraph of `README.md` that says they do not work. **U-1** (one quick start) and **S-199** (operations pages) take the procedures this ticket left in place; they keep the pointers.
- **The prompt ticket** and **the redaction pass** take the follow-ups under `prompts/` and `aria_souvenirs/`; when `prompts/` is clean, `"prompts/"` leaves `EXCLUDED` in the test.

## Verification
Run from the root of the clone; the interpreter is the host venv of the live checkout.
```bash
docs() { git grep -n -I "$@" -- '*.md' ':!aria_souvenirs' ':!aria_mind' ':!aria_memories' ':!prompts'; }   # the documents in scope
# 1. The whole-directory test command: documents and Makefile.
{ docs -E 'pytest( +-[^ ]+)* +tests/?([^A-Za-z0-9_./-]|$)'; git grep -n -E 'pytest( +-[^ ]+)* +tests/?([^A-Za-z0-9_./-]|$)' -- Makefile; } | wc -l
# EXPECTED: 0        (at da8e25b: 22)
# 2. Private network addresses in documents.
docs -E '(^|[^0-9A-Za-z_.])(10\.[0-9]{1,3}\.[0-9]{1,3}|172\.(1[6-9]|2[0-9]|3[01])\.[0-9]{1,3}|192\.168\.[0-9x*]{1,3})\.[0-9x*]{1,3}' | wc -l
# EXPECTED: 0        (at da8e25b: 8)
# 3. Key files under a home directory, SSH lines with a real key, the account in a home path or a label.
git grep -n -I -i -E '\.ssh/[A-Za-z0-9_.-]*(_key|id_rsa|id_ed25519|id_ecdsa)([^A-Za-z0-9_]|$)|ssh -i [^<]|/(Users|home)/[a-z]|com\.[a-z]+\.ollama' -- DEPLOYMENT.md tasks/lessons.md | wc -l
# EXPECTED: 0        (at da8e25b: 15)
# 4. The facts corrected, by their old wording (the changelog keeps its dated records).
docs -E 'Qwen 3\.8|nightmedia|Qwen3-4B-Instruct-2507|:8100|aria-engine (status|health|agents)|PostgreSQL 16|Traefik v3\.1|traefik:v3\.1|v2\.42\.0|\]\(ROLLBACK\.md\)|\]\(docker-compose\.yml\)|AUDIT\.md\)|python -m aria_mind --|16 services|profile sandbox|SEED_WORKING_MEMORY|benchmark-only' | grep -v -c '^CHANGELOG.md:'
# EXPECTED: 0        (at da8e25b: 40)
docs '18793' | grep -v -E '^(CHANGELOG\.md|docs/archive/)'
# EXPECTED: one line, stacks/brain/ENV.md:352 (the default of LITELLM_PORT, under the sentence that says it opens no host port)
# 5. Changelog headings.
grep -c '^## \[Unreleased\]' CHANGELOG.md; grep -n '^## 20' CHANGELOG.md
# EXPECTED: 1, then lines 13, 57 and 84 with the dates 2026-12-13, 2026-09-25, 2026-02-27
# 6. The status sentence, and the Makefile by dry run only (never run a target).
grep -c '^> \*\*Status (2026-12-18):\*\*' README.md; make -n test; make -n test-integration; make -n test-coverage
# EXPECTED: 1, then
# python -m pytest tests/unit tests/skills tests/test_streaming_activity.py tests/test_chat_activity_dom.py tests/test_backup_delivery.py -v --tb=short
# python -m pytest tests/integration -v --tb=short -m integration
# python -m pytest tests/unit tests/skills tests/test_streaming_activity.py tests/test_chat_activity_dom.py tests/test_backup_delivery.py --cov=src/api --cov-report=term-missing
# 7. Nothing outside the scope changed; the compose targets are as they were.
git diff --name-only da8e25b HEAD | grep -c -E '^(aria_mind|aria_souvenirs|aria_memories|prompts)/'; git diff da8e25b HEAD -- Makefile | grep -c -E '^[+-].*COMPOSE\) (build|up|down|logs|restart)'
# EXPECTED: 0 and 0
# 8. The test of this ticket and the document tests beside it.
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest tests/unit/test_document_guards.py \
  tests/unit/test_first_run.py tests/unit/test_souvenir_index.py tests/unit/test_operator_notice.py tests/unit/test_prompt_docs_registered_tools.py -o addopts=""
# EXPECTED last line contains: 71 passed, 2 skipped        (the guard alone: 30 passed)
# 9. Whole host suite, architecture check, and the two production environments.
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest tests/unit tests/skills \
  tests/test_streaming_activity.py tests/test_chat_activity_dom.py tests/test_backup_delivery.py -o addopts="" -q -p no:cacheprovider
~/aria/.venv/bin/python tests/check_architecture.py
~/.aria_clones/run_suite.sh engine "$PWD" s195; ~/.aria_clones/run_suite.sh api "$PWD" s195
# EXPECTED: 1482 passed, 2 skipped · 0 errors · engine and api: 1436 passed, 6 skipped, failing ids: 0 (the guard runs there: 30 passed)
# 10. AFTER DEPLOY (the lead's step): the nightly command skips the guard instead of failing.
docker exec -w /app aria-engine python -m pytest tests/unit/test_document_guards.py -o addopts="" -q
# EXPECTED: 1 skipped
```

## Rollback
`git revert` the commits of this ticket (documents, three make recipes, one test file); nothing is stored, nothing restarts, no data changes. By hand: `git checkout da8e25b -- <file>` for a page that no later ticket has edited, and `git rm tests/unit/test_document_guards.py`. Do not restore `README.md`, `DEPLOYMENT.md`, `STRUCTURE.md` or `stacks/brain/ENV.md` as whole files once other tickets of the batch have edited them. A rollback puts the host's address, account and key path back into two tracked documents.

## Prompt for Agent
You implement S-195 in the clone you were given (a copy of the repository without a remote). You change documents, three recipes of the `Makefile` and one new test. Restart nothing, run no make target and no compose command (`make -n <target>` only), make no HTTP request, read no `.env`.

**Read first**
- `tests/conftest.py:22-48` (where the tests find their API) and `pyproject.toml:124-131` (`testpaths`).
- `stacks/brain/docker-compose.yml`: service names, `image:`, `ports:`, `profiles:`, `networks:`. `aria_models/models.yaml:64-239`. `aria_engine/entrypoint.py:153-231`. `aria_mind/cli.py:162-175`.
- `tests/unit/test_first_run.py:16-22` (how a test in `tests/unit` skips where its files are not mounted).

**Steps**
1. Apply Fix 1 to the `Makefile` and compare `make -n test`, `make -n test-integration`, `make -n test-coverage` with Verification 6. Touch no other line of that file.
2. Write Fix 7, `tests/unit/test_document_guards.py`. Run it: the two document guards fail, the Makefile guard and the pattern cases pass. Commit ("S-195: work in progress").
3. Apply Fix 2 to 6, one page at a time, `CONTRIBUTING.md` first (the other pages point to it). Before writing a fact, check it in the source file named in the Problem tables; if the source has moved since `da8e25b`, the source wins: write what it says and report the difference. Commit after each page.
4. Run Verification 1 to 9 and compare with the expected output.

**Do not** edit anything under `aria_mind/`, `aria_souvenirs/`, `aria_memories/` or `prompts/`, any compose file, Dockerfile, launchd file or `.env.example`, the compose targets of the `Makefile`, the "Backups", "Deploying code changes" and "Operator notice" sections of `DEPLOYMENT.md`, U-13's sentence in `README.md`, or any changelog entry. Add no person's name: the roles are the operator and the agent. Write no host address, account or key path anywhere, the test file included; do not describe how the dashboard can be reached or what an open weakness allows. Create no operations file.

**Constraints that apply:** (2) host values belong in the untracked `stacks/brain/.env`. (3) a model is named by its catalog id; the product behind `trinity_backup` is written in `models.yaml` only. (4) no compose command; tests in the host venv with explicit paths; never the whole `tests/` directory. (6) no file under `aria_mind/`.

**Deploy rule (the lead's action):** no restart. After the batch is live, Verification 10.
