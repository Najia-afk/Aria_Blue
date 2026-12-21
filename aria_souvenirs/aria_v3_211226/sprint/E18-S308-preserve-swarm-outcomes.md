# E18-S308: Preserve swarm vote and consensus evidence
**Epic:** E18 — Memory-stack reliability | **Priority:** P1 | **Points:** 3 | **Phase:** 1

**Review status:** Provisional ID. A reconciled swarm adaptation is included
in isolated source-review merge `88df1ebab74a329b6605c1cabe52df8a981139ca`
and described in [E16-S304](E16-S304-swarm-archive-fidelity.md). It is not
deployed. The original proposal below is historical; final combined runtime
acceptance remains open. Unlike the original `None` proposal, the reconciled
wire response retains numeric and boolean compatibility defaults with
availability markers; those defaults are not recorded outcomes.

## What this changes for Aria
Swarm details loaded from the database after process-local results are gone will report the persisted votes, confidence, duration, consensus score, convergence, and elapsed time. Older records that never stored those values will report them as unknown instead of inventing neutral values. Swarm execution and agent selection remain unchanged.

## Problem
- `aria_engine/swarm.py:288-309`: the consensus message stores only `agent_id` and optional chunk metadata; `SwarmResult` already has `consensus_score`, `converged`, `iterations`, and `total_duration_ms`.
- `aria_engine/swarm.py:432-444`: each `SwarmVote` has parsed `vote`, `confidence`, and `duration_ms`, but `_persist_message` is called without those fields.
- `src/api/routers/engine_roundtable.py:1133-1194`: the database fallback fabricates `"extend"`, `0.5`, and `0` for every stored vote and returns `0.0`, `False`, and `0` for the consensus result.

## Root Cause
The live `SwarmResult` contains the evidence, but `_persist_message` only writes the message content and metadata supplied by its caller. The fallback route has no stored vote or consensus metrics to read, so its hardcoded defaults are not observations of the completed swarm.

## Fix
Persist the already-computed fields in the existing message metadata and read them back. Do not add a table, model call, or persistence destination. Treat absent metadata on legacy rows as unknown (`None`) rather than a fabricated result.

### `aria_engine/swarm.py:288-309` — consensus message metadata

**BEFORE**
```python
        # Persist consensus
        consensus_meta = {"agent_id": "swarm"}
        if consensus_chunk_meta:
            consensus_meta.update(
                {
                    "chunked_mode": True,
                    "chunk_count": int(consensus_chunk_meta.get("chunk_count", 0)),
                    "chunk_notice": consensus_chunk_meta.get("notice"),
                    "chunk_kind": consensus_chunk_meta.get("kind"),
                }
            )
```

**AFTER**
```python
        # Persist consensus
        consensus_meta = {
            "agent_id": "swarm",
            "consensus_score": consensus_score,
            "converged": converged,
            "iterations": iterations_completed,
            "vote_count": len(all_votes),
            "total_duration_ms": total_ms,
        }
        if consensus_chunk_meta:
            consensus_meta.update(
                {
                    "chunked_mode": True,
                    "chunk_count": int(consensus_chunk_meta.get("chunk_count", 0)),
                    "chunk_notice": consensus_chunk_meta.get("notice"),
                    "chunk_kind": consensus_chunk_meta.get("kind"),
                }
            )
```

### `aria_engine/swarm.py:432-444` — vote message metadata

**BEFORE**
```python
        await self._persist_message(
            session_id, agent_id, content, f"swarm-{iteration}",
        )
```

**AFTER**
```python
        await self._persist_message(
            session_id,
            agent_id,
            content,
            f"swarm-{iteration}",
            metadata={
                "iteration": vote.iteration,
                "vote": vote.vote,
                "confidence": vote.confidence,
                "duration_ms": vote.duration_ms,
            },
        )
```

### `src/api/routers/engine_roundtable.py:1150-1194` — database fallback

**BEFORE**
```python
                    votes.append({
                        "agent_id": meta.get("agent_id", "unknown"),
                        "iteration": iteration,
                        "content": msg.content,
                        "vote": "extend",
                        "confidence": 0.5,
                        "duration_ms": 0,
                    })
```
```python
                "consensus_score": 0.0,
                "converged": False,
                "total_duration_ms": 0,
```

**AFTER**
```python
                    confidence = meta.get("confidence")
                    duration_ms = meta.get("duration_ms")
                    vote_type = meta.get("vote")
                    votes.append({
                        "agent_id": meta.get("agent_id", "unknown"),
                        "iteration": iteration,
                        "content": msg.content,
                        "vote": vote_type if isinstance(vote_type, str) else None,
                        "confidence": confidence if isinstance(confidence, (int, float)) else None,
                        "duration_ms": duration_ms if isinstance(duration_ms, int) else None,
                    })
```
```python
                "consensus_score": consensus_meta.get("consensus_score")
                if isinstance(consensus_meta.get("consensus_score"), (int, float)) else None,
                "converged": consensus_meta.get("converged")
                if isinstance(consensus_meta.get("converged"), bool) else None,
                "total_duration_ms": consensus_meta.get("total_duration_ms")
                if isinstance(consensus_meta.get("total_duration_ms"), int) else None,
```

Add focused tests in `tests/test_engine_roundtable_router.py` (or an existing unit test module) proving new-format persistence round-trips the actual metrics and legacy rows return unknown values. Existing message retention and archive cleanup remain authoritative; metadata follows the message and is deleted/archived with it.

### `src/web/templates/engine_swarm_recap.html:152-154` and `src/web/templates/engine_roundtable.html:991,1278-1279` — show unknown outcomes honestly

**BEFORE — swarm recap detail**
```javascript
    badge.className = `convergence-badge ${data.converged ? 'converged' : 'diverged'}`;
    badge.textContent = data.converged ? '✓ Converged' : '✗ Diverged';
```

**AFTER**
```javascript
    const convergenceLabel = data.converged === true
        ? '✓ Converged'
        : data.converged === false ? '✗ Diverged' : 'Unknown';
    badge.className = `convergence-badge ${
        data.converged === true ? 'converged' : data.converged === false ? 'diverged' : ''
    }`;
    badge.textContent = convergenceLabel;
```

    **BEFORE — swarm recap score**
    ```javascript
        const score = data.consensus_score != null ? (data.consensus_score * 100).toFixed(0) : '—';
    ```
    ```javascript
            <div class="stat-card"><div class="stat-value">${esc(score)}%</div><div class="stat-label">Consensus</div></div>
    ```

    **AFTER**
    ```javascript
        const score = data.consensus_score != null
            ? (data.consensus_score * 100).toFixed(0) + '%'
            : 'Unknown';
    ```
    ```javascript
            <div class="stat-card"><div class="stat-value">${esc(score)}</div><div class="stat-label">Consensus</div></div>
    ```

**BEFORE — roundtable detail**
```javascript
    if (isSwarm && rt.consensus_score != null) {
        consensusBox.style.display = 'block';
        const pct = Math.round(rt.consensus_score * 100);
        document.getElementById('consensus-bar').style.width = pct + '%';
        document.getElementById('consensus-score').textContent = pct + '%';
        document.getElementById('consensus-score').style.color =
            pct >= 70 ? '#22c55e' : pct >= 50 ? '#f59e0b' : '#ef4444';
        document.getElementById('swarm-iters').textContent = rt.iterations || '—';
        document.getElementById('swarm-converged').textContent = rt.converged ? 'Yes ✓' : 'No';
        document.getElementById('swarm-dominant').textContent = rt.dominant_vote || '—';
    } else {
        consensusBox.style.display = 'none';
    }
```

**AFTER**
```javascript
    if (isSwarm) {
        consensusBox.style.display = 'block';
        const pct = rt.consensus_score != null ? Math.round(rt.consensus_score * 100) : null;
        document.getElementById('consensus-bar').style.width = (pct ?? 0) + '%';
        document.getElementById('consensus-score').textContent = pct === null ? 'Unknown' : pct + '%';
        document.getElementById('consensus-score').style.color = pct === null
            ? '' : pct >= 70 ? '#22c55e' : pct >= 50 ? '#f59e0b' : '#ef4444';
        document.getElementById('swarm-iters').textContent = rt.iterations ?? '—';
        document.getElementById('swarm-converged').textContent =
            rt.converged === true ? 'Yes ✓' : rt.converged === false ? 'No' : 'Unknown';
        document.getElementById('swarm-dominant').textContent = rt.dominant_vote || '—';
    } else {
        consensusBox.style.display = 'none';
    }
```

**BEFORE — roundtable consensus card**
```javascript
                            <span>Score: ${Math.round((rt.consensus_score || 0) * 100)}%</span>
                            <span>${rt.converged ? 'Converged ✓' : 'Not converged'}</span>
```

**AFTER**
```javascript
                            <span>Score: ${rt.consensus_score != null ? Math.round(rt.consensus_score * 100) + '%' : 'Unknown'}</span>
                            <span>${rt.converged === true ? 'Converged ✓' : rt.converged === false ? 'Not converged' : 'Unknown'}</span>
```

Add browser/UI regressions in `tests/unit/test_soul_and_swarm_pages.py` asserting that a legacy response with null metrics renders “Unknown,” not “Diverged,” “Not converged,” or a 0% score.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 0 | Aria stays autonomous (additive, nothing withdrawn, no new veto) | ✅ | Adds evidence to existing persisted output; does not change agent decisions or tools. |
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | Reuses existing ORM message metadata and API fallback; no layer is bypassed. |
| 2 | `.env` for secrets (zero in code) | ✅ | No secrets or environment changes. |
| 3 | `models.yaml` single source of truth | ✅ | No model selection or model references. |
| 4 | Docker-first testing | ✅ | Must pass in local Compose before any deployment; do not start Compose beside active production services. |
| 5 | `aria_memories` only writable path | ✅ | No filesystem writes are added. |
| 6 | No soul modification | ✅ | No soul files are touched. |
| 7 | Open source and free, commercial use possible | ✅ | No dependencies or services are added. |
| 8 | Modular, one source of truth, nothing hardcoded | ✅ | Reads the values computed by `SwarmResult`; no duplicate outcome calculation. |
| 9 | Every store states its retention and clean-up | ✅ | Uses existing message metadata; it inherits existing message/archive retention and cleanup. |
| 10 | Every model call through LiteLLM | ✅ | This ticket makes no model calls. |

## Dependencies
None. The change uses the existing swarm result and message persistence path.

## Verification
Run from the isolated clone, never from the production-bound checkout:
```bash
python -m pytest tests/test_engine_roundtable_router.py -q
# EXPECTED: all tests pass, including live-result fidelity and legacy unknown-value cases.

python -m pytest tests/unit/test_soul_and_swarm_pages.py -q
# EXPECTED (web-enabled test environment): all tests pass, including unknown legacy metrics.
# The API-only host venv lacks Flask/Playwright; run this test in the web-enabled locked environment.

python tests/check_architecture.py
# EXPECTED: 0 errors; existing non-blocking warnings may remain.
```
The host run of `tests/unit/test_soul_and_swarm_pages.py` was skipped because Flask/Playwright are absent from the API-only venv; a Node runtime check of both changed renderers passed. Before deployment, run the UI test in the web-enabled locked environment and verify with `docker compose up` in an isolated, safe environment. Do not start or restart a Docker stack on the shared production host during this ticket.

## Prompt for Agent
Implement only E18-S308 in an isolated clone. Do not access or modify the production-bound checkout, production services, `.env`, runtime memory contents, soul files, or live agents.

**Files to read first**
- `prompts/sprint/ticket-format.md` and `prompts/sprint/execution-and-deploy.md`
- `aria_engine/swarm.py:250-315` and `420-450`
- `src/api/routers/engine_roundtable.py:1125-1200`
- `tests/test_engine_roundtable_router.py`
- `src/web/templates/engine_swarm_recap.html:145-165`
- `src/web/templates/engine_roundtable.html:980-1000` and `1268-1285`
- `tests/unit/test_soul_and_swarm_pages.py`

**Steps**
1. Recheck the ticket source excerpts and current diff before editing.
2. Persist vote and consensus evidence already computed by the swarm in existing message metadata.
3. Make the DB fallback read validated stored fields. For older messages without those fields, return unknown values rather than fabricated values.
4. Add focused tests for new-format round trips and legacy records. Ensure the UI renders unknown legacy metrics as unknown; keep live swarm behavior and response structure otherwise unchanged.
5. Run the verification commands above; report unavailable Docker/container gates without substituting a production run.
6. Review the final diff for unrelated files and commit only this ticket's changes on the agent's isolated branch.

**Applicable constraints:** 0–10, all as evaluated above. No deployment, restart, migration, live test, or model call is part of this ticket.
