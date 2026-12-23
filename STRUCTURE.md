# Aria Blue ⚡️ — Project Structure

Which directory holds what. Counts, file lists and module lists are not kept here: the directories are their own source, and every document is on [the map](docs/index.md).

## Directories

| Path | What it holds |
|---|---|
| `aria_mind/` | Aria's own files. Identity and soul (`SOUL.md`, `IDENTITY.md` and `soul/` never change), what each agent is told (`AGENTS.md`, `TOOLS.md` and the other mind files), the scheduled jobs (`cron_jobs.yaml`), the modules of the mind. `CHANGES.md` tells her what each deploy changed, `README.md` (generated) says which file is in which agent's prompt, `operator/` holds the notice the operator writes after a deploy |
| `aria_engine/` | The engine: chat, the model gateway, scheduling, sessions, tool execution, the allowance, the guards. `aria_engine/tickets/` holds the ticket catalog (`tickets.yaml`) and the executor |
| `aria_skills/` | One folder for each skill: `skill.json` (the manifest: its tools and its layer), `__init__.py` (the code), `SKILL.md` (the guide Aria reads). `turn_identity.py` signs the requests of a turn |
| `aria_agents/` | Agent loading and multi-agent orchestration |
| `aria_models/` | The model catalog, `models.yaml`, and its loader; `workspace.yaml`, the categories, roots, limits and clean-up of her workspace; `workspace_files.py`, the rules for its files |
| `aria_memories/` | The one place Aria writes: a folder for each ticket, letters, knowledge, research, memory, drafts, logs. Git tracks little of it |
| `aria_souvenirs/` | Dated sprint records, one folder for each date. Not documents: never edited after their date |
| `src/api/` | The FastAPI backend: `routers/`, the ORM models in `db/models.py`, the schema steps in `db/session.py`. `data/` holds the component inventory and its licence policy. The operator commands that clean or copy a store are modules here (for example `cleanup_commands.py`, `tickets_migrate.py`) |
| `src/web/` | The Flask dashboard: `app.py` with the one registry of the menu, `templates/`, `static/`. `static/vendor/versions.json` names the versions of the front-end libraries |
| `stacks/brain/` | The stack: `docker-compose.yml`, `.env.example`, the LiteLLM, Traefik and Prometheus configuration, `init-scripts/` for an empty database, identity seeds, `locks/` |
| `stacks/sandbox/` | The image of the code sandbox |
| `deploy/` | Host files: launchd agents and the MLX guide for macOS in `deploy/mac/`, unit templates for launchd and systemd with their renderer in `deploy/templates/`, `compose-safe-defaults.patch` (the safe defaults of a first run, prepared and not applied), Grafana dashboards |
| `scripts/` | Host scripts: first run, backup, seeds, health; the operator commands (`aria_doctor.py`, `aria_export.sh`, `aria_uninstall.sh`); the generators (`generate_reference_docs.py`, `component_inventory.py`) |
| `tests/` | `tests/unit` and `tests/skills` are the core of the host suite, whose full list of paths is in `CONTRIBUTING.md` ("Running Tests"); most files directly under `tests/`, and `tests/integration` and `tests/e2e`, call a running API |
| `docs/` | Documents: the map (`docs/index.md`), `docs/operations/`, `docs/reference/` (generated from the code), `docs/decisions/`, `docs/images/` (the two screenshots the README shows), feature pages, `docs/archive/` |
| `prompts/` | Prompts for development sessions; the sprint prompt has its modules in `prompts/sprint/` |
| `tasks/` | `tasks/lessons.md`: what earlier sessions learned |
| `articles/`, `images/` | Published texts; image assets |
| `.github/workflows/` | The CI workflow, `ci.yml` |

## Root files

| File | What it is |
|---|---|
| `README.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `LICENSE` | Overview, history, how to contribute, licence |
| `ARCHITECTURE.md`, `SKILLS.md`, `MODELS.md`, `API.md` | How Aria is built |
| `UPGRADING.md` | What an upgrade needs: schema steps, rebuilds and changed variables of each change set |
| `THIRD_PARTY_NOTICES.md` | The generated inventory of packages, images, models and front-end libraries with their licences |
| `DEPLOYMENT.md` | A pointer to `docs/operations/` |
| `Makefile` | Shortcuts; `make help` lists them |
| `Dockerfile`, `pyproject.toml` | The engine image and the Python project |

## Where each area lives

The parts added in December 2026, by area. [CHANGELOG.md](CHANGELOG.md) says what each does.

| Area | Where |
|---|---|
| Tickets | `aria_engine/tickets/`; `aria_skills/tickets/`; `src/api/routers/tickets.py`, `ticket_reads.py`, `ticket_checks.py`, `ticket_queue.py`, `ticket_schedule.py` and `ticket_analysis.py`; `src/api/ticket_mirror.py` (tickets, goals and proposals as one list) and `ticket_steps.py`; `src/web/templates/tickets.html` and `ticket_detail.html` |
| Memory | `aria_engine/embeddings.py`, `recall_policy.py`, `memory_scope.py` and `private_session.py`; `src/api/routers/memory_validity.py`, `memory_scope.py`, `memory_review.py`, `recall_log.py` and `data_health.py`; `src/web/templates/memory_area.html` |
| Leading agents | `aria_engine/orchestration.py` (the rules) and `turn_outcome.py`; `src/api/background_delegation.py`, `delegation_wake.py`, `delegation_rounds.py`, `delegation_control.py` and `delegation_view.py`; `aria_skills/agent_manager/`; `src/web/static/js/delegation-cards.js` |
| Allowance | `aria_engine/allowance.py`; `src/api/routers/engine_allowance.py` and `allowance_moves.py`; `src/web/templates/engine_allowance.html` |
| Guards and security | `aria_engine/turn_signing.py`, `aria_skills/turn_identity.py`, `aria_engine/guard_events.py`; `src/api/advisory_watch.py` and `src/api/routers/advisories.py`; `src/api/data/` |
| Live architecture | `src/api/routers/flow.py`; `src/api/declared_map.py` (what a tool, a route and a table can reach, read from the code); `src/api/request_log.py` (every request recorded: caller, route template, tables read and written) and `src/api/request_flow.py` with `routers/flow_measured.py` (what was measured); the catalog section `flow` in `aria_models/workspace.yaml`; `src/web/templates/architecture.html` and `_flow.html`; `src/web/static/js/flow.js` |
| How memory works | `src/api/routers/memory_flow.py`; the catalog section `memory_flow` in `aria_models/workspace.yaml` (every box, line and word); `src/web/templates/memory_flow.html` and `_memory_flow.html` (also on Home), drawn by `_flow.html` and `flow.js` |
| Soul and identity (diagram) | `src/api/routers/identity_flow.py`; the catalog section `identity_flow` in `aria_models/workspace.yaml` (the words); `src/web/templates/identity_flow.html` and `_identity_flow.html` (also on Home), drawn by `_flow.html` and `flow.js` |
| Patterns | `src/api/pattern_detection.py` and `pattern_findings.py` |
| Her workspace | `aria_models/workspace.yaml`; `src/api/routers/workspace.py`, `artifact_index.py` and `history.py` |
| Engine | `aria_engine/env.py`, `limits.py`, `runs.py`, `version.py`; `deferred.py` (built, switched off) |
| Documents | `docs/index.md`, `docs/operations/`, `docs/reference/`, `docs/decisions/`, `docs/OPERATOR_COMMANDS.md`, `UPGRADING.md`, `THIRD_PARTY_NOTICES.md`, `aria_mind/CHANGES.md`, `aria_mind/README.md`, `prompts/sprint/` |
| Operator tooling | `scripts/aria_doctor.py`, `aria_export.sh`, `aria_uninstall.sh`, `aria_backup_rotate.sh`; `deploy/templates/`; `deploy/compose-safe-defaults.patch`; `.github/workflows/ci.yml` |

## The data path

`Database ↔ SQLAlchemy ORM ↔ FastAPI ↔ api_client ↔ skills ↔ agents`: a skill holds no SQL and no ORM, and reaches the database only through the `api_client` skill. [ARCHITECTURE.md](ARCHITECTURE.md) explains it; `tests/check_architecture.py` checks it.
