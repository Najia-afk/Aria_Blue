# Council round 1 — Adopter seat (2026-12-18)

1. A developer who reads the compose file can reach a first chat on a Mac in a few hours. One who follows only the documents cannot: of 26 documented steps traced below, 9 work, 6 fail, 6 are guesses and 5 need the author's machine.
2. Obstacle 1: no single path that exists. Four documents give four procedures; the recommended script drops the OpenRouter key it asks for, moves the sandbox port and does not do the seeding the README promises; every `make` compose target is dead.
3. Obstacle 2: the default install is open and autonomous. Dashboard, API and Traefik are published on all interfaces with no login, the page carries the API key, and 17 scheduled jobs start by themselves; an account that has bought no credits (50 free requests a day) is empty about one hour after the first start.
4. Obstacle 3: the product and the author's instance are one tree. A clone brings her agent's identity, her owner profile, 669 Markdown souvenirs, launchd plists with her home path, a NAS backup design and her LAN address in the deployment guide.
5. Nothing on the board builds a newcomer path: 14 tickets are missing (U-1 to U-14). Five board tickets would bake in more of her machine or her data unless changed (S-159, S-147, S-240, S-243, S-214).
6. Method: paper installation. On the host I only read files (`bash -n`, `grep`, `git ls-files`, `git log`, syntax parses, read-only counts); no setup, container or test command and no request to Aria. Runtime statements that code alone cannot prove are marked HYPOTHESIS. Product facts were looked up today on public pages and registries: [L1] to [L14] at the end.

## Paper installation on a Mac

Followed in the order the documents give: `README.md` Quick Start (lines 36-88), then `DEPLOYMENT.md`, to which the README points (line 88), then the files those name. Host assumed: an Apple Silicon Mac with a container runtime and no access to the author's hosts. "AUTHOR'S MACHINE" means: depends on a path, host, label, share or address of the author's machine.

| # | Step and source | Command | What it would do | Result |
|---|---|---|---|---|
| 1 | Prerequisites. `README.md:3-7`, `CONTRIBUTING.md:11-16` | none given | Stated: Python 3.13+, Docker and Compose "latest stable", PostgreSQL 16+, Git. Not stated: which runtime on macOS, VM memory, buildx, `jq`. "5GB free disk" (`DEPLOYMENT.md:35`) is less than the LiteLLM image alone (5.55 GB, review 7 B) | GUESS |
| 2 | Prerequisites in the guide. `DEPLOYMENT.md:23,32-36` | `ssh -i <key> <user>@<LAN address>` | SSH access to the author's Mac Mini; "All Sprint 13 tests passing" | AUTHOR'S MACHINE |
| 3 | Clone. `README.md:68-69`, `DEPLOYMENT.md:108-109` | `git clone …; cd Aria_moltbot` | 1,492 tracked files, 769 of them souvenirs | WORKS |
| 4 | First run. `README.md:44-45` | `chmod +x scripts/first-run.sh && ./scripts/first-run.sh` | Checks Docker (`first-run.sh:48-72`), copies `.env.example` to `stacks/brain/.env` (`:104`), generates nine secrets (`:111-143`). `DEPLOYMENT.md:112` omits `chmod`; the file is mode 100644, so that form is refused | WORKS |
| 5 | Same script, key prompt. `README.md:58` | type the OpenRouter key | `fill_env` replaces only empty `KEY=` lines (`first-run.sh:126-130`); `.env.example:65` holds a placeholder, so the key is not written while the script prints "OpenRouter key saved" (`:209-212`). Same in `first-run.ps1:124,196` | FAILS (silent) |
| 6 | Same script, ports. `README.md:57` | automatic | Randomises 15 ports (`:162-198`), among them `SANDBOX_PORT` (`:176,198`), which is the sandbox's own listening port (`docker-compose.yml:666`, `stacks/sandbox/server.py:109`), while the skill calls `aria-sandbox:9999` (`aria_skills/sandbox/__init__.py:61`): code execution cannot connect (HYPOTHESIS, from code) | FAILS (silent) |
| 7 | Same script, identity seed. `README.md:59-60`, `DEPLOYMENT.md:479-480` | automatic | Not implemented: neither first-run script contains "seed"; nothing calls `scripts/seed_identity_memory.sh`; `ARIA_SEED_WORKING_MEMORY_ON_FIRST_RUN` exists only in the two documents | FAILS |
| 8 | Model key by hand. `DEPLOYMENT.md:168-171`, `first-run.sh:247` | `nano stacks/brain/.env` | Replace the placeholder at `.env.example:65`; line 66 (`OPEN_ROUTER_KEY_DEEP`) is used by no model | WORKS |
| 9 | MLX server. `README.md:75-77`, `DEPLOYMENT.md:124-132` | `mlx_lm.server --model nightmedia/… --host 0.0.0.0 --port 8080 &` | "Optional" in `README.md:24,75`, required in the checklist (`DEPLOYMENT.md:719`). The model differs from the catalog (`aria_models/models.yaml:80`) and the plist (`deploy/mac/com.aria.mlx-server.plist:15`). Port 8080 is also the default Traefik HTTP port (`.env.example:138`, `docker-compose.yml:202`): with default ports Traefik cannot bind | GUESS |
| 10 | Ollama for embeddings. `README.md:88`, `docker-compose.yml:265-267` | none given | No document says to install Ollama or to pull `nomic-embed-text`; the name is only in `models.yaml:129`. `deploy/mac/MLX_SETUP.md:243-256` tells the reader to disable Ollama | GUESS |
| 11 | Ollama at login. `DEPLOYMENT.md:242-300` | `launchctl bootstrap gui/$(id -u) …` | Plist with the author's label, home path and Homebrew path (`:242,250,254,270-274`), bound to all interfaces (`:261`) | AUTHOR'S MACHINE |
| 12 | Build. `first-run.sh:248` | `cd stacks/brain && docker compose build` | Four Dockerfiles, six images. No Dockerfile reads `stacks/brain/locks/`; `src/api/requirements.txt:4` is `fastapi>=0.109.0`, so today's build takes versions the author has never run (review 7 A1, A5). Whether that image works: HYPOTHESIS | WORKS |
| 13 | Start. `first-run.sh:249`, `README.md:80-81`, `DEPLOYMENT.md:139-140` | `docker compose up -d` | 12 services (11 long-running and `certs-init`). `DEPLOYMENT.md:703` says not to run this command; that rule is about her running host, and the page does not separate the two cases | WORKS |
| 14 | Makefile path. `README.md:142,145`, `Makefile:2` | `make up`, `make build`, `make test`, `make down` | `COMPOSE = docker compose` without `-f` (`Makefile:4`) and no compose file at the root; `make up` first runs first-run in auto mode (`:37-41`), then fails | FAILS |
| 15 | Verify the API. `README.md:84-85`, `DEPLOYMENT.md:153` | `curl http://localhost:8000/api/health` | Correct with default ports; after step 6 the port is random and the script printed it (`first-run.sh:240`) | WORKS |
| 16 | Verify the engine. `DEPLOYMENT.md:156,613-614,640-641,726` | `curl http://localhost:8081/health`; `docker exec aria-engine aria-engine status` | Host port 8081 is the Traefik dashboard (`docker-compose.yml:204`); the engine publishes no port. `aria-engine` takes no arguments and starts a second engine (`aria_engine/entrypoint.py:195-231`) that stops at the health port (`:173`): HYPOTHESIS | FAILS |
| 17 | Health script. `DEPLOYMENT.md:51` | `./scripts/health_check.sh` | Not executable (100644); Homebrew path (`:3`); `aria-engine cron list` (`:39`); `/tmp/test_mlx.py` (`:42`); Traefik expected on port 80 (`:50`) | AUTHOR'S MACHINE |
| 18 | Database and identity. `DEPLOYMENT.md:347-352` | automatic | `init-scripts/00,01,02` run on the empty volume (`docker-compose.yml:13`); the guide names two other files. Tables, then seed rows naming the author as creator (`01-aria-data.sql:538-544`) | WORKS |
| 19 | Reverse proxy and certificate | automatic | `certs-init` installs openssl from the network and writes a new ten-year self-signed certificate each time it runs, with no existence check (`docker-compose.yml:148-165`); Traefik serves HTTP and HTTPS and adds the API key to `/api` for every caller (`traefik-dynamic.template.yaml:46-55,209-213`) | WORKS |
| 20 | First chat. `first-run.sh:250` | open `http://localhost:<TRAEFIK_HTTP_PORT>` | Opens the dashboard home with 43 navigation links (review 5). No document names the chat page (`/chat/`, `src/web/app.py:556-561`). No login is asked | GUESS |
| 21 | Autonomy. `README.md:12`, `DEPLOYMENT.md:710-711` | none given | 17 of 21 jobs are enabled and synced at API start (`aria_mind/cron_jobs.yaml`, `src/api/cron_sync.py:83`); no document says how to start without them | GUESS |
| 22 | Backups. `DEPLOYMENT.md:666-697` | install two launchd agents | The daily plist is not tracked; the NAS plist uses the author's home path and an SSH login to the same Mac (`deploy/mac/com.aria.nas-backup.plist:22-24`) | AUTHOR'S MACHINE |
| 23 | Tests. `README.md:133`, `CONTRIBUTING.md:47`, `DEPLOYMENT.md:44` | `pytest tests/ -v [--timeout=60]` | Calls the live API on `localhost:8000` (`tests/conftest.py:26-31`) and writes into the new instance; `--timeout` needs a plugin absent from `pyproject.toml:50-69`; in `CONTRIBUTING.md:42-47` it runs after `cd stacks/brain` | FAILS |
| 24 | Stop. `docs/RUNBOOK.md:5` | `docker compose -f stacks/brain/docker-compose.yml down` | Removes containers, keeps volumes. This page is the only one whose compose commands work from the repository root | WORKS |
| 25 | Upgrade | none given | No procedure, no release, nothing to pin (see below) | GUESS |
| 26 | Remote deploy. `DEPLOYMENT.md:40-64` | `./scripts/deploy_production.sh` | rsync and SSH to a remote Mac, paths under `/Users/…` (`:49-50,181`), calls Alembic, which no image has (`:208`) | AUTHOR'S MACHINE |

**Count: 26 steps: 9 WORKS, 6 FAILS, 6 GUESS, 5 AUTHOR'S MACHINE.** Two further documented paths: `CONTRIBUTING.md:41-44` works and starts an API with no key at all (see "inherits"); `deploy/README.md:5-20,47` fails (root compose file, `./deploy.sh` and a root `.env` do not exist).

**Creating `.env`: names compared.**
- Compose interpolates 116 names; `.env.example` has 160 active names and 5 commented; `ENV.md` documents 196. Compose requires none: `:?` is never used and there is no `env_file`, so only names written in an `environment:` block reach a container.
- An empty value becomes a known default, because `${VAR:-default}` also applies to empty values [L12]: `DB_PASSWORD` → `admin` (`docker-compose.yml:9`), `LITELLM_MASTER_KEY` → `sk-change-me` (`:58,236`), `WEB_SECRET_KEY` → `aria-dev-secret-key` (`:440`); empty `ARIA_API_KEY` and `ARIA_ADMIN_KEY` mean "no authentication" (`src/api/auth.py:64-67,79-82`).
- Generated by `first-run.sh`: `DB_PASSWORD`, `WEB_SECRET_KEY`, `LITELLM_MASTER_KEY`, `ARIA_API_KEY`, `ARIA_ADMIN_KEY`, `ARIA_ADMIN_TOKEN`, `BROWSERLESS_TOKEN`, `GRAFANA_PASSWORD`, `PGADMIN_PASSWORD`. Not generated: `TRAEFIK_DASHBOARD_PASSWORD_HASH` (`.env.example:124`), `TELEGRAM_WEBHOOK_SECRET` (`:210`). Nothing validates the file.
- In compose, absent from `.env.example` (3): `OPENROUTER_API_KEY`, `OPENROUTER_API_KEY_DEEP` (aliases, `:60-61`), `SANDBOX_EGRESS_PORTS` (`:713`).
- In `.env.example`, read by nothing (19): `ARIA_LOGIN`, `ARIA_SMTP_HOST`, `ARIA_SMTP_PORT`, `ARIA_SMTP_SECURITY`, `ARIA_SMTP_TIMEOUT`, `ARIA_SMTP_USERNAME`, `ARIA_X_HANDLE`, `ARIA_X_PASSWORD`, `BROWSERLESS_PORT`, `KEEP_DAYS`, `NUC_HOST`, `NUC_USER`, `NUC_PASSWORD`, `OLLAMA_CPU_LIMIT`, `OLLAMA_MEM_LIMIT`, `TOR_PROXY`, `X_AUTH_TOKEN`, `X_CT0_TOKEN`, `X_WEB_BEARER`.
- In `.env.example`, read inside a container but not passed by compose, so setting them changes nothing (12): `LOG_FORMAT`, `LOG_LEVEL`, `EMBED_REMOTE_TIMEOUT_SECONDS`, `EMBED_REMOTE_RETRY_AFTER_SECONDS`, `MLX_ENABLED`, `OTEL_EXPORTER_OTLP_ENDPOINT`, `ARIA_WEB_URL`, `DB_PORT`, `ARIA_API_URL`, `API_INTERNAL_URL`, `MLX_API_BASE`, `OLLAMA_API_BASE`. Host scripts only (16): `NAS_BACKUP_*` (5), `ARIA_DEPLOY_*` (8), `MAC_HOST`, `MAC_USER`, `SSH_KEY_PATH`.
- Read by code, in neither file nor compose: `ARIA_ENV` (`ENV.md:30` documents it as the switch to fail-closed authentication; it is never passed, so it cannot be set), `LLM_DAILY_SPEND_CAP_USD` (`aria_engine/llm_gateway.py:261`), `SANDBOX_URL`, `ARIA_BROWSER_LAN_CIDRS`, `ARIA_CONSENT_MODE`, `DOCKER_HOST_IP` (the one Linux hint, `ENV.md:395`).
- `OLLAMA_URL` and `MLX_URL` feed status checks only (`src/api/config.py:60,80`); the model path uses the addresses typed in `models.yaml:81,130` and copied to `litellm-config.yaml:12,31`.

**Model key.** The guide says "Get free API key" (`DEPLOYMENT.md:169-171`) and, six lines later, that the daily quota is "50 or 1,000" (`:177`). Today: an account with fewer than 10 credits bought gets 50 free-model requests a day and 20 a minute; with at least 10 credits (US$10 plus a 5.5% card fee, minimum $0.80) it gets 1,000 a day [L1][L2]. The architecture assumes 1,000 (decision 12). The Free Models Router picks a free model at random for each request [L3]. If `OPEN_ROUTER_KEY` is empty, the gateway passes no key (`llm_gateway.py:175-181`) and the pinned SDK falls back to the global key, which the gateway sets to the LiteLLM master key (`:121`; `litellm/main.py:3190-3196` of the pinned SDK 1.82.0, read in the host venv): the master key goes to OpenRouter (HYPOTHESIS, from code).

**Local model servers.** Not needed for a first chat: reasoning calls go straight to the provider (`llm_gateway.py:155-196`). Without Ollama: recall is skipped and logged at debug level only (`aria_engine/memory_cache.py:488-490`); one warning per 120 s in the API log (`src/api/routers/memories.py:270-272,297-300`); semantic writes answer HTTP 502 (`:412-415`). Without MLX: sentiment falls to the in-process lexicon, labelled `lexicon_fallback`, with two failed usage rows per message (`src/api/sentiment_autoscorer.py:473-543`). No page states the degraded mode (HYPOTHESIS: pages not loaded). Installing Ollama and the 274 MB model: [L8].

**First start.** Time and size are stated nowhere. Read from the registries today: about 2.0 GB compressed for the six pinned images on arm64 [L10], plus base images and four `pip` installs. Memory limits add up to 4.4 to 4.9 GiB plus an unlimited browser (`docker-compose.yml:24,118,225,260,404,478,594,635,697,724`; `.env.example:294`); the author's 1.92 GiB VM is full (review 10 B1) and Colima's default VM is 2 GiB [L7]. LiteLLM has about 70 s to become healthy (`docker-compose.yml:249-254`) before engine, brain and Traefik are refused; that a first schema creation can take longer is a HYPOTHESIS.

**Identity.** The newcomer's agent is the author's agent: seed rows (`01-aria-data.sql:538-544`), read-only mind files (`aria_mind/IDENTITY.md:8,35,57,69`) and, if he runs the seed script, a "creator profile" of the author (`stacks/brain/identity_seed.default/identity_index.md:7-8`). There is no neutral default. `USER_DISPLAY_NAME` (`.env.example:361`) changes a label only.

**Scheduled jobs.** `work_cycle` runs every 15 minutes (`cron_jobs.yaml:18-19`), first 15 minutes after the engine starts (`DEPLOYMENT.md:710-711`), at 16.2 requests a cycle (review 3 section 6): 50 requests are gone during the fourth cycle. Social jobs are enabled too (`cron_jobs.yaml:125-196`). A job disabled in the dashboard is enabled again at the next API start, because the YAML wins (`cron_sync.py:147-161`). The only way to start without autonomy is undocumented: do not start `aria-engine` and `aria-brain`, or edit the tracked YAML.

**Backups.** Nothing fails without a NAS as long as the plists are not installed. The local snapshot is portable (`scripts/aria_backup.sh:39-194`), but old runs are deleted only in the NAS branch and only when NAS-verified (`:196-199,335-353`): without a NAS the disk fills. `--nas-only` without a NAS exits 1 (`:354-357`). `KEEP_DAYS` is not read (`:201`).

**Stopping and upgrading.** Seven version strings hold three values: 3.0.0 (`pyproject.toml:3`, `aria_engine/__init__.py:12`, `aria_engine/tracing.py:54`, `src/api/config.py:115`), 2.0.0 (`aria_engine/entrypoint.py:162`, `aria_engine/metrics.py:373`), 1.1.0 (`aria_mind/__init__.py:24`). Tags are `v3`, `v3.1` (March) and dated `golden-*`; `RELEASE_NOTES.md:3` names a tag that does not exist; GitHub shows no release [L14]; the changelog starts with "[Unreleased]". Source directories are bind-mounted, so `git pull` changes running code at the next restart while images keep old dependencies. `aria_memories/memory/context.json` is tracked and rewritten at runtime, so a later pull can conflict.

**Cost and where data goes.** Free models cost nothing. Paid models are outside the automatic fallback (`models.yaml:222`); a US$3 daily cap on paid fallbacks exists, but its variable is not passed to the container (`llm_gateway.py:245-275`). Every turn sends mind files, recalled memory, history and up to 200 tool schemas to a provider chosen at random; no data-policy filter is set (review 4 risk 3), and OpenRouter routes to providers that may train only if the account allows it [L4]. The dashboard loads scripts and fonts from public CDNs on pages that carry the API key (review 7 D12).

**The 30 tracked scripts.**

| Script (`scripts/`) | What it does | For a newcomer |
|---|---|---|
| `first-run.sh` | Creates `.env`, nine secrets, random ports, asks for keys | Usable; three defects (steps 5-7) |
| `first-run.ps1` | PowerShell twin | Same defects (`:124,171,196`) |
| `seed_identity_memory.sh` | Copies three seed files into `aria_memories/memory/` | Works; seeds the author as creator; called by nothing |
| `import_working_memory_seed.sh` | Posts three seed items to the API; needs `jq`; default `localhost:8000` (`:5,54`) | Works with default ports; items describe the author |
| `health_check.sh` | Curls 24 pages and 21 routes, cron list, MLX test, Traefik on port 80 | Author's machine (step 17) |
| `health_watchdog.sh` | One cycle: restarts a container after three unhealthy checks | Usable; no timer unit provided |
| `aria_backup.sh` | Local dumps and memory archive; `--nas-only` pushes to an SMB share | Local part portable; NAS part macOS-only; no pruning without a NAS |
| `backup_db.sh` | Older single dump with seven-day pruning | Default path under the author's home (`:8`) |
| `deploy_production.sh` | rsync and SSH deploy to a remote Mac | Author's machine; calls Alembic (`:208`) |
| `apply_patch.sh` | Copies a patch directory over the tree, backs up, restarts three containers | Author's workflow |
| `retrieve_logs.sh` | Pulls logs from the Mac over SSH | Author's machine (`:14-15`) |
| `retrieve_logs.ps1` | The same from Windows | Author's machine |
| `install_hooks.sh` | Installs the pre-commit hook | Usable |
| `pre-commit-hook.sh` | Blocks commits of `aria_memories/` and runs the architecture check | Usable |
| `generate_litellm_config.py` | Writes `litellm-config.yaml` from `models.yaml` | Usable; no check mode (S-251) |
| `generate_endpoint_matrix.py` | Route inventory written into a dated souvenir file | Author's archive |
| `generate_endpoint_call_matrix.py` | Route and caller matrix | Author's archive |
| `generate_skill_audit.py` | Markdown report of skills | Usable |
| `generate_skill_graph.py` | Posts skill entities to the knowledge graph through the API | Usable on one's own instance |
| `analyze_logs.py` | Parses logs into a report | Usable |
| `sanitize_logs.py` | Copies February cycle logs into one souvenir folder (typed paths) | Dead |
| `retitle_sessions.py` | Retitles sessions; meant to be run from `/tmp` on the server | Author's workflow |
| `session_dashboard.py` | Lists and prunes sessions from a terminal | Usable |
| `talk_to_aria.py` | Ten scripted conversations on `localhost:8000`; text holds a person's first name and a LAN URL (`:123,237`) | Author's instance; spends quota |
| `x_authorize.py` | OAuth 2.0 PKCE flow for the X account; tokens go to `stacks/brain/secrets/` (`:108`) | Usable if X is wanted (paid API) |
| `_create_gitkeeps.py` | Creates `.gitkeep` files in memory directories | Usable |
| `rpg/rpg_chat.py` | Sends messages to role-play agents through chat sessions | Optional feature; spends quota |
| `rpg/rpg_roundtable.py` | Starts role-play roundtable sessions | Optional feature; spends quota |
| `rpg/rpg_send.py` | Sends campaign messages to the agent | Optional feature; spends quota |
| `rpg/rpg_session.py` | Drives a role-play session through the API | Optional feature; spends quota |

## The same on Linux

- **Mac-only today:** the three plists (`deploy/mac/*.plist`: `/Users/…`, `/opt/homebrew/bin/python3.14`) and the Ollama plist in the guide; MLX as documented (`deploy/mac/MLX_SETUP.md:8-16`; Linux CPU and CUDA builds of MLX exist today [L9], untested here); `deploy/mac/host-stats-server.py:14-25,76-100` (`vm_stat`, `sysctl`, `diskutil`), read by the API at `src/api/routers/health.py:151-156`; the NAS branch of the backup (`stat -f`, `mount_smbfs`, `date -v`: `aria_backup.sh:208,260,335`); Docker Desktop paths and assumptions (`aria_backup.sh:15`, `first-run.sh:50`, `MLX_SETUP.md:285`).
- **A Linux newcomer must replace:** launchd by systemd units and timers (the Ollama installer creates its own service [L8]); the Ollama bind address, because on Linux `host-gateway` is the bridge address and Ollama listens on 127.0.0.1 by default [L8]; ownership of `aria_memories/` and `stacks/brain/secrets/`, because all four images run as uid 1001 (`Dockerfile:47-48`, `src/api/Dockerfile:26-27`, `src/web/Dockerfile:23-24`) and a bind-mounted directory owned by uid 1000 is not writable (HYPOTHESIS; macOS file sharing hides it); the firewall assumption, because published ports bypass ufw [L11].
- **The compose stack itself is portable:** no macOS path in it; `host.docker.internal:host-gateway` on the four services that need it (`docker-compose.yml:120-121,262-263,402-403,596-597`); `DOCKER_SOCKET_PATH` for other socket locations (`:625`); all six pinned digests are multi-platform indexes with amd64 and arm64 [L10]. Traefik's `/ollama` route has no host mapping and fails on Linux (`traefik-dynamic.template.yaml:81-88,343-346`), which is the safer outcome. Under Colima, whether `host-gateway` reaches the Mac and which host address forwarded ports bind to: not confirmed [L7].
- **Minimal profile with no local model (HYPOTHESIS, not run):** `docker compose -f stacks/brain/docker-compose.yml up -d aria-db aria-api aria-web`. The API depends only on the database (`:580-582`) and holds the chat engine and gateway. It gives dashboard and chat on free OpenRouter models. It lacks: memory recall and semantic writes, embedding and model sentiment (lexicon only), browser and sandbox tools, all scheduled work, HTTPS, host statistics. After S-210 the LiteLLM proxy joins this profile (740 MB more to pull [L10]).

## What a newcomer inherits that he should not

Categories and paths only.
- **Identity of the author's agent:** name, public handles on two platforms and creator statements in `aria_mind/IDENTITY.md:8,35,57,69`, `aria_mind/ARIA.md:7`, `aria_mind/MEMORY.md:54-61`; seed rows in `stacks/brain/init-scripts/01-aria-data.sql:538-544`; three seed files labelled clone-safe and `stacks/brain/working_memory_seed.default.json:9-25`. A new instance would present itself as her agent and name her accounts as its own.
- **Owner profile:** `aria_mind/USER.md` (nine fields: name, pronouns, timezone, languages, style, stack, project names, workstation, channel), served by the API without the admin key (review 4); `stacks/brain/identity_seed.default/identity_najia_v1.md` (name, role, relationship, working style). The owner's first name is also in code: memory importance keywords (`aria_mind/memory.py:499`), the default reviewer of proposals (`src/api/schemas/requests.py:201`, `src/web/templates/proposals.html:131`), a tool description sent to the model (`aria_skills/api_client/skill.json:857`), an alert text (`aria_skills/health/__init__.py:394`).
- **Host details:** user name, LAN address and SSH key file name in `DEPLOYMENT.md:23,32,87-93`, `scripts/deploy_production.sh:17-18`, `scripts/retrieve_logs.sh:14-15`, `prompts/PO_SCRUM_SPRINT.md:269` and three other prompts, `tasks/lessons.md:128`; home paths in three plists, `scripts/backup_db.sh:8` and `DEPLOYMENT.md:242-275`; a LAN URL and a second person's first name in `scripts/talk_to_aria.py:123,237`; her machines as variable names (`.env.example:193-197,334-336`).
- **Runtime state and work of her instance:** 8 of the 19 tracked `aria_memories/` files have content (a state snapshot, a bootstrap protocol, two social drafts, a dated plan, three research files), although `.gitignore:34-36` says the directory is never committed.
- **Internal history as memory:** 769 tracked souvenir files, 669 of them Markdown (the brief says 790; review 1 counts 627 as eligible for ingest; about 800 files are on disk with today's untracked folder), mounted into the API container (`docker-compose.yml:575`) and read from the product tree by the ingest (`aria_engine/memory_file_ingest.py:43`). Today the ingest runs only on request (`memories.py:440`), so a new instance starts without them. S-159 would schedule it: the author's sprint history, incidents and security reviews would become the new agent's own curated memory and be quoted to the model provider. `prompts/`, `tasks/lessons.md`, `articles/`, `images/` and `docs/PRODUCTION_REVIEW_2026-10-18.md` are material of the same kind.
- **Open defaults, the café case:** web, API and Traefik ports are published without a host address (`docker-compose.yml:201-204,465-466,578-579`), which Docker documents as reachable from outside the host [L11]. The dashboard has no login (no `before_request` in `src/web/app.py`), puts the API key in every page (`app.py:54-65`, `templates/base.html:542`) and adds the admin key for `/api/admin/*` and for goal and proposal changes (`app.py:101-108`). Anyone on the same network who finds the port can read every conversation and memory, chat as the operator, run code in the sandbox, let the browser tool open LAN addresses (default `192.168.0.0/16,10.0.0.0/8`, `aria_skills/browser/__init__.py:36`), approve proposals and delete data. Random ports (step 6) hide; they do not protect. With the `CONTRIBUTING.md` path there is no key at all. On a Linux server with a public address, ufw does not stop this [L11]. Whether the macOS firewall blocks it by default: not confirmed.
- **Default credentials:** database `admin`/`admin` and LiteLLM key `sk-change-me` when values are empty (neither port is published), Flask secret `aria-dev-secret-key`, pgAdmin `admin` on a published port in the monitoring profile (`docker-compose.yml:9,58,415,419,440`). The guard against default database credentials needs `ARIA_ENV=production` (`aria_engine/config.py:89`), which cannot be set.

## Licence from a user's view

- **Allowed, free:** use, copy, modify and study for education, personal non-commercial private projects and portfolio (`LICENSE:7-16`). **Not allowed without a paid agreement:** any use in a business, for clients, for revenue "directly or indirectly" or as a hosted service (`:18-35`). **Never:** removing the notice, claiming authorship, commercial redistribution, using the project name or the author's identity for endorsement (`:37-44`). Contributions fall under the same terms (`:46-49`).
- **Unclear for a user:** no licensor is named (`:3`); publishing a modified copy non-commercially is neither granted nor forbidden; no termination, patent or governing-law clause; it is not an OSI licence (`pyproject.toml:16`, README badge "Source Available"); whether running an instance under the same agent name and identity is "using the author's identity" (`:44`); whether souvenirs, articles and images are covered.
- **Third-party terms accepted by running the stack:** the browser image is SSPL-1.0 or a commercial licence, and the LiteLLM image contains a directory under a separate enterprise licence [L6] (review 7 I.1 rows 9, 12); Docker Desktop, if chosen, is free only for personal use and small businesses [L5]; Colima, Lima, Podman, Rancher Desktop, Docker Engine and Compose are MIT or Apache-2.0 [L6]; PostgreSQL and pgvector (PostgreSQL licence), Traefik, Ollama and MLX (MIT) [L6]; the Postgres driver is LGPL-3.0 and base images contain GPL programs (review 7 I.1 rows 6, 13, 14); OpenRouter's terms and each free model's own terms; Moltbook and X terms if social jobs are used (rows 22-24).
- **Missing:** a third-party notices file (`LICENSE` is the only licence file tracked; `src/web/static/js/vis-network.min.js` and `cytoscape.min.js` are vendored without theirs); a statement of what in the default stack is not open source; a named licensor in `LICENSE`; one README sentence that "free" describes Aria's own code, not every image it starts.

## Ticket review

From the adopter's side only: setup, safe operation, understanding, upgrading, and whether a ticket bakes in more of the author's machine. "—" means no effect on an adopter.

| ID | Verdict | From the adopter's side |
|---|---|---|
| **Track 0** | | |
| S-143 | — | Done; concerns the author's nightly job. The fixed test file ships with a clone |
| **Track 1** | | |
| S-144 | APPROVE | A write dropped with HTTP 200 looks like a broken install to anyone who tests memory with the word "test" |
| S-145 | APPROVE | Search that returns nothing on a fresh instance cannot be told from a bad setup |
| S-146 | CONDITIONS | Deploy with S-147; the reset rule must also hold for an account limited to 50 a day |
| S-147 | CHANGE | Read the daily limit from the provider (`free_model_daily_requests.limit` [L2]) or one setting; reserves as shares, not 100/50/150 of a typed 1,000; at a limit of 50, scheduled classes get nothing by default; show the budget before the first job runs |
| S-148 | CONDITIONS | Must be the product default, not a value in her `.env`: ports bound to 127.0.0.1 in the compose file, login on with a generated passphrase, key out of pages and out of the Traefik injection, API fails closed when keys are empty |
| S-149 | CONDITIONS | Widen from `aria_memories/` to the identity seeds, `USER.md`, database seed rows, working-memory seed and host details in documents; leave neutral templates (U-4) |
| S-150 | APPROVE | Safe default; `first-run` should generate the secret when Telegram is enabled |
| S-151 | APPROVE | A public-facing agent must not receive private memory on any instance |
| S-152 | APPROVE | Lowers the chance that a new instance posts by accident; social jobs should still start disabled (U-3) |
| S-216 | — | Internal ordering fix |
| S-203 | APPROVE | A fresh build already takes the newest packages; the pinned Traefik image does not move by itself. Needs S-202 to stay true |
| S-243 | CONDITIONS | Loopback works with Docker Desktop's host name; on Linux `host-gateway` is the bridge address, so a server bound to 127.0.0.1 is unreachable. Document per-platform values and test under Colima |
| S-181 | APPROVE | A status page that writes surprises every operator |
| **Track 2** | | |
| S-220 | APPROVE | Needed before a login or per-role keys; the operator must be "the operator of this instance", not a typed name (`requests.py:201`) |
| S-221 | CONDITIONS | The migration of 902 goals is instance work: a no-op on an empty database, none of her rows shipped; the catalog file is product |
| S-222 | APPROVE | Makes agent claims checkable for an operator who does not know the system |
| S-223 | CONDITIONS | Behind the login (already stated) and with an empty state for a new instance |
| S-224 | CONDITIONS | The triage is her data; fix the reviewer name typed in `proposals.html:131` in the same ticket |
| S-225 | APPROVE | 37 fewer schemas means fewer tokens per request, which matters at 50 requests a day |
| S-226 | CONDITIONS | The dispatcher obeys an autonomy switch that is off on a new instance, and the budget |
| S-227 | APPROVE | Cost per piece of work is what an adopter asks first |
| S-228 | CONDITIONS | Only after `aria_memories/` has left the product repository (S-149, U-4); otherwise a repository inside a tracked directory |
| S-229 | APPROVE | Fewer parallel paths to learn; list removed jobs and keys in the upgrade notes (U-8) |
| S-230 | DEFER | After the newcomer path |
| S-231 | DEFER | One more service and port; optional profile only, never default |
| S-157 | — | Absorbed |
| S-168 | — | Absorbed; fewer requests per cycle helps every quota |
| S-173 | — | Absorbed |
| S-174 | — | Absorbed |
| **Track 3** | | |
| S-153 | APPROVE | No effect on setup; fewer duplicate rows on any instance |
| S-158 | APPROVE | Same |
| S-165 | CONDITIONS | The evaluation set comes from her memories: keep it out of the public tree or use synthetic rows |
| S-154 | — | One-off clean-up of her database |
| S-155 | APPROVE | The schema part helps everyone; the marking of old rows is her data |
| S-156 | APPROVE | A recall log with ids shows an operator what was sent to the provider |
| S-159 | CHANGE | Do not schedule ingest of the product tree's `aria_souvenirs/`: on a new instance it makes 669 files of her history the agent's own memory. Ingest from an instance directory that is empty by default (U-5) |
| S-160 | APPROVE | Search that states its result count is easier to trust |
| S-161 | APPROVE | Lets a new operator correct what the agent believes |
| S-162 | APPROVE | Stop it: consolidation that spends quota should be off until designed |
| S-163 | APPROVE | No effect on setup |
| S-164 | CONDITIONS | Keep "no substitute vector" and add a visible degraded state when no embedding server exists (U-6) |
| **Track 4** | | |
| S-166 | APPROVE | An honest count is what a 50-a-day operator needs |
| S-167 | APPROVE | Fewer wasted requests |
| S-210 | CONDITIONS | Good for adopters: one holder of provider keys, and the fallback to the master key (`llm_gateway.py:121`) ends. Conditions: the LiteLLM image builds on amd64 and arm64, a missing key is refused before any call, the minimal profile is documented |
| S-169 | APPROVE | 21,900 tokens of schemas per call are a cost on every instance |
| S-170 | APPROVE | Same for 18,600 tokens of mind files |
| S-171 | APPROVE | Fewer hidden constants |
| S-172 | APPROVE | No effect on setup |
| **Track 5** | | |
| S-202 | APPROVE | Earlier: a fresh clone builds versions the author never ran (`src/api/requirements.txt:4`). Locks are the adopter's reproducibility; before any invitation to users |
| S-212 | APPROVE | Removes the SSPL image and a 1 GB pull [L10]; build for both architectures |
| S-213 | APPROVE | Produces the notices file and the list of what is not open source |
| S-214 | CONDITIONS | The host script must run from cron or a systemd timer as well as launchd, and be optional |
| S-204 | APPROVE | Fewer profiles mean fewer variables and ports in `.env.example` |
| S-205 | APPROVE | Smaller images |
| S-206 | APPROVE | With S-202; today a fresh build takes the newest FastAPI untested |
| S-207 | APPROVE | Earlier: versioned schema steps are the precondition of any upgrade note (U-8) |
| S-208 | CONDITIONS | Say so in the upgrade notes; keep `requires-python` and the documents in step |
| S-209 | CONDITIONS | Publish the procedure for an existing volume (image change, `ALTER EXTENSION`), not only her window |
| S-211 | APPROVE | One always-on container fewer (512 MiB limit) whose model calls all fail today |
| S-215 | CONDITIONS | Write the result as a supported-runtime statement (Colima on macOS, Docker Engine on Linux) with the tested host name, socket path and port binding; no Colima path in scripts |
| S-217 | APPROVE | Add the user's side: which terms someone accepts by enabling Moltbook, X or free models |
| **Track 6** | | |
| S-240 | CONDITIONS | A launchd and `vm_stat` collector is Mac-only: optional, with a Linux variant, and no alert when no collector exists |
| S-241 | APPROVE | Makes MLX unnecessary; the default profile then needs one small Ollama model at most |
| S-242 | APPROVE | The product default should be "no MLX"; decision 13 can hold for her host |
| S-244 | CONDITIONS | E-mail optional; the inbox works without SMTP; rules stay silent when NAS, collector or nightly jobs do not exist |
| S-245 | APPROVE | Protects small servers too |
| S-246 | APPROVE | Bounded logs on small disks |
| S-247 | CONDITIONS | Turn the finding into a documented minimum (VM memory and swap) for every host |
| S-248 | APPROVE | Remove: takes dead profiles, two passwords and several ports out of the newcomer's file |
| **Track 7** | | |
| S-175 | APPROVE | The owner column defaults to the instance's operator, not a named person |
| S-176 | APPROVE | Expected by any user of a system that stores everything |
| S-177 | APPROVE | Same |
| S-178 | APPROVE | A new instance needs default retention; NAS rules optional |
| S-179 | APPROVE | Earlier: what is sent where is the adopter's first question. Ship the no-training filter as default and document the account setting [L4] |
| S-180 | DEFER | After the owner login |
| **Track 8** | | |
| S-182 | APPROVE | First contact may be a phone |
| S-183 | APPROVE | Earlier: visible quota state is the only way a 50-a-day user understands failures |
| S-184 | APPROVE | With an empty state for a new instance |
| S-185 | APPROVE | A typed "ONLINE" misleads during setup |
| S-186 | APPROVE | 43 links are hard to learn |
| S-187 | APPROVE | `/soul` is where an adopter would look at the identity he received |
| S-188 | APPROVE | No effect on setup |
| S-189 | DEFER | After the newcomer path |
| S-190 | APPROVE | Shows what was recalled and sent |
| S-191 | APPROVE | No effect on setup |
| S-192 | APPROVE | Lighter pages help small servers |
| S-193 | APPROVE | Earlier: pages that hold the key load scripts and fonts from third parties |
| **Track 9** | | |
| S-232 | APPROVE | The catalog should carry the instance root (U-4) |
| S-233 | — | Agent efficiency |
| S-234 | — | Same |
| S-235 | — | Same |
| S-236 | — | Same |
| S-237 | — | Her workspace |
| S-238 | APPROVE | Fewer schemas per request |
| S-239 | CONDITIONS | Off by default, bound to loopback, behind the login |
| **Track 10** | | |
| S-194 | — | Her archive |
| S-195 | CHANGE | Widen to the whole newcomer path: SSH prerequisites and LAN address out, `make` targets, test command, `aria-engine status` commands, first-run claims, the MLX model and port (steps 2, 7, 9, 14, 16, 23) |
| S-196 | — | Her process |
| S-197 | APPROVE | The map separates "run Aria" from "Najia's host" |
| S-198 | APPROVE | `env.md` generated from one list, with the container each name reaches |
| S-199 | CONDITIONS | Operations pages split a generic host from her host (NAS, launchd, SSH to the same Mac) |
| S-200 | — | Contributors only |
| S-201 | CONDITIONS | Add to D1: list the owner-specific statements per file and propose a template or overlay that leaves soul files untouched (U-4) |
| **Track 11** | | |
| S-250 | APPROVE | Tools that call missing routes confuse every operator |
| S-251 | APPROVE | A stale generated file is a trap after any catalog edit |
| S-252 | APPROVE | A reader for the base URL lets Linux users move the embedding server without editing tracked files |
| S-253 | APPROVE | No effect on a fresh database; avoids drift later |
| S-254 | APPROVE | Earlier: 47 names in `.env.example` never reach a container; one reader per name makes the file truthful (with U-2) |
| S-255 | APPROVE | No effect on setup |
| S-256 | CONDITIONS | Add a per-job default for a new instance and stop the YAML overriding the operator's choice at each start (`cron_sync.py:147-161`) |
| S-257 | APPROVE | Limits in one place can be documented |
| S-258 | — | Internal |
| S-259 | — | Internal |
| S-260 | APPROVE | A services page built from the compose file fits any host |

## Missing tickets

- **U-1 One quick start that exists.** README, DEPLOYMENT, CONTRIBUTING and `deploy/README.md` give four procedures; `make up` has no compose file (`Makefile:4,40-41`). One page, one command path from the repository root, ending at the chat URL; the other three deleted or pointing to it. Size M. First.
- **U-2 `aria doctor` and an env generator.** Nothing validates `.env`: placeholders pass as keys (`.env.example:65-66`), empty secrets become defaults (`docker-compose.yml:9,58,440`), 47 names never reach a container. Checks with clear messages and an exit code: required names, placeholder and default values, port clashes, provider key and daily limit [L2], embedding server reachable, uid 1001 can write, VM memory. Size M. With U-1.
- **U-3 Safe defaults for a first run.** Ports on 127.0.0.1 in the compose file; login on with a generated one-time passphrase; API fails closed when keys are empty (`auth.py:64-67`); every job disabled on a new instance until the operator enables it, and his choice survives a restart (`cron_sync.py:147-161`); LAN browsing off (`browser/__init__.py:36`); the request budget shown before the first job. Size M. With S-148; gate G1.
- **U-4 Neutral default identity and an instance directory.** One untracked `instance/` (or a path outside the tree) holds memories, souvenirs, owner profile, identity overlay, job overrides and secrets. The product ships a template identity without the owner's name or handles (`IDENTITY.md:8,35,57,69`, `01-aria-data.sql:538-544`, `memory.py:499`, `requests.py:201`); init asks the agent's and the operator's names. Size L. After X2; before S-159 and S-228.
- **U-5 Empty curated memory for a new instance.** The author's souvenirs, articles, lessons and prompts with host details move to her instance; the ingest and the mount read the instance path (`memory_file_ingest.py:43`, `docker-compose.yml:575`). How: a submodule keeps one tree for her and an empty directory for others; a separate private repository also ends the publication of internal reviews. Size M. With U-4.
- **U-6 Optional local models with a visible degraded mode.** A status route and a banner: "embeddings off: no recall, no semantic writes; sentiment: lexicon". Documented install of Ollama and the model [L8]; embedding address from settings, not typed in `models.yaml:130`. Size M. With S-164 and S-241.
- **U-7 Portable host services, or a statement that they are Mac-only.** Plist templates with placeholders instead of `/Users/…`; systemd units and timers for Linux; a local backup that prunes without a NAS (`aria_backup.sh:196-199,335-353`); the uid 1001 note. Size M. After U-1.
- **U-8 A version and upgrade notes that mean something.** One version source (seven strings, three values), a tag and a GitHub release per change set, `UPGRADING.md` with schema steps (S-207), rebuilds and changed variables; correct `RELEASE_NOTES.md:3`. Size S. With S-207.
- **U-9 Continuous integration on the public repository.** The workflow was removed on 2026-03-08 (commit `5a451b8`); Actions is free for public repositories [L13]. Jobs: host suite (`tests/unit`, `tests/skills`), architecture check, link check, and a fresh-clone smoke test (generate env, build, start the minimal profile, health). Size M. After S-202; the smoke test is the standing proof of U-1.
- **U-10 Tests cannot reach a live instance by accident.** `tests/conftest.py:26-31` defaults to `localhost:8000`. Integration tests refuse to run unless `ARIA_TEST_API_URL` is set; documents name the host suite. Size S. With S-195.
- **U-11 Guided first conversation.** Empty states on home and work pages, a setup checklist fed by the doctor, three sample prompts that use no tool. Size S. After U-3.
- **U-12 Uninstall and data export.** One command to export (dump plus instance directory) and one to remove containers, volumes, images and host units; documented. Size S. After U-4.
- **U-13 Repair `first-run`.** Key not saved (`first-run.sh:126-130,209-212`), `SANDBOX_PORT` randomised (`:176,198`), promised seeding absent (`README.md:59-60`), default Traefik port equal to the MLX port (`.env.example:138`), the same in `first-run.ps1:124,171,196`, non-executable scripts called with `./`. Size S. First, with the small Sprint 12 items.
- **U-14 Resources, cost and data-flow statement.** One README section: minimum VM memory and disk, download size [L10], the 50 or 1,000 requests and the US$10 purchase [L1], what is sent to which third party, how to run without autonomy. Size S. With U-1.

## Order and gates

What the adopter needs, in this order: (1) U-13, S-195 widened, U-1, U-14; (2) S-148 with U-3, and S-150; (3) U-2 with S-254; (4) X2 decided, then S-149 with U-4 and U-5; (5) S-147 as changed, with S-146, S-166, S-183; (6) S-202, then U-9; (7) S-207 with U-8; (8) S-179 and S-193; (9) S-241, S-242, U-6, U-7. Then the rest of the board.

- **G1.** While the default install publishes an unauthenticated dashboard on all interfaces, nothing invites users: no social post points to the repository (review 4 notes that the X profile does), no new operator feature is announced (S-223, S-231, S-239, S-180), and the README states today's status in one sentence. Lifted by S-148 with U-3.
- **G2.** S-159 does not ship before U-5.
- **G3.** S-226 and any ticket that adds scheduled requests do not ship before the autonomy switch (U-3) and the provider-derived budget (S-147 as changed).
- **G4.** S-228 does not ship before S-149 and U-4.
- **G5.** The LiteLLM image of S-210 and the browser image of S-212 become defaults only when they build on amd64 and arm64 from the locks of S-202.
- **G6.** The council folder, this file included, is committed only after S-148: it lists open weaknesses with file and line. I agree with the default of X2.

## Objections

1. S-159 as written: scheduled ingest of the product tree's souvenirs. Lifted by U-5.
2. S-147 with absolute reserves and a typed 1,000. Lifted by shares of the limit the provider reports.
3. S-148 delivered through values in her `.env`, or with the admin key as the password. Lifted by compose defaults, a generated passphrase and a fail-closed API.
4. S-240, S-214 and S-244 as launchd-only designs whose rules assume that the collector, the NAS and the nightly jobs exist. Lifted by an optional collector, rules that stay silent when a source is absent, and a systemd variant.
5. S-243 written into product documents as "bind to 127.0.0.1". Lifted by per-platform values and a test.
6. A secrets-manager container as a required service (next section). Lifted by an optional provider behind one accessor.
7. S-221 or S-165 shipping rows from her database as migration data or fixtures. Lifted by synthetic fixtures and a migration that is a no-op on an empty database.

## Making Aria better

1. One `aria` command (`init`, `doctor`, `up`, `down`, `backup`, `export`, `upgrade`) in place of 30 scripts. First step: a `doctor` subcommand on the existing console script (`pyproject.toml:109`).
2. Compose profiles as tiers: `chat` (database, API, web), `tools` (browser, sandbox, LiteLLM, HTTPS), `autonomous` (engine). First step: `profiles: ["autonomous"]` on `aria-engine` and `aria-brain`.
3. A keyless smoke model: one catalog entry answered by a local stub, so an install and CI can prove that chat works without a provider key or quota. First step: the stub in the test image.
4. A generated egress list: every external host the default install contacts (provider, CDNs, the package mirror used by `certs-init`, social APIs), written by the reference generator of S-198. First step: grep the templates and `models.yaml`.
5. A setup-status route whose checks show as a banner until all pass. First step: three checks (key valid, quota left, embeddings).

## Questions only Najia can answer

1. Is adoption by others a goal at all, and for whom: hobbyists under the free terms, companies under a commercial licence, or nobody for now? If nobody, G1, U-3 and one status sentence are enough.
2. Which parts are product and which are your instance: souvenirs, articles, images, prompts, lessons, `USER.md`, soul and identity files?
3. May another instance be called "Aria Blue" and carry the same soul and identity, or must an adopter's agent have its own name (`LICENSE:44`)?
4. Does the rule that `SOUL.md` and `IDENTITY.md` are not modified forbid a template or overlay that leaves your files untouched?
5. Who is the licensor, may a modified copy be published non-commercially, and do contributions give you the right to license them commercially (`LICENSE:3,46-49`)?
6. Is Linux a supported target, or is the product "macOS on Apple Silicon" (`DEPLOYMENT.md:33`)?
7. Should a new install be chat-only by default, with autonomy enabled by the operator?
8. Do you want issues and pull requests from strangers? There is a contributing guide and no CI.
9. Will `main` stay the branch your production host runs, or will releases be cut for others?
10. Should the souvenirs stay public, given that they are also your agent's memory?

## Secrets management proposal

**What a newcomer has today.** One file, `stacks/brain/.env`, with 160 names of which 27 are secret-like. `first-run.sh` generates nine, he types the rest, nothing checks the result, and an empty or forgotten value silently becomes a known default (`docker-compose.yml:9,58,440`) [L12]. The same file mixes settings worth pasting into a bug report (ports, limits, URLs), secrets, and the author's host concepts (NAS, NUC, Mac Mini). Values reach seven containers as environment variables (the lead's count).

**What a secrets-manager container would mean for him.**
- As a required part of the default stack it is a burden: one more always-on service on a VM that is already full, an initialisation and unseal step before the first chat, a first secret he must still keep somewhere, and a new way for the whole stack not to start after a reboot. For one person with one provider key it protects nothing that file permissions and a login do not. OpenBao's memory footprint: not confirmed.
- It helps a company: several operators, rotation without redeploy, an audit trail. That user also needs a commercial licence from Najia, so it is a later, optional provider.
- Vaultwarden is a password manager for people (AGPL-3.0 [L6]). It is where an operator may keep his recovery key, not something containers read.

**What helps every adopter.**
1. A generated secret set. Init creates every internal secret (database, API key, admin key, operator passphrase, LiteLLM master key, web secret, browser token, webhook secret, Traefik dashboard hash), asks only for provider keys, validates them (`GET /api/v1/key` [L2]) and prints only the first-login passphrase.
2. A split he can see: a settings file (documented, no secret, safe to share, example tracked) and a secrets directory outside the repository tree, mode 700, never read by Compose interpolation. `.env.example` shrinks from 160 names to the settings that have a reader.
3. Compose file secrets for delivery. They are portable to Linux: Compose bind-mounts each file at `/run/secrets/<name>` in Linux containers, which every Mac runtime also runs [L12]. One trap: `uid`, `gid` and `mode` are not applied to file-based secrets [L12] and all four Aria images run as uid 1001, so on a Linux host a mode-600 file owned by uid 1000 is unreadable in the container. Use mode 444 inside the 700 directory and let the doctor check readability. The database image reads `POSTGRES_PASSWORD_FILE` [L12]. `DATABASE_URL` is built by interpolating the password into four URLs (`docker-compose.yml:56,237,343,498`); with file secrets the code builds it from parts, which is the one-accessor work.
4. A key per role, so that the key in a browser is not the key of the engine and the host scripts.
5. A doctor that refuses to start with a placeholder, a default or an empty required secret, and names it.
6. Optional: SOPS and age (MPL-2.0 and BSD-3-Clause, both in Homebrew [L6][L7]) for an encrypted copy of the secret set that may leave the machine. Optional for an adopter, sensible for Najia.

**On the lead's order.** I agree with it and with "not a container first". Changes from this seat: (a) the generator and the accessor with `*_FILE` support and an environment fallback are additive, so they can ship for new installs before the production window; the window is needed only to move Najia's own containers. (b) "Store the backup on the NAS" must be a destination setting, not a design: an adopter has no NAS. Local directory first, any mounted path second, encryption to an age recipient for whatever leaves the host. (c) Rotation needs a command, not only a runbook: the database password is applied only when the data directory is empty [L12], so changing the file later locks every service out. (d) The migration is a script with a dry run that an adopter can run too, described in the upgrade notes (U-8). (e) FileVault and the Keychain are decisions about her host; nothing in the product may depend on them.

**Hard constraint 2, reworded.** "No secret in code, in a tracked file or in an image. Every secret is read through one accessor, from a file under `/run/secrets` (or the path given in `NAME_FILE`), with the environment as a development fallback. Where those files come from (generated files, a decrypted SOPS bundle, an external provider) is deployment configuration. Environment files hold non-secret settings only."

**Ready?** Not for a full migration today: one key serves every role and is printed in pages; there is no accessor (232 of 271 environment reads are outside the config modules, review 11); a cold start from backup has never been rehearsed; and the `.env` to be migrated is itself in no backup (`DEPLOYMENT.md:682`).

**SUPPORT WITH CHANGES.** Yes to the goal and to taking secrets out of `.env`; no to a secrets-manager container as a required service; an optional provider last. Tickets: **U-15** settings and secrets split, with init generating the secret set (M; with U-2, before the window). **U-16** one secrets accessor with `*_FILE` support and Compose file secrets in the default profile, readable by uid 1001 on Linux (M; code before the window, her containers in the window). **U-17** pluggable encrypted backup destination and a rotate command (M; with S-178). **U-18** optional external secrets provider behind the accessor, OpenBao first (L; last, on demand).

## Lookups (all 2026-12-18)

- [L1] OpenRouter FAQ, https://openrouter.ai/docs/faq : free models 50 requests a day, 1,000 a day after buying at least 10 credits; an account, credits and an API key to start; 5.5% card fee, $0.80 minimum.
- [L2] OpenRouter limits, https://openrouter.ai/docs/api_reference/limits : fewer than 10 credits 20 a minute and 50 a day, at least 10 credits 20 a minute and 1,000 a day; `GET /api/v1/key` returns `free_model_daily_requests {used, limit, remaining}` per UTC day.
- [L3] OpenRouter Free Models Router, https://openrouter.ai/docs/guides/routing/routers/free-router : "selects a free model at random".
- [L4] OpenRouter provider logging, https://openrouter.ai/docs/guides/privacy/provider-logging : an account setting allows providers that may train, with separate settings for paid and free models; a per-request data-policy filter exists.
- [L5] Docker Desktop licence, https://docs.docker.com/subscription/desktop-license/ : free for personal use, education, non-commercial open source and businesses under 250 employees and $10 million; paid otherwise.
- [L6] Licence files on raw.githubusercontent.com and the GitHub API: Colima MIT; Lima, Rancher Desktop, Podman, Podman Desktop, moby, Compose Apache-2.0; Ollama, MLX, mlx-lm, Traefik MIT; SOPS and OpenBao MPL-2.0; age BSD-3-Clause; Vaultwarden AGPL-3.0; pgvector PostgreSQL licence; browserless "SSPL OR commercial"; LiteLLM MIT with `enterprise/` under a separate licence.
- [L7] Colima, https://github.com/abiosoft/colima (README, FAQ, default config): Homebrew install, Docker client needed, default VM 2 CPUs and 2 GiB, `brew services start colima`, socket in `~/.colima/default/`, DNS maps `host.docker.internal` to the Lima host. Homebrew formula API https://formulae.brew.sh/api/formula/ : colima 0.10.3, docker 29.10.2, docker-compose 5.8.1, ollama 0.40.23, sops 3.13.3, age 1.4.0, openbao 2.7.4.
- [L8] Ollama, https://docs.ollama.com/linux , /faq , /macos : install script with a systemd service; binds 127.0.0.1:11434 unless `OLLAMA_HOST` is set; macOS 14 or newer. `nomic-embed-text` 274 MB, https://ollama.com/library/nomic-embed-text .
- [L9] MLX install, https://ml-explore.github.io/mlx/build/html/install.html : Apple silicon, native Python 3.11+, macOS 14+; Linux CUDA and CPU builds exist. mlx-lm 0.32.2, MIT, https://pypi.org/project/mlx-lm/ .
- [L10] Registry manifests (registry-1.docker.io, ghcr.io) for the six pinned digests: all are indexes with linux/amd64 and linux/arm64; compressed arm64 sizes: browserless 1,045 MB, LiteLLM 740 MB, pgvector 156 MB, Traefik 59 MB, socket proxy 14 MB, alpine 4 MB.
- [L11] Docker, https://docs.docker.com/engine/network/port-publishing/ ("Publishing container ports is insecure by default … available … to the outside world") and https://docs.docker.com/engine/network/packet-filtering-firewalls/ (published ports are routed before ufw rules apply).
- [L12] Compose, https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/ (`${VAR:-default}` also for empty values; `${VAR:?error}`; `.env` from the directory of the first `-f` file); https://docs.docker.com/compose/how-tos/use-secrets/ (file mounted at `/run/secrets/<name>`, Linux containers); Compose specification, https://github.com/compose-spec/compose-spec/blob/main/spec.md (`uid`, `gid`, `mode` not implemented for file sources); Postgres image, https://github.com/docker-library/docs/blob/master/postgres/content.md (`POSTGRES_PASSWORD_FILE`; its variables and init scripts apply only to an empty data directory).
- [L13] GitHub Actions billing, https://docs.github.com/en/billing/concepts/product-billing/github-actions : standard GitHub-hosted runners in public repositories are free.
- [L14] The public repository, https://github.com/Najia-afk/Aria_moltbot : public, 2 forks, no description; `/releases`: "There aren't any releases here"; `/tags`: 10 tags.
- Not confirmed today: the macOS firewall default; Colima's handling of `host-gateway` and of the host address of forwarded ports; OpenBao's memory footprint; whether the LiteLLM proxy reads keys from files.
