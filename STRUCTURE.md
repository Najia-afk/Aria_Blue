# Aria Blue ⚡️ — Project Structure

Which directory holds what. Counts, file lists and module lists are not kept here: the directories are their own source, and every document is on [the map](docs/index.md).

## Directories

| Path | What it holds |
|---|---|
| `aria_mind/` | Aria's own files. Identity and soul (`SOUL.md`, `IDENTITY.md` and `soul/` never change), what each agent is told (`AGENTS.md`, `TOOLS.md` and the other mind files), the scheduled jobs (`cron_jobs.yaml`), the modules of the mind |
| `aria_engine/` | The engine: chat, the model gateway, scheduling, sessions, tool execution |
| `aria_skills/` | One folder for each skill: `skill.json` (the manifest: its tools and its layer), `__init__.py` (the code), `SKILL.md` (the guide Aria reads) |
| `aria_agents/` | Agent loading and multi-agent orchestration |
| `aria_models/` | The model catalog, `models.yaml`, and its loader |
| `aria_memories/` | The one place Aria writes: memories, logs, deliveries. Git tracks little of it |
| `aria_souvenirs/` | Dated sprint records, one folder for each date. Not documents: never edited after their date |
| `src/api/` | The FastAPI backend: `routers/`, the ORM models in `db/models.py` |
| `src/web/` | The Flask dashboard and its templates |
| `stacks/brain/` | The stack: `docker-compose.yml`, `.env.example`, the LiteLLM, Traefik and Prometheus configuration, `init-scripts/` for an empty database, identity seeds, `locks/` |
| `stacks/sandbox/` | The image of the code sandbox |
| `deploy/` | Host files: launchd agents and the MLX guide for macOS in `deploy/mac/`, Grafana dashboards |
| `scripts/` | Host scripts: first run, backup, seeds, health, generators |
| `tests/` | `tests/unit` and `tests/skills` are the core of the host suite, whose full list of paths is in `CONTRIBUTING.md` ("Running Tests"); most files directly under `tests/`, and `tests/integration` and `tests/e2e`, call a running API |
| `docs/` | Documents: the map, `docs/operations/`, `docs/decisions/`, feature pages, `docs/archive/` |
| `prompts/` | Prompts for development sessions |
| `tasks/` | `tasks/lessons.md`: what earlier sessions learned |
| `articles/`, `images/` | Published texts; image assets |

## Root files

| File | What it is |
|---|---|
| `README.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `LICENSE` | Overview, history, how to contribute, licence |
| `ARCHITECTURE.md`, `SKILLS.md`, `MODELS.md`, `API.md` | How Aria is built |
| `DEPLOYMENT.md` | A pointer to `docs/operations/` |
| `Makefile` | Shortcuts; `make help` lists them |
| `Dockerfile`, `pyproject.toml` | The engine image and the Python project |

## The data path

`Database ↔ SQLAlchemy ORM ↔ FastAPI ↔ api_client ↔ skills ↔ agents`: a skill holds no SQL and no ORM, and reaches the database only through the `api_client` skill. [ARCHITECTURE.md](ARCHITECTURE.md) explains it; `tests/check_architecture.py` checks it.
