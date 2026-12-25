# Upgrading

What an installation needs when it moves from one change set to the next: the schema steps that
will run, the images to rebuild and the variables that changed. Newest first.

## The version

The version is written once, in `aria_engine/version.py`. The package metadata (`pyproject.toml`),
`aria_engine`, `aria_mind`, `aria_skills`, the API (`GET /health`, the OpenAPI page), the engine's
health answer, its `build_info` metric and its trace resource read that line.

A change set that is released changes that line, gets the tag `v<version>` and a section below.

## Every upgrade

For an already running host, follow the
[running-host deployment rules](docs/operations/deploy.md) and an approved
landing plan before changing bind-mounted files or services. Preserve and
reconcile local changes; do not use a generic pull or bare Compose start there.

1. Keep a copy: `bash scripts/aria_export.sh --yes` (see [docs/OPERATOR_COMMANDS.md](docs/OPERATOR_COMMANDS.md)).
2. Fetch the code or check out the tag in an appropriate clean checkout. For a running host, use
   the approved landing plan instead. The source folders are mounted into the containers, so new
   code runs at the next restart; an image keeps the libraries it was built with until rebuilt.
3. Variables: read "Variables" of every section between your version and the new one, edit
   `stacks/brain/.env`, then run `python3 scripts/aria_doctor.py check`.
4. Rebuild what "Rebuild" names: `cd stacks/brain && docker compose build <service>`.
5. Start a new stack with `docker compose up -d`. On a running host, follow the targeted service
   procedure in the running-host deployment rules instead; do not use a bare Compose start.
6. Schema steps need no command. The API runs them at every start (`ensure_schema()` in
   `src/api/db/session.py`): each step creates what is missing (a schema, an extension, a table of
   the ORM, a column of the column list) and nothing else. No step drops, renames or rewrites.
   A step that fails is named by `GET /health/db` and is tried again at the next start.
   The files under `stacks/brain/init-scripts/` run only on an empty database volume.
7. Check: `GET /health` answers with the new version, `GET /health/db` names no failed step.

Which file rebuilds which service:

| Changed file | Rebuild |
|--------------|---------|
| `Dockerfile`, the dependencies in `pyproject.toml` | `aria-engine`, `aria-brain` |
| `src/api/Dockerfile`, `src/api/requirements.txt` | `aria-api` |
| `src/web/Dockerfile`, `src/web/requirements.txt` | `aria-web` |
| `stacks/sandbox/` | `aria-sandbox`, `sandbox-egress` |

## Safe defaults and the instance directory

The compose file has defaults that are safe on a first run. They came in with one change, kept as
`deploy/compose-safe-defaults.patch`. A new installation has them already and needs nothing from this
section. An instance that ran before that change first writes down the default it ran with, so that
nothing changes for it.

| Setting | New default | What it does | An instance that already runs keeps |
|---|---|---|---|
| `ARIA_BIND_ADDRESS` | `127.0.0.1` | Every published port answers on this machine only | every interface |
| `ARIA_ENV` (API) | `production` | With no API key set the API answers 503 instead of running open | `dev` |
| `CRON_JOBS_START_DISABLED` | `true` | A job new to the database starts disabled; the switch of the Cron Jobs page survives a restart | `false`: `aria_mind/cron_jobs.yaml` decides at every start |
| `ARIA_BROWSER_LAN_CIDRS` | empty | The browser opens no private address | the two ranges of `aria_skills/browser/__init__.py` |
| `ARIA_SOUVENIRS_DIR` | `../../instance/souvenirs` | The curated memory she indexes comes from the instance and is empty at first | `../../aria_souvenirs` |

The old values are written once, on the `@pinned` lines of `stacks/brain/.env.example`. The patch
also mounts the instance directory read-only at `/instance` in `aria-engine` and `aria-api`
(`ARIA_INSTANCE_DIR`, default `../../instance`, untracked) and sets `ARIA_INSTANCE_PATH=/instance`
there: `instance/mind/<FILE>.md` then takes the place of the file of the same name in `aria_mind/`
in every prompt, and `instance/doctor_report.json` feeds the set-up checklist of the home page.
With no such file the prompts are what they were.

On an instance from before the change, in this order:

1. `python3 scripts/aria_doctor.py pin` names the settings `.env` does not set and changes nothing;
   `python3 scripts/aria_doctor.py pin --write` appends them. A name the file already sets is left
   alone: read what `pin` says about it, an empty value takes the new default.
2. Take the new `stacks/brain/docker-compose.yml`.
3. `cd stacks/brain && docker compose config | grep -n -E "host_ip|ARIA_ENV|CRON_JOBS_START_DISABLED|aria_souvenirs"`
   shows what the containers will get: the old values. Then recreate, service by service
   ([docs/operations/deploy.md](docs/operations/deploy.md)).

Before step 2, look at two things. `ARIA_BIND_ADDRESS=0.0.0.0` publishes on IPv4 only: an instance
that is reached over IPv6 sets the address it needs. And `ARIA_ENV` is passed to the API for the
first time: a `.env` that already holds `ARIA_ENV=production` turns the closed mode on.

Not in the patch: a login for the dashboard with a generated passphrase. Until it exists, the
loopback address is what keeps a new dashboard private.

## Change sets

### 4.12.0 (25 December 2026)

- Schema, rebuild, variables, compose file: nothing. Restart `aria-api` and `aria-web`, then `aria-engine` and `aria-brain`.

### 4.11.0 (25 December 2026)

- Schema, rebuild: nothing. The compose file changed: recreate `aria-api` and `aria-engine` by name, then restart `aria-brain`, `aria-web` and `traefik`.
- A model at home now gets the light tool list, a cloud model every tool. `ARIA_DEFERRED_LOADING=off` brings the old way back. A `.env` that says
  `true` or `false` is still understood; on the Settings page the values are `always`, `home` and `off`.
- New, optional: `ARIA_ALWAYS_LOADED_TOOLS`. New defaults: `ARIA_DEFERRED_WINDOW_DAYS` 7, `ARIA_DEFERRED_MIN_CALLS` 50.
- After a start the search by meaning reads the descriptions of the tools once, in the background: about two minutes on a processor. Until then it
  searches by words.

### 4.10.0 (25 December 2026)

- Schema, rebuild: nothing. The compose file changed: recreate `aria-api` and `aria-brain` by name
  ([docs/operations/deploy.md](docs/operations/deploy.md)), then restart `aria-engine` and `aria-web`.
- Variables: `ARIA_EMAIL` and `ARIA_EMAIL_PASSWORD` are read by nothing. Take them out of `.env` and keep them elsewhere if the account is still yours.
  New, optional: `ARIA_DEFERRED_MIN_CALLS`.
- The Settings page: run `python3 scripts/aria_settings.py import` once. It hands the ports, limits and switches of `.env` to the page, takes them out of
  the upper part of the file and writes those that differ from the default as one block at its end. Docker reads the same values as before.
- With `CRON_JOBS_START_DISABLED=true` your own switches stay: turn `session_cleanup` off on the Cron Jobs page. A job you edited in the app keeps your
  text; if `session_cleanup`, `maintenance_cycle` or `memory_bridge` is one, reset it there.
- `aria_memories/HEARTBEAT.md` is replaced by the new guide at the first start. Your own guide belongs in `instance/mind/HEARTBEAT.md`; the old copy is beside
  it as `HEARTBEAT.md.before.bak`.

### 4.9.1 (25 December 2026)

- Schema, rebuild, variables: nothing. Restart `aria-api`, `aria-engine`, `aria-brain` and `aria-web`.
- An answer of a cloud model may take 120 seconds instead of 90, and a slow model is asked once more before another one steps in.
- A slow machine at home behind a cloud model: on the Models page choose *Only when no request is left or the key is refused* under "When it steps in".

### 4.9.0 (25 December 2026)

- Schema: nothing. Rebuild: nothing. Variables: nothing. Restart `aria-api`, `aria-engine`, `aria-brain` and `aria-web`.
- No agent is set to *Only a model at home* by itself. An agent set so needs a model at home as its own, or one under the fallbacks of the Models page.
- It keeps words from cloud models, not from the internet: a tool such as the browser or a post still sends what the agent gives it, and files, goals and
  tickets it writes are read by every agent. Give it only the skills it needs.

### 4.8.1 (25 December 2026)

From 4.8.0: restart `litellm`, `aria-api`, `aria-engine` and `aria-brain`. With a model on a machine of your own, restart `litellm` at every
update: it lets go of requests nobody waits for any more, which would otherwise keep that machine busy.

### 4.8.0 (25 December 2026)

From 4.7.0: take the new compose file, then **recreate** `aria-api` (a restart is not enough: it gets a new mount), and restart `aria-engine`, `aria-brain` and
`aria-web`. No image has to be rebuilt, no schema step runs, no variable is new.

- **`aria-api` now sees the instance directory** at `/instance`, read-only, as `aria-engine` does and as this page said before. If you have files in
  `instance/mind/`, they now count for the chat as well, not only for her jobs.
- **The report of the backup** appears after the next run of `scripts/aria_backup.sh`. Until then System health says that none is recorded.

### 4.7.0 (25 December 2026)

From 4.6.0: take the new compose file, then recreate `litellm`, `aria-api`, `aria-engine` and `aria-brain`, and restart `aria-web`. No image has to be rebuilt, no schema step runs.

- **Variables, all optional:** `OWN_MODEL_VISION`, `ARIA_IMAGE_MODEL`, `ARIA_IMAGES_PER_DAY`, `IMAGES_API_KEY`, `IMAGES_THREADS`, `IMAGES_MEM_LIMIT`. `STRATA_VISION` now reaches Aria too.
- **Pictures** are switched on with the installer, or by hand: [docs/operations/pictures.md](docs/operations/pictures.md).

### 4.6.0 (25 December 2026)

From 4.5.0: restart `aria-api`, `aria-engine`, `aria-brain` and `aria-web`. No image has to be rebuilt, no schema step runs.

- **A model on a slow machine of your own:** untick *Reasoning* on the Models page, or it thinks for minutes before every answer.

### 4.5.0 (25 December 2026)

From 4.4.0: take the new compose file, then recreate `litellm`, `aria-browser`, `aria-api`, `aria-engine` and `aria-brain`, and restart `aria-web`. No image has to be rebuilt, no schema step runs.

- **Nothing changes unasked.** Without `ARIA_MODEL_SETUP` the models are the ones of before (`openrouter-mlx`); without `ARIA_MODULES` every
  part is on. To choose, run `install.ps1` or `./install.sh`, or write the two lines yourself.
- **If you had uncommented the Ollama examples** in `aria_models/models.yaml`: take the new file and set `ARIA_MODEL_SETUP=openrouter-ollama` and
  `COMPOSE_PROFILES=local-models`. The models are the same ones, so stored memories stay readable.
- **What is edited in the app now stays.** Agents, models and jobs changed on their pages keep the change at a start. A job you changed there before this
  version was overwritten at each start: it has the values of the file.
- **The Models page now changes what runs.** A model edited there earlier, without effect until now, takes effect: look for the badge *edited*, and press *Reset* where
  you do not want it.
- **Encrypted settings in the backup** are off until you put a public key in place ([backups](docs/operations/backups-and-restore.md)).
- Scores of agents start to count failed calls: they may go down for a while.

### 4.4.0 (23 December 2026)

From 4.3.1: recreate `traefik` and `aria-api` with the new compose file, and restart engine and brain. If you use the editor access, set
`ARIA_EDITOR_KEY` (`openssl rand -hex 32`) and give it to your editor.

### 4.3.1 (23 December 2026)

From 4.3.0: recreate `aria-api`. `ARIA_EDITOR_REMEMBER` is not read any more: choose the model `aria` or `aria-private` in the editor.

### 4.3.0 (23 December 2026)

From 4.2.0: restart API, engine and brain; no image has to be rebuilt and nothing is required.

- **Editor access** is new and off. To use it, set `ARIA_EDITOR_ACCESS=true` and recreate `aria-api` ([guide](docs/operations/editor.md)).

### 4.2.0 (23 December 2026)

From 4.1.0: restart API, engine, brain and web; no image has to be rebuilt.

- **Settings:** nothing new is required. Rotate `LITELLM_MASTER_KEY` when yours is an old default.
- **Personas:** the text of a stored persona is not replaced. To give the orchestrator its new one ("adaptive"), edit it under Agents, Focus profiles.
- **Jobs:** a job switched off on the page now stays off after a restart.

### 4.1.0 (23 December 2026)

From 4.0.1: everything under "Chat, delegation and memory" below, and:

- **Rebuild:** API, engine, brain, web and sandbox; their locked packages changed.
- **Schema:** the column `aria_data.ticket_queue.work_state` (JSONB, default `{}`), added at the first start of the API.
- **Tailscale:** `TAILNET_NAME` in `.env` (the part between machine name and `.ts.net`) lets the pages work under that
  name. Recreate `traefik` after setting it. Empty: nothing changes.
- **Souvenirs:** the pages read `ARIA_SOUVENIRS_DIR`; set it to `../../aria_souvenirs` to show those of the repository.

### Chat, delegation and memory (22 December 2026)

In use since 22 December 2026. Make a backup before the first start: the schema steps run then
([backups](docs/operations/backups-and-restore.md)). On a running host follow
[deploy.md](docs/operations/deploy.md), not a bare Compose start.

- **Background delegation:** on by default; `ARIA_BACKGROUND_DELEGATION_ENABLED=false` turns it off.
- **Memory v2:** nothing changes until `scripts/memory_v2.py refresh --apply` has run once; see the
  [runbook](docs/operations/runbook.md#memory-v2). After that every refresh writes snippets
  and deletes the rows they replace, including those an earlier version had hidden.
- **Sentiment sync v2:** optional, off on a new install; the change-over is in [ENV.md](stacks/brain/ENV.md).
- **Job weekdays:** a number in the weekday field was read one day late. It now follows cron (0 and 7 are
  Sunday): check the jobs you changed to make up for it.
- **Telegram:** without `TELEGRAM_CHAT_ID` the bot no longer reads messages.
- **Backups:** a snapshot now also holds your keys, not encrypted, in `private_config.tar.gz`.
- **Variables no longer read:** `ARIA_LOGIN`, `ARIA_X_PASSWORD`, `ARIA_X_HANDLE`, `X_CT0_TOKEN`, `X_AUTH_TOKEN`,
  `X_WEB_BEARER`, `ARIA_SMTP_*`, `NUC_*`, `TOR_PROXY`. Delete them from `.env`.
- **Schema:** the existing API bootstrap creates `ExternalActorPrincipal`,
  `ExternalActorTask` and `ExternalActorEvent` ORM tables and adds nullable
  `participant_kind` and `actor_principal_id` columns to live/archive chat
  messages. Existing rows remain unattributed; they are not backfilled by guess.
- **Schema (directions):** the bootstrap creates the table `aria_data.directions` and nothing else; no existing row changes.
- **Image dependencies:** the API image adds the locked Pillow/pypdfium2 packages
  and local Tesseract/English data. Rebuild the API image before using the
  attachment parser; preserve the bundled third-party notices. No external OCR
  service or automatic model change is introduced.
- **Files:** persist the existing shared `aria_memories` volume. Managed uploads
  are session-owned under `.chat_attachments`, not ordinary workspace artifacts.
  Orphan, private and final-session cleanup follow the workspace catalog.
- **Cache settings:** optional `KG_ENTITY_CACHE_TTL_SECONDS` and
  `KG_TRAVERSAL_CACHE_TTL_SECONDS` are forwarded to API/engine/brain. Both Python
  defaults are 24 hours; zero disables storage. Other processes can remain
  stale until expiry or explicit refresh; this is not distributed invalidation.
- **Peers:** provision a separately scoped actor credential only when desired.
  Do not give external clients API/admin keys or place the one-time credential
  in a transcript. See [the open actor contract](docs/external-actor-contract.md).

The lists below were read from the repository: tables from `src/api/db/models.py`, columns from the
column list of `ensure_schema()`, variables from `stacks/brain/.env.example`, rebuilds from the
files of the table above.

### 4.0.0, 2026-12-20: portable rebuild

- **Schema steps:** none.
- **Rebuild:** rebuild `aria-api`, `aria-engine`, `aria-brain`, `aria-web` and `litellm` after the
  fresh image and model-routing changes.
- **Variables:** `OLLAMA_MODEL` is obsolete and no longer read. Model names live in
  `aria_models/models.yaml`. On macOS the native host URL remains
  `http://host.docker.internal:11434`; on Linux or Docker Engine, use the Ollama container URL or
  keep the host URL with Docker `host-gateway`.
- **Documents:** third-party notices are now modular under `docs/legal/third-party/`.
- **Deferred:** OAuth and public website exposure remain disabled.

### In progress: packages of 2026-12-19 (not released)

- **Schema steps:** none from the adopter tooling. Each other package adds its line here.
- **Rebuild:** none. The next build of `aria-engine` and `aria-brain` reads the version from
  `aria_engine/version.py`.
- **Variables:** added `BACKUP_DEST_DIR` and `BACKUP_DEST_KEEP_DAYS`, both optional and read on the
  host only, by `scripts/aria_backup_rotate.sh`. `.env.example` gained a `@generated` comment line
  that `scripts/aria_doctor.py` reads; an existing `.env` needs no change.
- **Tests:** a test that reaches a live instance now needs `ARIA_TEST_API_URL`
  (`ARIA_TEST_WEB_URL` for the dashboard). The host suite needs neither.

### Sprint 12, 2026-12-18: tag `pre-s12-programme` to commit `b379dd1`

- **Schema steps:** tables `provider_quota_state`, `working_memory_checkpoints`; columns
  `aria_data.improvement_proposals.decision_note`, `.outcome_by`, `.outcome_at`, `.outcome_note`
  and `aria_data.model_usage.response_model`, `.call_kind`, `.request_class`.
- **Rebuild:** none. Restart `aria-api` (it runs the schema steps) and `aria-engine`.
- **Variables:** none added, none removed.

### March to December 2026: tag `v3.1` to tag `pre-s12-programme` (includes Sprint 11, 2026-12-13)

- **Schema steps:** table `cache_metric_snapshots`; column `aria_data.skill_invocations.agent_id`.
- **Rebuild:** `aria-engine` and `aria-brain` (`Dockerfile`, `pyproject.toml`), `aria-api`
  (`src/api/requirements.txt`), and the sandbox images (`stacks/sandbox/`). The compose file and
  `stacks/brain/litellm-config.yaml` changed too: `docker compose up -d` recreates the containers.
- **Variables:** added `KEEP_DAYS`, `NAS_BACKUP_ENABLED`, `NAS_BACKUP_HOST`, `NAS_BACKUP_USER`,
  `NAS_BACKUP_SHARE`, `NAS_BACKUP_PASSWORD` (host only, for the backup scripts) and `X_CLIENT_ID`,
  `X_CLIENT_SECRET`, `X_MONTHLY_BUDGET_USD`. Removed `OLLAMA_MODEL` (model names live in
  `aria_models/models.yaml`) and `X_API_KEY`, `X_API_SECRET`, `X_ACCESS_TOKEN`, `X_ACCESS_SECRET`.

### March 2026: tag `v3` to tag `v3.1`

- **Schema steps:** tables `circuit_breaker_state`, `rate_limit_windows`, `website_sources`.
- **Rebuild:** `aria-engine` and `aria-brain` (`pyproject.toml`). The compose file and
  `stacks/brain/litellm-config.yaml` changed: `docker compose up -d` recreates the containers.
- **Variables:** none added, none removed.
