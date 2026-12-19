# S-281: Reading the rest — range reads on artifacts and pages on the list tools
**Epic:** E13 — Sprint 12 | **Priority:** P1 | **Points:** 2 | **Phase:** 1
**Status:** Ready, not implemented (written 2026-12-18)

## What this changes for Aria
- `api_client__read_artifact` gains two optional arguments, `offset` and `limit` (characters), so she can read a long file in parts and follow `next_offset`.
- `api_client__get_goals`, `get_memories`, `get_activities`, `get_thoughts` and `get_social_posts` now show the `page` argument their code already accepts; `get_proposals` gains `limit` (page size). Their descriptions state the real page sizes.
- Every call she makes today, without the new arguments, sends the same request and returns exactly what it returns today. Nothing is capped or removed by this ticket.
- It is the precondition for the cap of S-167 part (b): a result is only ever cut for a tool that can return the rest.

Baseline for every line number and BEFORE block: commit `a5456c1`. BEFORE blocks and table cells are exact text (a table cell is the line without its indentation, which is kept); a cell with several line numbers means the same line occurs at each and all are changed. Sources: `aria_souvenirs/aria_v3_181226/council/COUNCIL-1-aria.md` (entry S-167, measure M4), `SPRINT_12_BOARD.md` row S-281; sizes measured on 2026-12-18 over the tool rows of `aria_engine.chat_messages_archive`, 12-15 to 12-17.

## Problem
1. **An artifact is all or nothing.** `GET /artifacts/{category}/{filename}` takes no range (`src/api/routers/artifacts.py:323-324`), reads the file whole (`:353`) and returns it whole (`:355-363`). The client method has three parameters (`aria_skills/api_client/__init__.py:1877-1885`) and the manifest declares the same three (`aria_skills/api_client/skill.json:713-732`).
2. **The list tools page on the server and in the client, and the manifest does not say so.** The routes take `page` and `limit` (`src/api/routers/goals.py:124-127`, `src/api/routers/memories.py:202-205`, `src/api/routers/activities.py:838-841`, `src/api/routers/thoughts.py:22-23`, `src/api/routers/social.py:136-139`). The client methods take `page` (`aria_skills/api_client/__init__.py:116`, `:205`, `:234-238`, `:289-293`, `:738-742`). The manifest offers `limit` and a filter only (`aria_skills/api_client/skill.json:16`, `:126`, `:161`, `:228`, `:466`), so the model never sees `page`. Of all registered tools, four declare any parameter that reaches a later part of a result: `api_client__read_source` (`start_line`), `api_client__get_proposals` (`page`), `moltbook__get_feed` (`cursor`), `telegram__get_updates` (`offset`).
3. **`get_proposals` has a page and no page size.** The route takes `per_page` (`src/api/routers/proposals.py:61-65`); the client sends `page` and `status` only (`aria_skills/api_client/__init__.py:1750-1756`). A page of 25 full rows averages 26,805 bytes.
4. **The manifest states page sizes that are not the real ones.** It says "default: 100" for activities, thoughts, memories and goals and "default: 50" for social posts (`aria_skills/api_client/skill.json:18`, `:128`, `:163`, `:230`, `:468`); the client defaults are 50, 25, 25, 25 and 25.
5. **These are the tools whose results are largest.** Results above 20,000 bytes in the three days: `get_goals` 23 (largest 84,207), `get_memories` 18 (107,652), `get_activities` 15 (71,046), `read_source` 15 (36,500), `get_proposals` 6 of 8, `get_thoughts` 5, `get_social_posts` 2 (67,097). Without a way to read the rest, a cap on them would make part of what she reads today unreadable (rule 0).

## Root Cause
- `read_artifact(category: str, filename: str)` was written for whole files; `HEARTBEAT.md` at 13,759 characters was the largest regular read.
- The client methods were given `page` when the routes were paginated; the manifest entries were not updated, and the engine advertises only what the manifest declares, while it checks a call against the handler's signature (`aria_engine/tool_registry.py:861`). So `page` works today for a model that guesses it and is invisible to one that reads the schema.
- `api_client__read_source` needs nothing: it already reads by lines with `start_line` and `max_lines` and answers `total_lines`, `truncated` and `next_start_line` (`src/api/routers/source.py:372-377`, `:486-497`).

## Fix
### 1. `src/api/routers/artifacts.py`: optional range, in characters
Characters, not lines: artifacts are mostly JSON and Markdown, and a JSON log is often one line. `read_source` keeps its lines.
**BEFORE** (line 324)
```python
async def read_artifact(category: str, filename: str):
```
**AFTER**
```python
async def read_artifact(
    category: str,
    filename: str,
    offset: int | None = Query(None, ge=0, description="First character to return, from 0."),
    limit: int | None = Query(None, ge=1, description="Number of characters to return."),
):
```
**BEFORE** (lines 364-366)
```python
        if resolved_from:
            result["resolved_from"] = resolved_from
        return result
```
**AFTER**
```python
        if resolved_from:
            result["resolved_from"] = resolved_from
        if offset is not None or limit is not None:
            # A range read (S-281). Without offset and limit the answer above is unchanged.
            start = min(offset or 0, len(content))
            end = len(content) if limit is None else min(start + limit, len(content))
            result.update(
                content=content[start:end], total_chars=len(content), offset=start,
                returned_chars=end - start, next_offset=end if end < len(content) else None,
            )
        return result
```

### 2. `aria_skills/api_client/__init__.py`: the client passes the range and the page size
**BEFORE** (lines 1877-1884)
```python
    async def read_artifact(
        self, category: str, filename: str, subfolder: str | None = None
    ) -> SkillResult:
        """Read a file artifact from aria_memories/<category>/[<subfolder>/]<filename>."""
        try:
            if subfolder:
                filename = f"{subfolder.strip('/')}/{filename.lstrip('/')}"
            resp = await self._request_with_retry("GET", f"/artifacts/{category}/{filename}")
```
**AFTER**
```python
    async def read_artifact(
        self, category: str, filename: str, subfolder: str | None = None,
        offset: int | None = None, limit: int | None = None,
    ) -> SkillResult:
        """Read a file artifact from aria_memories/<category>/[<subfolder>/]<filename>.

        offset and limit (characters) read one part of a long file; the answer then carries
        total_chars and next_offset. Without them the whole file is returned, as before.
        """
        try:
            if subfolder:
                filename = f"{subfolder.strip('/')}/{filename.lstrip('/')}"
            params = {k: int(v) for k, v in (("offset", offset), ("limit", limit)) if v is not None}
            # No params keyword at all for a plain read: the request is the one sent today.
            resp = await self._request_with_retry(
                "GET", f"/artifacts/{category}/{filename}", **({"params": params} if params else {})
            )
```
**BEFORE** (lines 1750-1753)
```python
    async def get_proposals(self, status: str = None, page: int = 1) -> SkillResult:
        """List improvement proposals."""
        try:
            params: dict[str, Any] = {"page": page}
```
**AFTER**
```python
    async def get_proposals(self, status: str = None, page: int = 1, limit: int | None = None) -> SkillResult:
        """List improvement proposals. `limit` is the page size; omitted, the route's default applies."""
        try:
            params: dict[str, Any] = {"page": page}
            if limit is not None:
                params["per_page"] = int(limit)
```

### 3. `aria_skills/api_client/skill.json`: declare what the handlers accept
One-line edits. A new property is written on the line that opens the next one, so that every edit replaces exactly one line; the file stays valid JSON.

| File:line | BEFORE | AFTER |
|---|---|---|
| `src/api/routers/artifacts.py:16` | `from fastapi import APIRouter, HTTPException, Request` | `from fastapi import APIRouter, HTTPException, Query, Request` |
| `aria_skills/api_client/skill.json:16,126,161,228,466` | `"limit": {` | `"page": {"type": "integer", "description": "Page number, starting at 1 (default: 1). The result reports the total; ask for the next page to read on"}, "limit": {` |
| `aria_skills/api_client/skill.json:18` | `"description": "Maximum number of activities to return (default: 100)"` | `"description": "Activities per page (default: 50)"` |
| `aria_skills/api_client/skill.json:128` | `"description": "Maximum number of thoughts to return (default: 100)"` | `"description": "Thoughts per page (default: 25)"` |
| `aria_skills/api_client/skill.json:163` | `"description": "Maximum number of memories (default: 100)"` | `"description": "Memories per page (default: 25)"` |
| `aria_skills/api_client/skill.json:230` | `"description": "Maximum number of goals (default: 100)"` | `"description": "Goals per page (default: 25)"` |
| `aria_skills/api_client/skill.json:468` | `"description": "Maximum posts (default: 50)"` | `"description": "Posts per page (default: 25)"` |
| `aria_skills/api_client/skill.json:910` | `"page": {` | `"limit": {"type": "integer", "description": "Proposals per page (default: 25)"}, "page": {` |
| `aria_skills/api_client/skill.json:726` | `"subfolder": {` | `"offset": {"type": "integer", "description": "First character to return, counting from 0. With limit, reads a long file in parts: follow next_offset in the answer"}, "limit": {"type": "integer", "description": "Number of characters to return from offset. Omit offset and limit to get the whole file"}, "subfolder": {` |
| `aria_skills/api_client/skill.json:714` | `"description": "Read a file artifact from aria_memories/<category>/<filename>. Pass the `filename` value returned by list_artifacts unchanged, with the same category. Do not guess dated filenames.",` | `"description": "Read a file artifact from aria_memories/<category>/<filename>. Pass the `filename` value returned by list_artifacts unchanged, with the same category. Do not guess dated filenames. For a long file, pass offset and limit (characters) and follow next_offset.",` |

Lines 16, 126, 161, 228 and 466 are the `limit` property of `get_activities`, `get_thoughts`, `get_memories`, `get_goals` and `get_social_posts`. The five description rows correct numbers that are false today; they change no behaviour. These manifest strings are sent to the model with every call (prompt input): the wording above is to be used as given.

### Not changed, and why
- **`api_client__read_source`, `src/api/routers/source.py`.** It already has the range read this ticket was asked to add (Root Cause, last point). No route, client or manifest change.
- **The list routes.** `page` and `limit` exist on all five (Problem 2); only the manifest was missing. The proposals route already has `per_page`.
- **The transcript of a delegate.** The tool that reads it (`agent_manager__read_delegate_transcript`) is specified in S-167, not here: S-167 is the ticket that stops returning the transcript, so the way to read it on demand has to ship in the same restart as that change, and S-167 part (a) ships before this ticket.
- **A lean proposals list** (fewer fields per row; COUNCIL-1 item A-3) is a separate change. Here `limit` lets her ask for a smaller page.
- **Tools that stay without a way to read the rest** and returned more than 20,000 bytes in the window: `pattern_recognition__detect_patterns` (7), `browser__snapshot` (4), `working_memory__recall` (3), `unified_search__search` (3), `sandbox__write_file` (2), `goals__list_goals` (2), `knowledge_graph__query` (2). S-167 part (b) never cuts them.

### 4. Tests
| File | Test | Arrange and act | Assert |
|---|---|---|---|
| `tests/unit/test_artifacts_api.py` | `test_read_without_range_is_what_it_was` | write `logs/long.md` with `"0123456789" * 10`; `GET /artifacts/logs/long.md` | status 200; the keys are exactly `success`, `content`, `filename`, `category`, `path`, `size`, `modified`; `content` is the whole text |
| same | `test_read_range_returns_the_part_and_where_to_go_on`, parametrized on the query | (a) `offset=95&limit=3`; (b) `offset=98`; (c) `limit=4`; (d) `offset=500`; (e) `offset=-1`; (f) `limit=0` | (a) `content == "567"`, `total_chars == 100`, `offset == 95`, `returned_chars == 3`, `next_offset == 98`; (b) `"89"`, `next_offset is None`; (c) `"0123"`, `offset == 0`, `next_offset == 4`; (d) `content == ""`, `offset == 100`, `returned_chars == 0`, `next_offset is None`; (e) and (f) status 422 |
| `tests/skills/test_api_client_artifacts.py` | `test_read_passes_a_range_only_when_asked` | `_respond(api_client, 200, {"success": True})`; call `read_artifact(category="logs", filename="x.json")`, then with `offset=10, limit=5` | first: `request.assert_called_with("GET", "/artifacts/logs/x.json")` (no `params` keyword); second: `call_args.kwargs["params"] == {"offset": 10, "limit": 5}` |
| same | `test_proposals_page_size_is_sent_as_per_page` | `get_proposals(page=2)`, then `get_proposals(page=2, limit=5)` | params `{"page": 2}`, then `{"page": 2, "per_page": 5}` |
| `tests/unit/test_tool_contracts.py` | `test_paging_parameters_are_declared_and_accepted`, parametrized | registry from the real manifests; (`api_client__read_artifact`, {`offset`, `limit`}), (`api_client__read_source`, {`start_line`, `max_lines`}), (`api_client__get_proposals`, {`page`, `limit`}), and {`page`, `limit`} for `get_goals`, `get_memories`, `get_activities`, `get_thoughts`, `get_social_posts` | the names are in `tool.parameters["properties"]` and in `inspect.signature(tool._handler).parameters` |

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | Route (API layer), client method (`api_client`), manifest (skill). No SQL, no ORM change, no skill calling another skill. The artifact route keeps its resolver and its root checks (`src/api/routers/artifacts.py:333-349`): the range is applied to text already read through them. |
| 2 | .env for secrets | ❌ | No secret, no variable. |
| 3 | models.yaml single source of truth | ❌ | No model involved. |
| 4 | Docker-first | ✅ | Tests in the host venv with explicit paths. Deploy is `docker restart aria-api` only. No test container. |
| 5 | aria_memories only writable path | ❌ | Read path only; nothing is written. |
| 6 | No soul modification | ✅ | No soul or identity file. Ten manifest strings change (prompt input): two tools gain arguments, six gain a declared `page`, five descriptions state the real page size. `tests/unit/test_prompt_docs_registered_tools.py` and `tests/unit/test_cron_jobs_agents_hold_their_tools.py` are in Verification. |

## Dependencies
- None blocks this ticket. No DDL, so it does not wait for S-282.
- **Blocks S-167 part (b)** (the cap on tool results): the cap applies only to a tool that declares `offset`, `page`, `start_line` or `cursor`; before this ticket that is four tools, after it ten, including every list and read tool of Problem 5.
- **S-233** (search over her files and source) builds on the artifact range read. **A-3** (lean proposals list) is not written; S-167 part (b) names it as a second gate.

## Verification
```bash
cd ~/aria
# 1. Unit and skill tests, host venv, explicit paths (no second -q: pyproject already sets one and two hide the count).
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x .venv/bin/python -m pytest tests/unit/test_artifacts_api.py tests/skills/test_api_client_artifacts.py tests/unit/test_tool_contracts.py tests/unit/test_prompt_docs_registered_tools.py tests/unit/test_cron_jobs_agents_hold_their_tools.py
# EXPECTED last line: 106 passed   (89 at a5456c1, plus 7 + 2 + 8 new cases)
# 2. The manifest is valid and declares the parameters; no database, no provider.
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -c "
import json
tools = {t['name']: set(t['parameters']['properties']) for t in json.load(open('aria_skills/api_client/skill.json'))['tools']}
print(sorted(tools['read_artifact']), sorted(tools['get_proposals']), [n for n in ('get_goals', 'get_memories', 'get_activities', 'get_thoughts', 'get_social_posts') if 'page' in tools[n]])"
# EXPECTED: ['category', 'filename', 'limit', 'offset', 'subfolder'] ['limit', 'page', 'status'] ['get_goals', 'get_memories', 'get_activities', 'get_thoughts', 'get_social_posts']
# 3. AFTER THE OWNER'S RESTART. The registry of the running image offers the new parameters (no HTTP request, no model call):
docker exec aria-api python -c "
from aria_engine.tool_registry import ToolRegistry
r = ToolRegistry(); r.discover_from_manifests()
print(sum(1 for t in r._tools.values() if {'offset', 'page', 'start_line', 'cursor'} & set((t.parameters or {}).get('properties', {}))))" 2>/dev/null
# EXPECTED: 10   (4 at a5456c1: read_source, get_proposals, moltbook__get_feed, telegram__get_updates)
```

## Rollback
`git checkout a5456c1 -- src/api/routers/artifacts.py aria_skills/api_client/__init__.py aria_skills/api_client/skill.json` and the three test files (after `git diff --stat` shows they carry no other ticket's edits), then `docker restart aria-api` under the deploy rule. No data is involved. If S-167 part (b) is live, roll that part back first: its cap must not outlive the range reads.

## Prompt for Agent
You implement S-281 in `~/aria`, a live production checkout. Change code, the manifest and tests only; restart nothing.

**Read first**
- `src/api/routers/artifacts.py` lines 14-20 and 321-372; `src/api/routers/source.py` lines 372-377 and 480-497 (the range read that already exists; do not change it).
- `aria_skills/api_client/__init__.py` lines 116-122, 205-212, 234-249, 289-303, 738-754, 1285-1300, 1750-1759, 1877-1899.
- `aria_skills/api_client/skill.json` lines 11-22, 121-132, 156-171, 223-238, 461-476, 713-733, 901-916.
- `tests/unit/test_artifacts_api.py` lines 1-66, `tests/skills/test_api_client_artifacts.py` lines 1-60, `tests/unit/test_tool_contracts.py` lines 1-27.

**Steps**
1. Apply Fix 1 (two blocks and the import row for `src/api/routers/artifacts.py`).
2. Apply Fix 2 (two blocks in `aria_skills/api_client/__init__.py`).
3. Apply the nine manifest rows of Fix 3. Each replaces one line; the row for lines 16, 126, 161, 228 and 466 changes five lines. Then run `python3 -c "import json; json.load(open('aria_skills/api_client/skill.json'))"`.
4. Write the tests of Fix 4.
5. Run Verification 1 and 2 and compare with the expected output. Report the diff. Verification 3 follows the owner's restart.

**Constraints that apply:** (1) route, client and manifest only; no SQL; keep the artifact resolver and root checks untouched. (4) Tests in the host venv with the explicit paths above; never `pytest tests/`; no test container; no `docker compose up -d`. (6) No soul or identity file; the manifest strings are prompt input and must read exactly as given. Rule 0: a call without the new arguments must send the same request and return the same answer as today; test 1 and test 3 of Fix 4 hold that. Never read or print `.env`, `stacks/brain/.env` or `stacks/brain/secrets/`. No LLM call, no request to the live API, no database write.

**Deploy rule (owner's action):** no gate from other tickets. `Q "SELECT count(*) FROM aria_engine.cron_jobs WHERE last_status = 'running'"` (the read-only wrapper) prints 0, then `docker restart aria-api` (never a bare `docker compose up -d`); `aria-engine` needs no restart. Then Verification 3.
