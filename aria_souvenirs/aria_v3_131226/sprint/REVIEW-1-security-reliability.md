# REVIEW-1: security and reliability (guardrails owner)

Reviewed 2026-12-13 19:34–20:00 PST against the working tree (HEAD `7267710` + uncommitted changes). Tickets: S-104 to S-109 and S-103 Part B.

| Ticket | Verdict | Tonight? |
|---|---|---|
| S-104 artifact read contract | APPROVE WITH CHANGES | Yes, with R1–R3 |
| S-105 advertised tools | APPROVE WITH CHANGES | Yes, with R1–R3 |
| S-106 guardrail labels | APPROVE WITH CHANGES | Yes, with R1–R2 |
| S-107 skill_guide names | APPROVE | Yes |
| S-108 tool-name resolver | APPROVE WITH CHANGES | Yes, with R1 |
| S-109 input_guard crash | APPROVE WITH CHANGES | Yes, with R1–R2 |
| S-103 Part B upgrades | REJECT | No |

These are technical verdicts. `RECOVERY-2026-12-13.md:31-32` still says "hold all feature work pending unattended success"; lifting that is the owner's call.

## How this was checked

- Read-only. This file is the only file written. No container was started, and the live API and database were not contacted.
- All 41 BEFORE blocks in S-104 to S-109 match the current files exactly once, at the stated line. I re-checked at 19:50, after `chat_engine.py` and `streaming.py` were edited again at 19:44 (lines 1119 and 1840, below the ticket regions). **No BEFORE block in S-104 to S-109 fails to match.** The prose line references also still hold (`tool_registry.py:737-757`, `:806-827`, `:831`).
- **S-103 no longer matches.** All six Part A1 BEFORE lines in `stacks/brain/docker-compose.yml` are gone: four are already pinned and two are already upgraded. Every compose line reference after line 29 has drifted by 1 or 2.
- AFTER code for S-104, S-106, S-107, S-108 and S-109 was applied in memory and compiled; router, skill and resolver behaviour was exercised in-process, with reads only against the real `aria_memories` tree. S-105's manifest and prompt edits were applied in memory and checked against handler signatures.
- Baseline `tests/skills/test_input_guard.py` + `tests/unit/test_tool_contracts.py`: 24 passed. I did not run the ticket tests that need `tmp_path`, or `tests/test_engine_internals.py`.
- Host venv is Python 3.14.3; the containers run 3.13. The traversal results below were not re-run inside a container.
- Upstream version and CVE claims in S-103 were not verified, except the two Traefik tag digests.

## Cross-cutting findings

### X-1. Registered tools can reach any API route (exists today, not introduced by these tickets)

`aria_skills/api_client/__init__.py` builds URLs from model-written arguments, and httpx collapses `../`. Built offline with the real client, never sent:

- `api_client__update_goal(goal_id="../engine/agents/aria", skills=[...], system_prompt="...")` becomes `PATCH /api/engine/agents/aria` with that body (`__init__.py:346-383`; `**kwargs` goes into the body). That route persists an agent's skill list and system prompt (`src/api/routers/engine_agents.py:143-160`, `aria_engine/agent_pool.py:661`). The skill list is what the capability check enforces.
- `update_goal` or `update_hourly_goal` with `goal_id="../proposals/<id>", status="approved"` becomes `PATCH /api/proposals/<id>`, recorded with `reviewed_by` defaulting to `"najia"` (`src/api/schemas/requests.py:198-201`, `src/api/routers/proposals.py:84-105`).
- `get_goal("../proposals")` and `read_artifact(filename="../../skills/stats")` become arbitrary GETs.
- The `schedule` skill uses the same client: `schedule__enable_job(job_id="../engine/cron/<id>")` becomes `PUT /api/engine/cron/<id>`.

None of these tools is consent-gated. Exact fix, in `_request_with_retry` (`__init__.py:1284`), directly after the `if not self._client:` check:

```python
        # Tool arguments are model-written and are interpolated into paths; httpx
        # collapses "../", which would let one tool reach another router.
        if ".." in path.split("?", 1)[0].split("/"):
            raise ValueError(f"Unsafe API path (dot segment): {path!r}")
```

Verified in memory: all six escapes above are refused before any request; normal ids and a filename like `sub/file..v2.json` still pass. Skills with their own httpx clients were not audited. This is required by S-105 R1 and should land even if S-105 does not.

### X-2. Production moved during the review; saving a file is a deploy

- `aria-api` restarted at 19:44:36 and `aria-engine` at 19:44:50 PST (`docker inspect`), so production now runs the uncommitted tree. Any ticket edit on disk ships with the next restart by anyone.
- Prompt files reach live agents within 60 s of saving, with no restart (`aria_engine/prompts.py:68`, TTL cache). Skill modules are imported lazily (`tool_registry.py:455-465`), so an edited skill can load on first use. Manifests and engine code load only at start.
- **Do not deploy with `docker compose up -d`.** Compose config hashes differ from the running containers for `aria-db`, `litellm`, `docker-socket-proxy` and `certs-init` (the A1 digest pins), so `up -d` would recreate the database container. Use `docker restart aria-api aria-engine`, with the API first.

### X-3. No ticket states a rollback

`chat_engine.py`, `streaming.py`, `tool_registry.py`, `api_client/__init__.py` and `tests/unit/test_tool_contracts.py` carry other tickets' uncommitted work. `git checkout`, `git restore` or `git stash` on them would destroy it. Required in every ticket: "Rollback: reverse-apply each block (AFTER to BEFORE) and delete the appended tests; never use git checkout/restore/stash on these files."

---

## S-104: APPROVE WITH CHANGES

The AFTER code runs and does what the ticket says. On the real tree, `sort=newest&limit=1` returned the newest file with `total=3153`; all 50 listed `filename` values read back 200; 48 of 50 bare names resolved and the 2 duplicates stayed 404. No existing caller breaks: the route default stays `name`, and the web memory library uses `/files/memories`, not this route.

**Blocking: reading and listing outside `aria_memories` is left open, and Constraint 5 says otherwise.**

- `src/api/routers/artifacts.py:153-155` validates only `category`. `GET /artifacts/logs/%2e%2e/%2e%2e/pyproject.toml` returns **200 with the file content**, on the current code and on the S-104 AFTER code. httpx does not normalise `%2e%2e`, so the agent can send it through `api_client__read_artifact`. The middleware skips GETs (`security_middleware.py:240`). In the container the same shape reaches `/proc/self/environ` and `/app`; I did not test that.
- `artifacts.py:204` passes `pattern` straight to `rglob`. `pattern=../../../*` lists files in the home directory. With the AFTER code it also returns `total=27441` and `filename` values that start with `../`.
- Symlinks: neither the primary path nor the new basename branch checks the resolved path. There are no symlinks in `aria_memories` today, so this is by reading only.
- S-104 introduces no new reach, but it rewrites both routes and leaves these in.

Required changes:

- **R1.** Replace the Fix 2 AFTER block with:
  ```python
      _validate_path_segment(filename)
      filepath = ARIA_MEMORIES_PATH / category / filename
      if not filepath.exists():
          # Root-level fallback — e.g. /aria_memories/HEARTBEAT.md
          root_filepath = ARIA_MEMORIES_PATH / filename
          if root_filepath.exists() and root_filepath.is_file():
              filepath = root_filepath
          else:
              filepath = _resolve_artifact_miss(category, filename)
      if not filepath.resolve().is_relative_to(ARIA_MEMORIES_PATH.resolve()):
          raise HTTPException(status_code=404, detail=f"Artifact not found: {category}/{filename}")
  ```
- **R2.** In the Fix 3 AFTER block, add `_validate_path_segment(pattern)` on the line after `_validate_path_segment(category)`.
- **R3.** Append this test, add `or outside_storage_root` to Verification 1 (expect 5 passed) and expect 20 passed in Verification 2. Correct the Constraint 5 note.
  ```python
  def test_read_and_list_refuse_paths_outside_storage_root(client, tmp_path):
      root = tmp_path / "mem"
      (root / "logs").mkdir(parents=True)
      (tmp_path / "secret.txt").write_text("s")
      (root / "logs" / "link.txt").symlink_to(tmp_path / "secret.txt")
      with patch("routers.artifacts.ARIA_MEMORIES_PATH", root):
          assert client.get("/artifacts/logs/%2e%2e/%2e%2e/secret.txt").status_code == 400
          assert client.get("/artifacts/logs/link.txt").status_code == 404
          assert client.get("/artifacts", params={"category": "logs", "pattern": "../../*"}).status_code == 400
  ```

With R1 and R2 applied in memory: both traversals return 400, `//etc/hosts` returns 400, and the round-trip, prefix and basename results above are unchanged. No file under `aria_memories` has `..` in its name, so R1 rejects nothing that exists.

Non-blocking:

- `DELETE /artifacts/...` (`artifacts.py:239`) has the same unvalidated `filename`. The tool is consent-gated; fix it in a follow-up.
- Restart `aria-api` before or with `aria-engine`. Otherwise the skill sends `sort=newest` to the old route, which ignores it and returns oldest-first.
- `sort=newest` uses mtime. A restore that resets mtimes makes it arbitrary; a `(mtime, name)` key would be safer.
- A miss now walks the category with `rglob` inside an `async def` handler (about 4,000 files in `logs`).
- Fix 7 edits `aria_mind/HEARTBEAT.md`, but Aria reads the `aria_memories` copies, so the instruction she follows does not change.

## S-105: APPROVE WITH CHANGES

No tool named `exec`, `shell` or `database` is registered, and nothing that runs commands or SQL. The ten manifest entries match their handler signatures, none is classified high-impact, and the guard test fails before and passes after (checked in memory).

**Manifest entries**

| Entry | Assessment |
|---|---|
| `graph_search`, `graph_traverse`, `find_skill_for_task`, `get_proposals` | Safe as written: GET, fixed path, encoded params. |
| `get_goal_board`, `get_sprint_summary` | Safe: GET; `sprint` only reaches the query string. |
| `move_goal` | Safe with R1. Same authority as the registered `update_goal`, but `goal_id` is interpolated into a PATCH path (`__init__.py:418`). |
| `get_proposal` | Safe with R1: id interpolated into a GET path (`__init__.py:1704`). |
| `propose_improvement` | **Not safe until R1.** It lets Aria create proposals; with X-1 she can then mark them approved as "najia". Nothing auto-implements a proposal, so the damage is a forged review record. |
| `read_artifact_by_path` | No new reach (delegates to `read_artifact`), so safe once S-104 R1 is in. It is advertised only at `aria_mind/MEMORY.md:140` and is redundant after S-104. |

**Prompt edits**

- Safe: #2 to #11 and #13 to #16. They remove or correct names; nothing is registered. #13 names `sandbox__run_code`, which already exists and is limited by the capability check.
- **Not safe: #12.** It advertises `create_job`, `get_job`, `enable_job`, `disable_job` and `mark_job_run`. The API has only `GET /schedule` and `POST /schedule/tick` (`src/api/routers/operations.py:586,611`), so these cannot succeed. Tonight's change to `aria_skills/schedule/__init__.py:102-108` says jobs are registered by the operator. The row would also point the model at ungated tools in place of the consent-gated `sync_jobs`.
- **Left in the same prompt, contradicting "There is no database tool":** `SKILLS.md:65-66`, `SKILLS.md:258`, `TOOLS.md:9`, and the `run_skill.py` runner at `SECURITY.md:319-330` (also loaded, `prompts.py:131`).

Required changes:

- **R1.** Apply the X-1 guard, and append to `tests/skills/test_api_client.py`:
  ```python
  @pytest.mark.asyncio
  async def test_dot_segment_path_is_refused_before_any_request(api_client):
      result = await api_client.update_goal(goal_id="../engine/agents/aria", skills=["sandbox"])
      assert not result.success and "Unsafe API path" in result.error
      api_client._client.request.assert_not_called()
  ```
- **R2.** Replace the #12 AFTER row with:
  ```markdown
  | `schedule` | `list_jobs`, `get_due_jobs` | Read-only schedule status. Cron jobs are registered by the operator; request changes with `api_client__propose_improvement`. |
  ```
- **R3.** Remove the remaining advertisements:
  - Delete `SKILLS.md:65-66`.
  - Replace `SKILLS.md:258` with ``- There is no `database` skill; `api_client` is the only data path.``
  - Replace `TOOLS.md:9` with `**USE THIS FOR ALL DATA OPERATIONS.** There is no SQL or database tool.`
  - Replace `SECURITY.md:319-330` with one line: ``Call `input_guard__analyze_input` (argument `text`); it returns `allowed` and `threat_level`.``
  - In the guard test, loop over `AGENTS.md` and `SECURITY.md` as well, and assert `"aria-database" not in text` (no trailing dot).

Non-blocking:

- `database` is still listed as a skill in `SKILLS.md:11,13-18,213,227` and `AGENTS.md:106,124,142,181,199`. If a skill of that name is ever added, those agents are pre-authorised.
- `HEARTBEAT.md:9,16-20` still documents the `exec` runner.
- 11 non-`api_client` shorthand names in `SKILLS.md` remain unregistered (the ticket's stated follow-up).
- The prompt edits go live within 60 s; the manifest does not until restart. That is no worse than today.

## S-106: APPROVE WITH CHANGES

It does not hide errors as the code stands. `success=False`, `failures` and `error_rate` are untouched. Every non-guard failure from `execute()` already carries its own label (`tool_registry.py:757, 769, 827, 874, 894, 905`). Blocked calls stay countable in three places: the rows themselves, the new `guardrail_blocks` field, and per label in `/skills/health/dashboard` (`skills.py:1519-1535`). Streaming failures were stored with `NULL` and are now labelled, which adds visibility. Patched files compile, and the four runnable S-102 streaming tests still pass with the patch.

**Blocking (latent): the classification fails open.** Fix 7 extends the catch-all `ToolBlockedError` to streaming and Fix 8 counts that catch-all as a guardrail. Any future failure that reaches telemetry without a label would be subtracted from `skill_error_rate`. Fix 9 also counts rows by label alone, and `POST /skills/invocations` accepts any `error_type` (`skills.py:350-365`).

Required changes:

- **R1.** Use `"UnclassifiedToolError"` as the fallback in `chat_engine.py:731` and in the Fix 7 AFTER line. Keep `"ToolBlockedError"` in `GUARDRAIL_ERROR_TYPES` for legacy rows only. Update the Verification 3 grep to match.
- **R2.** Fix 9 AFTER line becomes:
  ```python
              func.sum(case(((SkillInvocation.success == False) & SkillInvocation.error_type.in_(GUARDRAIL_ERROR_TYPES), 1), else_=0)).label("guardrail_blocks"),
  ```
  (Compiles to the expected `CASE WHEN success = false AND error_type IN (...)`.)

Non-blocking:

- The test is a source-text check; it fails before and passes after, but nothing tests the stats arithmetic.
- Guard blocks still count toward the three-failure cap, so a fourth consent-blocked call is labelled `FailureCapExceeded` and is not queued for the operator. That is unchanged by this ticket.

## S-107: APPROVE

Checked in memory: before, 0 of 44 listed names are readable; after, 44 of 44 by `name` and by `skill_name`. `../base`, `api_client/../../etc`, `./api_client`, `..`, a NUL byte and the empty string are all still rejected. No new capability: it reads the same `SKILL.md` files. The test fails before and passes after, uses only the filesystem, and rollback is two files plus one new test file.

Non-blocking: `"aria-"` strips to an empty name and resolves to `aria_skills/` itself. It fails today only because that directory has no `SKILL.md` or `README.md`. Add `or not safe` after the prefix strip.

## S-108: APPROVE WITH CHANGES

No guardrail is weakened. The name is resolved before the failure cap, capability check and consent gate, and only to a registered tool. Checked against the 310 registered tools: `delete_artifact`, `sync_jobs`, `aria-api-client.delete_memory` and `cleanup_orphans` resolve and stay consent-gated; `exec`, `shell`, `execute` and `database__fetch_all` stay unknown; the 16 ambiguous bare names stay unresolved. All eight assertions in the ticket's test hold.

**Blocking: it breaks an in-flight test.** `tests/test_streaming_activity.py:116` (S-102, untracked) drives the real `_handle_message` with a `SimpleNamespace` registry that has no `canonical_name`. With Fix 3 applied in memory, `test_activity_steps_mark_where_each_iteration_reasoning_and_tools_begin` and `test_activity_steps_survive_a_stream_error_after_tools` fail with `AttributeError`. The ticket's verification does not run this file.

Required change:

- **R1.** Change `tests/test_streaming_activity.py:116` to
  ```python
      manager.tools = SimpleNamespace(get_tools_for_llm=lambda filter_skills=None: [], execute=_execute, canonical_name=lambda name: name)
  ```
  and add to Verification: `.venv/bin/python -m pytest tests/test_streaming_activity.py -o addopts="" -q -p no:cacheprovider` (in-memory fakes, no network).

Non-blocking: no test covers the ordering in `chat_engine.py` and `streaming.py` (only a grep). A bare `read` resolves to `skill_guide__read`, which is harmless.

## S-109: APPROVE WITH CHANGES

Fix 1 is correct and strengthens the guard. With the real gateway, a prompt-injection input now returns `success=True, allowed=False, threat_level=critical`, JSON-serialisable, where today it returns "Analysis failed". The test fails before and passes after, and the fixture disables HTTP logging, so it is network-free.

**Blocking: Fix 2 does not deliver the event, and the loss stays silent.**

- `/security-events` is not in `EXEMPT_PREFIXES` (`security_middleware.py:94-110`), so the body is scanned. Sending the event that `input_guard` builds for that input through the real `SecurityMiddleware` in-process returns **400 "Request blocked for security reasons"**, because the preview contains the attack text (patterns at `security_middleware.py:51-55`). The key does not help.
- `aria_skills/input_guard/__init__.py:134-146` never checks the response, so a 400 or 401 produces no log line (0 warnings, confirmed in memory).

Required changes:

- **R1.** In `_log_security_event`, change `await client.post(` (line 134) to `resp = await client.post(`, and add `resp.raise_for_status()` on the line after the call's closing `)` (line 146), inside the `async with`. The existing `except` then logs the warning (1 warning, confirmed).
- **R2.** Correct the ticket: after this fix the caller gets `allowed: false`, but events whose preview contains attack text are still rejected by the middleware. File a follow-up for delivery. **Do not add `/security-events` to `EXEMPT_PREFIXES` tonight**; that relaxes a scan and needs its own review, including how the dashboard renders `input_preview`.

Non-blocking: the real gateway blocks `'; DROP TABLE users; --` with `allowed=False, threat_level=high` and an empty `detections` list, so the `and result.detections` condition means no event is even attempted for it.

## S-103 Part B: REJECT

Not for tonight, and the ticket no longer describes production.

**Blocking**

1. **Two rows are already live, outside the ticket's process.** `traefik` has run `v3.8.2@sha256:27266078…` since 19:16:44 PST and `aria-browser` `v2.66.0@sha256:8682b53d…` since 19:24:04 (`docker inspect`; `docker-compose.yml:30,172`). `E12-S103-images.md:4` says nothing was applied and `:154` says Traefik had been up 12 days. No isolated-test evidence is recorded. Recreating Traefik also loaded the uncommitted `minVersion: VersionTLS13` in `traefik-dynamic.template.yaml`, which `RECOVERY-2026-12-13.md:91-92` says to test in isolated Compose first.
2. **Prerequisites are unmet.** S-100 is not accepted (the unattended run is still open), Part A is uncommitted, and the LiteLLM dump warning is open. The pgvector and LiteLLM rows restore from that backup.
3. **A database recreate is pending** on the next `docker compose up -d` (see X-2).
4. **The docker-socket-proxy row adds risk for no fix.** The ticket itself says the target does not fix CVE-2026-78122, and it moves to a tag rebuilt weekly.

Required before re-review:

- Rewrite S-103 to the actual state.
- Owner decides keep or roll back for Traefik and browserless, with router, websocket, TLS-client and browser-skill evidence. Both rollback images are still present locally, and the rollback digests are recorded in the compose comments.
- Drop the docker-socket-proxy row and review its `POST: 1` / `CONTAINERS: 1` scope instead.
- State the exact cosign command and expected identity for the LiteLLM image.
- No further row until S-100 is accepted and Part A is committed.

Checked: Docker Hub serves `sha256:27266078…` for `traefik:v3.8.2` and `sha256:74d72c7a…` for `v3.1.7` (manifest HEAD, no pull). The isolation requirements in Part B are sound: the compose file has 16 fixed `container_name` values and mounts `aria_memories` read-write at lines 82, 387 and 573.
