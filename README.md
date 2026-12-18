# Aria Blue ⚡️ — Autonomous AI Agent Platform

[![Python](https://img.shields.io/badge/Python-3.13+-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-v3.0_API-009688.svg)](https://fastapi.tiangolo.com/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED.svg)](https://www.docker.com/)
[![Aria Engine](https://img.shields.io/badge/Aria_Engine-Gateway-purple.svg)](https://github.com/Najia-afk/Aria_moltbot)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-blue.svg)](https://www.postgresql.org/)
[![License](https://img.shields.io/badge/License-Source%20Available-orange.svg)](#license)

<img src="aria_mind/aria-profile-v1.png" alt="Aria Blue" width="180" align="right" style="margin-left: 20px; border-radius: 10px;">

Aria is an autonomous AI agent that **thinks like a CEO**: she analyzes tasks, delegates to specialized focus personas, runs parallel roundtable discussions across domains, and synthesizes results — all on a self-driven work cycle with goal tracking, persistent memory, and full observability.

Built on a native Python engine (`aria_engine`) with multi-model LLM routing via LiteLLM (OpenRouter, Moonshot/Kimi, local MLX).

> **Status (2026-12-18):** Aria is one operator's running system and is not yet offered for installation by others: the dashboard has no login yet, so it must not be exposed beyond a machine you trust.

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| **AI Gateway** | `aria_engine` — native Python agent orchestration, tool execution |
| **LLM Router** | [LiteLLM](https://github.com/BerriAI/litellm) — multi-model routing, automatic failover |
| **Local Inference** | [MLX](https://github.com/ml-explore/mlx) — Apple Silicon Metal GPU (optional) |
| **API** | [FastAPI](https://fastapi.tiangolo.com/) + [Strawberry GraphQL](https://strawberry.rocks/) |
| **ORM** | [SQLAlchemy 2.0](https://www.sqlalchemy.org/) async + [psycopg 3](https://www.psycopg.org/psycopg3/) |
| **Database** | [PostgreSQL](https://www.postgresql.org/) — dual databases (Aria + LiteLLM isolated) |
| **Dashboard** | [Flask](https://flask.palletsprojects.com/) + [Chart.js](https://www.chartjs.org/) |
| **Containers** | [Docker Compose](https://docs.docker.com/compose/) — multi-service stack |
| **Monitoring** | [Prometheus](https://prometheus.io/) + [Grafana](https://grafana.com/) |
| **Reverse Proxy** | [Traefik](https://traefik.io/) — HTTPS, automatic TLS |
| **Language** | Python 3.13 — async throughout, fully typed |

Image versions are not repeated here: their source is the compose file, [`stacks/brain/docker-compose.yml`](stacks/brain/docker-compose.yml), and the [Docker Stack](DEPLOYMENT.md#docker-stack) table lists them.

---

## Quick Start

### First-Run Setup (recommended)

The first-run script generates all required secrets and creates your `.env` file:

```bash
# macOS / Linux
chmod +x scripts/first-run.sh
./scripts/first-run.sh
```

```powershell
# Windows PowerShell
.\scripts\first-run.ps1
```

This will:
- Check Docker and Docker Compose are installed
- Copy `.env.example` → `.env`
- Generate secure random passwords for DB, API keys (incl. `ARIA_ADMIN_TOKEN`, `BROWSERLESS_TOKEN`), LiteLLM, Grafana, pgAdmin
- Randomize all host-exposed ports (20000-60000 range) to avoid conflicts
- Optionally prompt for external API keys (OpenRouter, Moonshot)

> Use `--auto` (sh) or `-Auto` (ps1) for non-interactive mode (secrets only, default ports).
>
> The first-run scripts seed nothing: identity and working-memory defaults are seeded by `scripts/seed_identity_memory.sh` and `scripts/import_working_memory_seed.sh`, run by hand (see [DEPLOYMENT.md](DEPLOYMENT.md)).

### Manual Setup

```bash
# Clone
git clone https://github.com/Najia-afk/Aria_moltbot.git
cd Aria_moltbot

# Configure
cp stacks/brain/.env.example stacks/brain/.env
nano stacks/brain/.env  # Set API keys, DB credentials

# Optional (Apple Silicon): local MLX server, used for sentiment only.
# Model, port and launchd agent: deploy/mac/MLX_SETUP.md

# Deploy (from stacks/brain directory where docker-compose.yml lives)
cd stacks/brain
docker compose up -d

# Verify
docker compose ps
curl http://localhost:8000/api/health
```

See [DEPLOYMENT.md](DEPLOYMENT.md) for the full guide — API keys, environment config, troubleshooting, and macOS Ollama `launchd` auto-start.

---

## Documentation

| Document | Purpose |
|----------|---------|
| **[ARCHITECTURE.md](ARCHITECTURE.md)** | System design, layer diagram, data flow, Aria's self-architecture |
| **[DEPLOYMENT.md](DEPLOYMENT.md)** | How to deploy, configure, and operate the stack |
| **[DEPLOYMENT.md](DEPLOYMENT.md)** (Ollama macOS launchd) | Persistent Ollama auto-start/auto-restart on macOS (`launchd`) |
| **[SKILLS.md](SKILLS.md)** | Skill system, 5-layer hierarchy, how to create new skills |
| **[MODELS.md](MODELS.md)** | Model routing strategy, tiers, configuration |
| **[API.md](API.md)** | REST API, GraphQL, dashboard, security middleware |
| **[STRUCTURE.md](STRUCTURE.md)** | Repository directory layout |
| **[CHANGELOG.md](CHANGELOG.md)** | Version history |
| **[docs/RUNBOOK.md](docs/RUNBOOK.md)** | Operational runbook |
| **[docs/API_ENDPOINT_INVENTORY.md](docs/API_ENDPOINT_INVENTORY.md)** | Comprehensive endpoint reference |
| **[docs/RPG_SYSTEM.md](docs/RPG_SYSTEM.md)** | Pathfinder 2e RPG engine |
| **[docs/ANALYSIS_SYSTEM.md](docs/ANALYSIS_SYSTEM.md)** | Sentiment & pattern analysis |

### Source-of-Truth Files

These canonical files contain the live, authoritative data. Don't duplicate their contents — reference them.

| Data | Source |
|------|--------|
| Model catalog & routing | [`aria_models/models.yaml`](aria_models/models.yaml) |
| Skill registry | [`aria_skills/*/skill.json`](aria_skills/) |
| API routers | [`src/api/routers/`](src/api/routers/) |
| ORM models | [`src/api/db/models.py`](src/api/db/models.py) |
| Docker services | [`stacks/brain/docker-compose.yml`](stacks/brain/docker-compose.yml) |
| Focus personas | [`aria_mind/soul/focus.py`](aria_mind/soul/focus.py) |
| Agent roles | [`aria_agents/base.py`](aria_agents/base.py) |
| Dashboard templates | [`src/web/templates/`](src/web/templates/) |
| Test suite | [`tests/`](tests/) |
| Skill standard | [`aria_skills/SKILL_STANDARD.md`](aria_skills/SKILL_STANDARD.md) |

---

## Running Tests

The test command is stated once, in [CONTRIBUTING.md](CONTRIBUTING.md#running-tests): the host suite, with its explicit paths. Do not give pytest the whole `tests/` directory: part of it sends requests to a running API.

`make help` lists the [Makefile](Makefile) shortcuts; `make test` runs the host suite. The compose shortcuts (`make build`, `make up`, `make down`, `make logs`, `make restart`) do not work at present: they call `docker compose` from the repository root, and the compose file is in `stacks/brain/`. They are being repaired under a separate ticket.

---

## License

**Source Available License** — Free for educational and personal use.

| Use Case | Allowed | Cost |
|----------|---------|------|
| Learning / Education | ✅ | Free |
| Personal Projects | ✅ | Free |
| Academic Research | ✅ | Free |
| Portfolio | ✅ | Free |
| Commercial / Business | ⚠️ | [Contact](https://datascience-adventure.xyz/contact) |

See [LICENSE](LICENSE) for full terms.

---

**Built with:** Python · FastAPI · Flask · SQLAlchemy · Strawberry GraphQL · Chart.js · Aria Engine · LiteLLM · MLX · PostgreSQL · Docker · Traefik · Prometheus · Grafana
