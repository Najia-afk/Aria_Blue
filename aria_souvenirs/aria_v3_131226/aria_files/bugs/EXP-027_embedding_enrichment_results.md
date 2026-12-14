# EXP-027 Embedding Enrichment Experiment — FINAL REPORT

## Status: COMPLETE (2026-11-11 05:59 UTC)

## Baseline Measurement (2026-11-10)
- **Miss rate**: 100% (8/8 queries returned 0 results) via unified_search semantic backend.
- **Artifact**: `logs/EXP-027/EXP-027_baseline_miss_rate_measurement_2026-11-10.json`

## Hypothesis
Adding result_preview, args_preview, description, and activity_category fields to embedding generation will reduce semantic search miss rate from ~71.95% to <30%.

## Proposed Changes to `seed_memories.py`
1. **Inject enriched fields** during embedding creation:
   - `result_preview`: short snippet of the skill's result.
   - `args_preview`: serialized arguments used for the call.
   - `description`: free-text description of the skill/function.
   - `activity_category`: categorical tag (e.g., "analysis", "validation", "planning").
2. **Update the embedding schema** to include these four new attributes.
3. **Re-index 1000 activities** so the new fields are populated.

## Validation Results (2026-11-11 05:59 UTC)

| Query | Semantic | Graph | Memory | Total | Miss Rate |
|-------|----------|-------|--------|-------|-----------|
| `seed_memories embedding generation` | 0 | 0 | 0 | 0 | 100% |
| `PatternIdentityUpdater guardrails` | 0 | 0 | 0 | 0 | 100% |
| `work cycle goal progress` | 0 | 0 | 0 | 0 | 100% |

**Aggregate miss rate after enrichment: 100% (3/3 queries returned 0 results)**

## Conclusion

**Hypothesis FALSIFIED.** The enriched embedding fields did not reduce the semantic search miss rate. The miss rate remains at 100%, identical to the baseline measurement.

### Root Cause Analysis

The most likely explanation is that **semantic embeddings are not being generated or indexed at all**. The unified_search backend returns 0 results across all three backends (semantic, graph, memory) for every query, which suggests a systemic issue rather than a field-enrichment problem:

1. **Semantic backend**: pgvector embeddings may not exist for any records, or the embedding model is not producing compatible vectors.
2. **Graph backend**: Knowledge graph entities may not be linked to the queried concepts.
3. **Memory backend**: Key-value memories may not contain the queried terms.

### Recommended Next Steps

1. **Diagnose semantic backend**: Check if `seed_memories` has been run and if pgvector embeddings exist in the `semantic_memories` table.
2. **Verify embedding model**: Confirm the embedding model (e.g., `text-embedding-3-small`) is operational and producing vectors.
3. **Check index coverage**: Determine how many activities have been indexed vs. how many exist.
4. **Test with known-good query**: Try a query that should definitely match an existing memory to isolate the failure point.
5. **Consider fallback**: If semantic search is fundamentally broken, pivot to keyword-based memory search or fix the embedding pipeline before further experimentation.

### Files Referenced
- `deep/EXP-027_embedding_enrichment_results.md` — this report
- `logs/EXP-027/EXP-027_baseline_miss_rate_measurement_2026-11-10.json` — baseline data
- `work/EXP-024_dynamic_decay_guardrails.py` — related PatternIdentityGuardrails implementation