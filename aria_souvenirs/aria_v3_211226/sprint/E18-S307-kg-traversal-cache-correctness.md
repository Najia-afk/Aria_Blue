# E18-S307: Keep KG traversal cache results correct
**Epic:** E18 — Memory-stack reliability | **Priority:** P1 | **Points:** 2 | **Phase:** 1

**Review status:** Provisional ID. Isolated source-review merge
`88df1ebab74a329b6605c1cabe52df8a981139ca` includes reconciled cache regression
tests alongside the existing E16-S307 implementation, not a second wholesale
implementation of this proposal. Nothing here is deployed. The original
proposal below is historical; final combined runtime acceptance remains open.

## What this changes for Aria
Traversal results are separated by direction and are no longer retained after a graph write. Aria keeps the same traversal tools and arguments; only stale or incorrectly reused cache entries stop being returned.

## Problem
- `aria_skills/api_client/cache.py:155-188`: `_traversal_key` hashes entity, depth, relation, and entity type, but not traversal direction.
- `aria_skills/api_client/__init__.py:771-799, 830-857` and `src/api/routers/knowledge.py:633-754`: traversal endpoints accept and use `direction`, but cache reads and writes omit it.
- `aria_skills/api_client/cache.py:191-197`: invalidation searches hashed traversal keys for the entity name. The traversal key contains only the `trav:` prefix and digest, so this search cannot invalidate those entries.

## Root Cause
`KGCacheManager.get_traversal` and `put_traversal` derive their key from `_traversal_key`, which omits `direction`; for example, incoming and outgoing queries share the same key. `invalidate` calls `LRUCache.delete_matching(entity_name)` on traversal keys after hashing the original query fields, so the name is not present to match. The cache has no index connecting a graph entity mutation to affected traversal digests.

## Fix
Append a defaulted `direction` argument to preserve existing callers, include it in the key, pass the API's actual direction at each traversal callsite, and clear the bounded traversal cache on graph invalidation because the digest cannot be selectively matched. Leave the existing TTL and capacity unchanged.

### `aria_skills/api_client/cache.py:155-202`

**BEFORE**
```python
    @staticmethod
    def _traversal_key(
        entity_name: str,
        depth: int,
        relation: str | None = None,
        entity_type: str | None = None,
    ) -> str:
        raw = f"{entity_name}|{depth}|{relation or ''}|{entity_type or ''}"
        return f"trav:{hashlib.sha256(raw.encode()).hexdigest()[:16]}"

    def get_traversal(
        self,
        entity_name: str,
        depth: int,
        relation: str | None = None,
        entity_type: str | None = None,
    ) -> Optional[dict]:
        key = self._traversal_key(entity_name, depth, relation, entity_type)
        return self._traversals.get(key)

    def put_traversal(
        self,
        entity_name: str,
        depth: int,
        result: dict,
        relation: str | None = None,
        entity_type: str | None = None,
    ) -> None:
        key = self._traversal_key(entity_name, depth, relation, entity_type)
        self._traversals.put(key, result)

    def invalidate(self, entity_name: str) -> int:
        """Invalidate all cache entries related to *entity_name*."""
        count = self._entities.delete_matching(entity_name)
        count += self._traversals.delete_matching(entity_name)
        if count:
            logger.debug("KG cache: invalidated %d entries for %s", count, entity_name)
        return count
```

**AFTER**
```python
    @staticmethod
    def _traversal_key(
        entity_name: str,
        depth: int,
        relation: str | None = None,
        entity_type: str | None = None,
        direction: str = "both",
    ) -> str:
        raw = f"{entity_name}|{depth}|{relation or ''}|{entity_type or ''}|{direction}"
        return f"trav:{hashlib.sha256(raw.encode()).hexdigest()[:16]}"

    def get_traversal(
        self,
        entity_name: str,
        depth: int,
        relation: str | None = None,
        entity_type: str | None = None,
        direction: str = "both",
    ) -> Optional[dict]:
        key = self._traversal_key(entity_name, depth, relation, entity_type, direction)
        return self._traversals.get(key)

    def put_traversal(
        self,
        entity_name: str,
        depth: int,
        result: dict,
        relation: str | None = None,
        entity_type: str | None = None,
        direction: str = "both",
    ) -> None:
        key = self._traversal_key(entity_name, depth, relation, entity_type, direction)
        self._traversals.put(key, result)

    def invalidate(self, entity_name: str) -> int:
        """Invalidate matching entity entries and all traversal results after a graph write."""
        count = self._entities.delete_matching(entity_name)
        traversal_count = self._traversals.stats["size"]
        self._traversals.clear()
        count += traversal_count
        if count:
            logger.debug("KG cache: invalidated %d entries for %s", count, entity_name)
        return count
```

### Traversal callsites

**BEFORE — `aria_skills/knowledge_graph/__init__.py:194,221`**
```python
            cached = self._cache.get_traversal(entity_name, depth, relation, entity_type)
```
```python
                    self._cache.put_traversal(entity_name, depth, result_data, relation, entity_type)
```

**AFTER**
```python
            cached = self._cache.get_traversal(entity_name, depth, relation, entity_type, direction="both")
```
```python
                    self._cache.put_traversal(
                        entity_name, depth, result_data, relation, entity_type, direction="both",
                    )
```

**BEFORE — `aria_skills/api_client/__init__.py:777-790,836-849`**
```python
            cached = cache.get_traversal(start, max_depth, relation_type)
```
```python
                cache.put_traversal(start, max_depth, data, relation_type)
```

**AFTER**
```python
            cached = cache.get_traversal(start, max_depth, relation_type, direction=direction)
```
```python
                cache.put_traversal(start, max_depth, data, relation_type, direction=direction)
```

Pass `direction=direction` to the corresponding server-side cache get/put calls in `src/api/routers/knowledge.py:647,753` as well. Add regressions in `tests/skills/test_kg_cache.py` proving that directions do not share entries and invalidation clears traversal entries.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 0 | Aria stays autonomous (additive, nothing withdrawn, no new veto) | ✅ | Existing traversal methods and defaults remain available. |
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | The existing API/client/skill path is preserved; only its cache contract is corrected. |
| 2 | `.env` for secrets (zero in code) | ✅ | No secrets or environment changes. |
| 3 | `models.yaml` single source of truth | ✅ | No model selection or model references. |
| 4 | Docker-first testing | ✅ | Must pass in local Compose before any deployment; do not start Compose beside active production services. |
| 5 | `aria_memories` only writable path | ✅ | No filesystem writes are added. |
| 6 | No soul modification | ✅ | No soul files are touched. |
| 7 | Open source and free, commercial use possible | ✅ | No dependencies or services are added. |
| 8 | Modular, one source of truth, nothing hardcoded | ✅ | Uses the direction already accepted by the API; no duplicate configuration is introduced. |
| 9 | Every store states its retention and clean-up | ✅ | No new store; existing TTL/capacity stay unchanged, and traversal entries clear on graph writes. |
| 10 | Every model call through LiteLLM | ✅ | This ticket makes no model calls. |

## Dependencies
None. This corrects the existing KG cache key and invalidation behavior.

## Verification
Run from the isolated clone, never from the production-bound checkout:
```bash
python -m pytest tests/skills/test_kg_cache.py -q
# EXPECTED: all tests pass, including direction separation and invalidation regressions.

python tests/check_architecture.py
# EXPECTED: 0 errors; existing non-blocking warnings may remain.
```
Before deployment, run the prescribed host and locked-container suites and verify with `docker compose up` in an isolated, safe environment. Do not start or restart a Docker stack on the shared production host during this ticket.

## Prompt for Agent
Implement only E18-S307 in an isolated clone. Do not access or modify the production-bound checkout, production services, `.env`, runtime memory contents, soul files, or live agents.

**Files to read first**
- `prompts/sprint/ticket-format.md` and `prompts/sprint/execution-and-deploy.md`
- `aria_skills/api_client/cache.py:150-205`
- `aria_skills/api_client/__init__.py:760-860`
- `aria_skills/knowledge_graph/__init__.py:180-230`
- `src/api/routers/knowledge.py:633-760`
- `tests/skills/test_kg_cache.py`

**Steps**
1. Recheck the ticket's source excerpts and current diff before editing.
2. Add direction to traversal-cache identity while preserving existing caller defaults; update every traversal cache callsite to pass the actual query direction.
3. Ensure graph mutation invalidation removes traversal results even though their keys are hashed. Keep the existing TTL and capacity.
4. Add focused regressions for direction collisions and invalidation; preserve current successful response shapes.
5. Run the verification commands above; report unavailable Docker/container gates without substituting a production run.
6. Review the final diff for unrelated files and commit only this ticket's changes on the agent's isolated branch.

**Applicable constraints:** 0–10, all as evaluated above. No deployment, restart, migration, live test, or model call is part of this ticket.
