# E12 · S-101 — Restore focus reads and make persona changes effective

**P1 · Phase 1 (agent reliability) · 8 points · HOLD** — Owner: agent runtime + skills. Review baseline `7267710` (Oct 18, 2026). Proposed changes only; no live switch performed.

Review gates: no implementation dependency; S-100 gates production rollout. SRE: `aria_engine/agent_pool.py:212–247` must distinguish a lookup error from an absent profile, surface the former and retry successfully before claiming activation. PO: test A → B on the actual serving worker and after restart; verify B exactly once, no A, and distinguish configured from effective profile. The draft below does not yet meet these gates.

## Evidence and limits

“Post Oct 18” starts 2026-10-19 00:00 UTC. At 2026-12-14 02:07 UTC, local web GET `/api/skills/stats?hours=1346` on port 5050 returned 109 skill names, **73,532 invocations: 69,092 successes, 4,440 failures**. Summed `total`, `successes`, `failures` across `stats`; counts reconcile. This strict subset starts ~00:07 UTC. Adjacent `hours=1347` returned 73,534 / 69,094 / 4,440, including ~53 minutes before cutoff. Not an exact calendar total: independent rolling reads, no historical completeness guarantee.

| Skill (1346 h) | Success | Failure |
|---|---:|---:|
| api_client | 49,168 | 3,638 |
| skill_guide | 418 | 198 |
| focus | 0 | 146 |
| browser | 934 | 69 |
| list_artifacts | 0 | 66 |
| sandbox | 5,462 | 57 |

- Focus also 0/146 in the wider read. `/api/skills/stats/focus?hours=1346`: latest 100 all failed; only 25 returned (Dec 5–13), 13 `focus__status`, 12 `focus__list`, all `HTTPStatusError`. **Not 146 failed switches.** No activation in that sample; earlier tool breakdown, historical transitions and actual prompt application unknown.
- GET `/api/engine/focus` and `/api/engine/agents`: eight enabled profiles, eleven agents with a focus label; nine match five distinct enabled profiles, two unmatched. Snapshot ≠ switch history. No reassignment or identity inference. `:8000/metrics` exposes skill calls/errors/executions but no focus-labelled total observed; not a dated ledger.
- `docker logs --since 2026-10-19T00:00:00Z --until 2026-12-14T02:06:38Z aria-api` reduced in memory: 147 lines matching `engine/focus|focus__|focus skill`, 131 also containing `401`, none containing `focus__activate`. Corresponding marker scan on engine/brain found none. These are line counts, not correlated requests; retention and deployment parity unknown. Direct unauthenticated GET `:8000/api/engine/focus` returned 401; web GET succeeded. No secrets, request bodies, prompts or identifiers recorded.

## Verified chain and cause

1. `src/api/db/models.py:1051–1065,1082–1094`: `aria_engine.agent_state` PK `agent_id`, nullable `focus_type` without declared FK; `focus_profiles` PK `focus_id`. PK lookups suffice. `:840–859` `aria_data.skill_invocations` has separate skill, descending time, success and agent indexes, no old/new focus. No migration; model definitions, not live index inspection.
2. `src/api/routers/engine_focus.py:267–323`: `/active` is a memory-backed L1/L2/L3 **level**, not a persona. `engine_agents.py:26–47,126–153` reads pool summaries and PATCHes `focus_type`; catch-all 404 can hide persistence failures. `skills.py:388–440,483–513,516–538` explains grouped counts, 100/25 detail caps and insights.
3. `src/web/templates/engine_focus.html:418` targets the profile catalog; `engine_agents.html:227–251,317` displays the summary label, not the applied overlay. `skill_stats.html:1089` fetches insights. No UI contract change.
4. `aria_skills/focus/skill.json:8–49`, `__init__.py:24–28,43–89,93–128,138–226`: standalone HTTP client omits the shared authentication setup; even 401 is marked healthy. List/status raise on HTTP errors; activation parses non-404 errors as profiles with `enabled` defaulting true. This explains a reproducible failure mode, not each historical error. `aria_skills/api_client/__init__.py:54–82,105–110,1284–1330,1352–1358` already owns authenticated transport and returns `SkillResult`.
5. Independent defect: `aria_engine/agent_pool.py:140–165,212–247,342–374,482–494,651–695` consumes cached `_focus_profile` but restore/spawn never populate it; PATCH changes the label before commit and never refreshes the overlay. No `process()` stale-cache guard despite skill lines 151–153. A successful summary alone cannot prove a changed persona. Scope: same pool, next turn; not cross-worker propagation or live profile-editor invalidation.

## Exact replacement blocks (before → after, unified diff)

`aria_skills/focus/__init__.py` — own a standard API client, one attempt per operation so PATCH isn't replayed; retain aliases, compact data and addon stripping.

```diff
-ARIA_API_BASE = os.environ.get("ARIA_API_URL", "http://aria-api:8000/api")
+from aria_skills.api_client import AriaAPIClient
@@
-        try:
-            import httpx
-            self._http = httpx.AsyncClient(
-                base_url=ARIA_API_BASE,
-                timeout=15.0,
-            )
-            self._status = SkillStatus.AVAILABLE
-            return True
-        except ImportError:
-            self.logger.error("httpx not installed — focus skill unavailable")
-            self._status = SkillStatus.UNAVAILABLE
-            return False
+        self._http = AriaAPIClient(SkillConfig(
+            name="api_client", config={"timeout": 15, "max_retries": 1},
+        ))
+        ready = await self._http.initialize()
+        self._status = SkillStatus.AVAILABLE if ready else SkillStatus.UNAVAILABLE
+        return ready
@@
-            await self._http.aclose()
+            await self._http.close()
+            self._http = None
@@
-            if resp.status_code < 500:
+            if resp.success and isinstance(resp.data, list):
@@
-        resp.raise_for_status()
-        raw = resp.json()
+        if not resp.success:
+            return SkillResult.fail("Focus list unavailable")
+        raw = resp.data
@@
-        if resp.status_code == 404:
-            return SkillResult(success=False, data=None,
-                               error=f"Focus '{focus_id}' not found. "
-                                     "Use focus__list to see available profiles.")
-        resp.raise_for_status()
-        profile = resp.json()
+        if not resp.success or not isinstance(resp.data, dict):
+            return SkillResult.fail("Focus unavailable; check focus__list")
+        profile = resp.data
@@
-        Cache refresh: S73's process() stale-cache guard detects the focus_type
-        change on the very next LLM call and clears _focus_profile automatically.
-        No explicit cache-bust endpoint needed.
+        The serving pool publishes the profile after a committed update.
@@
-        if check.status_code == 404:
-            return SkillResult(
-                success=False, data=None,
-                error=f"Focus profile '{focus_id}' not found. "
-                      "Use focus__list to see available profiles.",
-            )
-        profile = check.json()
-        if not profile.get("enabled", True):
+        if not check.success or not isinstance(check.data, dict):
+            return SkillResult.fail("Focus lookup failed")
+        profile = check.data
+        if profile.get("focus_id") != focus_id or profile.get("enabled") is not True:
@@
-            json={"focus_type": focus_id},
+            data={"focus_type": focus_id},
         )
-        if patch.status_code == 404:
-            return SkillResult(success=False, data=None,
-                               error=f"Agent '{target}' not found.")
-        patch.raise_for_status()
+        if (not patch.success or not isinstance(patch.data, dict)
+                or patch.data.get("agent_id") != target
+                or patch.data.get("focus_type") != focus_id):
+            return SkillResult.fail("Focus update not confirmed")
@@
-        if resp.status_code == 404:
-            return SkillResult(success=False, data=None,
-                               error=f"Agent '{target}' not found.")
-        resp.raise_for_status()
-        agent = resp.json()
+        if not resp.success or not isinstance(resp.data, dict):
+            return SkillResult.fail("Agent status unavailable")
+        agent = resp.data
```

`aria_engine/agent_pool.py` — use existing loader for restore/spawn (unmatched labels remain base-only). Stage explicit updates in one transaction and publish only after commit, without an intervening await. Preserve non-focus PATCH fields.

Loader exception branch at lines 240–247: surface failure rather than publishing an agent with a misleading label. Test retry at the caller, not inside the transaction.

```diff
                 self.focus_type,
                 exc,
             )
-            self._focus_profile = None
+            raise EngineError("Focus profile lookup failed") from exc
```

```diff
             agent._llm_gateway = self._llm_gateway
+            await agent.load_focus_profile(self._db_engine)
             self._agents[row.agent_id] = agent
@@
         agent._llm_gateway = self._llm_gateway
+        await agent.load_focus_profile(self._db_engine)
         self._agents[agent_id] = agent
@@
-        if model is not None:
-            agent.model = model
-        if system_prompt is not None:
-            agent.system_prompt = system_prompt
-        if focus_type is not None:
-            agent.focus_type = focus_type
-        if temperature is not None:
-            agent.temperature = temperature
-        if skills is not None:
-            agent.skills = skills
-
         update_vals: dict[str, Any] = {"updated_at": func.now()}
@@
-        async with self._db_engine.begin() as conn:
-            await conn.execute(
+        from db.models import FocusProfileEntry
+        from sqlalchemy.ext.asyncio import AsyncSession
+
+        async with AsyncSession(self._db_engine) as session, session.begin():
+            if focus_type is not None:
+                profile = await session.scalar(
+                    select(FocusProfileEntry).where(
+                        FocusProfileEntry.focus_id == focus_type,
+                        FocusProfileEntry.enabled.is_(True),
+                    ).with_for_update(read=True)
+                )
+                if profile is None:
+                    raise EngineError("Focus unavailable")
+                overlay = profile.to_dict()
+            saved = await session.scalar(
                 update(EngineAgentState)
                 .where(EngineAgentState.agent_id == agent_id)
                 .values(**update_vals)
+                .returning(EngineAgentState.agent_id)
             )
+            if saved is None:
+                raise EngineError("Agent unavailable")
+        for key, value in update_vals.items():
+            if key != "updated_at":
+                setattr(agent, key, value)
+        if focus_type is not None:
+            agent._focus_profile = overlay
         return agent
```

## Constraints and dependencies

| Constraint | Enforced boundary |
|---|---|
| Layering | Web → API; skill → `api_client` → API → existing engine/ORM. No skill SQL, direct transport or new route. |
| `.env` | Existing deployment injection only; never read, log, copy or edit secrets. |
| `models.yaml` | `aria_models/models.yaml` remains authoritative; no model literals or catalog edits. |
| Docker first | Isolated CI container, mounted checkout, mock HTTP/LLM and persistence; no live PATCH, seed or restart. |
| Memories-only Aria writes | Aria filesystem output only under `aria_memories/`; no runtime source writes. Existing authorized operator/API config persistence only. |
| Immutable soul | Never edit `aria_mind/soul/` or replace base identity; append one enabled overlay only. |

Requires working shared client configuration, an existing agent and enabled profile, engine CI image with pytest and DB models. No migration, new secret, UI release or dependency on fixing other failing skills. Before rollout confirm operator authorization for existing agent PATCH and process topology; if workers differ, require separate propagation work before claiming global activation. Do not guess mappings for the two unmatched labels.

## Autonomous implementation prompt / CI

1. From repo root read `src/api/db/models.py:840–859,1051–1135`, `src/api/routers/{engine_focus.py:267–323,engine_agents.py:26–47 and 126–153,skills.py:388–440 and 483–538}` and the web ranges above. Check baseline drift; preserve API shapes and level semantics.
2. Read `aria_skills/base.py:79–116`, `aria_skills/api_client/__init__.py:54–110,1284–1358`, `aria_skills/focus/{skill.json:1–55,__init__.py:18–226}`, `aria_engine/agent_pool.py:116–247,330–376,482–499,651–695`, `stacks/brain/docker-compose.yml:80–100`. Use only synthetic profiles and agent IDs.
3. First add `tests/test_persona_switch.py` with fake transport, transactional session and capturing gateway. Reproduce false healthy 401 and A→B label-only switch before implementing. Cover successful list/get/status, addon omission, failed lookup (401/403/404/5xx), disabled or mismatched profile → no PATCH; failed or mismatched PATCH → no confirmation. Verify exactly one successful PATCH, restore/spawn, missing row, rollback, unrelated edits, unmatched base-only and next turn base+B once with no A, no DB call inside `process()`.
4. Apply both diffs only to named files, keep imports grouped. In disposable CI with isolated configuration run:

   ```sh
   docker compose -f stacks/brain/docker-compose.yml run --rm --no-deps \
     --entrypoint python aria-engine -B -m pytest -p no:cacheprovider -q \
     tests/test_persona_switch.py tests/test_architecture.py
   git diff --check
   ```

5. Expected: regressions fail before, pass after, architecture green, both exits 0. Missing runner/dependency is blocked, not passed. Report test counts and remaining unknowns without private payloads. No CI executed for this planning-only review. Roll back skill and pool changes together if confirmation diverges from the captured next turn; never rewrite historical telemetry.
