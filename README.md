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

Image versions are not repeated here: their source is the compose file, [`stacks/brain/docker-compose.yml`](stacks/brain/docker-compose.yml), and [docs/operations/services.md](docs/operations/services.md) lists them.

---

## Quick Start

One page takes you from a clone to a running instance and a first chat: **[docs/operations/quickstart.md](docs/operations/quickstart.md)**. It is the only place that holds those steps.

---

## Documentation

Every document is on one page, each with the question it answers: **[docs/index.md](docs/index.md)**, the map. Start there.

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

`make help` lists the [Makefile](Makefile) shortcuts: `make test` runs the host suite, and the compose shortcuts (`make up`, `make ps`, `make logs`, `make down`) name the compose file of the stack, `stacks/brain/docker-compose.yml`.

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
