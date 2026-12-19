# Architecture and standing decisions — as of 2026-12-18

One page for everyone who reviews or implements Sprint 12 tickets. It states what runs today, what
Najia decided today, and what follows. Where a decision is not yet true in the code, the ticket that
makes it true is named. Sources: the reviews in [reviews/](reviews/) and the code at `9674b01`.

## What runs

- **One host is the whole harness.** A Mac Mini (16 GiB) runs everything: the Compose stack
  (`stacks/brain/docker-compose.yml`, 17 services declared, 11 running), the launchd jobs (backups at
  03:15 and 04:00, host statistics, local model servers) and the developer sessions.
- **Running containers:** `aria-db` (PostgreSQL 17 with pgvector), `aria-api` (FastAPI; it also hosts the
  chat engine, the tool registry and the model gateway), `aria-engine` (scheduler), `aria-brain`
  (heartbeat and consolidation loop), `aria-web` (Flask dashboard), `litellm` (model proxy), `traefik`,
  `aria-browser`, `aria-sandbox` with `sandbox-egress`, `docker-socket-proxy`.
- **Agents:** `aria` (orchestrator), `devops`, `analyst`, `creator`, `memory`, and the isolated
  `publisher`; further conversational and role-play agents are declared in `aria_mind/AGENTS.md`.
- **Five layers:** Database ↔ SQLAlchemy ORM (`src/api/db/models.py`) ↔ FastAPI (`src/api/routers`) ↔
  `api_client` over httpx (`aria_skills/api_client`) ↔ skills (`aria_skills/*`, tools declared in
  `skill.json`, named `skill__tool`) ↔ agents and mind (`aria_mind`, `aria_agents`, `aria_engine`).
- **Schema changes** are applied at API start by `ensure_schema()` (`src/api/db/session.py`): tables
  from the ORM, added columns from the `_column_migrations` list, indexes by `CREATE INDEX IF NOT EXISTS`.

## Decision 0 — Aria is autonomous, first

Najia, 2026-12-18: "Aria is autonomous and should stay [so]: first, 0. Then after, we do tools for her."
"I asked for improvement and more options for Aria."

Everything below is read through this. What it means for every ticket:

- **Additive.** A new tool arrives beside what she has. Nothing she uses is withdrawn by a ticket; an old
  tool is retired only when her own usage shows she has moved on, or she says so. To save cost, a tool or
  a document is kept reachable on demand rather than removed.
- **Inform, do not veto.** Her judgment of her own work stands. The server offers verification as a
  service and reports the result to her before a close is final. Two marks are recorded: met according
  to Aria, verified by a check.
- **She runs her loop.** She decides what to do in each cycle. An executor runs the assignments she
  queues; it never chooses work for her.
- **An allowance she manages, not caps on her.** The provider's limit is a fact. Two reserves are
  protected: Najia can always talk to her, and the jobs Najia asked for can run. The rest is hers,
  refilled through the day and visible to her.
- **Her blocked initiatives become legitimate tools**: her own schedule, patches she can test, a
  verification service (her own idea), a channel to the operator.
- **The gates decided in December stay as they are**: consent for high-impact actions, review of
  proposals, resuming on-hold goals, operator-controlled files, no unverified "deployed" claim in public
  posts. They concern authority over the running system and the operator's name, not her judgment.
  No new veto is added on top of them.

## Standing decisions

The six hard constraints of the sprint prompt stay: five layers; secrets only in `.env`; `models.yaml`
is the single source for models; Docker Compose first; Aria writes only under `aria_memories/`; soul and
identity files are not modified. Added on 2026-12-18:

| # | Decision | State today | Made true by |
|---|---|---|---|
| 7 | Open source and free, licences that allow commercial use | Three components conflict: the browser image (SSPL or commercial), a proprietary package inside the proxy image, Docker Desktop (paid business terms) | S-212, S-210, S-215, S-213 |
| 8 | Modular, one source of truth, nothing hardcoded | 20 live inconsistencies (review 11) | Track 11, and each new module |
| 9 | Every store states its retention and clean-up | No store expires anything | S-178 and each new table |
| 10 | **Every model call goes through the LiteLLM proxy.** It is the mandatory gateway for logging, routing and key custody | Embeddings and sentiment go through it; reasoning calls bypass it (`aria_engine/llm_gateway.py` calls the provider with the SDK) while `models.yaml` says `routing.bypass: false` | S-210, with S-251 and S-252 first |
| 11 | **Aria's gateway stays the policy layer** in front of the proxy: fallback chain, quota cooldown, circuit breaker, tool-call repair, all driven by `models.yaml`. Retries and fallbacks are switched off in the proxy so each failure costs one request | Policy exists in the gateway; the proxy has its own retry settings | S-210 |
| 12 | **Reasoning runs on the free OpenRouter tier today**: 1,000 requests per UTC day, shared by all agents | Demand is about 1,700 a day | S-147, S-146, track 2 |
| 13 | **Small local work stays local, on Metal: embeddings and sentiment.** The local model server is kept | Sentiment uses a 4B MLX model that stays loaded (2.6 to 3.4 GiB); embeddings are served by Ollama | S-241 (right-size, keep local); S-242 is changed from "stop the server" to "choose the smallest adequate local model and its load policy" |
| 14 | **Providers are pluggable.** A further inference provider is added by one catalog entry and one proxy entry; no code names a provider | The catalog already works this way for three providers | S-251, S-252, S-253 keep it true |
| 15 | **The tool protocol is Aria's own**: manifests, registry, `api_client`. It is not replaced by MCP. A purpose-built route plus one tool is preferred to a new skill. What is sent on each call stays small; what exists is not withdrawn (rule 0) | 315 tools from 45 manifests; the orchestrator is offered 200 on every call | S-271, S-225, S-238; S-239 (an MCP facade for outside assistants) is optional and last |
| 16 | **Tickets are a tool for Aria, inside the five layers**, not an external tracker and not a harness: she owns the board, the criteria, the order and the close | Goals without history, assignee or evidence | Tracks 2 and 12 |
| 17 | **This is production.** A saved file is live at the next restart; deploy by named restart, never a bare `docker compose up -d`, never while a job is running, never test containers beside production; nightly backups are verified on the NAS before anything that deletes | In force since Sprint 11 | Every ticket |

## What follows for the order of work

0. Every ticket states what it changes for Aria and passes the autonomy check (S-270) before it is
   implemented.
1. Nothing that adds requests ships before the request budget (S-147) and honest counting (S-166).
2. Nothing that adds a table or column ships without its retention rule (decision 9).
3. The model path is unified in this order: generator and catalog readers (S-251, S-252, S-253), then
   the gateway through the proxy behind the existing `routing.bypass` key (S-210), then the proxy
   upgrade in a window.
4. Identity before attribution: the API must know which agent and session is calling (S-220) before
   tickets, provenance on memories or per-agent recall can be trusted.
5. Locks and one inventory (S-202, S-213) before any upgrade.
