# Data and graph architecture review — 21 December 2026

Reviewer: Data Architect. Source revision: `65fdf8afb4efc86a7421171a948b5bfc0ae9f80f`.
This is a scoped, static review, not a production-state assessment. The complete assigned
`prompts/ARIA_P0_ARCHITECTURE_REVIEW_COMPLETE.md` and the four requested sprint modules were
read; their historical counts and diagrams are not treated as current evidence. `ARCHITECTURE.md`
and the superseded `src/api/db/MODELS.md` were also read; relevant generated data-model sections
were checked against code. No Aria chat, live database, production, model or API calls were made.

## Health and contracts

| Area | Grade | GOOD | BAD / RISKS |
|---|---|---|---|
| Database and ORM | B− | Explicit schemas; relation FKs cascade (`src/api/db/models.py:252-285,298-328`); archive has a trigram content index (`src/api/db/models.py:1694-1700`); connection pools have pre-ping and timeouts (`src/api/db/session.py:55-82`). | Startup schema and historical migrations need operator-aware evolution, not a casual destructive rebuild (`src/api/db/session.py:103-145`). Actual DB indexes and query plans were not inspected. |
| Organic KG | C | API resolves UUIDs, names, and auto-creates; BFS batches each level (`src/api/routers/knowledge.py:38-96,633-753`); graph edges have FK integrity. | Cache cross-contamination and invalidation below can return wrong/stale answers; names are not unique and resolution uses `limit(1)` (`src/api/routers/knowledge.py:56-73`; `src/api/db/models.py:252-269`). Identity is ambiguous, not proof of existing bad rows. |
| Skill graph | C− | Separate tables protect organic knowledge; unique `(name,type)`, FK cascades and transaction-scoped rebuild (`src/api/db/models.py:294-339`; `src/api/graph_sync.py:99-104`). API offers traversal/search (`src/api/routers/knowledge.py:166-205,391-465,476-515`). | Missing dependency edges in current source manifests; rebuild changes UUIDs (`src/api/graph_sync.py:73-77,193-198`). Stable references across sync are not a supported assumption. |
| RPG graph | C+ | Campaign view returns UUID nodes and directed edges, with bounded depth (`src/api/routers/rpg.py:303-313,343-369`). Existing campaigns are not replaced. | Seed is selected by title/name and can fall back to a partial match (`src/api/routers/rpg.py:315-340`); BFS does per-node and per-neighbor queries (`src/api/routers/rpg.py:374-422`). Cross-campaign identity collisions and performance are risks, not observed live incidents. |
| Memory and actors, scoped | B− | Sessions and semantic memories have owner, sensitivity and provenance; inherited session scope and original session ID survive archive seeding (`src/api/db/models.py:920-945,1538-1599`; `src/api/routers/analysis.py:590-610`). Embedding searches filter by current space (`src/api/routers/memories.py:536,594`; catalog `aria_models/models.yaml:185`). | An author field is not a general actor/participant identity: session `agent_id`, message `role` and nullable `agent_id` are different concepts (`src/api/db/models.py:1543-1549,1583-1586`). KG models have no dedicated source/actor/scope fields (`src/api/db/models.py:252-282`). External actors need an additive, explicit provenance design, not a reinterpretation of Aria or existing roles. |
| Architecture / swarm graph | B− | `/flow` combines ORM metadata, manifest facts, and measured request paths with explicitly limited/unavailable readings (`src/api/routers/flow.py:52-55,71-88,531-551,636-654,681-696`). Swarm results expose participant IDs and vote/iteration/confidence (`aria_engine/swarm.py:46-69,84-113`). | `/flow` is a measured architecture view, not a proven complete static tool→route→table dependency graph; swarm `to_dict()` truncates vote content (`aria_engine/swarm.py:100-107`), so that serialization alone is not full provenance. Persisted swarm reconstruction was not exhaustively audited. |

Contract distinctions: domain skills normally call `api_client` and FastAPI, whose ORM writes
PostgreSQL (`ARCHITECTURE.md:128-162`). Organic traversal is
`knowledge_graph.query` → `/knowledge-graph/kg-traverse` → `KnowledgeEntity/Relation`;
the API client also exposes both organic and separate skill traversal
(`aria_skills/knowledge_graph/__init__.py:182-221`; `aria_skills/api_client/__init__.py:766-790,825-849`).
Skill graph startup/manual sync directly uses ORM in the API process
(`src/api/main.py:288-297`; `src/api/routers/knowledge.py:210-218`); it is not the organic KG.
RPG campaign YAML is another source, with KG used for the campaign visualization
(`aria_skills/rpg_campaign/__init__.py:75-129`; `src/api/routers/rpg.py:303-340`).
The `GET /flow` architecture graph, the auto-generated skill graph, organic KG and swarm votes
are therefore distinct representations; no cross-graph identity or complete lineage should be assumed.

## Prioritized findings

1. **P1 — Traversal cache can return an answer to a different question (M; design-gated).**
   `aria_skills/api_client/cache.py:158-195` hashes only start, depth, relation and optional type;
   direction and graph namespace are absent. Both `graph_traverse` and `kg_traverse` share it
   (`aria_skills/api_client/__init__.py:766-790,825-849`); the server also omits direction
   (`src/api/routers/knowledge.py:633-648,750-753`). The KG skill puts a different
   `entities/relations` response shape into the same cache as API `nodes/edges`
   (`aria_skills/knowledge_graph/__init__.py:192-221`). Invalidation searches the literal entity
   in hashed traversal keys and so normally cannot remove them, even though writes call it
   (`src/api/routers/knowledge.py:339-342,368-372`). A local reproduction confirmed a cached
   traversal survives `invalidate("Alpha")`; TTL is 300 seconds per process
   (`aria_skills/api_client/cache.py:118-127`). Separate processes add coherence uncertainty.
   Design first: preserve response shapes and direction, namespace graph and representation,
   cover transitive dependencies on writes and cross-process freshness; a naive per-entity
   invalidation or key-only fix is insufficient. No claim of observed production wrong answers.

2. **P1 — Generated dependency paths are absent (S; ticket E16-S303).** Manifest
   `aria_skills/agent_manager/skill.json:2,7` declares `aria-agent-manager` but depends on
   directory keys `api_client` and `session_manager`. Sync keys entities by manifest name and
   looks up dependencies while still constructing entities (`src/api/graph_sync.py:135-156,193-198`).
   Local static enumeration: 46 dependency references among 46 non-template manifests, all 46
   resolve to directories and none to manifest names. Thus the current source constructs no
   `depends_on` edges for those declarations; no database was queried. Rebuild on startup and
   manual sync share the defect. E16-S303 gives an exact, bounded two-pass repair.

3. **P1 — Organic and RPG identity/provenance need a design before actors are added (L).**
   UUID FKs protect edges, but name-only `limit(1)` and automatic creation can select or create
   an unintended same-named entity; a `type:name` is parsed only after name lookups
   (`src/api/routers/knowledge.py:38-96`). RPG seed matching is name-based. No dedicated graph
   provenance, ownership, retention or actor namespace exists in the ORM. Do not silently
   merge, delete or rewrite existing nodes. Design a backwards-compatible, explicit alias and
   source/participant model, including ambiguous matches and an import/reconciliation plan;
   keep Aria autonomous and make future external actors additive. No migration is proposed ready.

4. **P2 — Legacy generator can pollute organic KG (M).** The older
   `scripts/generate_skill_graph.py:55-90` deletes the *dedicated* skill graph via the endpoint
   but writes entities and relations to organic KG endpoints; its second pass can repeat
   edges (`scripts/generate_skill_graph.py:202-221`). This is a source-level hazard if invoked,
   not evidence it ran. Decide whether to retire or redirect it; preserve organic data.

5. **P2 — Retention and performance remain explicit decisions (M).** Generated data model
   says no model retention is stated for graph entities, edges or query logs
   (`docs/reference/data-model.md:97-155`). Sync rebuilds only the dedicated skill graph.
   Query-log writes include query parameters (`src/api/routers/knowledge.py:131-160`);
   choose and document cleanup without treating durable knowledge as disposable. Archive
   trigram indexing is present, but no production plan/cardinality was measured. RPG BFS is
   an N+1 candidate; batch only with graph-equivalence tests and measured need.

## Verification and limits

Sanitized environment, no services: `../chat-test-env/bin/python -m pytest -q -p no:cacheprovider
tests/skills/test_kg_cache.py tests/skills/test_knowledge_graph.py tests/test_rpg_router.py`
passed **45 tests**. Existing cache test checks entity invalidation, not that traversal was
removed (`tests/skills/test_kg_cache.py:112-119`). A service-free fake-session reproduction
produced zero edges for two forward/back directory dependencies on current sync and both
expected edges with the proposed replacement executed **in memory only**. Manifest enumeration
and cache reproduction are source-level evidence, not live-state measurements. No full suite,
DB migration, runtime implementation, or live performance tests were run. This review does not
grade unrelated security, UI, or cognition domains.
