# Aria Blue

<img src="aria_mind/aria-profile-v1.png" alt="Aria Blue" width="140" align="right">

Aria is an autonomous AI agent. She runs on her owner's machine as a set of Docker services and works without being asked: a scheduled work cycle starts every 15 minutes, and in it she chooses work from her goals and tickets, does each step with her own tools or hands it to a specialist agent, and records the result. She has her own memory, her own tickets and schedule, a daily allowance of model requests, and guards that refuse what she may not do and record each refusal. An operator talks to her in a chat and follows her work on a dashboard.

This repository holds what she is made of: the engine that runs her agents, her skills (the tools she calls), the API with its database schema, the dashboard, the files that tell each agent who it is, the Docker Compose stack, the tests and the documents.

![The live architecture diagram of the dashboard over seven days: the two triggers, the chat engine, the agents and their delegations, the skills, the API client, the security and guards at the API's entrance, the ORM, the stores of the database, the endpoints outside, and the model path beneath](docs/images/architecture.png)

*The Architecture page of the dashboard, seven days of a running instance. Every box and every figure is read from the API (`GET /flow`): who triggered a turn, which agent called which skill or delegated to which agent, what went through the API's guards to which store, what left for the web, the code sandbox or a social platform, and every model call. A solid line with a figure was measured; a dashed line is declared in the code. Pressing an item lights its path across the layers (`GET /flow/trace`).*

![The activity chart of the Tickets page: tickets by day and state, as stacked bars](docs/images/tickets-activity.png)

*The chart that opens the Tickets page, the one page for her work: tickets by day and state.*

## How it is built

Data moves along one path, and each layer talks only to the one next to it:

```
   The operator (dashboard and chat, src/web/)      The scheduler (jobs, her own ticket schedule)
                          │                                        │
                          ▼                                        ▼
5  Mind and agents   aria_mind/, aria_agents/     who she is, which agents exist, what each is told
4  Skills            aria_skills/<skill>/         her tools, declared in a skill.json for each skill
3  api_client        aria_skills/api_client/      the one skill that calls the API
2  API               src/api/routers/             FastAPI routes
1  ORM               src/api/db/models.py         SQLAlchemy models, the only code that reaches the database
   Database          PostgreSQL with pgvector     the service aria-db of stacks/brain/docker-compose.yml
```

- **The engine**, `aria_engine/`, runs the agents: chat turns, the scheduler, the ticket executor, tool calls, the allowance.
- **A skill holds no SQL and no ORM.** It reaches the database only through `api_client`; `tests/check_architecture.py` checks it. The skills are also sorted in five levels of their own, L0 to L4: [SKILLS.md](SKILLS.md).
- **Every model call goes through one gateway**, the LiteLLM proxy (the service `litellm`), configured from the catalog `aria_models/models.yaml`. Reasoning runs on free models of one provider; two local models on the host serve embeddings and sentiment.
- **The dashboard**, `src/web/`, is a Flask application that shows what the API answers.

The pages of [docs/reference/](docs/reference/) are generated from the live code and catalogs, and a test fails when they are out of date. Read those pages for the current routes, tables, tools, jobs and models; do not treat a historical count as a limit or a version. The longer explanation is [ARCHITECTURE.md](ARCHITECTURE.md), which also lists [what she is built with](ARCHITECTURE.md#built-with).

## What she can do

**Memory.** Key-value memories, semantic memories searched by vector, a working memory with checkpoints and a knowledge graph, all in PostgreSQL.

- Text is embedded in one place, `aria_engine/embeddings.py`, by a local model. A failed embedding is reported, never replaced by an empty vector.
- A memory can be marked as superseded by a correction. It stays readable, shows the mark, and the mark can be contested. Nothing is deleted.
- Recall follows a policy by session type and agent (`aria_engine/recall_policy.py`), and a recall log keeps for 30 days what was put into a turn, by ids.
- A memory says whose it is, how sensitive it is (public, internal, personal or secret) and who wrote it. One filter decides what a reader gets, and an answer says how many rows were withheld.
- The operator can open a private session: it is not archived, scored or used as a source of memories. When it ends, its messages and the work it handed to other agents are deleted.
- What the owner says in a chat stays there. One exception, line by line: a direction, one short sentence she notes and he can delete, is read by all her sessions but the isolated publisher ([how it works](docs/operations/runbook.md#directions)).
- Tickets, conversations and days become short snippets that link to their source; the longer rows they replace are hidden from search, not deleted.
- The dashboard has a review queue and browse pages for memory. An operator command removes exact copies of a semantic memory, after exporting them.

**Tickets.** A ticket is the unit of work. States, kinds, checks and limits are one catalog, `aria_engine/tickets/tickets.yaml`.

- A goal or a proposal she writes is also a ticket, written in the same transaction. Experiments and fact-check claims are ticket kinds too.
- A ticket carries criteria with two marks: met according to the agent, and verified by a check that only the server writes.
- An executor runs the tickets she queues, and nothing else. She can put a ticket on her own schedule: every day, every week, or once.
- `GET /tickets/<id>/cost` says what a ticket cost in provider requests and tokens.

**Skills.** A skill is a folder under `aria_skills/` with a manifest, its code and a guide she can read. Among them: tickets, goals, working memory, knowledge graph, search over all her stores, delegation to specialist agents and roundtables, a headless browser, fact-checking, experiments, security scans, a test runner, posting to the social platforms she is given keys for. She can read her own source, and she writes only under `aria_memories/`. The full list with every argument: [docs/reference/tools.md](docs/reference/tools.md).

**The model gateway and her allowance.** The free models of the provider are limited to a number of requests per day. The engine reads that limit from the provider and shares it out, as the `allowance:` block of `aria_models/models.yaml` says: a tenth is reserved for the operator's chat, a fifth for the jobs the operator scheduled, and the rest is hers. A quarter of her share is there at 00:00 UTC and the rest refills evenly through the day. She can move requests inside her own share: hold some back for a larger task, or bring part of the day's refill forward. A work cycle that has no room is skipped, not failed.

**Guards and security events.** The guards are code, not instructions in a prompt:

- every request of a turn is signed with the identity of its agent (`aria_engine/turn_signing.py`);
- a consent gate holds a high-impact call, such as a change to the job schedule, until the operator agrees;
- the allowance, the memory scopes, the private session and the limit of her writes to `aria_memories/` each refuse what they must;
- the skill `input_guard` and the middleware of the API scan what comes in.

A refusal is stored as one security event under the name of its guard, and the Security page lists the guards with their events. Schema changes are numbered steps that each run once. One generated inventory lists every package, image, model and front-end library with its licence: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). A job that looks the inventory up in a public advisory database is built and ships disabled.

**The dashboard.** The header shows Home, Chat and five menus: Memory, Work, Agents, Operations and Settings. Pages that belong together form a family, and each page of a family shows the others as a strip of tabs.

In scheduled-session chat transcripts (including archives), user messages of at least 1,000 Unicode code points have a manual disclosure named for the job recorded in the session metadata, or “Scheduled message” when no name is recorded. They start fully visible: click the header, or focus it and press Enter or Space, to collapse or expand the message. The choice is retained for recently toggled, identified messages while the page remains open. This is a display-only control, not a claim that the message was generated by a job; existing rows do not record that provenance. Ordinary interactive chat is unchanged, and no prompts, stored messages or job results are modified.

- A chat takes files: text, Markdown, CSV, JSON, PDF, PNG, JPEG and WebP. Work handed to another agent shows as a card.
- Home opens with headline figures, the ticket activity chart and the live architecture diagram.
- Tickets is the one work page: the activity chart first, then views by kind, and proposals are decided there.
- Architecture draws the live diagram from `GET /flow`; a box opens with its own figures, read from `GET /flow/node/{id}`.
- How memory works (Operations, How she works) draws the way of a memory by the same rules, from `GET /memory-flow`: sources, processing, stores, reading and who uses it. A new kind of memory, store or job appears by itself. Home shows it too.
- Soul and identity (Operations, How she works) draws from `GET /identity-flow` which files, guidance and additions each agent gets, what comes back, and the hard rules held by code.
- Agents is one page with tabs, and Models is one page with tabs.
- Patterns ranks what recurs in her tickets, job runs, tool calls and memories, read from its own store. Performance shows each run of her review jobs.

**Built, and switched off until a maintenance window.**

- Deferred loading of tools and reference sections (`aria_engine/deferred.py`): off unless `ARIA_DEFERRED_LOADING` is set.
- Reading goals and proposals from ticket rows: the setting `GOALS_READ_FROM_TICKETS` is unset. Today a goal is written to both stores and read from the goal table.
- A history of the files of her workspace: it needs the git program in the API image and the setting `ARIA_WORKSPACE_GIT_DIR`. Until then the tool answers that history is not available.
- Front-end libraries served by the dashboard itself (`src/web/static/vendor/`): the pages still load them from public CDNs.

## Quick Start

The steps are on one page, [docs/operations/quickstart.md](docs/operations/quickstart.md), and this is their summary. You need Docker with Compose v2, `git`, `make`, `bash` and a key for a provider enabled in [`aria_models/models.yaml`](aria_models/models.yaml). From the root of a clone:

1. `make check-env` writes `stacks/brain/.env` from `stacks/brain/.env.example`, with a generated value for each secret and the default ports. It does nothing when the file exists.
2. Set the provider key named by `aria_models/models.yaml` and `stacks/brain/.env.example`.
3. `make doctor` checks the file. `make up` builds the images of this repository, downloads the others and starts the services. `make ps` lists them with their state.
4. The API answers at `http://localhost:8000/health`, and the chat is at `http://localhost:5050/chat/`.

She then starts working on her own: the first work cycle runs 15 minutes after the engine starts, and each cycle spends requests. Semantic memory needs the embedding model on the host: [docs/operations/host-services.md](docs/operations/host-services.md). Monitoring, tracing and the Tor proxy are optional profiles of the compose file and do not start by default. `make down` removes the containers and keeps the volumes. Read the next section before you start.

## What it needs, what it costs, where your data goes

**Memory.** The memory limits of the services that start by default add up to about 5.9 GiB, and the headless browser has no limit. The limits are the `*_MEM_LIMIT` settings of `stacks/brain/.env.example` and the values written in `stacks/brain/docker-compose.yml`. A limit is a ceiling, not a need: a container VM of 8 GiB holds every limit and leaves room for the browser, while the 2 GiB default of some container runtimes is too small. The optional profiles and the model servers on the host (Ollama, MLX) come on top.

**Disk.** The six pinned images are about 2 GB to download (compressed, arm64, read from the registries on 2026-12-18) and several times that on disk. The services of this repository are built on the machine as further images. Keep 15 GB free for images; that figure is an estimate. The database volume, `aria_memories/` and the backups grow with use.

**Requests and cost.** Reasoning runs on free models of one provider, OpenRouter, and a free model costs nothing per request. What the provider limits is the number of free-model requests per account and UTC day: 50 for an account that has bought fewer than 10 credits, 1,000 once it has bought 10, and 20 a minute in both cases ([provider FAQ](https://openrouter.ai/docs/faq), read on 2026-12-18). Her scheduled work is sized for the 1,000; 50 are spent within a few work cycles. No file of this repository holds the limit: the engine reads it from the provider and shares it out as the `allowance:` block of `aria_models/models.yaml` says ([how it works](docs/operations/configuration.md#api-keys)). A paid model is called only when it is chosen by name and its own key is set.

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

## Where things are

Every document is on one map, each with the question it answers: [docs/index.md](docs/index.md).

| Path | What it holds |
|---|---|
| [`docs/`](docs/) | The map; [`docs/operations/`](docs/operations/) (run, deploy, back up, restore); [`docs/reference/`](docs/reference/) (generated: routes, tools, jobs, models, tables); [`docs/decisions/`](docs/decisions/README.md) (what the owner decided) |
| [`aria_mind/`](aria_mind/) | Her own files: what each agent is told ([`AGENTS.md`](aria_mind/AGENTS.md) says which agent loads which file), the scheduled jobs (`cron_jobs.yaml`), her soul and identity, and [`CHANGES.md`](aria_mind/CHANGES.md), what each deploy changed for her |
| [`aria_engine/`](aria_engine/) | The engine: chat, scheduler, sessions, tool execution, allowance, guards; the ticket catalog and executor in `aria_engine/tickets/` |
| [`aria_skills/`](aria_skills/) | One folder for each skill: `skill.json`, the code, `SKILL.md`. How to write one: [`HOW_TO_ADD_A_SKILL.md`](aria_skills/HOW_TO_ADD_A_SKILL.md) |
| [`aria_agents/`](aria_agents/), [`aria_models/`](aria_models/) | Agent loading and orchestration; the model catalog [`models.yaml`](aria_models/models.yaml) and its loader |
| [`src/api/`](src/api/) | The API: [`routers/`](src/api/routers/), the ORM models in [`db/models.py`](src/api/db/models.py), the schema steps in `db/session.py` |
| [`src/web/`](src/web/) | The dashboard: `app.py` with the one registry of its menu, [`templates/`](src/web/templates/), `static/` |
| [`stacks/brain/`](stacks/brain/) | The stack: [`docker-compose.yml`](stacks/brain/docker-compose.yml), `.env.example`, the gateway and proxy configuration |
| [`tests/`](tests/), [`scripts/`](scripts/) | The tests; host scripts and the generators of the reference pages and the inventory |
| `aria_memories/` | The one place she writes: ticket results, letters, notes, logs. Git tracks little of it |

The rest of the layout is [STRUCTURE.md](STRUCTURE.md); the history is [CHANGELOG.md](CHANGELOG.md); the operator's commands are in `docs/OPERATOR_COMMANDS.md`.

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

**Licence.** Source Available License. Use for learning, teaching, academic research, personal non-commercial projects and portfolio demonstration is free. Commercial use needs a licence from the owner. [LICENSE](LICENSE) holds the terms and says how to ask.

**Status, 20 December 2026.** Aria is one operator's running system and is not yet offered for installation by others. If you run it, keep it on a machine and a network you trust, and publish none of its ports.
