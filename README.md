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

> **Status (2026-12-18):** Aria is one operator's running system and is not yet offered for installation by others. If you run it, keep it on a machine and a network you trust, and publish none of its ports.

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

One page takes you from a clone to a running instance and a first chat: **[docs/operations/quickstart.md](docs/operations/quickstart.md)**. It is the only place that holds those steps; in short: set up with `make env-init`, add your provider key, run `make doctor`, then start. Operator commands are in `docs/OPERATOR_COMMANDS.md`, upgrades in `UPGRADING.md`. Read the next section before you start.

---

## What it needs, what it costs, where your data goes

**Memory.** The memory limits of the services that start by default add up to about 4.5 GiB, and the headless browser has no limit. The limits are the `*_MEM_LIMIT` settings of `stacks/brain/.env.example` and the values written in `stacks/brain/docker-compose.yml`. A limit is a ceiling, not a need: a container VM of 6 GiB holds every limit and leaves room for the browser, while the 2 GiB default of some container runtimes is too small. The monitoring and tracing profiles and the model servers on the host (Ollama, MLX) come on top.

**Disk.** The six pinned images are about 2 GB to download (compressed, arm64, read from the registries on 2026-12-18) and several times that on disk: the LiteLLM image alone unpacks to about 5.5 GB. The services of this repository are built on the machine as further images. Keep 15 GB free for images; that figure is an estimate. The database volume, `aria_memories/` and the backups grow with use.

**Requests and cost.** Reasoning runs on free models of one provider, OpenRouter, and a free model costs nothing per request. What the provider limits is the number of free-model requests per account and UTC day: 50 for an account that has bought fewer than 10 credits, 1,000 once it has bought 10 (US$10 plus the provider's card fee), and 20 a minute in both cases ([provider FAQ](https://openrouter.ai/docs/faq), read on 2026-12-18). Her scheduled work is sized for the 1,000; 50 are spent within a few work cycles. No file of this repository holds the limit: the engine reads it from the provider and shares it out as an allowance, the `allowance:` block of `aria_models/models.yaml` ([how it works](docs/operations/configuration.md#api-keys)). A paid model is called only when it is chosen by name and its own key is set.

**Where your data goes.** The database, her memories and the embedding and sentiment models stay on the machine. This leaves it:

| To | When | What |
|---|---|---|
| OpenRouter, and the model provider it picks for the request | Every model call of every agent | The agent's instructions (its mind files), recalled memories, the conversation, the tool definitions and the tool results |
| Moonshot | A call to a paid model chosen by name, with its key set | The same |
| Moltbook | When the publishing agent posts or reads there, with its key set | The text of the post or comment |
| Molt Church | When a tool of that skill is called, with its key set | The text sent there |
| Telegram | When the bot token is set | The messages she sends to the configured chat |
| X | When its credentials are set; a paid API with its own budget setting | The text she posts |
| CoinGecko | When a market-data tool is called | The symbols asked for |
| httpbin.org | When the health skill tests the way out | A request without content; the answer is the public address of the machine |
| The web sites she opens | When a browser tool is called | Page requests from the headless browser |
| Public CDNs (jsDelivr, cdnjs, unpkg, Google Fonts, Plotly) | When a person opens the dashboard | That person's browser asks them for script, style and font files |

Keys, tokens and the names of these settings: `stacks/brain/.env.example`.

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
