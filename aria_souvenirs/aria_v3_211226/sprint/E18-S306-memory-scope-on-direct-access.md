# E18-S306: Enforce memory scope on direct access
**Epic:** E18 — Memory-stack reliability | **Priority:** P1 | **Points:** 3 | **Phase:** 1

**Review status:** Provisional ID. A scoped adaptation is included in isolated
source-review merge `88df1ebab74a329b6605c1cabe52df8a981139ca`; it is not
deployed. The original proposal below is historical, not a description of
every detail of that adaptation. On 2026-12-21, Najia accepted the scoped
withheld mutation-404 sensitivity-class/count disclosure as a product decision,
as recorded in the [acceptance board](../SPRINT_CHAT_ACTORS_211226.md).
This is not independent privacy clearance, PostgreSQL concurrency proof or
release approval; those review and runtime gates remain open.

## What this changes for Aria
No tools or capabilities are removed. A reader can no longer update or delete a KV memory outside its sensitivity classes, and a message opened from archive search inherits the archived session's sensitivity. Authorized reads and writes keep their existing response shapes.

## Problem
- `src/api/routers/memories.py:949-980`: `GET /memories/{key}` checks the caller's reader scope, while `DELETE` and `PATCH` accept no `caller_scope` and mutate by key alone.
- `src/api/routers/memories.py:1408-1458`: `read_memory_item` checks the message row for `sensitivity`; `EngineChatMessageArchive` has no such column, while the parent `EngineChatSessionArchive` does (`src/api/db/models.py:1617-1676`). A direct item read can therefore return a message without checking its session's class.

## Root Cause
The KV read route calls `memory_scope.is_withheld(memory, memory_scope.as_scope(scope).reader)`; the adjacent mutation routes do not resolve a reader or check the row. The archive item route selects only `EngineChatMessageArchive` and passes that row to `is_withheld`. The archive model stores `session_id` and relates to `EngineChatSessionArchive`, whose `sensitivity` is the authoritative class.

## Fix
Use the existing scope catalog and ORM models. No schema change, new store, skill-to-skill call, or model call is required.

### `src/api/routers/memories.py:962-987` — DELETE and PATCH

**BEFORE**
```python
@router.delete("/memories/{key}")
async def delete_memory(key: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(delete(Memory).where(Memory.key == key))
    if not result.rowcount:
        raise HTTPException(status_code=404, detail="No memory has this key")
    await db.commit()
    return {"deleted": True, "key": key}


@router.patch("/memories/{key}")
async def update_memory(key: str, body: UpdateMemory, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Memory).where(Memory.key == key))
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Memory not found")
    updates = body.model_dump(exclude_unset=True)
    for k, value in updates.items():
        setattr(row, k, value)
    await db.commit()
    await db.refresh(row)
    return row.to_dict()
```

**AFTER**
```python
@router.delete("/memories/{key}")
async def delete_memory(
    key: str, scope: Any = Depends(caller_scope), db: AsyncSession = Depends(get_db),
):
    reader = memory_scope.as_scope(scope).reader
    result = await db.execute(select(Memory).where(Memory.key == key).with_for_update())
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="No memory has this key")
    if memory_scope.is_withheld(row, reader):
        guard_events.record("memory_scope", "write_withheld", "A delete of one memory was withheld from its reader.",
                            source="memories")
        raise HTTPException(status_code=404, detail=memory_scope.withheld_row(row))
    result = await db.execute(delete(Memory).where(Memory.id == row.id))
    if not result.rowcount:
        raise HTTPException(status_code=404, detail="No memory has this key")
    await db.commit()
    return {"deleted": True, "key": key}


@router.patch("/memories/{key}")
async def update_memory(
    key: str, body: UpdateMemory, scope: Any = Depends(caller_scope), db: AsyncSession = Depends(get_db),
):
    reader = memory_scope.as_scope(scope).reader
    result = await db.execute(select(Memory).where(Memory.key == key).with_for_update())
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Memory not found")
    if memory_scope.is_withheld(row, reader):
        guard_events.record("memory_scope", "write_withheld", "An update of one memory was withheld from its reader.",
                            source="memories")
        raise HTTPException(status_code=404, detail=memory_scope.withheld_row(row))
    updates = body.model_dump(exclude_unset=True)
    for k, value in updates.items():
        setattr(row, k, value)
    await db.commit()
    await db.refresh(row)
    return row.to_dict()
```

### `src/api/routers/memories.py:1442-1458` — archive item read

**BEFORE**
```python
    model, shown = readers[item_type]
    rows = (await db.execute(select(model).where(model.id == item_id).limit(1))).scalars().all()
    if not rows:
        raise HTTPException(status_code=404, detail="Item not found")
    if memory_scope.is_withheld(rows[0], memory_scope.as_scope(scope).reader):
        raise HTTPException(status_code=404, detail=memory_scope.withheld_row(rows[0]))
    fields = shown(rows[0])
```

**AFTER**
```python
    model, shown = readers[item_type]
    reader = memory_scope.as_scope(scope).reader
    stmt = select(model).where(model.id == item_id)
    if item_type == "archived_conversation":
        stmt = stmt.join(
            EngineChatSessionArchive,
            model.session_id == EngineChatSessionArchive.id,
        ).where(memory_scope.readable(EngineChatSessionArchive, reader))
    rows = (await db.execute(stmt.limit(1))).scalars().all()
    if not rows:
        raise HTTPException(status_code=404, detail="Item not found")
    if item_type != "archived_conversation" and memory_scope.is_withheld(rows[0], reader):
        raise HTTPException(status_code=404, detail=memory_scope.withheld_row(rows[0]))
    fields = shown(rows[0])
```

Add focused regressions in `tests/unit/test_memory_scope.py`: hidden-class KV rows cannot be patched or deleted; archived item SQL joins the parent session and filters by the caller's allowed classes; an allowed-class archived item remains readable.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 0 | Aria stays autonomous (additive, nothing withdrawn, no new veto) | ✅ | Preserves the existing routes for authorized readers; only enforces the existing scope policy. |
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | Fix is in the existing API/ORM boundary; no layer is bypassed. |
| 2 | `.env` for secrets (zero in code) | ✅ | No secrets or environment changes. |
| 3 | `models.yaml` single source of truth | ✅ | No model selection or model references. |
| 4 | Docker-first testing | ✅ | Must pass in local Compose before any deployment; do not start Compose beside active production services. |
| 5 | `aria_memories` only writable path | ✅ | No filesystem writes are added. |
| 6 | No soul modification | ✅ | No soul files are touched. |
| 7 | Open source and free, commercial use possible | ✅ | No dependencies or services are added. |
| 8 | Modular, one source of truth, nothing hardcoded | ✅ | Reuses the existing scope catalog and ORM relationships. |
| 9 | Every store states its retention and clean-up | ✅ | No store or retained data is added. |
| 10 | Every model call through LiteLLM | ✅ | This ticket makes no model calls. |

## Dependencies
None. This is a self-contained correction to existing read/write authorization.

## Verification
Run from the isolated clone, never from the production-bound checkout:
```bash
python -m pytest tests/unit/test_memory_scope.py tests/unit/test_read_routes_do_not_write.py -q
# EXPECTED: all tests pass, including the new mutation and archive-parent scope regressions.

python tests/check_architecture.py
# EXPECTED: 0 errors; existing non-blocking warnings may remain.
```
Before deployment, also run the repository's prescribed host and locked-container suites and verify the change with `docker compose up` in an isolated, safe environment. Do not start or restart a Docker stack on the shared production host during this ticket.

## Prompt for Agent
You are implementing E18-S306 in an isolated clone. Do not access or modify the production-bound checkout, production services, `.env`, runtime memory contents, soul files, or live agents.

**Files to read first**
- `prompts/sprint/ticket-format.md` and `prompts/sprint/execution-and-deploy.md`
- `aria_engine/memory_scope.py:50-145`
- `src/api/routers/memories.py:940-990` and `1408-1460`
- `src/api/db/models.py:1617-1685`
- `tests/unit/test_memory_scope.py`
- `tests/unit/test_read_routes_do_not_write.py:95-140`

**Steps**
1. Recheck the ticket's source excerpts and current branch diff before editing.
2. Add scope checks to KV PATCH/DELETE using `caller_scope`, `memory_scope`, and the existing guard-event convention. Ensure unauthorized rows are not changed and retain the existing 404 behavior.
3. Filter archived message item reads by the joined parent session's sensitivity. Keep authorized response shape, and do not add a schema migration.
4. Add focused regression tests for blocked and allowed readers.
5. Run the verification commands above; report any unavailable Docker/container gate without substituting a production run.
6. Review the final diff for unrelated files and commit only this ticket's changes on the agent's isolated branch.

**Applicable constraints:** 0–10, all as evaluated above. No deployment, restart, migration, live test, or model call is part of this ticket.
