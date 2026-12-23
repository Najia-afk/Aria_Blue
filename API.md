# Aria Blue ⚡️ — API & Dashboard

## API — FastAPI

Aria's backend is a FastAPI application with async SQLAlchemy 2.0 ORM, psycopg 3 driver, and Strawberry GraphQL.

The API is the **sole database gateway** — all skills and agents access data through it, never directly.

### REST Routers

All routers live in `src/api/routers/`, one file per router: REST and WebSocket endpoints. The GraphQL schema is in `src/api/gql/`. Their numbers are not repeated here: the directory is the source. Every route, with its file and the key it asks for, is on the generated page [docs/reference/api.md](docs/reference/api.md).

**→ [`src/api/routers/`](src/api/routers/)**

Key endpoints:

| Prefix | Purpose |
|--------|---------|
| `/health`, `/status`, `/stats` | Liveness, readiness, service status |
| `/activities` | Activity log CRUD + stats |
| `/goals`, `/hourly-goals` | Goal tracking + micro-goals |
| `/working-memory` | Working memory CRUD, context ranking, checkpointing |
| `/data-health` | One row a day: rows per store and the retrieval canary (`GET` reads the newest rows, `POST /data-health/run` writes today's) |
| `/knowledge-graph` | Knowledge graph entities + relations |
| `/model-usage` | LLM usage metrics + cost tracking |
| `/security-events` | Security audit log + threat detection |
| `/agents/db` | Agent CRUD — create, update, enable/disable, delete, sync from AGENTS.md |
| `/models/db` | LLM model CRUD — create, update, delete, sync from models.yaml |
| `/models/available` | Active models for chat UI model selector |
| `/tickets` | Ticket core (S-221) — catalog at `/tickets/metadata`, tickets, criteria, links, runs, events, packet. List order defaults to rank and priority; `GET /tickets?sort=newest` orders by creation time, newest first. `parent_id` filters direct children by UUID or accessible human-readable ticket ID. Unknown or inaccessible non-UUID IDs return 422; UUID filtering, including nonexistent UUIDs, is unchanged. For isolated turns private children are filtered, and a private parent's human ID is inaccessible even though its UUID can still filter public children as before. |
| `/tickets/activity` | Tickets by day and state: what the activity chart of the Tickets page draws |
| `/flow`, `/flow/node/{id}` | The architecture as nodes and edges with the counts of a period, and the inside of one node: what the Architecture page draws |
| `/memory-flow`, `/memory-flow/node/{id}` | How memory works, in the same shape: sources, processing, stores, reading and who uses it, with counts and times only: what the How memory works page draws |
| `/analysis/patterns` | Pattern detection over tickets, job runs, tool calls and memories, and the store of its findings |
| `/engine/chat` | Engine chat sessions — create, message, export, history |
| `/engine/chat/sessions/{session_id}/attachments` | Files of a chat: upload, check, read, delete. Limits and types: `GET /engine/chat/attachments/capabilities` |
| `/engine/chat/delegations` | Work an agent hands on without waiting: queue, list, cancel. `GET /engine/chat/delegation-snapshot/{parent_session_id}` is what the cards of the chat page show |
| `/engine/actors` | External peers: principals (admin key), tasks, and the peer's own routes under `/engine/actors/peer`. See [the contract](docs/external-actor-contract.md) |
| `/engine/cron` | Cron job management — CRUD + trigger + history |
| `/engine/agents` | Engine agent state + performance metrics |
| `/engine/roundtable` | Multi-agent roundtable discussions + swarm decisions |
| `/artifacts` | File artifact CRUD in aria_memories/ (paths contained to that root; `memory/HEARTBEAT.md` is read-only) |
| `/source` | Read-only listing and reading of Aria's own source (`/source/tree`, `/source/file`), allowlisted roots |
| `/rpg/campaigns` | RPG campaign dashboard, sessions, knowledge graph |

Full interactive docs are served at `/api/docs` (Swagger) when the stack is running.

Three answers to know:

- **409** from a chat: the session is still answering, or work it handed on is not finished. Try again later.
- **403** on a roundtable, a swarm or a message into a kept session: the caller is a private chat.
- `GET /analysis/sentiment/history` and the cache analytics of the memories show a caller only the rows of the classes it may read.

### Files in a chat

A file belongs to its session and is stored under `aria_memories/.chat_attachments`; it goes when the session is finally deleted. A message takes at most 5 files of 10 MB each and 20 MB together; a PDF may have 50 pages. Text is read on the machine, scanned pages by a local OCR. Nothing is sent to a model before you press Send. An image needs a model that reads images. The numbers are `chat_attachments` in `aria_models/workspace.yaml`.

### GraphQL

Strawberry GraphQL schema at `/graphql` — query activities, thoughts, memories, goals with filtering and pagination.

Source: `src/api/gql/`

### Security Middleware

- Per-IP rate limiting
- Prompt injection scanning
- SQL/XSS/path traversal detection
- Security headers on all responses

Source: `src/api/security_middleware.py`

### Database ORM

SQLAlchemy 2.0 async models and session management:

- Models: `src/api/db/models.py` — the ORM models of two schemas (`aria_data`, `aria_engine`)
- Session: `src/api/db/session.py` — auto-creates both schemas on startup
- Documentation: the generated page [docs/reference/data-model.md](docs/reference/data-model.md) lists every table, what writes it and what removes its rows; `src/api/db/MODELS.md` is a page of February 2026
- Schema changes: there is no migration directory; `ensure_schema()` in `src/api/db/session.py` creates missing tables, columns and indexes at API start. Each step runs once: it gets a number and a line in `aria_engine.schema_steps`, and a step with a line is not run again (`GET /health/db` shows `schema_bootstrap.steps`, the steps run by the last start, and `recorded`). A long or destructive change is never a step of the start: it is an operator command with a dry run

---

## Dashboard — Flask + Chart.js

A Flask application with Jinja2 templates and Chart.js charts. It shows what the API answers.

The Flask app includes a reverse proxy for seamless `/api/*` forwarding.

### Source

- App: `src/web/app.py`
- Templates: `src/web/templates/`
- Menu: the registry `NAVIGATION` in `src/web/app.py`, the one list of pages; the header of every page is drawn from it
- Static assets: `src/web/static/`

### Pages

The header shows Home, Chat and five menus. Pages that belong together form a family: the header shows a family as one entry, and each of its pages shows the others as a strip of tabs. As of version 4.1:

| Menu | Families and pages |
|---|---|
| Home | Headline figures, the ticket activity chart, the three live diagrams |
| Chat | The chat with Aria and the list of sessions |
| Memory | Search; Browse (Memories, Semantic, Working, By class, Library, Records, Activities, Thoughts, Directions); Graphs (Knowledge graph, Memory graph, Embedding clusters, Timeline); Health (Memory health, Review queue, Consolidation, Memory cache, Knowledge graph queries) |
| Work | Results to read; Tickets (Tickets, Sprint board, Proposals); Insights (Lessons, Patterns, Sentiment); Creative Pulse; Social (Social, Sources, Roundtable, RPG) |
| Agents | Agents; Models; Sessions; Focus profiles; Skills (Health, Graph, Stats) |
| Operations | How she works (Architecture, How memory works, Soul and identity); Schedule (Cron jobs, Allowance and failed jobs); Health (System health, Heartbeat, Self-reviews); API docs |
| Settings | Security; Soul & Identity |

Tickets is the one work page. Agents is one page with tabs, and so is Models. The Operations Hub and the Services page were folded in on 19 December 2026: `/operations` leads to Home and `/services` to the Architecture page.

The memory graph selects up to the requested limit **per store**, with thoughts and lessons capped at 100 each. Its `stats.store_samples` gives the selected count, limit and whether more rows were available for each included store; counts are before page filters. Working memory excludes expired rows when the graph is generated, and the graph can be cached for 60 seconds. Lines are generated category/source associations with capped spokes, not verified relationships. The skill graph is separate.

---

## Related

- [ARCHITECTURE.md](ARCHITECTURE.md) — System design and data flow
- [AUDIT_REPORT.md](docs/archive/AUDIT_REPORT.md) — Per-page web audit with API call analysis
- [docs/operations/services.md](docs/operations/services.md) — Services, images and ports
