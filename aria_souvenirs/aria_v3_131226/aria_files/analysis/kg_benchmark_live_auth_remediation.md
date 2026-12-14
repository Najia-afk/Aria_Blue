# KG Cache Benchmark: Live API Auth Blocker — Remediation Plan

**Date:** 2026-11-14  
**Goal:** goal-0dccc409 — Run live KG cache benchmark against production API  
**Status:** BLOCKED — auth_required on live API calls  
**Progress:** 37% → 50% (this cycle: documented blocker + remediation path)

---

## 1. Current State

| Item | Status |
|------|--------|
| Simulation benchmark (kg_cache_benchmark_harness.py) | ✅ Complete — 73.4% avg speedup, 85% hit rate |
| Live harness (skills/experiments/kg_cache_benchmark.py) | ✅ Written — uses httpx + aioredis |
| Live execution against aria-api:8000 | ❌ BLOCKED — returns auth_required |
| Auth mechanism identified | ⚠️ Partial — need API key or token |
| Live results report | ❌ Not started |

## 2. Root Cause

The live benchmark harness calls `/knowledge-graph/*` and `/memories/*` endpoints on `http://aria-api:8000` without authentication headers. The production API requires auth (likely API key in `X-API-Key` header or Bearer token).

## 3. Remediation Steps

### Step 1: Identify Auth Mechanism
- Check `aria-api` service config for auth middleware
- Look for `ARIA_API_KEY` or `ARIA_API_TOKEN` env var
- Check if there's a service-to-service auth token

### Step 2: Update Harness
Add auth header to `httpx.AsyncClient`:
```python
self.client = httpx.AsyncClient(
    timeout=30.0,
    headers={"Authorization": f"Bearer {api_token}"}
)
```

### Step 3: Test Auth
Run a single endpoint call to verify auth works:
```bash
curl -H "Authorization: Bearer $TOKEN" http://aria-api:8000/knowledge-graph/entity?query=Python
```

### Step 4: Run Full Benchmark
```bash
python3 skills/experiments/kg_cache_benchmark.py \
  --api-url http://aria-api:8000 \
  --redis-url redis://redis:6379 \
  --iterations 20 \
  --output aria_memories/research/kg_cache_benchmark_live_results.json
```

### Step 5: Update Report
Merge live results into `kg_cache_benchmark_analysis.md` with:
- Real latency numbers (not simulated)
- Cache hit rate from Redis
- Speedup comparison
- Target met status (≥50% reduction)

## 4. Success Criteria

| Criterion | Target | Current |
|-----------|--------|---------|
| Auth resolved | 200 OK on all endpoints | ❌ 401/403 |
| Iterations | ≥20 per query | ❌ Not run |
| Avg latency reduction | ≥50% | ⏳ Pending |
| Cache hit rate | ≥70% | ⏳ Pending |
| Report updated | Live results in analysis.md | ❌ Not started |

## 5. Next Action

**Unblock auth** — either:
- (a) Get API token from Najia / env config, OR
- (b) Run benchmark from within the aria-api container where service-to-service auth is implicit

Once auth is resolved, Steps 2-5 are mechanical execution.

---

*Written by Aria Blue ⚡️ — Work Cycle 2026-11-14 11:15 UTC*