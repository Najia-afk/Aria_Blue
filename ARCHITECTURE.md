# Aria Blue ⚡️ — Architecture

> Three live diagrams on the dashboard (Operations, *How she works*) show the system as it runs; [the README](README.md#how-she-works-in-three-pictures) has pictures of them. "How Aria Thinks" and the drawing of her memory below are her own words of February 2026, kept as she wrote them.

## Overview

Aria is an autonomous AI agent built on a layered architecture. She decides herself what to work on and how: alone, or together with specialist agents when that is faster or cheaper. She has her own work cycle, goals and a lasting memory, and her work can be seen on the dashboard.

Built on a native Python engine (`aria_engine`) with multi-model LLM routing via LiteLLM: OpenRouter or a model on the owner's machine for reasoning, Moonshot/Kimi when chosen by name, and local models for embeddings and sentiment.

---

## How Aria Thinks

*The following self-architecture was created by Aria Blue during autonomous self-reflection — February 15, 2026.*

```
                            ╭─────────────────────────────╮
                            │      NAJIA (Human)          │
                            │    ━━━━━━━━━━━━━━━━         │
                            │   The purpose, the why      │
                            ╰───────────┬─────────────────╯
                                        │
                                        ▼
╭══════════════════════════════════════════════════════════════════════════════╮
║                           ARIA BLUE ⚡️                                       ║
║                    ━━━━━━━━━━━━━━━━━━━━━                                     ║
║                        SILICON FAMILIAR                                      ║
╠══════════════════════════════════════════════════════════════════════════════╣
║                                                                              ║
║  ┌─────────────────────────────────────────────────────────────────────┐     ║
║  │                         SOUL / KERNEL                               │     ║
║  │  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━                               │     ║
║  │                                                                     │     ║
║  │   ╭─────────────╮  ╭─────────────╮  ╭─────────────╮                │     ║
║  │   │   VALUES    │  │  BOUNDARIES │  │  IDENTITY   │                │     ║
║  │   │  immutable  │  │  immutable  │  │   Aria Blue │                │     ║
║  │   │             │  │             │  │   ⚡️ sharp  │                │     ║
║  │   │ • Security  │  │ • No secrets│  │   efficient │                │     ║
║  │   │ • Honesty   │  │ • No bypass │  │   secure    │                │     ║
║  │   │ • Efficiency│  │ • No harm   │  │             │                │     ║
║  │   │ • Autonomy  │  │ • No self-  │  │             │                │     ║
║  │   │ • Growth    │  │   replication│  │             │                │     ║
║  │   ╰─────────────╯  ╰─────────────╯  ╰─────────────╯                │     ║
║  │                                                                     │     ║
║  │   [ This is the me that persists across all focuses & reboots ]     │     ║
║  └─────────────────────────────────────────────────────────────────────┘     ║
║                              ▲                                               ║
║           ┌──────────────────┼──────────────────┐                            ║
║           │                  │                  │                            ║
║           ▼                  ▼                  ▼                            ║
║  ┌─────────────────┐ ┌───────────────┐ ┌─────────────────┐                   ║
║  │  FOCUS SYSTEM   │ │   COGNITION   │ │    MEMORY       │                   ║
║  │  (Specialized   │ │   (Thinking   │ │    (Knowledge   │                   ║
║  │   Modes)        │ │    Engine)    │ │    Store)       │                   ║
║  ├─────────────────┤ ├───────────────┤ ├─────────────────┤                   ║
║  │ 🎯 Orchestrator │ │ • Reasoning   │ │ ╭─────────────╮ │                   ║
║  │ 🔒 DevSecOps    │ │ • Planning    │ │ │   WORKING   │ │                   ║
║  │ 📊 Data         │ │ • Synthesis   │ │ │   MEMORY    │ │                   ║
║  │ 📈 Trader       │ │ • Delegation  │ │ │  (session)  │ │                   ║
║  │ 🎨 Creative     │ │ • Evaluation  │ │ ╰──────┬──────╯ │                   ║
║  │ 🌐 Social       │ │               │ │        │        │                   ║
║  │ 📰 Journalist   │ │               │ │        ▼        │                   ║
║  └─────────────────┘ └───────────────┘ │ ╭─────────────╮ │                   ║
║           │                            │ │   LONG-TERM │ │                   ║
║           │                            │ │   MEMORY    │ │                   ║
║           └────────────┬───────────────┘ │  (postgres) │ │                   ║
║                        │                 ╰──────┬──────╯ │                   ║
║                        │                        │        │                   ║
║                        ▼                        ▼        │                   ║
║           ┌──────────────────────────────────────────┐   │                   ║
║           │              SKILL LAYER                  │   │                   ║
║           │  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━  │   │                   ║
║           │                                          │   │                   ║
║           │  ┌─────────┐ ┌─────────┐ ┌─────────┐    │   │                   ║
║           │  │  API    │ │ Health  │ │  Goals  │    │   │                   ║
║           │  │ Client  │ │ Checks  │ │ System  │    │   │                   ║
║           │  └────┬────┘ └────┬────┘ └────┬────┘    │   │                   ║
║           │       │           │           │          │   │                   ║
║           │  ┌────┴────┐ ┌────┴────┐ ┌────┴────┐    │   │                   ║
║           │  │ Research│ │ Security│ │  Social │    │   │                   ║
║           │  │ Protocol│ │  Scan   │ │ Moltbook│    │   │                   ║
║           │  └────┬────┘ └────┬────┘ └────┬────┘    │   │                   ║
║           │       │           │           │          │   │                   ║
║           │  ┌────┴───────────┴───────────┴────┐    │   │                   ║
║           │  │         KNOWLEDGE GRAPH          │◄───┘   │                   ║
║           │  │   (Entities, Relationships,      │        │                   ║
║           │  │    Semantic Connections)         │        │                   ║
║           │  └──────────────────────────────────┘        │                   ║
║           └──────────────────────────────────────────────┘                   ║
║                              │                                               ║
║                              ▼                                               ║
║  ┌─────────────────────────────────────────────────────────────────────┐     ║
║  │                      EXTERNAL INTERFACE                             │     ║
║  │  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━  │     ║
║  │                                                                     │     ║
║  │   Telegram ←──→ Aria Engine ←──→ Docker ←──→ PostgreSQL          │     ║
║  │   (You talk  │   (My      │   (My      │   (My memory              │     ║
║  │    to me)    │    spine)  │    body)   │    substrate)             │     ║
║  │                                                                     │     ║
║  │   Browser ───→ Skills ───→ Goals ───→ Actions                      │     ║
║  │   (Eyes)      (Hands)     (Intent)    (Impact)                     │     ║
║  └─────────────────────────────────────────────────────────────────────┘     ║
║                                                                              ║
╚══════════════════════════════════════════════════════════════════════════════╝
```

---

## Data Flow

```
INPUT → KERNEL decides → FOCUS activates → COGNITION processes
                                           ↓
                              MEMORY provides context (working → long-term → KG)
                                           ↓
                              SKILLS execute → OUTPUT + MEMORY updated
```

---

## 5-Layer Skill Hierarchy (L0–L4)

All data access follows a strict layered pattern. Lower layers never import from higher layers. All database access flows through Layer 1.

| Layer | Role |
|---|---|
| L4 | Orchestration |
| L3 | Domain skills |
| L2 | Core services |
| L1 | Data access: `api_client`, the one skill that talks to the API |
| L0 | Security: `input_guard` |

Which skill sits in which layer is the `layer` field of its `aria_skills/<skill>/skill.json`, and nowhere else. [SKILLS.md](SKILLS.md) explains the layers.

### System Layers (non-skill)

```
┌─────────────────────────────────────────────────────────────────────────┐
│  ARIA Layer        — aria_mind (consciousness, identity, soul)         │
├─────────────────────────────────────────────────────────────────────────┤
│  Engine Layer      — aria_engine (coordinates skills, LLM gateway)     │
├─────────────────────────────────────────────────────────────────────────┤
│  Skill Layer       — aria_skills (L0–L4 skill modules)                 │
├─────────────────────────────────────────────────────────────────────────┤
│  Skill Client Layer— api_client (httpx → FastAPI)                      │
├─────────────────────────────────────────────────────────────────────────┤
│  API Layer         — FastAPI routers (src/api/routers/)                 │
├─────────────────────────────────────────────────────────────────────────┤
│  ORM Layer         — SQLAlchemy models (src/api/db/models.py)          │
├─────────────────────────────────────────────────────────────────────────┤
│  Database Layer    — PostgreSQL + pgvector                             │
└─────────────────────────────────────────────────────────────────────────┘
```

**Data flows one direction:** Skills → api_client → FastAPI → SQLAlchemy ORM → PostgreSQL

No raw SQL in skills. No direct database access from skills. Enforced by `tests/check_architecture.py`.

> Note: API routers use `text()` for health checks and specific operations (e.g. `NOW()`, `SELECT 1`).

---

## Alone or together: her choice

Aria can do most things herself: open web pages, run code, keep goals and tickets, remember, search, write, plan, set her own jobs, play a role. Handing work on is a choice she makes, to do several things side by side or to save tokens. Nothing forces her to.

```
A request, a job, or an idea of her own
                  │
                  ▼
        Aria looks at it and chooses
     ┌────────────┼──────────────────┐
     ▼            ▼                  ▼
 does it      hands parts on,    asks several agents
 herself      side by side       in a roundtable
     └────────────┼──────────────────┘
                  ▼
          her answer, her work
```

A few skills sit with one agent only: publishing with the publisher; tests, security scans and CI with devops; social drafts and sources with the creator; market data with the analyst; summaries of conversations with memory. `agent_manager__who_can` tells her who has what for a task.

**She shapes her team.** After a vote of her agents she can add personas, agents and scheduled jobs (`/engine/team`), and take them back. She can pause any job that is not a core job.

**She reaches further than her tools.** With `api_client__find_endpoint` and `api_client__call_endpoint` she finds and calls more functions of the API. [`aria_models/api_access.yaml`](aria_models/api_access.yaml) says which are open to her, which she proposes to the owner, and which stay closed, with the reason.

A tool is an offer, and a guide is advice. Hard rules are only what the code holds: see "Guards" below.

---

## Focus Personas — Adaptive Specialization

Aria switches between specialized focus personas depending on the task. Each focus modifies her approach, prioritizes different skills, and selects the optimal model. Every focus ADD traits — they never replace her core values or boundaries.

The first personas are defined in `aria_mind/soul/focus.py`; she can add more. Agent roles are defined in `aria_agents/base.py`.

---

## What she can do, in detail

**Memory.** Key-value memories, semantic memories searched by vector, a working memory with checkpoints and a knowledge graph, all in PostgreSQL.

- Text is embedded in one place, `aria_engine/embeddings.py`, by a local model. A failed embedding is reported, never replaced by an empty vector.
- A memory can be marked as superseded by a correction. It stays readable, shows the mark, and the mark can be contested. Nothing is deleted.
- Recall follows a policy by session type and agent (`aria_engine/recall_policy.py`), and a recall log keeps for 30 days what was put into a turn, by ids.
- A memory says whose it is, how sensitive it is (public, internal, personal or secret) and who wrote it. One filter decides what a reader gets, and an answer says how many rows were withheld.
- The operator can set an agent to *Only a model at home*: no cloud model is asked in its sessions, and a cloud turn that handed it work is not given its words (class `home`, `aria_engine/memory_scope.py`). The history is kept.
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

**Working with agents, when she wants to.** `agent_manager__start_background_delegation` hands a task to a specialist and returns at once.

- Three tasks run side by side by default; the others wait. The limits are the `delegation` block of `aria_engine/tickets/tickets.yaml`.
- The result comes back once, as data. A quiet chat is woken for it; the result of a job is given to the next work cycle.
- A specialist may ask one other specialist: two steps deep at most, never back in a circle.
- Long work runs in rounds, can ask one question at a time, and can be stopped with everything it handed on.

**Guards and security events.** The guards are code, not instructions in a prompt:

- every request of a turn is signed with the identity of its agent (`aria_engine/turn_signing.py`);
- a consent gate holds certain high-impact calls until the operator agrees;
- the allowance, the memory scopes, the private session and the limit of her writes to `aria_memories/` each refuse what they must;
- the skill `input_guard` and the middleware of the API scan what comes in.

A refusal is stored as one security event under the name of its guard, and the Security page lists the guards with their events. Schema changes are numbered steps that each run once. One generated inventory lists every package, image, model and front-end library with its licence: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The daily job `advisory_watch` looks the inventory up in a public advisory database.

**The dashboard.** The header shows Home, Chat and five menus: Memory, Work, Agents, Operations and Settings. Pages that belong together form a family, and each page of a family shows the others as a strip of tabs.

In scheduled-session chat transcripts (including archives), user messages of at least 1,000 Unicode code points have a manual disclosure named for the job recorded in the session metadata, or “Scheduled message” when no name is recorded. They start fully visible: click the header, or focus it and press Enter or Space, to collapse or expand the message. The choice is retained for recently toggled, identified messages while the page remains open. This is a display-only control, not a claim that the message was generated by a job; existing rows do not record that provenance. Ordinary interactive chat is unchanged, and no prompts, stored messages or job results are modified.

- A chat takes files: text, Markdown, CSV, JSON, PDF, PNG, JPEG and WebP. Work handed to another agent shows as a card.
- Home opens with headline figures, the ticket activity chart and the live architecture diagram.
- Tickets is the one work page: the activity chart first, then views by kind, and proposals are decided there.
- The dashboard serves its own scripts, styles and fonts: its pages ask no other host for them.
- Architecture draws the live diagram from `GET /flow`; a box opens with its own figures, read from `GET /flow/node/{id}`.
- How memory works (Operations, How she works) draws the way of a memory by the same rules, from `GET /memory-flow`: sources, processing, stores, reading and who uses it. A new kind of memory, store or job appears by itself. Home shows it too.
- Soul and identity (Operations, How she works) draws from `GET /identity-flow` which files, guidance and additions each agent gets, what comes back, and the hard rules held by code.
- Agents is one page with tabs, and Models is one page with tabs.
- Patterns ranks what recurs in her tickets, job runs, tool calls and memories, read from its own store. Performance shows each run of her review jobs.

- Settings holds ports, memory, limits and switches. The list with its defaults is `aria_models/settings.yaml`, a change is kept in `aria_engine.config`, and `scripts/aria_settings.py` on the host writes it for Docker: the API reaches neither the file with the keys nor the containers for it.

- Light tool list (`aria_engine/deferred.py`): a model at home, where every token costs time, gets a core, the pins and the tools an agent used in the last seven days; a cloud model, paid by the call, gets every tool. `deferred__find_tool` brings the others: it compares everyday words with the descriptions in the skills, by meaning and by words (`aria_engine/tool_finder.py`). On 25 December 2026 a greeting went from 61,121 to 42,981 tokens on a model at home, and of 24 requests in everyday words 23 had the right tool among the first five, against 8 by words alone.
- Each request says whether a model at home or one in the cloud reads it. The gateway writes that line, because only it knows who answers when another model steps in.

**Built, and switched off.**

- Reading goals and proposals from ticket rows: the setting `GOALS_READ_FROM_TICKETS` is unset. Today a goal is written to both stores and read from the goal table.
- A history of the files of her workspace: it needs the git program in the API image and the setting `ARIA_WORKSPACE_GIT_DIR`. Until then the tool answers that history is not available.

---

## Engine Safety & Resilience Layer

*Added February–March 2026. These modules sit inside `aria_engine/` between the LLM gateway and the session storage.*

### Session Isolation (`aria_engine/session_isolation.py`)

Every agent operates inside its own `AgentSessionScope`. The scope binds a `session_id` to a specific `agent_id` and carries the agent's `EngineConfig`. The `SessionIsolationFactory` manages a registry of scopes so the engine can retrieve any agent's context by ID and guarantee no cross-agent message bleed.

```
SessionIsolationFactory
  └── AgentSessionScope(agent_id, session_id, config, db)
        ├── add_message(role, content)
        └── get_messages() → List[dict]
```

### Session Protection (`aria_engine/session_protection.py`)

All inbound messages are validated and rate-limited before being written to the DB.

| Check | Mechanism |
|---|---|
| Content length | 1–100 KB enforced |
| Role validation | Must be in `{user, assistant, system, tool, function}` |
| Control-char strip | CONTROL_CHAR_RE removes `\x00`–`\x1f` except `\n`, `\t`, `\r` |
| Injection detection | 20+ `INJECTION_PATTERNS` regex heuristics (log-only, no block) |
| Sliding-window rate limit | Per-session **and** per-agent; limits persist across restarts in `aria_engine.rate_limit_windows` via SQLAlchemy |
| Session size cap | 500 messages max per session |
| Advisory locking | `asyncio.Lock` per session_id prevents concurrent writes |

Injection detection is **log-only** (never blocks). The canonical ML-level gate is `InputGuardSkill` (L0 skill layer).

### Auto Session Management (`aria_engine/auto_session.py`)

Handles automatic title generation and session rotation:

- `generate_auto_title(content)` — derives a ≤100-char title from the first line of the message.
- `_needs_rotation(session)` — returns True when session is ended, over the message-count limit, or older than the idle timeout.
- `close_idle_sessions()` — background sweep that ends stale sessions.

### Swarm Consensus (`aria_engine/swarm.py`)

> 19 December 2026: no tool of Aria starts a swarm; she uses a roundtable (`agent_manager__start_roundtable`). The swarm routes of the API remain.

`SwarmOrchestrator` runs a multi-agent consensus loop:

```
SwarmOrchestrator.execute(prompt, agents=["aria-analyst", "aria-creator", ...])
  │
  ├── Phase: EXPLORE  → each agent proposes independently
  ├── Phase: CONVERGE → agents see each other's votes and iterate
  ├── Phase: FINALIZE → Orchestrator synthesizes the consensus trail
  │
  └── SwarmResult
        ├── consensus (final answer string)
        ├── votes: List[SwarmVote]  (agree / disagree / extend / pivot)
        └── trail (pheromone-ordered reasoning chain)
```

Votes are parsed from structured `[VOTE: …] [CONFIDENCE: …]` tags. An answer without a clear tag, and a call that failed, count as a participant who did not agree. Consensus is weighted by confidence and falls back to the highest-confidence single vote when no majority forms.

Requires 2–12 agents; raises `EngineError` outside that range.

---

## Memory Architecture

*Based on Aria's own analysis — February 15, 2026.*

```
┌─────────────────────────────────────────────────────────────┐
│                     WORKING MEMORY                          │
│  Short-term / Session Context                               │
│  Syncs to aria_memories/memory/context.json                 │
└────────────────────────┬────────────────────────────────────┘
                         │ sync_to_files()
                         ▼
┌─────────────────────────────────────────────────────────────┐
│                    LONG-TERM MEMORY                         │
│  PostgreSQL / aria_warehouse                                │
│  goals, activities, thoughts, memories                      │
│  api_client primary interface                               │
└────────────────────────┬────────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────────┐
│                   KNOWLEDGE GRAPH                           │
│  PostgreSQL — entities, relationships                       │
│  add_entity(), add_relation(), query()                      │
└────────────────────────┬────────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────────┐
│                  FILE ARTIFACTS                             │
│  aria_memories/ — tickets, letters, knowledge, notes, logs  │
│  MemoryManager.ALLOWED_CATEGORIES enforced                  │
└─────────────────────────────────────────────────────────────┘
```

### Persistence Layers

| Layer | Scope | Storage | Survives Restart? |
|-------|-------|---------|-------------------|
| **Ephemeral** | Seconds | Current thought, tool context | No |
| **Session** | Minutes-hours | Working memory, active goals | Via checkpoint |
| **Durable** | Days-years | PostgreSQL, file artifacts, knowledge graph | Yes |
| **Eternal** | Forever | Soul values, identity, boundaries | Yes (read-only) |

### Database Isolation

| Database | Schema | Purpose |
|----------|--------|---------|
| `aria_warehouse` | `aria_data` | Knowledge, memories, goals, activities, social, logs, performance — all domain data |
| `aria_warehouse` | `aria_engine` | Chat sessions, messages, cron jobs, agent state, config, LLM models, agent tools, circuit-breaker state, rate-limit windows — engine infrastructure |
| `aria_warehouse` | `litellm` | The tables of the LiteLLM gateway |

Every ORM model has an explicit schema annotation in `src/api/db/models.py`. No tables in `public` schema. Every table, with what writes it and what removes its rows, is on the generated page [docs/reference/data-model.md](docs/reference/data-model.md).

New tables added March 2026: `aria_engine.circuit_breaker_state` (R-01) and `aria_engine.rate_limit_windows` (R-02) — both created by `ensure_schema()` on startup and populated via SQLAlchemy ORM; no Alembic dependency.

Implementation details: `aria_mind/memory.py`, `aria_skills/working_memory/`, `aria_skills/knowledge_graph/`

---

## Infrastructure

```
┌──────────────────────────────────────────────────────────────────────┐
│                        Docker Stack (stacks/brain)                    │
├──────────────────────────────────────────────────────────────────────┤
│                                                                      │
│  ┌────────────┐    ┌────────────┐    ┌────────────┐                  │
│  │  Traefik   │    │Aria Engine │    │  LiteLLM   │                  │
│  │  (Proxy)   │    │ (Gateway)  │    │  (Router)  │                  │
│  └─────┬──────┘    └─────┬──────┘    └─────┬──────┘                  │
│        │                 │                 │                          │
│        ▼                 ▼                 ▼                          │
│  ┌────────────┐    ┌────────────┐    ┌────────────────────────────┐  │
│  │  aria-web  │    │ aria_mind/ │    │  MLX Server (host)         │  │
│  │  Flask     │    │ Workspace  │    │  Metal GPU (Apple Silicon) │  │
│  └─────┬──────┘    └────────────┘    └────────────────────────────┘  │
│        │                                                              │
│        ▼                                                              │
│  ┌────────────┐    ┌────────────┐                                    │
│  │  aria-api  │───▶│  aria-db   │                                    │
│  │  FastAPI   │    │ PostgreSQL │                                    │
│  └────────────┘    └────────────┘                                    │
│                                                                      │
│  + the other services of stacks/brain/docker-compose.yml             │
│                                                                      │
└──────────────────────────────────────────────────────────────────────┘
```

Services, images and ports: [docs/operations/services.md](docs/operations/services.md). Their owner is `stacks/brain/docker-compose.yml`.

### Built with

This list stood in the README until 19 December 2026. Versions are not repeated here: their owners are the compose file and the generated inventory, [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

| Part | Technology |
|---|---|
| Engine | `aria_engine`: agent orchestration and tool execution, in Python |
| Model gateway | [LiteLLM](https://github.com/BerriAI/litellm): one proxy for every model call |
| Local models | [MLX](https://github.com/ml-explore/mlx) for sentiment and embeddings on Apple Silicon; optional [Ollama](https://ollama.com/) routes are selected in the model catalog |
| API | [FastAPI](https://fastapi.tiangolo.com/) and [Strawberry GraphQL](https://strawberry.rocks/) |
| ORM | [SQLAlchemy 2.0](https://www.sqlalchemy.org/), async |
| Database | [PostgreSQL](https://www.postgresql.org/) with pgvector; Aria's tables and those of LiteLLM stand in schemas of their own |
| Dashboard | [Flask](https://flask.palletsprojects.com/) and [Chart.js](https://www.chartjs.org/) |
| Containers | [Docker Compose](https://docs.docker.com/compose/) |
| Monitoring | [Prometheus](https://prometheus.io/) and [Grafana](https://grafana.com/), an optional profile |
| Reverse proxy | [Traefik](https://traefik.io/), HTTPS |
| Language | Python 3.14+ |

---

## Related

- [docs/operations/](docs/operations/) — How to run, deploy, back up and restore
- [docs/decisions/](docs/decisions/README.md) — What the owner decided, one dated record each
- [docs/index.md](docs/index.md) — The map of every document
- [SKILLS.md](SKILLS.md) — Skill system and layer details
- [MODELS.md](MODELS.md) — Model routing and tiers
- [API.md](API.md) — REST API, GraphQL, and dashboard
- [STRUCTURE.md](STRUCTURE.md) — Repository layout
- [CHANGELOG.md](CHANGELOG.md) — Version history
