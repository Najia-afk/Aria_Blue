# S-151: Isolated agents receive no memory — no working-memory block, no recall, no goal titles, no activity summary in the publisher's context, and the flag survives edits
**Epic:** E13 — Sprint 12 | **Priority:** P1 | **Points:** 2 | **Phase:** 1
**Status:** Ready, not implemented (written 2026-12-18; revised 2026-12-18 after council round 1 and owner rule 0; line numbers re-verified at `a5456c1`)

## What this changes for Aria
- `aria` and her specialists (`devops`, `analyst`, `creator`, `memory`): nothing. Their prompts, recall, working memory, goal titles and context compression stay as they are.
- Her public side (`publisher`) starts each run with its contract, `IDENTITY.md`, `SOUL.md` and what its own tools return, and nothing else. In a very long run its oldest messages are dropped, with a one-line notice in the conversation, instead of being replaced by a summary of every agent's activity.
- Nothing she uses is withdrawn and no new gate is put on her (rule 0). The isolated publisher is a December decision; this ticket makes the engine respect it. The one refusal added is on an operator route her tools do not reach: changing `isolated` through the agents API.

## Problem
`publisher` is declared `isolated` (`aria_mind/AGENTS.md:199`) so that text written by strangers cannot reach memory, goals or the sandbox: it holds only `moltbook`, `social`, `x` and the input guard (`aria_engine/tool_registry.py:611-615`; live row in `aria_engine.agent_state`: `["input_guard", "moltbook", "social", "x"]`). The isolation covers what the agent can call. It does not cover what the engine puts into its context, and the engine puts private state there through five channels. Sources: `REVIEW-4-privacy-multiuser.md` risk 4 (ticket T5), `REVIEW-1-memory-architecture.md` finding 6. Line numbers are those of commit `a5456c1` (no cited file changed since `9674b01`).

| # | Channel | Where | Check of the agent | Measured (read-only SQL, sessions since 2026-12-14) |
|---|---|---|---|---|
| 1 | Working-memory block: the 8 highest-ranked rows, 200 characters each, appended to every cron prompt | `aria_engine/scheduler.py:703-738` (fetch `:709-713`, cut `:719-728`, appended `:738`) | none | 9 of 9 publisher cron prompts contain the block (1,632 to 1,675 characters each) |
| 2 | Semantic recall: 5 nearest rows of `semantic_memories` | called at `aria_engine/chat_engine.py:988` and `aria_engine/streaming.py:1658`; query `aria_engine/memory_cache.py:432-441` | none | not observable: recalled blocks are added to the in-memory message list only (`chat_engine.py:990`), never stored. Mechanism verified in code |
| 3 | Archive recall: up to 5 excerpts of archived conversations | called at `chat_engine.py:999` and `streaming.py:1665`; query `memory_cache.py:519-536` | none | same as 2 |
| 4 | Titles of up to 10 active goals in the system prompt (`## Current Goals`) | `aria_engine/prompts.py:296-307`, called for every new session at `src/api/routers/engine_chat.py:204` | none | 3 of 9 publisher sessions carry the section |
| 5 | Context compression: above 70% of the model's prompt limit the engine replaces the middle of the session with a summary of the last 6 hours of the activity log of all agents | `aria_engine/chat_engine.py:1371-1430` and `aria_engine/streaming.py:231-299` (the call: `:1403-1407`, `:272-276`); the summary is built at `src/api/routers/memories.py:547-575` | none, and the call does not pass through the agent's skill list | not observed: the 9 publisher sessions had 4 to 24 messages. It triggers in a long run, which for the publisher is the run with much reader text |

Channel 4 is not in either review (found while re-verifying the first version of this ticket); channel 5 was found by the council's security seat. A leak of any of this into a published post has not been observed. The exposure is that the one agent that reads strangers' text and writes to Moltbook and X works with private text in its context, and the outbound guard only looks for credentials, private addresses and host paths (`aria_skills/outbound_guard.py:5-35`).

## Root Cause
- `isolated` is read in exactly one place, the skill wiring: `agent.get("isolated")` in `ToolRegistry.build_agent_skill_map` (`aria_engine/tool_registry.py:611`), fed from `metadata` at `src/api/main.py:204`. Nothing that builds a prompt asks the question.
- `EngineScheduler._dispatch_to_agent(self, job_id, agent_id, ...)` (`scheduler.py:671-680`) has `agent_id` in hand and never uses it for the block.
- `retrieve_semantic_memories(db, user_message)` and `retrieve_archived_conversations(db, user_message)` (`memory_cache.py:396`, `:502`) take no agent, so neither `_build_context` can scope them.
- `PromptAssembler.assemble_for_session` loads the agent's row for `mind_files` (`prompts.py:278-292`) and then loads goals for everyone.
- `_maybe_compress_context` calls `memory_compression__compress_session` through `self.tools.execute` for every session, whatever skills its agent holds.
- **An ordinary edit can lose the flag.** `PUT /agents/db/{agent_id}` replaces `metadata_json` with the body's value and sets `app_managed` (`src/api/routers/agents_crud.py:244-249`); the start-up sync then skips the whole row (`src/api/agents_sync.py:168-171`), so `isolated: true` in `AGENTS.md` would no longer reach the table. Today the publisher row is correct (isolated, not `app_managed`); 9 of 12 rows are `app_managed` (read-only count, 2026-12-18).

**Where "is this agent isolated" is answered.** `src/api/agents_sync.py` parses `isolated: true` from `AGENTS.md` (`:120`) and stores it as `metadata.isolated` in `aria_engine.agent_state` (`:189-192` on update, `:210-213` on insert). That column is the single source. This ticket adds one reader for it in `aria_engine/tool_registry.py`, next to `get_allowed_skills` (`:697`): `metadata_marks_isolated(metadata)` is the rule, `is_agent_isolated(db, agent_id)` the lookup. All five channels use it. The name `publisher` appears nowhere in the fix.

**What the publisher legitimately needs, and still gets.** Its contract text, its system prompt from `IDENTITY.md` and `SOUL.md` (`AGENTS.md:202`), and the results of its own tools. Both contracts name every input as a tool call: drafts and the last published post through `social__social_list` (`aria_mind/cron_jobs.yaml:166`, `:167`, `:184`, `:185`), readers through `moltbook__get_home`, `moltbook__get_comments` and `x__get_mentions` (`:168`, `:186`), budget through `x__get_status` (`:179`). Neither `social_publish` (`:163-169`) nor `social_x` (`:179-188`) refers to working memory, recalled memories or goals, and the publisher never needs the brief (the writer does; if it ever did, `social__social_list` with platform `social_brief` reaches it). Nothing the job relies on is removed.

## Fix
Failure handling, decided (fail closed): a lookup that fails counts as isolated (no memory for that turn). A session without an agent counts as isolated: the engines offer it every tool, the `exclusive` public-channel skills included (`aria_engine/chat_engine.py:422-430`). An agent id with no `agent_state` row is not isolated: it is offered core infrastructure only (`aria_engine/tool_registry.py:736-741`), which holds no `exclusive` skill, and a test keeps that true. So an agent that could hold an `exclusive` skill without a row is always treated as isolated.
### 1. `aria_engine/tool_registry.py` — the one reader of `metadata.isolated`
**BEFORE** (`aria_engine/tool_registry.py:72`)
```python
class ToolRegistry:
```
**AFTER**
```python
def metadata_marks_isolated(metadata: Any) -> bool:
    """The reading rule for ``isolated`` in ``aria_engine.agent_state.metadata``.

    ``src/api/agents_sync.py`` copies ``isolated: true`` from ``aria_mind/AGENTS.md``
    into that column; nothing else decides whether an agent is isolated.
    """
    return isinstance(metadata, dict) and bool(metadata.get("isolated"))


async def is_agent_isolated(db: Any, agent_id: str | None) -> bool:
    """Whether ``agent_id`` is declared isolated. Isolated agents are given no memory.

    Fails closed. A lookup that fails counts as isolated: one turn without memory
    costs little, memory in the context of the agent that writes to the internet does
    not. A session without an agent counts as isolated too: the engines offer it every
    tool, the exclusive public-channel skills included. An agent id with no
    ``agent_state`` row is offered core infrastructure only, which holds no exclusive
    skill, so it is not isolated.
    """
    if not agent_id:
        return True
    try:
        from sqlalchemy import select
        from db.models import EngineAgentState

        result = await db.execute(
            select(EngineAgentState.metadata_json).where(EngineAgentState.agent_id == agent_id)
        )
        row = result.first()
    except Exception as exc:
        logger.warning("Isolation lookup failed for agent %s, treated as isolated: %s", agent_id, exc)
        return True
    return metadata_marks_isolated(row[0]) if row else False


class ToolRegistry:
```
### 2. `aria_engine/memory_cache.py` — recall must name the agent; an isolated agent gets nothing and no query runs
**BEFORE** (`aria_engine/memory_cache.py:396`)
```python
async def retrieve_semantic_memories(db, user_message: str) -> Optional[str]:
```
**AFTER**
```python
def no_memory_for_isolated_agents(recall):
    """Recall decorator: the caller must name the agent; an isolated one gets nothing.

    An isolated agent reads text written by strangers and writes to public
    platforms, so no recalled memory enters its context and no query is issued.
    """
    import functools

    @functools.wraps(recall)
    async def guarded(db, user_message: str, *, agent_id: str | None) -> Optional[str]:
        from aria_engine.tool_registry import is_agent_isolated

        if await is_agent_isolated(db, agent_id):
            logger.info("Recall skipped: agent %s is isolated", agent_id)
            return None
        return await recall(db, user_message)
    return guarded


@no_memory_for_isolated_agents
async def retrieve_semantic_memories(db, user_message: str) -> Optional[str]:
```
### 3. `aria_engine/scheduler.py` — the lookup, on the scheduler's own session factory
**BEFORE** (`aria_engine/scheduler.py:671`)
```python
    async def _dispatch_to_agent(
```
**AFTER**
```python
    async def _agent_is_isolated(self, agent_id: str) -> bool:
        """Whether this job's agent is isolated (aria_engine.tool_registry.is_agent_isolated)."""
        from aria_engine.tool_registry import is_agent_isolated

        async with self._session_factory() as db:
            return await is_agent_isolated(db, agent_id)

    async def _dispatch_to_agent(
```
### 4. `aria_engine/scheduler.py` — no working-memory block for an isolated agent
**BEFORE** (`aria_engine/scheduler.py:707-708`)
```python
            wm_context_block = ""
            try:
```
**AFTER**
```python
            wm_context_block = ""
            try:
                # An isolated agent gets no working memory. Raising here uses the
                # handler below: the block stays empty and the reason is logged.
                # A lookup that itself fails ends there too: unknown means none.
                if await self._agent_is_isolated(agent_id):
                    raise PermissionError(f"agent {agent_id} is isolated")
```
The existing handler at `scheduler.py:735-736` logs `Job <id>: WM context fetch skipped: agent <agent> is isolated` and leaves `wm_context_block` empty, so `enriched_payload` (`:738`) is the contract alone. The fetch block (`:709-734`) keeps its indentation.
### 5. `aria_engine/prompts.py` — no goal titles for an isolated agent (the row is already loaded; no extra query)
**BEFORE** (`aria_engine/prompts.py:292-294`)
```python
                        mind_files = mf
            except Exception as e:
                logger.debug("Could not load agent state: %s", e)
```
**AFTER**
```python
                        mind_files = mf
                from aria_engine.tool_registry import metadata_marks_isolated
                isolated = bool(agent) and metadata_marks_isolated(agent.metadata_json)
            except Exception as e:
                logger.debug("Could not load agent state: %s", e)
                isolated = True  # unknown: withhold goal titles rather than hand them out
```
### 6. `src/api/agents_sync.py` — isolation is written before the `app_managed` test
**BEFORE** (`src/api/agents_sync.py:167-171`)
```python
            if existing:
                if existing.app_managed and not force:
                    # Row was edited through the API/UI — don't overwrite
                    skipped += 1
                    continue
```
**AFTER**
```python
            if existing:
                # Isolation is declared in AGENTS.md only, so it is written before the
                # app_managed test: a row edited through the API or the UI keeps (or
                # regains) the flag and the exact skill list of an isolated agent.
                meta = dict(existing.metadata_json or {})
                if agent["isolated"]:
                    meta["isolated"] = True
                    existing.skills = agent["skills"]
                else:
                    meta.pop("isolated", None)
                if meta != (existing.metadata_json or {}):
                    existing.metadata_json = meta
                if existing.app_managed and not force:
                    # Row was edited through the API/UI — don't overwrite
                    skipped += 1
                    continue
```
### 7. `src/api/routers/agents_crud.py` — the update route keeps the flag and refuses a request that changes it
**BEFORE** (`src/api/routers/agents_crud.py:244-246`)
```python
        updates = body.model_dump(exclude_unset=True)
        if "metadata" in updates:
            updates["metadata_json"] = updates.pop("metadata")
```
**AFTER**
```python
        updates = body.model_dump(exclude_unset=True)
        if "metadata" in updates:
            # "isolated" is declared in aria_mind/AGENTS.md and written by the start-up sync
            # only: this route keeps the stored value and refuses a request that changes it.
            new_meta = dict(updates.pop("metadata") or {})
            stored = bool((row.metadata_json or {}).get("isolated"))
            if "isolated" in new_meta and bool(new_meta["isolated"]) != stored:
                raise HTTPException(
                    409,
                    "'isolated' is not changed here: it is declared in aria_mind/AGENTS.md "
                    "(isolated: true) and applied at the next start of aria-api. Nothing was saved.",
                )
            new_meta.pop("isolated", None)
            if stored:
                new_meta["isolated"] = True
            updates["metadata_json"] = new_meta
```
### 8. Insertions and one-line edits — BEFORE is each `-` line (exact current text), AFTER each `+` line; a line starting with a space is unchanged context
```diff
@@ aria_engine/memory_cache.py:502
+@no_memory_for_isolated_agents
 async def retrieve_archived_conversations(db, user_message: str) -> Optional[str]:
@@ aria_engine/chat_engine.py:988
-            memory_block = await retrieve_semantic_memories(db, current_content)
+            memory_block = await retrieve_semantic_memories(db, current_content, agent_id=session.agent_id)
@@ aria_engine/chat_engine.py:999
-            archive_block = await retrieve_archived_conversations(db, current_content)
+            archive_block = await retrieve_archived_conversations(db, current_content, agent_id=session.agent_id)
@@ aria_engine/streaming.py:1658
-        memory_block = await retrieve_semantic_memories(db, current_content)
+        memory_block = await retrieve_semantic_memories(db, current_content, agent_id=session.agent_id)
@@ aria_engine/streaming.py:1665
-            archive_block = await retrieve_archived_conversations(db, current_content)
+            archive_block = await retrieve_archived_conversations(db, current_content, agent_id=session.agent_id)
@@ aria_engine/prompts.py:307
                 logger.debug("Could not load goals: %s", e)
+            if isolated:
+                goals = []  # goal titles are private state: none for an isolated agent
@@ aria_engine/chat_engine.py:1401
+        # An isolated agent gets no summary: it is built from the activity log of every
+        # agent. The oldest middle messages are cut instead, and the conversation says so.
+        from aria_engine.tool_registry import is_agent_isolated
+        if await is_agent_isolated(db, session.agent_id):
+            from aria_engine.transcript import normalize_tool_transcript
+            logger.info("Context cut, no summary: session=%s, %d messages dropped", session.id, len(middle_messages))
+            notice = f"[{len(middle_messages)} earlier messages of this session were dropped to stay within the context limit. No summary was added.]"
+            return normalize_tool_transcript(head_messages + [{"role": "system", "content": notice}] + tail_messages)
+
         try:
@@ aria_engine/streaming.py:270
+        # An isolated agent gets no summary: it is built from the activity log of every
+        # agent. The oldest middle messages are cut instead, and the conversation says so.
+        from aria_engine.tool_registry import is_agent_isolated
+        if await is_agent_isolated(db, session.agent_id):
+            from aria_engine.transcript import normalize_tool_transcript
+            logger.info("Context cut, no summary: session=%s, %d messages dropped", session.id, len(middle_messages))
+            notice = f"[{len(middle_messages)} earlier messages of this session were dropped to stay within the context limit. No summary was added.]"
+            return normalize_tool_transcript(head_messages + [{"role": "system", "content": notice}] + tail_messages)
+
         try:
@@ tests/unit/test_memory_pipeline_runtime.py:62
-    block = await retrieve_semantic_memories(database, "a controlled memory question")
+    block = await retrieve_semantic_memories.__wrapped__(database, "a controlled memory question")
@@ tests/unit/test_memory_pipeline_runtime.py:88
-    block = await retrieve_semantic_memories(database, "a controlled memory question")
+    block = await retrieve_semantic_memories.__wrapped__(database, "a controlled memory question")
```
The two test lines call the recall query itself, below the guard. The cut passes through `normalize_tool_transcript`, so it cannot leave a tool result without its call on either path that reaches it (`_build_context` and the hard-limit shrink, `chat_engine.py:1105`, `:1455`; `streaming.py:1771`, `:318`). Left alone on purpose: `src/api/main.py:204` keeps its own `bool(...get("isolated"))`, the same rule, because a fault there disables all tool wiring at start-up; the unused duplicate `StreamManager._retrieve_semantic_memories` (`streaming.py:1786`) has no caller and is removed by REVIEW-1 ticket T18.
### 7. New file `tests/unit/test_isolated_agent_gets_no_memory.py` (18 cases)
Under `tests/unit` the `db` package is a `MagicMock` (`tests/unit/conftest.py`), so wrap calls that build a query in `patch("sqlalchemy.select", MagicMock())`. Scheduler tests follow `tests/unit/test_scheduler_runtime.py:20-35` (`EngineScheduler.__new__`, `aiohttp.ClientSession` patched).

| Test | Cases | Expected |
|---|---|---|
| `test_isolation_is_read_from_agent_state_metadata` | 6 rows returned by the query: `({"isolated": True},)`, the same plus `mind_files`, `({"mind_files": [...]},)`, `({},)`, `(None,)`, no row | `is_agent_isolated` is `True` for the first two, `False` for the rest |
| `test_a_failed_isolation_lookup_counts_as_isolated` | 1: `db.execute` raises | `True`; and `agent_id=None` gives `False` without a query |
| `test_isolated_agent_gets_no_recall_and_no_recall_query_is_issued` | 2: each recall function, `is_agent_isolated` patched to `True`, `agent_id="publisher"` | returns `None`; `db.execute` never awaited |
| `test_other_agents_recall_is_unchanged` | 2: each recall function, `is_agent_isolated` patched to `False` | the wrapped function is awaited once with `(db, message)` and its block is returned; `fn.__wrapped__.__name__` is the function's own name |
| `test_recall_cannot_be_called_without_naming_the_agent` | 1 | `TypeError` when `agent_id` is omitted |
| `test_both_context_builders_name_the_agent_on_every_recall` | 1: `inspect.getsource` of `ChatEngine._build_context` and `StreamManager._build_context` | each contains `current_content, agent_id=session.agent_id)` exactly twice and exactly two recall calls |
| `test_isolated_agents_cron_prompt_has_no_working_memory_block` | 1: `_agent_is_isolated` mocked `True`, working-memory endpoint returning one row | message sent equals the contract; the endpoint is not called |
| `test_other_agents_cron_prompt_keeps_the_working_memory_block` | 1: mocked `False` | message equals `CONTRACT\n\n## Working Memory (recent context)\n- [note/k] private\n` |
| `test_unanswered_isolation_question_means_no_working_memory_block` | 1: bare scheduler without session factory | message equals the contract; the endpoint is not called |
| `test_isolated_agent_gets_no_goal_titles_in_its_system_prompt` | 2: agent row metadata with and without `isolated`, one active goal | `assemble` receives `goals=None`, respectively the one title |

Written and run against a patched copy outside the repository on 2026-12-18: 18 passed; against the code at `9674b01`: 16 failed, 2 passed. In that copy, `tests/unit` and `tests/skills` together, with S-150 and S-152 also applied: 1155 passed, 2 skipped (one skip is a test that needs a deployment file the copy lacks).

## Constraints
| # | Constraint | Applies | How |
|---|---|---|---|
| 1 | 5-layer architecture | Yes | Engine code only. The lookup uses the ORM model `EngineAgentState` on the session the caller already holds, as `get_allowed_skills` does. No skill is touched; no raw SQL. |
| 2 | `.env` holds secrets | No | No variable read or added. |
| 3 | `models.yaml` single source | No | No model name involved. |
| 4 | Docker-first | Yes | Host venv tests with explicit paths. Scheduler code changes, so both containers restart: `docker restart aria-api`, then `docker restart aria-engine`, in one batch, never while a job is running, not between 17:30 and 19:00 UTC (restarting `aria-engine` resets interval timers). |
| 5 | Aria writes only under `aria_memories/` | No | Nothing is written. |
| 6 | Soul and prompt files | No | `aria_mind/AGENTS.md` and `aria_mind/cron_jobs.yaml` are read, not edited: `isolated: true` is already declared and no contract step depends on the removed input. |

## Dependencies
- **None blocking.** No decision is needed: this is the subset of the recall question that has only one safe answer.
- **S-156** (recall policy by session type and agent, decision) generalises this: which non-isolated agents and which session types receive recall, and about what. It will extend the same decorator and the same `agent_id` argument; nothing here has to be undone.
- **S-175** (provenance and sensitivity on memories, decision): related. Once rows carry a sensitivity class, "isolated agents get nothing" can become "isolated agents get `public` rows only" (REVIEW-4, first slice item 3).
- Same files, other places: **S-152** edits `get_allowed_skills` in `aria_engine/tool_registry.py` (lines 703-704); S-158 edits the scheduler's write-back (`scheduler.py:833-857`); S-166 and S-167 edit `chat_engine.py` and `streaming.py`. None overlaps a block of this ticket. Locate each change by its BEFORE text; the line numbers are those of `9674b01`.
- **S-167** (tool-result cap) and **S-150**: unrelated.

## Verification
```bash
# 1. New tests plus the suites that cover the edited functions
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x .venv/bin/python -m pytest -p no:cacheprovider -q -o addopts="" \
  tests/unit/test_isolated_agent_gets_no_memory.py tests/unit/test_scheduler_runtime.py \
  tests/unit/test_memory_pipeline_runtime.py tests/unit/test_guardrail_telemetry.py
# EXPECTED: 46 passed
# 2. Every recall call names the agent; both recall functions are guarded; no agent name is hard-coded
grep -c "current_content, agent_id=session.agent_id)" aria_engine/chat_engine.py aria_engine/streaming.py
# EXPECTED:
# aria_engine/chat_engine.py:2
# aria_engine/streaming.py:2
grep -c "^@no_memory_for_isolated_agents" aria_engine/memory_cache.py
# EXPECTED: 2
cat aria_engine/scheduler.py aria_engine/memory_cache.py aria_engine/prompts.py aria_engine/tool_registry.py | grep -c "publisher"
# EXPECTED: 0
# 3. The edited files still parse (a saved file is live at the next restart)
.venv/bin/python -c "import ast,sys; [ast.parse(open(f).read()) for f in sys.argv[1:]]; print('ok')" aria_engine/tool_registry.py aria_engine/memory_cache.py aria_engine/scheduler.py aria_engine/prompts.py aria_engine/chat_engine.py aria_engine/streaming.py
# EXPECTED: ok
# 4. Live, read-only, after the restart and one run of social_publish or social_x (18:20 and 18:45 UTC).
#    Replace <deploy> with the restart time, for example 2026-12-19 14:00+00.
docker exec -e PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=20000" aria-db psql -U admin -d aria_warehouse -P pager=off -At -c "SELECT CASE WHEN count(*) = 0 THEN 'no publisher run yet' WHEN count(*) FILTER (WHERE m.content LIKE '%## Working Memory (recent context)%') = 0 THEN 'ok' ELSE 'working memory still injected' END FROM (SELECT session_id, content FROM aria_engine.chat_messages WHERE role = 'user' AND created_at >= '<deploy>' UNION ALL SELECT session_id, content FROM aria_engine.chat_messages_archive WHERE role = 'user' AND created_at >= '<deploy>') m JOIN (SELECT id FROM aria_engine.chat_sessions WHERE agent_id = 'publisher' AND session_type = 'cron' AND created_at >= '<deploy>' UNION ALL SELECT id FROM aria_engine.chat_sessions_archive WHERE agent_id = 'publisher' AND session_type = 'cron' AND created_at >= '<deploy>') s ON s.id = m.session_id"
# EXPECTED: ok        (with <deploy> = 2026-12-14 the same query answers today: working memory still injected)
docker exec -e PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=20000" aria-db psql -U admin -d aria_warehouse -P pager=off -At -c "SELECT count(*) FILTER (WHERE system_prompt LIKE '%## Current Goals%') FROM (SELECT system_prompt FROM aria_engine.chat_sessions WHERE agent_id = 'publisher' AND created_at >= '<deploy>' UNION ALL SELECT system_prompt FROM aria_engine.chat_sessions_archive WHERE agent_id = 'publisher' AND created_at >= '<deploy>') s"
# EXPECTED: 0
docker logs aria-api --since 24h 2>&1 | grep -q "Recall skipped: agent publisher is isolated" && echo recall-skipped
# EXPECTED: recall-skipped
```
`no publisher run yet` is the honest answer until the chain runs: all four social jobs failed on 2026-12-16 and 2026-12-17 with `All configured LLM candidates are in quota cooldown` before any session was created (`aria_engine.cron_jobs.last_error`), which is outside this ticket.

## Rollback
Reverse fixes 6 to 1 (AFTER back to BEFORE, `+` lines back to `-` lines), delete `tests/unit/test_isolated_agent_gets_no_memory.py`, then restart both containers under the same rule. Fix 6 must be reversed together with fix 2: the decorated functions refuse a call without `agent_id`. Rolling back returns working memory, recall and goal titles to the publisher's context.

## Prompt for Agent
You are stopping the engine from putting memory into the context of isolated agents, in the Aria repo at `~/aria`. The checkout is live production: source is bind-mounted into the containers, so every file you save must stay importable. No database write, no request to the API, no container command. Do not edit `aria_mind/AGENTS.md`, `aria_mind/cron_jobs.yaml` or any `.env` file. Do not commit.
**Read first:** `aria_engine/tool_registry.py` lines 582-615 and 697-741; `aria_engine/scheduler.py` lines 671-738; `aria_engine/memory_cache.py` lines 390-412 and 500-512; `aria_engine/chat_engine.py` lines 956-1003; `aria_engine/streaming.py` lines 1633-1669; `aria_engine/prompts.py` lines 259-315; `src/api/agents_sync.py` lines 107-121 and 186-213; `tests/unit/test_scheduler_runtime.py`; `tests/unit/test_memory_pipeline_runtime.py` lines 55-90 and 165-191; `tests/unit/conftest.py`.
**Steps**
1. Apply fixes 1 to 6. Every BEFORE block and every `-` line occurs exactly once in its file, except the `-` line of `tests/unit/test_memory_pipeline_runtime.py`, which occurs twice and is changed twice. If one does not match byte for byte, stop and report.
2. After each save: `.venv/bin/python -c "import ast,sys; ast.parse(open(sys.argv[1]).read())" <file>`.
3. Write `tests/unit/test_isolated_agent_gets_no_memory.py` with the ten tests and 18 cases of fix 7.
4. Run Verification 1 to 3 and compare with EXPECTED. `test_prompt_loads_live_goal_states_in_priority_order` in `test_memory_pipeline_runtime.py` must still pass unchanged: it supplies exactly two query results, which is why fix 5 adds no query.
5. Report. Do not restart anything.
**Constraints that apply:** 1 (engine only, ORM through the caller's session), 4 (host venv, explicit paths; never `pytest tests/`), 6 (prompt files read-only).
**Deploy rule (owner):** `docker restart aria-api`, then `docker restart aria-engine`; never `docker compose up -d`; not while `SELECT count(*) FROM aria_engine.cron_jobs WHERE last_status = 'running'` is above 0; not between 17:30 and 19:00 UTC. Batch with S-150 and S-152. Then run Verification 4.
