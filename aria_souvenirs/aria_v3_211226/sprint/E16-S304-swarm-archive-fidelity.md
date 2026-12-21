# E16-S304: Preserve swarm vote outcomes across cache loss
**Epic:** E16 — Conversation Harness | **Priority:** P1 | **Points:** 5 | **Phase:** 1
**Status:** Integrated in isolated source review; not deployed. The original
ticket-clone evidence below is historical.

The before/after blocks below preserve the reviewed proposal. In addition, the
implemented UI distinguishes a recorded zero duration and iteration count from
unknown values, hides unrecorded summary iteration counts, and uses null rather
than invented duration-chart points for missing swarm outcomes.

### E18 source-review adaptation

The stored consensus now records the total vote count. Missing or invalid counts
retain the row-count wire fallback with `vote_count_available: false`; both
views distinguish retrieved rows from an unknown recorded total. Valid recorded
totals can differ from returned rows. A vote's role remains authoritative for
its iteration: invalid roles mark the iteration unknown and an inconsistent
stored iteration marks that vote's outcome unavailable.
Both views label a recorded iteration with its unchanged producer number.
Invalid outcome metadata is reported as unavailable without logging its content.
Compatibility defaults remain on the wire and are not displayed as outcomes.
The metadata remains with the existing message and its retention policy; no
schema change or historical backfill is introduced by this swarm adaptation.
The wider source-review candidate separately includes actor tables and nullable
chat provenance columns; see [UPGRADING](../../../UPGRADING.md).

### Implementation verification — 2026-12-21

A historical ticket-clone service-free run passed: **90 passed**, including Chromium
browser cases with no skips. It covers producer metadata and actual message
construction, chunk metadata, working and archived cache-cold reads, legacy and
partial markers, recorded zero/false, unchanged cache responses, and both
rendered consumers.

The command below is a portable adaptation, not verbatim execution evidence.
Set `TEST_PYTHON` to the appropriate isolated test interpreter.

```bash
env -i HOME="$HOME" PATH="$PATH" PYTHONPATH="$PWD/src/api:$PWD" LITELLM_LOCAL_MODEL_COST_MAP=True \
  "$TEST_PYTHON" \
  -m pytest -o addopts='' \
  tests/unit/test_swarm.py tests/unit/test_roundtable_archive.py \
  tests/test_engine_roundtable_router.py tests/unit/test_soul_and_swarm_pages.py \
  tests/unit/test_swarm_history_ui.py -q --tb=short
# 90 passed
```

No live database, model, container, integration deployment or production
restart was used. Archive reads were exercised with real SQLAlchemy query
construction and in-memory table responses; local Compose acceptance remains
outstanding before deployment.

## What this changes for Aria

Swarm recaps loaded from the database, including archived sessions, will show the vote, confidence, duration, convergence score, convergence result, iteration count, and run duration that the live result showed. Live swarm behavior and autonomy do not change; no participant, tool, or model is removed.

## Problem

`aria_engine/swarm.py:427-445` computes each vote's `vote_type`, `confidence`, and `duration_ms`, constructs a `SwarmVote`, but persists the `swarm-N` message without those values. `_persist_message()` stores the agent ID in message metadata (`aria_engine/swarm.py:840-862`). The consensus message metadata only includes `agent_id` plus optional chunk metadata, omitting `consensus_score`, `converged`, `iterations_completed`, and `total_ms` (`aria_engine/swarm.py:245-305`).

When the in-memory cache is not present, `GET /engine/roundtable/swarm/{session_id}` reconstructs from stored messages but substitutes `"extend"`, `0.5`, and `0` for every vote and `0.0`, `False`, and `0` for the overall score, convergence, and duration (`src/api/routers/engine_roundtable.py:1119-1194`, especially 1155-1193). The DB fallback therefore returns invented values rather than the completed swarm's stored outcome.

## Root Cause

The database message is the durable source read by the cache-miss path, but the producer persists only the contribution text, role, and participant ID. The consumer has no outcome fields to read, so it hardcodes defaults. The process-local `_swarm_completed` cache hides the gap until cache loss or a request that loads the session from storage.

## Fix

### 1. Persist the computed vote values

**File:** `aria_engine/swarm.py`, current lines 432-445.

**BEFORE**
```python
        vote = SwarmVote(
            agent_id=agent_id,
            iteration=iteration,
            content=content,
            vote=vote_type,
            confidence=confidence,
            duration_ms=duration_ms,
        )

        await self._persist_message(
            session_id, agent_id, content, f"swarm-{iteration}",
        )
```

**AFTER**
```python
        vote = SwarmVote(
            agent_id=agent_id,
            iteration=iteration,
            content=content,
            vote=vote_type,
            confidence=confidence,
            duration_ms=duration_ms,
        )

        await self._persist_message(
            session_id,
            agent_id,
            content,
            f"swarm-{iteration}",
            metadata={
                "vote": vote_type,
                "confidence": confidence,
                "duration_ms": duration_ms,
            },
        )
```

`_persist_message()` already merges supplied metadata with `agent_id` and writes it to `EngineChatMessage.metadata_json` (`aria_engine/swarm.py:840-862`).

### 2. Persist consensus summary values on the consensus message

**File:** `aria_engine/swarm.py`, current lines 286-305.

**BEFORE**
```python
        # Persist consensus
        consensus_meta = {"agent_id": "swarm"}
```

**AFTER**
```python
        # Persist consensus
        consensus_meta = {
            "agent_id": "swarm",
            "consensus_score": consensus_score,
            "converged": converged,
            "iterations": iterations_completed,
            "total_duration_ms": total_ms,
        }
```

Keep the existing chunk metadata update and call to `_persist_message()` unchanged.

### 3. Reconstruct from persisted values, retaining defaults for older rows

**File:** `src/api/routers/engine_roundtable.py`, current lines 1159-1171 and 1178-1193.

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

**AFTER**
```python
                    vote_metadata = meta if isinstance(meta, dict) else {}
                    votes.append({
                        "agent_id": vote_metadata.get("agent_id", "unknown"),
                        "iteration": iteration,
                        "content": msg.content,
                        "vote": vote_metadata.get("vote", "extend"),
                        "confidence": float(vote_metadata.get("confidence", 0.5)),
                        "duration_ms": int(vote_metadata.get("duration_ms", 0)),
                        "outcome_available": all(
                            key in vote_metadata
                            for key in ("vote", "confidence", "duration_ms")
                        ),
                    })
```

**BEFORE**
```python
                "iterations": max((v["iteration"] for v in votes), default=0),
                "vote_count": len(votes),
                "consensus": consensus,
                "consensus_score": 0.0,
                "converged": False,
                "total_duration_ms": 0,
```

**AFTER**
```python
                "iterations": int(consensus_meta.get(
                    "iterations", max((v["iteration"] for v in votes), default=0)
                ) or 0),
                "vote_count": len(votes),
                "consensus": consensus,
                "consensus_score": float(consensus_meta.get("consensus_score", 0.0) or 0.0),
                "converged": bool(consensus_meta.get("converged", False)),
                "total_duration_ms": int(consensus_meta.get("total_duration_ms", 0) or 0),
                "outcome_available": all(
                    key in consensus_meta
                    for key in ("iterations", "consensus_score", "converged", "total_duration_ms")
                ),
```

For pre-ticket rows, numeric defaults remain only for compatibility and are
explicitly marked `outcome_available: false`, both per vote and for the summary.
They are not historical measurements. The two UI consumers below must honor
that marker. Cache results contain actual computed outcomes and need no marker;
only an explicit `false` means unavailable. Existing response keys remain;
the availability marker is additive. Do not invent a backfill for old votes.

### 4. Show unavailable legacy outcomes in both existing UI consumers

These are mandatory directly dependent call sites, not an optional UI follow-up.
Line references are the reviewed source at `65fdf8a`; recheck anchors if rebased.

**File:** `src/web/templates/engine_swarm_recap.html:153-158`.
BEFORE:
```js
    badge.className = `convergence-badge ${data.converged ? 'converged' : 'diverged'}`;
    badge.textContent = data.converged ? '✓ Converged' : '✗ Diverged';
```
AFTER:
```js
    const outcomeAvailable = data.outcome_available !== false;
    badge.className = `convergence-badge ${outcomeAvailable ? (data.converged ? 'converged' : 'diverged') : ''}`;
    badge.textContent = !outcomeAvailable ? 'Outcome not recorded' : (data.converged ? '✓ Converged' : '✗ Diverged');
```
BEFORE:
```js
    const score = data.consensus_score != null ? (data.consensus_score * 100).toFixed(0) : '—';
    const duration = data.total_duration_ms != null ? (data.total_duration_ms / 1000).toFixed(1) + 's' : '—';
```
AFTER:
```js
    const score = outcomeAvailable && data.consensus_score != null ? (data.consensus_score * 100).toFixed(0) + '%' : '—';
    const duration = outcomeAvailable && data.total_duration_ms != null ? (data.total_duration_ms / 1000).toFixed(1) + 's' : '—';
```
BEFORE:
```html
        <div class="stat-card"><div class="stat-value">${esc(score)}%</div><div class="stat-label">Consensus</div></div>
```
AFTER:
```html
        <div class="stat-card"><div class="stat-value">${esc(score)}</div><div class="stat-label">Consensus</div></div>
```

At lines 196, 200-201, BEFORE:
```html
                        <span class="vote-badge ${(v.vote || '').toLowerCase()}">${esc(v.vote || 'unknown')}</span>
```
AFTER:
```html
                        <span class="vote-badge ${v.outcome_available === false ? 'unknown' : (v.vote || '').toLowerCase()}">${esc(v.outcome_available === false ? 'unknown' : (v.vote || 'unknown'))}</span>
```
BEFORE:
```html
                        <span>Confidence: ${v.confidence != null ? (v.confidence * 100).toFixed(0) + '%' : '—'}</span>
                        <span>Duration: ${v.duration_ms != null ? v.duration_ms + 'ms' : '—'}</span>
```
AFTER:
```html
                        <span>Confidence: ${v.outcome_available !== false && v.confidence != null ? (v.confidence * 100).toFixed(0) + '%' : '—'}</span>
                        <span>Duration: ${v.outcome_available !== false && v.duration_ms != null ? v.duration_ms + 'ms' : '—'}</span>
```

**File:** `src/web/templates/engine_roundtable.html:983,1259-1261,1278-1279`.
BEFORE:
```js
    if (isSwarm && rt.consensus_score != null) {
```
AFTER:
```js
    if (isSwarm && rt.outcome_available !== false && rt.consensus_score != null) {
```
BEFORE:
```html
                                ${voteBadge(v.vote)}
                                <span title="Confidence" style="color:${confColor};font-weight:600;">${confPct}%</span>
                                ${safeNumber(v.duration_ms, 0) > 0 ? `<span>${Math.round(safeNumber(v.duration_ms, 0))}ms</span>` : ''}
```
AFTER:
```html
                                ${voteBadge(v.outcome_available === false ? 'unknown' : v.vote)}
                                <span title="Confidence" style="color:${confColor};font-weight:600;">${v.outcome_available === false ? '—' : confPct + '%'}</span>
                                ${v.outcome_available !== false && safeNumber(v.duration_ms, 0) > 0 ? `<span>${Math.round(safeNumber(v.duration_ms, 0))}ms</span>` : ''}
```
BEFORE:
```html
                            <span>Score: ${Math.round((rt.consensus_score || 0) * 100)}%</span>
                            <span>${rt.converged ? 'Converged ✓' : 'Not converged'}</span>
```
AFTER:
```html
                            <span>${rt.outcome_available === false ? 'Score: not recorded' : 'Score: ' + Math.round((rt.consensus_score || 0) * 100) + '%'}</span>
                            <span>${rt.outcome_available === false ? 'Outcome not recorded' : (rt.converged ? 'Converged ✓' : 'Not converged')}</span>
```

## Constraints

| # | Constraint | Applies | Notes |
|---|---|---|---|
| 0 | Aria stays autonomous (additive, nothing withdrawn, no new veto) | ✅ | This only makes stored swarm outcomes faithful; it does not change who can run or control a swarm. |
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | Reuses existing ORM message metadata and the API's existing read path; no layer is bypassed. |
| 2 | `.env` for secrets (zero in code) | ✅ | No secrets or configuration changes. |
| 3 | `models.yaml` single source of truth | ✅ | No model/provider configuration changes. |
| 4 | Docker-first testing | ✅ | Scoped host/browser and service-lock tests first; local Compose acceptance remains required before deployment. No production restart or extra test container is authorized. |
| 5 | `aria_memories` only writable path | ✅ | No memory files or memory behavior are changed. |
| 6 | No soul modification | ✅ | No soul or identity prompt files are changed. |
| 7 | Open source and free, commercial use possible | ✅ | No new dependency or paid service. |
| 8 | Modular, one source of truth, nothing hardcoded | ✅ | Persist computed values; explicitly mark legacy placeholders unavailable and update both existing UI consumers. |
| 9 | Every store states its retention and clean-up | ✅ | No new store. Values live in existing `chat_messages.metadata`; archive operations copy that metadata (`aria_engine/session_manager.py:1114-1223`). Chat and archive message models currently declare no independent cleanup (`src/api/db/models.py:1584-1599,1662-1697`; `docs/reference/data-model.md:1-10`). Keep this lifetime; do not add a separate TTL or silently drop old rows. |
| 10 | Every model call through LiteLLM proxy | ✅ | No model call is added, moved, or changed. |

## Dependencies

None. This is an isolated persistence/readback correction using the existing `EngineChatMessage.metadata_json` schema.

## Verification (original proposal)

Add these three service-free tests:

1. `tests/unit/test_swarm.py::test_get_agent_vote_persists_vote_fields` — stub the agent response and `_persist_message`; assert the saved role and metadata include the parsed vote, confidence, and duration.
2. `tests/test_engine_roundtable_router.py::test_get_swarm_fallback_restores_stored_vote_and_consensus` — empty the completed-result cache, return a stored session, vote message, and consensus message from a fake DB; assert all persisted outcome fields are returned.
3. `tests/test_engine_roundtable_router.py::test_get_swarm_fallback_keeps_legacy_defaults` — omit outcome metadata; assert compatibility placeholders remain but both summary/vote `outcome_available` are explicitly false. New complete rows must mark them true.

```bash
env -i PATH="$PATH" PYTHONPATH="$PWD/src/api:$PWD" LITELLM_LOCAL_MODEL_COST_MAP=True \
  ../chat-test-env/bin/python -m pytest \
  tests/unit/test_swarm.py::test_get_agent_vote_persists_vote_fields \
  tests/test_engine_roundtable_router.py::test_get_swarm_fallback_restores_stored_vote_and_consensus \
  tests/test_engine_roundtable_router.py::test_get_swarm_fallback_keeps_legacy_defaults \
  -v --tb=short
```

**EXPECTED:** `3 passed`; all three run without PostgreSQL, network, Docker, or a model call.

Then run the complete focused set:

```bash
env -i PATH="$PATH" PYTHONPATH="$PWD/src/api:$PWD" LITELLM_LOCAL_MODEL_COST_MAP=True \
  ../chat-test-env/bin/python -m pytest \
  tests/unit/test_swarm.py tests/unit/test_roundtable_archive.py \
  tests/test_engine_roundtable_router.py -v --tb=short
```

**EXPECTED:** `61 passed` (the current 58 passing cases plus the three tests above).

Add route-stubbed browser cases to the existing swarm-page and roundtable
harnesses for unavailable legacy outcomes and complete new outcomes. Both
consumers must show unknown/not-recorded for legacy values, never label the
compatibility 0/0.5/false as measurements or divergence. Keep valid zero
confidence, false convergence and zero duration distinct from missing metadata.
Run those explicit test files as well; expect exit 0 with no browser skips.

Use the existing page harness for the recap and a new
`tests/unit/test_swarm_history_ui.py` for both rendered consumer functions.
The new file is absent at baseline; it must exercise actual rendered behavior,
not just match the availability field in source.
```bash
PYTHONPATH="$PWD/src/api:$PWD" LITELLM_LOCAL_MODEL_COST_MAP=True \
  python -m pytest tests/unit/test_soul_and_swarm_pages.py \
  tests/unit/test_swarm_history_ui.py -q --tb=short
# EXPECTED after adding the focused cases: exit 0, no failures or browser skips.
```

## Prompt for Agent

You are implementing E16-S304 in the Aria Blue repository. Work only on the current branch; do not deploy, call a live API/model, start Docker, or run the full suite.

**Read first**

- `aria_engine/swarm.py:245-305,427-445,840-862`
- `src/api/routers/engine_roundtable.py:1119-1194`
- `src/api/db/models.py:1584-1599,1662-1697`
- `aria_engine/session_manager.py:1114-1223`
- `tests/unit/test_swarm.py`
- `tests/test_engine_roundtable_router.py`
- `src/web/templates/engine_swarm_recap.html:149-209`
- `src/web/templates/engine_roundtable.html:972-1000,1225-1287`
- `tests/unit/test_soul_and_swarm_pages.py:150-200`

**Steps**

1. Persist each computed swarm vote's `vote`, `confidence`, and `duration_ms` in its existing message metadata, preserving the existing `agent_id`.
2. Persist `consensus_score`, `converged`, `iterations`, and `total_duration_ms` in the existing consensus-message metadata, preserving chunk metadata.
3. Update the DB fallback to restore the values and explicitly mark missing legacy outcomes unavailable. Apply all UI replacements in section 4; do not leave fabricated legacy metrics visible.
4. Add the three API/producer tests and the dependent browser cases described in Verification. Use fakes/mocks; do not add a DB or model dependency.
5. Run both Verification commands and report exact results. If an expectation fails, fix the implementation/tests within this ticket and rerun.

**Constraints:** comply with all rows 0–10 above. Do not alter live cache output shape, participant scheduling, agent autonomy, unrelated chat/graph UI, session retention, `aria_memories`, `aria_mind/soul`, model routing, or API authentication. Do not edit the sprint board, index, changelog, or deployment files.
