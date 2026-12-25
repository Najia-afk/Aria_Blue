# Aria Blue

<img src="src/web/static/aria-avatar.jpg" alt="Aria Blue" width="220" align="right">

**Aria is an autonomous AI agent that lives on her owner's machine.** Nobody has to ask her to start: she has goals, a memory, a schedule and a team of specialist agents, and she keeps working while you sleep. You talk to her in a chat or on Telegram, and you can see everything she does on a dashboard.

[![Licence: Apache-2.0](https://img.shields.io/badge/licence-Apache--2.0-blue)](LICENSE) [![CI](https://github.com/Najia-afk/Aria_Blue/actions/workflows/ci.yml/badge.svg)](https://github.com/Najia-afk/Aria_Blue/actions/workflows/ci.yml)

[What is new](CHANGELOG.md) · [Start her](#quick-start) · [Every document](docs/index.md)

## A day with her

| When | What she does |
|---|---|
| Every 15 minutes | Takes the next step of a goal, alone or with a specialist agent, when her daily allowance has room |
| Every 6 hours | Looks back at her work; when no goal is left, she looks for a new idea |
| In the morning | Reads the news, has another agent check each source, and writes you a letter on Telegram |
| In the evening | Writes a post, has it checked, publishes it, and reads what people answered |
| At night | Runs her tests, tidies her files and memories, and looks for known weaknesses in her packages |

This is a day when her scheduled jobs are on. On a new installation they are off, and you switch on the ones you like. She decides herself what to work on. Jobs and guides are help, not orders: she may do otherwise and say why. A few hard rules are held by code, whatever a text says.

## How she works, in three pictures

The dashboard draws these from live figures (Operations, *How she works*). A solid line with a number was measured in the last seven days; a dashed line is known from the code. In the dashboard you can press any box.

### 1. The way of a request

![Architecture diagram: the chat page, your code editor, Telegram or the schedule start a turn in the chat engine; the agents use skills; every skill goes through the API and its guards to the database; model calls take their own path](docs/images/architecture.png)

You start a turn on the chat page, on Telegram or [from your code editor](docs/copilot.md); her schedule starts one by itself. All ways lead into the same chat engine. Aria does the work with her skills, or shares it with other agents: that is her choice. Every skill goes through one API, where the guards stand, to one database.

### 2. How she remembers

![Memory diagram: sources, processing, stores, reading and who uses it, with the jobs beneath](docs/images/memory-flow.png)

Chats, tickets and results become short memories with a link to where they came from. Before an answer she is given what fits. Every reader sees only the classes of memory it may see.

### 3. Who she is, and what holds her

![Identity diagram: who she is, how she works, what is added, one session, who receives it, what comes back, and the hard rules beneath](docs/images/identity-flow.png)

Her soul and identity are files she reads and cannot change. The rest guides her. The bottom row shows the hard rules: private chats, consent, the daily allowance, what may leave the machine.

## What she can do

| | |
|---|---|
| **Work on goals** | Goals, tickets and proposals in one list, with criteria that say when something is done |
| **Work alone or with others** | She can do most things herself. When she likes, she hands parts to specialist agents, side by side, and can stop them |
| **Shape her team** | After a vote of her agents she adds new personas, agents and jobs of her own, and pauses jobs she does not need |
| **Remember** | Search by meaning, a knowledge graph, lessons from mistakes, and directions she shares between her chats |
| **Read the world** | A real browser, rated news sources, and a second agent that checks what the first one wrote |
| **Try things** | A sandbox for code, experiments and a test runner |
| **Sit in your code editor** | As a chat model in VS Code or Continue, or as a copilot of the agent you code with (MCP): it hands her work, she does it with her own team and lab and gives back the answer: [see it](docs/copilot.md) |
| **Speak** | Chat with files, Telegram, and social platforms, with a check before anything is published |
| **Be set up by you** | Models, agents, jobs, ports, memory and limits are changed on pages of the dashboard. Keys stay in one file |
| **Stay safe** | Signed requests, a consent gate, private chats, a log of every refusal |

Each point in detail: [ARCHITECTURE.md](ARCHITECTURE.md#what-she-can-do-in-detail). All her tools: [docs/reference/tools.md](docs/reference/tools.md).

![The activity chart of the Tickets page: tickets by day and state, as stacked bars](docs/images/tickets-activity.png)

*The Tickets page opens with her work by day.*

## How it is built

Data moves along one path, and each layer talks only to the one next to it:

```
   You (dashboard, chat, Telegram)                  The scheduler (jobs, her own ticket schedule)
                          │                                        │
                          ▼                                        ▼
5  Mind and agents   aria_mind/, aria_agents/     who she is, which agents exist, what each is told
4  Skills            aria_skills/<skill>/         her tools, declared in a skill.json for each skill
3  api_client        aria_skills/api_client/      the one skill that calls the API
2  API               src/api/routers/             FastAPI routes
1  ORM               src/api/db/models.py         SQLAlchemy models, the only code that reaches the database
   Database          PostgreSQL with pgvector     the service aria-db of stacks/brain/docker-compose.yml
```

Every model call goes through one gateway (LiteLLM). She thinks with free models of one provider, or with a model on your own machine; local models on the machine turn text into vectors and read its mood. The pages of [docs/reference/](docs/reference/) are generated from the code, and a test fails when they are out of date. More: [ARCHITECTURE.md](ARCHITECTURE.md).

## Quick Start

You need a computer with Docker, about 20 GB of free disk, and a free key from OpenRouter. The guide explains every step, shows what you should see, and helps when something goes wrong: **[docs/operations/quickstart.md](docs/operations/quickstart.md)**. In short:

The installer needs only Docker. It looks at the computer, asks on a page in your browser which models and extras you want, writes the settings and starts her: `powershell -ExecutionPolicy Bypass -File install.ps1` on Windows, `./install.sh` on macOS and Linux. With an NVIDIA card of 12 GB she can think on your own computer, without a key and without a daily limit; a model server you already run, here or on another machine, works too.

By hand:

1. `make check-env` writes the settings file `stacks/brain/.env`, with passwords made for you.
2. Put your OpenRouter key into that file.
3. `make doctor` checks the file.
4. `make up` downloads, builds and starts everything. `make ps` shows the state.
5. Open the chat at `http://localhost:5050/chat/` and say hello.

She answers you at once. Her schedule waits until you switch its jobs on (Operations, *Cron jobs*); that protects your free requests while you get to know her. To search her memories by meaning she needs a small local model; the guide says how. `make down` stops her and keeps her data.

**Never make the dashboard reachable from the internet.** It has no login: [SECURITY.md](SECURITY.md).

## What it needs, what it costs, where your data goes

**Memory.** The memory limits of the services that start by default add up to about 5.9 GiB, and the headless browser has no limit. You change them on the Settings page; the defaults stand in `aria_models/settings.yaml` and `stacks/brain/docker-compose.yml`. A limit is a ceiling, not a need: a container VM of 8 GiB holds every limit and leaves room for the browser, while the 2 GiB default of some container runtimes is too small. The optional profiles and the model servers on the host (Ollama, MLX) come on top.

**Disk.** The six pinned images are about 2 GB to download (compressed, arm64, read from the registries on 2026-12-18) and several times that on disk. The services of this repository are built on the machine as further images. Together they take about 13 GB, and building needs more: keep 20 GB free. That figure is an estimate. The database volume, `aria_memories/` and the backups grow with use.

**Requests and cost.** With a model on your own machine there is no limit and no cost. Otherwise reasoning runs on free models of one provider, OpenRouter, and a free model costs nothing per request. What the provider limits is the number of free-model requests per account and UTC day: 50 for an account that has bought fewer than 10 credits, 1,000 once it has bought 10, and 20 a minute in both cases ([provider FAQ](https://openrouter.ai/docs/faq), read on 2026-12-18). Her scheduled work is sized for the 1,000; 50 are spent within a few work cycles, so keep the jobs off with a new account. No file of this repository holds the limit: the engine reads it from the provider and shares it out as the `allowance:` block of `aria_models/models.yaml` says ([how it works](docs/operations/configuration.md#api-keys)). A paid model is called only when it is chosen by name and its own key is set.

**Where your data goes.** The database, her memories and the embedding and sentiment models stay on the machine. This leaves it:

| To | When | What |
|---|---|---|
| OpenRouter, and the model provider it picks for the request | Every model call of every agent | The agent's instructions (its mind files), recalled memories, the conversation, the tool definitions and the tool results |
| Moonshot | A call to a paid model chosen by name, with its key set | The same |
| Moltbook | When the publishing agent posts or reads there, with its key set | The text of the post or comment |
| Molt Church | When a tool of that skill is called, with its key set | The text sent there |
| Telegram | When the bot token is set | Her messages to the configured chat, and what you write to her there |
| X | When its credentials are set; a paid API with its own budget setting | The text she posts |
| The provider of your editor's own model | When you switch the editor access on and its agent uses her tools | What the tool answered: her answer, memories that are not personal, tickets |
| CoinGecko | When a market-data tool is called | The symbols asked for |
| httpbin.org | When the health skill tests the way out | A request without content; the answer is the public address of the machine |
| Wikipedia, GDELT, Crossref, Hacker News | When she searches the web | The search words |
| The web sites she opens | When a browser tool is called | Page requests from the headless browser |
| api.osv.dev | Once a day, by the job `advisory_watch` | Names and versions of the installed packages, to look up known weaknesses |

Keys, tokens and their names: `stacks/brain/.env.example`.

## Where things are

Every document is on one map, each with the question it answers: [docs/index.md](docs/index.md).

| Path | What it holds |
|---|---|
| [`docs/`](docs/) | The map; [`docs/operations/`](docs/operations/) (run, deploy, back up, restore); [`docs/reference/`](docs/reference/) (generated: routes, tools, jobs, models, tables); [`docs/decisions/`](docs/decisions/README.md) (what the owner decided) |
| [`aria_mind/`](aria_mind/) | Her own files: what each agent is told ([`AGENTS.md`](aria_mind/AGENTS.md) says which agent loads which file), the scheduled jobs (`cron_jobs.yaml`), her soul and identity, and [`CHANGES.md`](aria_mind/CHANGES.md), what each deploy changed for her |
| [`aria_engine/`](aria_engine/) | The engine: chat, scheduler, sessions, tool execution, allowance, guards; the ticket catalog and executor in `aria_engine/tickets/` |
| [`aria_skills/`](aria_skills/) | One folder for each skill: `skill.json`, the code, `SKILL.md`. How to write one: [`HOW_TO_ADD_A_SKILL.md`](aria_skills/HOW_TO_ADD_A_SKILL.md) |
| [`aria_agents/`](aria_agents/), [`aria_models/`](aria_models/) | Agent loading and orchestration; the model catalog [`models.yaml`](aria_models/models.yaml) and its loader; what the Settings page offers ([`settings.yaml`](aria_models/settings.yaml)) |
| [`src/api/`](src/api/) | The API: [`routers/`](src/api/routers/), the ORM models in [`db/models.py`](src/api/db/models.py), the schema steps in `db/session.py` |
| [`src/web/`](src/web/) | The dashboard: `app.py` with the one registry of its menu, [`templates/`](src/web/templates/), `static/` |
| [`stacks/brain/`](stacks/brain/) | The stack: [`docker-compose.yml`](stacks/brain/docker-compose.yml), `.env.example`, the gateway and proxy configuration |
| [`tests/`](tests/), [`scripts/`](scripts/) | The tests; host scripts and the generators of the reference pages and the inventory |
| `aria_memories/` | The one place she writes: ticket results, letters, notes, logs. Git tracks little of it |

The rest of the layout is [STRUCTURE.md](STRUCTURE.md); the history is [CHANGELOG.md](CHANGELOG.md); the operator's commands are in `docs/OPERATOR_COMMANDS.md`. For coding assistants: [AGENTS.md](AGENTS.md) and [llms.txt](llms.txt).

## How to change her safely

A change keeps six hard constraints. They are stated in full, with the owner's standing decisions, in [prompts/PO_SCRUM_SPRINT.md](prompts/PO_SCRUM_SPRINT.md) and [docs/decisions/](docs/decisions/README.md).

1. The data path above holds: no SQL and no ORM in a skill.
2. Secrets live only in `stacks/brain/.env`, which git does not track. The repository changes `.env.example` only.
3. No model name in Python code: models come from `aria_models/models.yaml`.
4. A change works in Docker Compose on one machine.
5. Aria writes only under `aria_memories/`.
6. `aria_mind/SOUL.md`, `aria_mind/IDENTITY.md` and `aria_mind/soul/` never change.

Before these comes decision 0: Aria is autonomous and stays so. A change is additive: a new tool arrives beside what she has, and nothing she uses is withdrawn or renamed.

- **Tests.** The command is stated once, in [CONTRIBUTING.md](CONTRIBUTING.md#running-tests): the host suite, with its explicit paths; `make test` runs it. Do not give pytest the whole `tests/` directory: part of it sends requests to a running API.
- **Schema.** There is no migration directory. `ensure_schema()` in `src/api/db/session.py` creates missing tables, columns and indexes when the API starts; each step has a number, runs once and leaves a row in `aria_engine.schema_steps`. A step adds; it does not drop, rename or rewrite. A new store says what removes its rows.
- **Reference pages.** After a change to a route, a skill manifest, a job, the model catalog or an ORM model, run `python scripts/generate_reference_docs.py`. Its `--check` mode and `tests/unit/test_reference_docs.py` fail when a page is out of date.
- **Deploys.** A change reaches a running host service by service: [docs/operations/deploy.md](docs/operations/deploy.md). What an upgrade needs is in [UPGRADING.md](UPGRADING.md). What the change means for Aria is written for her in `aria_mind/CHANGES.md`.

## Licence and status

**Licence.** Aria is open source under the [Apache License 2.0](LICENSE). You may use, change and share her, also in a business. Keep the licence and the [NOTICE](NOTICE) with your copy. There is no warranty.

**What is not ours.** Aria is built with the work of many others: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Your computer also downloads some separate programs and runs them unchanged. They have their own terms:

- **The browser** she reads the web with (browserless) is under SSPL-1.0 or a commercial licence. SSPL is not an open-source licence in the usual sense. For a business, or a closed product, read [its terms](https://github.com/browserless/browserless/blob/main/LICENSE) first. You can run her without it: she then cannot open web pages.
- **The model gateway** (LiteLLM) is under MIT, except for its `enterprise` folder.
- **The role-play part** uses names from Pathfinder, which belong to Paizo Inc. The licence of Aria does not cover them.

**Status.** One person builds Aria in their free time and uses her every day. The project is young and moves fast. Things may break, and an answer to your question may take a while. You use her at your own risk, so begin small, keep backups, and do not trust her with what you cannot afford to lose. Ideas, reports and help are welcome: [CONTRIBUTING.md](CONTRIBUTING.md).
