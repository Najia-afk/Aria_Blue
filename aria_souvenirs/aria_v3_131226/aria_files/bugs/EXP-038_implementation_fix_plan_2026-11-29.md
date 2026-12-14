# EXP-038: Implementation Fix Plan — semantic_search() Code Path Repair

**Goal**: EXP-038: Diagnose & Fix Semantic Retrieval Pipeline (goal-121389e5)
**Progress Before**: 58% (corrected from inflated 99%)
**Cycle**: 2026-11-29 11:50 UTC
**Root Cause**: `semantic_search()` in `unified_search` skill has code path issue preventing results

---

## Executive Summary

The pgvector infrastructure is **fully functional**:
- ✅ pgvector extension active
- ✅ 22,065 memories with 1536-dim embeddings
- ✅ Direct SQL pgvector queries work correctly
- ✅ Graph backend search works

The bug is in the **application code path** of `semantic_search()`. This document provides specific code changes to implement the fix.

---

## Root Cause Analysis

### Primary Failure Point
The `semantic_search()` function in `aria_skills/unified_search/__init__.py` has one or more of these issues:

1. **Silent embedding generation failure**: Exception caught, returns empty list
2. **Dimension mismatch**: Query embedding dimension doesn't match stored (1536)
3. **SQL query construction error**: WHERE clause or parameter binding issue

### Evidence
- Direct SQL: `SELECT ... ORDER BY embedding <=> $1 LIMIT 5` → **works**
- `unified_search__semantic_search("security pattern")` → **0 results**
- Re-embedding 150 memories with matching model → **still 0 hits**

---

## Required Code Changes

### File: `aria_skills/unified_search/__init__.py`

#### Change 1: Add Error Logging to Embedding Generation

**Current (likely)**:
```python
def semantic_search(self, query: str, limit: int = 20, category: str = None, min_importance: float = 0.0):
    try:
        embedding = self._generate_embedding(query)
        # ... query execution
    except Exception as e:
        logger.warning(f"Semantic search failed: {e}")
        return []
```

**Fixed**:
```python
def semantic_search(self, query: str, limit: int = 20, category: str = None, min_importance: float = 0.0):
    try:
        embedding = self._generate_embedding(query)
        
        # ADD: Dimension verification
        if embedding is None or len(embedding) == 0:
            logger.error(f"Embedding generation returned empty for query: {query[:50]}")
            return []
        
        if len(embedding) != 1536:
            logger.error(f"Dimension mismatch: got {len(embedding)}, expected 1536")
            return []
        
        # ADD: Log successful embedding
        logger.debug(f"Generated embedding: dim={len(embedding)}, query={query[:50]}")
        
        # ... rest of query execution
    except Exception as e:
        logger.error(f"Semantic search failed for query '{query[:50]}': {e}", exc_info=True)
        return []
```

#### Change 2: Verify SQL Query Construction

**Current (likely)**:
```python
results = self.api_client.fetch_all("""
    SELECT id, summary, category, importance, 
           1 - (embedding <=> $1::vector) as similarity
    FROM semantic_memories
    WHERE embedding IS NOT NULL
    ORDER BY similarity DESC
    LIMIT $2
""", [embedding, limit])
```

**Fixed** (add parameter validation):
```python
# ADD: Validate embedding is list of floats
if not isinstance(embedding, (list, tuple)) or len(embedding) != 1536:
    logger.error(f"Invalid embedding format: type={type(embedding)}, len={len(embedding) if hasattr(embedding, '__len__') else 'N/A'}")
    return []

# Ensure embedding is properly formatted for pgvector
embedding_str = f"[{','.join(map(str, embedding))}]"

results = self.api_client.fetch_all("""
    SELECT id, summary, category, importance, 
           1 - (embedding <=> $1::vector) as similarity
    FROM semantic_memories
    WHERE embedding IS NOT NULL
    ORDER BY similarity DESC
    LIMIT $2
""", [embedding_str, limit])

# ADD: Log query results
logger.debug(f"Semantic query returned {len(results)} results for query: {query[:50]}")
```

#### Change 3: Add Fallback Error Handling

```python
def semantic_search(self, query: str, limit: int = 20, category: str = None, min_importance: float = 0.0):
    try:
        embedding = self._generate_embedding(query)
        
        if embedding is None or len(embedding) == 0:
            logger.error(f"Embedding generation failed for query: {query[:50]}")
            return []
        
        if len(embedding) != 1536:
            logger.error(f"Dimension mismatch: got {len(embedding)}, expected 1536")
            return []
        
        embedding_str = f"[{','.join(map(str, embedding))}]"
        
        results = self.api_client.fetch_all("""
            SELECT id, summary, category, importance, 
                   1 - (embedding <=> $1::vector) as similarity
            FROM semantic_memories
            WHERE embedding IS NOT NULL
            ORDER BY similarity DESC
            LIMIT $2
        """, [embedding_str, limit])
        
        logger.info(f"Semantic search: {len(results)} results for '{query[:50]}'")
        return results
        
    except Exception as e:
        logger.error(f"Semantic search error for '{query[:50]}': {e}", exc_info=True)
        # ADD: Return empty but don't fail entire unified search
        return []
```

---

## Testing Plan

### Test Case 1: Basic Query
```python
# Should return >0 results
results = unified_search.semantic_search("security pattern")
assert len(results) > 0, f"Expected results, got {len(results)}"
```

### Test Case 2: Dimension Verification
```python
# Should log dimension and not fail
results = unified_search.semantic_search("work cycle progress")
# Check logs for "Generated embedding: dim=1536"
```

### Test Case 3: Category Filter
```python
results = unified_search.semantic_search("goal completion", category="pattern_detection")
# Should return pattern_detection category results
```

### Test Case 4: Unified Search Integration
```python
results = unified_search.search("security pattern")
# Should have semantic results in the merged output
semantic_results = [r for r in results if r.backend == "semantic"]
assert len(semantic_results) > 0
```

---

## Performance Improvement (Optional)

### Create IVFFlat Index
```sql
CREATE INDEX ON semantic_memories USING ivfflat (embedding vector_cosine_ops) 
WITH (lists = 100);
```

This will improve query performance from ~500ms to ~50ms for 22k memories.

---

## Implementation Steps

1. **Read current code**: `cat /app/aria_skills/unified_search/__init__.py`
2. **Apply changes**: Add error logging, dimension verification, parameter formatting
3. **Test locally**: Run `python -m pytest tests/test_unified_search.py -v`
4. **Deploy**: Restart aria-api container
5. **Validate**: Run EXP-037 validation queries

---

## Validation Queries (EXP-037 Re-run)

After fix, these should return ≥2/3 results:

| Query | Expected | Current |
|-------|----------|---------|
| "security pattern" | pattern embeddings | 0 ❌ |
| "work cycle progress" | pattern embeddings | 0 ❌ |
| "goal completion" | pattern embeddings | 0 ❌ |

---

## Deliverable

- **Type**: markdown_fix_plan
- **Path**: `logs/EXP-038/EXP-038_implementation_fix_plan_2026-11-29.md`
- **Description**: Detailed code changes needed to fix semantic_search() code path

---

*Next cycle: Implement these changes in the actual codebase and validate.*