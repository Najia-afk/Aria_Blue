# E18-S309: Route archive embeddings through the gateway
**Epic:** E18 — Memory-stack reliability | **Priority:** P1 | **Points:** 2 | **Phase:** 1

**Review status:** Provisional ID; held, not included in isolated merge
`88df1ebab74a329b6605c1cabe52df8a981139ca` or deployed. The following text is
the original proposal, not a claim about current routing. In this candidate,
archive query search calls `embed_locally`; the separate archive backfill calls
`_request` with a `direct_endpoint`. Both discover the local endpoint through
LiteLLM metadata but send inference directly to it, bypassing LiteLLM. The
separate backfill routing change is also held, and global rule-10 compliance
must not be claimed. Verify embedding-space and dimensional compatibility as
well as local-only routing, logging and failure behavior before adopting either
change.

## What this changes for Aria
Archive semantic search continues to accept the same query and return the same result shape, but its query embedding uses the shared catalog-backed embedding gateway and cache. If that gateway fails, the endpoint still returns an explicit service-unavailable error; it never falls back to a direct model endpoint.

## Problem
- `src/api/routers/memories.py:1533-1550`: `semantic_search_archived_conversations` imports `aria_engine.local_embedding.embed_locally` and calls it directly, bypassing the shared `generate_embedding` function used by semantic-memory search.
- `aria_engine/embeddings.py:1-7,124-140,170-218`: the shared embedding path documents and implements catalog-based model selection, LiteLLM routing, and the embedding cache.
- `tests/unit/test_memory_scope.py:146-188`: archive search tests currently assert the local embedding path.

## Root Cause
The archive-search route was wired to `embed_locally`, a separate path that resolves a route but sends inference to a local endpoint. The API already exposes `generate_embedding`, which delegates to `aria_engine.embeddings.embed_text`; that is the shared gateway implementation.

## Fix
Use the existing `generate_embedding(query, purpose="query")` helper. Catch the helper's `EmbeddingError`, return 503 with an archive-specific message, and update the focused tests to verify the shared gateway is used and failures do not reach the database.

### `src/api/routers/memories.py:1541-1551`

**BEFORE**
```python
    """Search indexed archive messages locally, without changing text-search behavior."""
    import httpx
    from aria_engine.local_embedding import embed_locally
    from aria_engine.memory_cache import SEMANTIC_MEMORY_MIN_SIMILARITY

    try:
        embedding = await embed_locally(query, purpose="query")
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Local archive embedding failed: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Local archive embedding is unavailable.") from exc
```

**AFTER**
```python
    """Search indexed archive messages by meaning without changing text-search behavior."""
    from aria_engine.memory_cache import SEMANTIC_MEMORY_MIN_SIMILARITY

    try:
        embedding = await generate_embedding(query, purpose="query")
    except EmbeddingError as exc:
        logger.warning("Archive embedding failed: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Archive embedding is unavailable.") from exc
```

Update the two archive semantic-search tests in `tests/unit/test_memory_scope.py` to monkeypatch `memories.generate_embedding`, assert `purpose="query"`, and assert a failed `EmbeddingError` returns 503 without executing a database statement.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 0 | Aria stays autonomous (additive, nothing withdrawn, no new veto) | ✅ | Keeps the endpoint and its result shape; changes only the inference route. |
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | Uses the existing API embedding helper and ORM query. |
| 2 | `.env` for secrets (zero in code) | ✅ | No secrets or environment changes. |
| 3 | `models.yaml` single source of truth | ✅ | Uses the existing catalog-backed embedding helper. |
| 4 | Docker-first testing | ✅ | Must pass in local Compose before any deployment; do not start Compose beside active production services. |
| 5 | `aria_memories` only writable path | ✅ | No filesystem writes are added. |
| 6 | No soul modification | ✅ | No soul files are touched. |
| 7 | Open source and free, commercial use possible | ✅ | No dependencies or services are added. |
| 8 | Modular, one source of truth, nothing hardcoded | ✅ | Reuses the common embedding implementation; adds no model name or duplicate route configuration. |
| 9 | Every store states its retention and clean-up | ✅ | No store or retained data is added. |
| 10 | Every model call through LiteLLM | ✅ | The query embedding now uses the shared LiteLLM gateway. |

## Dependencies
None. The shared embedding helper and error type already exist in `memories.py`.

## Verification
Run from the isolated clone, never from the production-bound checkout:
```bash
python -m pytest tests/unit/test_memory_scope.py -q
# EXPECTED: all tests pass, including the archive gateway routing and failure regressions.

python tests/check_architecture.py
# EXPECTED: 0 errors; existing non-blocking warnings may remain.
```
Before deployment, run the prescribed host and locked-container suites and verify with `docker compose up` in an isolated, safe environment. Do not start or restart a Docker stack on the shared production host during this ticket.

## Prompt for Agent
Implement only E18-S309 in an isolated clone. Do not access or modify the production-bound checkout, production services, `.env`, runtime memory contents, soul files, or live agents.

**Files to read first**
- `prompts/sprint/ticket-format.md` and `prompts/sprint/execution-and-deploy.md`
- `src/api/routers/memories.py:250-270` and `1533-1575`
- `aria_engine/embeddings.py:1-7` and `170-218`
- `tests/unit/test_memory_scope.py:135-195`

**Steps**
1. Recheck the ticket source excerpts and current diff before editing.
2. Replace the direct archive embedding call with the existing gateway helper; preserve the endpoint's response shape and sensitivity filter.
3. Keep failures explicit as HTTP 503 and do not add a direct-endpoint fallback.
4. Update focused tests to assert the gateway call and no database query on failure.
5. Run the verification commands above; report unavailable Docker/container gates without substituting a production run.
6. Review the final diff for unrelated files and commit only this ticket's changes on the agent's isolated branch.

**Applicable constraints:** 0–10, all as evaluated above. No deployment, restart, migration, live test, or model call is part of this ticket.
