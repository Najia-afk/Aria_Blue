# E16-S307: Truthful, isolated knowledge reads and cache coherence
**Epic:** E16 - Data and graph fidelity | **Priority:** P1 | **Points:** 5 | **Phase:** 2
**Status:** Implemented in the remote-free ticket branch; not deployed.

## What this changes for Aria

Reads distinguish an empty graph from an unavailable read and cached answers
belong to the question asked. Tools remain available. `refresh` bypasses caches,
and `_cache` reports age; no retry or choice is imposed.

## Problem

- `aria_skills/api_client/cache.py:158-195` keys traversal by start, depth,
  relation and entity type, but not graph namespace, direction or representation.
- `aria_skills/api_client/__init__.py:766-790,825-849` shares that cache between
  skill-graph and organic-KG traversal; `knowledge_graph/__init__.py:192-221`
  also caches its different `entities/relations` projection there.
- `src/api/routers/knowledge.py:633-648,750-753` omits direction in the
  server-side key. Writes invalidate by entity text at `:339-342,368-372`.
- `api_client/cache.py:199-204` searches that text inside hashed traversal keys;
  the data-review reproduction confirmed `invalidate("Alpha")` leaves its
  previously cached traversal. This is key construction, not a cryptographic
  collision or a cryptanalysis claim.
- `knowledge_graph/__init__.py:267-285` reports a successful empty fallback
  after API reads fail. Its old fallback dictionaries are not populated by
  confirmed writes (`:27-31,54-110`). `get_entity` can turn an unavailable read
  into a not-found answer (`:167-179`).

## Root Cause

A process-wide cache conflates different graph questions and response shapes;
text invalidation has lost the dependency information needed after hashing.
The older read fallback conflates absent data with unavailable infrastructure.
Existing tests cover entity invalidation, not removal of dependent traversals
(`tests/skills/test_kg_cache.py:112-119`).

## Implemented fix and owner decision

The owner approved bounded staleness with configurable **86,400-second entity
and traversal defaults**. Both caches are process-local bounded LRUs; expiry is
lazy on access and capacity evicts least-recently-used entries. Confirmed local
writes conservatively clear both caches, including intermediate dependencies,
aliases and searches; generations prevent in-flight reads from refilling after
invalidation. Other processes can remain stale until expiry or explicit refresh.
The source timestamp travels across layers so caching a cached response does not
restart its age. Refresh bypasses the relevant client, skill and server caches.
No new store, table, service or persistent cache was introduced.

Integration follow-up: invalid entity UUIDs answer HTTP 422 rather than an
empty list. Refresh advances the process-local generation at both start and
atomic publication, so delayed older or overlapping fills cannot overwrite it;
a newer refresh or confirmed write wins. A zero TTL disables its cache and
negative TTLs are rejected. Compose passes both optional settings to aria-api,
aria-engine and aria-brain; when unset, Python owns the defaults. Server cache
helper failures are no longer silently suppressed.

`aria_skills/api_client/cache.py` owns TTL configuration, age metadata, identity,
and invalidation. `aria_skills/api_client/__init__.py`,
`aria_skills/knowledge_graph/__init__.py`, and `src/api/routers/knowledge.py`
apply that contract at the existing boundaries; server entity and relation
queries support exact UUID and relation filtering. Create acknowledgements are
not cached as entities; name lookups paginate. Unavailable and malformed reads
fail rather than impersonate empty results. A search fallback after a confirmed
missing traversal start is marked partial. `skill.json` exposes refresh and ID.

### Historical design gate (resolved by the decision above)

BEFORE: the cited key, cache users, invalidation and fallback contracts.

AFTER acceptance contract:

1. Cache identity includes graph namespace, direction, all effective filters and
   response representation, or stores exactly one canonical representation and
   adapts it outside the cache. Resolve which option before exact diffs.
2. Decide source and dependency invalidation, including a changed intermediate
   node/edge, name aliases and writers in other processes. A key-only patch is
   insufficient. Existing TTL is a process-local upper bound, not a coherence
   guarantee. Either accept and label a bounded stale window explicitly, or
   design a compatible revision/invalidation mechanism.
3. Preserve existing public method names and successful response shapes.
   Make partial, stale or degraded results explicit. A failed authoritative
   read must not masquerade as an empty successful graph or authoritative
   not-found answer; use existing `SkillResult` failure/logging conventions.
4. Do not cache a create acknowledgement as a complete entity. Specify cold
   ID lookup, pagination and relation-only filtering separately from traversal.
5. Reuse DB -> ORM -> API -> client -> skill boundaries. No new graph store,
   Redis service, raw SQL in skills or silent local knowledge replica.
6. State TTL/size/cleanup ownership for every cache. If a revision counter or
   event is persisted, define retention, migration and cleanup before readiness.

Required exact before/after diffs must cover all cache users, writers and
directly dependent callers, not just `KGCacheManager`. The source review
identifies mechanisms, not production incident frequency. E16-S303's independent
dependency-edge repair does not solve this issue.

## Constraints

| # | Constraint | Applies | Notes |
|---|---|---|---|
| 0 | Autonomy | ✅ | Truthful information, no new tool-use veto or required retry. |
| 1 | Five layers | ✅ | Preserve API/client/skill boundaries; cache is not a second DB. |
| 2 | Secrets | ✅ | No `.env` access or secret-bearing cache/log keys. |
| 3 | Model catalog | ❌ | No model selection change. |
| 4 | Docker-first | ✅ | Cross-process and Compose acceptance required before future deploy. |
| 5 | Writable path | ✅ | No new files outside `aria_memories`; prefer existing memory cache. |
| 6 | Soul | ✅ | No identity changes. |
| 7 | Free/open/commercial | ✅ | No new dependency justified yet. |
| 8 | Single source/modularity | ✅ | One cache identity/representation contract; catalog-owned bounds. |
| 9 | Retention/cleanup | ✅ | Both default to 86400s, bounded LRU with lazy expiry; no new persistent store. |
| 10 | LiteLLM | ❌ | No model calls needed to verify cache behavior. |

## Dependencies

Independent from E16-S303 and E16-S304. Coordinate E16-S306's actor/source scope before
extending cache keys to a new actor-aware graph. Preserve existing knowledge
and RPG tools; no retroactive name merge or destructive graph rebuild.

## Verification

Service-free focused regressions cover isolated namespaces/directions/shapes,
24-hour age and expiry across layers, refresh, process-local stale windows,
local invalidation and in-flight reads, write acknowledgements, cold/warm ID
and paginated name lookup, relation filters and errors versus empty results.
Six of the new focused cases were run against the original modules loaded
in-memory; all six failed on the baseline. The real-ORM route SQL test runs in
an isolated subprocess because other test modules can install mock DB modules.

Refinement must provide explicit, service-free regressions for:
same start/depth across both graph namespaces; inbound/outbound; canonical vs
skill-shaped results; changed intermediate nodes/edges; confirmed empty vs
transport failure; cold/warm ID lookup and partial write acknowledgements.
Add a bounded multi-process coherence test only for the chosen contract.
Existing cache/knowledge/RPG tests must stay green.

```bash
env -i HOME="$HOME" PATH="$PATH" PYTHONPATH="$PWD/src/api:$PWD" \
  LITELLM_LOCAL_MODEL_COST_MAP=True "$PYTHON" -m pytest -o addopts='' \
  -q -p no:cacheprovider tests/skills/test_kg_cache.py \
  tests/skills/test_knowledge_graph.py tests/skills/test_kg_read_fidelity.py \
  tests/skills/test_kg_routes_fidelity.py tests/skills/test_api_client.py \
  tests/skills/test_unified_search.py tests/unit/test_bounded_caches.py \
  tests/test_rpg_router.py --basetemp=.pytest-fidelity-work
# EXPECTED: 178 passed. Remove .pytest-fidelity-work afterwards.
```

No live database, Docker, cross-host behavior, deployment or production state was
tested. Other processes remain potentially stale until their TTL or refresh.

## Prompt for Agent

Implementation is complete in the ticket branch. Future integration must preserve
the owner-approved 24-hour default, run the focused tests and separately verify
container behavior before any deployment. Do not touch production during review.
