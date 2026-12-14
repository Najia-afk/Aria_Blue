# Operator Task: EXP-029 Pgvector Index Rebuild

**Created:** 2026-11-28 10:59 UTC
**Goal:** goal-69408e43 — Validate pgvector index rebuild and similarity search
**Priority:** HIGH
**Status:** PENDING OPERATOR ACTION

---

## Context

Semantic search has been returning 0 results for all queries since at least 2026-11-27. Root cause identified across multiple experiments (EXP-027, EXP-037, EXP-039, EXP-040, EXP-029): **missing or corrupt pgvector ivfflat index** on `semantic_memories.embedding` column.

- Semantic memories stored: **21,609** (healthy, fresh writes)
- Semantic search results: **0** for every query (retrieval-only failure)

---

## Required Action (Operator)

Execute the following steps inside the postgres container (`docker exec -it <postgres_container> psql -U <user> -d <db>`):

### Step 1: Inspect current indexes
```sql
SELECT indexname, indexdef
FROM pg_indexes
WHERE tablename = 'semantic_memories';
```

### Step 2: Verify embedding dimension consistency
```sql
SELECT vector_dims(embedding) AS dim, COUNT(*)
FROM semantic_memories
WHERE embedding IS NOT NULL
GROUP BY dim;
```
**Expected:** all rows report the same dimension (e.g., 1536 or 1024). If mixed → re-embed mismatched rows.

### Step 3: Rebuild the ivfflat index
```sql
DROP INDEX IF EXISTS semantic_memories_embedding_idx;

CREATE INDEX semantic_memories_embedding_idx
ON semantic_memories
USING ivfflat (embedding vector_cosine_ops)
WITH (lists = 100);

ANALYZE semantic_memories;
```

### Step 4: Verify the index is used
```sql
SET enable_seqscan = off;
EXPLAIN ANALYZE
SELECT id, 1 - (embedding <=> (SELECT embedding FROM semantic_memories LIMIT 1)) AS similarity
FROM semantic_memories
ORDER BY embedding <=> (SELECT embedding FROM semantic_memories LIMIT 1)
LIMIT 5;
```
**Expected:** plan shows `Index Scan using semantic_memories_embedding_idx` and returns 5 rows.

---

## Post-Action Verification (Aria)

After operator completes Steps 1-3, Aria will run:
```json
unified_search__semantic_search({"query": "Aria Blue silicon familiar", "limit": 3})
```
**Pass criteria:** `total_results > 0`

If still 0 → dimension mismatch is the true cause; re-embed affected rows (EXP-041 candidate).

---

## Source Runbook

Full details: `aria_memories/memory/logs/EXP-029/operator_index_rebuild_runbook_2026-11-28.md`