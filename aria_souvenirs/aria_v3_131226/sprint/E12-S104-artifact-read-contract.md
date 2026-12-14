# S-104: Make artifact listings usable — newest-first order and a read contract that matches the listing
**Epic:** E12 - Recovery | **Priority:** P1 | **Points:** 5 | **Phase:** 1

Status: **APPLIED in the working tree on 2026-12-13 20:15 PST, with the required changes of both reviews. NOT LIVE** (`aria-api` and `aria-engine` were not restarted; nothing committed; no live API or database call). Applied: Fix 1–5 in `src/api/routers/artifacts.py` and `aria_skills/api_client/__init__.py`. **Not applied, waiting on their owners: Fix 6** (`aria_skills/api_client/skill.json`, the manifest) **and Fix 7** (replaced by a cron-prompt sentence, below). The section "As applied" at the end of this file is the record; where it differs from the Fix blocks, it wins.

Baseline for the BEFORE blocks: HEAD `7267710` plus the working tree as read on 2026-12-13 19:30 PST. Line numbers were computed then. Other in-flight tickets were editing the same checkout during this review (`aria_engine/chat_engine.py`, `streaming.py`, `tool_registry.py`, `agent_pool.py`, `aria_skills/focus/`, `aria_skills/schedule/`, `aria_skills/unified_search/`, one line of `aria_skills/api_client/__init__.py`), so if a number has drifted, match the BEFORE block by its text (each block occurs exactly once in its file).

## Problem

`api_client__read_artifact` is the largest single source of skill failures: **2,528 of 16,875 calls failed (15%)**, which is 57% of all 4,441 failures in the window. `api_client__list_artifacts` adds 8 more.

| error_type | rows | what it is |
|---|---:|---|
| `SkillExecutionError` | 1,819 | HTTP 4xx from `GET /artifacts/{category}/{filename}` (`src/api/routers/artifacts.py:146`) |
| `ToolBlockedError` | 647 | the per-tool failure cap after three misses in one turn (`aria_engine/chat_engine.py:110`, `aria_engine/chat_engine.py:627`) |
| `TypeError` | 62 (+8 on list) | wrong argument names: 51 × `subfolder`, 6 × missing `category`, 4 × missing `filename`, 1 × `limit` |

Evidence base: `aria_data.skill_invocations`, last 1,348 h (2026-10-18 → 2026-12-14 UTC), read-only SQL on 2026-12-13: 74,569 invocations, 4,441 failures, all but about 30 recorded with model `trinity`. The table stores only `error_type` (`src/api/db/models.py:840-853`); it has no message or argument column, so messages below come from the `aria-api` container log ("Tool execution failed" / "blocked" lines, which cover the whole window) and from Prometheus counters on `:8000/metrics` (which cover the 12 days since the API process started).

How each number was tied to its cause:

- In the 12 days since the API process started, telemetry has 366 `read_artifact` `SkillExecutionError` rows and the route counter `http_requests_total{handler="/artifacts/{category}/{filename:path}",method="GET",status="4xx"}` reads 372 (2xx: 3,035).
- The `aria-api` log has exactly 647 `Tool api_client__read_artifact failed N times in session` warnings, the same as the 647 `ToolBlockedError` rows. Once a turn reaches three misses, every later read in that turn is refused, including reads with a correct path.
- The log has 51 `api_client__read_artifact — got an unexpected keyword argument 'subfolder'` lines.

Reproduced on production with read-only GETs through the web proxy (status codes only):

| request | result |
|---|---|
| `GET /api/artifacts?category=logs&pattern=work_cycle_*&limit=50` | 50 files, all in subfolders, newest modified 2026-12-07; on disk there are 3,152 matches and the newest is 2026-12-13 |
| read each of those 50 by its `name` field | **404 × 50** |
| read each of those 50 by its `path` minus the category | 200 × 50 |
| `filename` prefixed with `aria_memories/` | 404 |
| `filename` that is a directory | 400 |

## Root Cause

Four defects in the artifact contract, all verified in source:

1. **The listing cannot return recent files.** `src/api/routers/artifacts.py:204-216` iterates `sorted(folder.rglob(pattern))` and stops at `limit`. The order is path-ascending and there is no sort parameter; the skill's default limit is 50 (`aria_skills/api_client/__init__.py:1822`). `aria_memories/logs` holds 3,934 files. Yet `aria_mind/HEARTBEAT.md:92-93` tells the agent to "read the most recent `work_cycle_*.json` … (sort by filename descending, take first)", which the API cannot do.
2. **The listing does not return the value the read route needs.** Each entry has `name` (basename) and `path` (prefixed with the category) (`src/api/routers/artifacts.py:208-209`), while the read route joins `category / filename` (`src/api/routers/artifacts.py:155`). 5,815 of the 10,305 artifact files (56%) sit below their category folder, so `name` is wrong for most files. The system prompt meanwhile instructs "Use only identifiers and artifact filenames returned by tools; do not guess dated filenames" (`aria_engine/prompts.py:198-202`).
3. **Write and read take different arguments.** `write_artifact(content, filename, category, subfolder)` (`aria_skills/api_client/__init__.py:1775`) versus `read_artifact(category, filename)` (`aria_skills/api_client/__init__.py:1792`); the manifest mirrors this (`aria_skills/api_client/skill.json:675` and `aria_skills/api_client/skill.json:701`). The model reuses `subfolder` on read and gets a `TypeError` from the signature check at `aria_engine/tool_registry.py:831`.
4. **The failure cap turns three misses into a blocked turn.** `aria_engine/chat_engine.py:627` (and the same check in `aria_engine/streaming.py`) refuses the tool once it has failed three times. This is working as designed and is not changed here; the 647 blocked rows disappear when the misses do.

Not determined: how the 1,819 4xx split between these path mistakes and files that genuinely do not exist. Telemetry keeps no arguments, and reading tool arguments or results was outside this review's bounds. Requests for files that do not exist will still return 404 after this ticket.

## Fix

### 1. `src/api/routers/artifacts.py` — line 144 — add the miss resolver above the read route

**BEFORE** — `src/api/routers/artifacts.py` line 144
```python
# ── Read Artifact ────────────────────────────────────────────────────────────
```

**AFTER**
```python
def _resolve_artifact_miss(category: str, filename: str) -> Path:
    """Resolve the two path mistakes LLM callers make most; otherwise raise 404.

    1. Storage-root prefix: "aria_memories/logs/x.json" -> "logs/x.json".
    2. Bare basename of a nested file (the ``name`` field of the listing):
       accepted only when exactly one file in the category has that name.
    """
    _validate_path_segment(filename)
    root = ARIA_MEMORIES_PATH.resolve()
    folder = ARIA_MEMORIES_PATH / category

    stripped = filename.removeprefix("aria_memories/")
    if stripped != filename:
        for candidate in (ARIA_MEMORIES_PATH / stripped, folder / stripped):
            if candidate.is_file() and candidate.resolve().is_relative_to(root):
                return candidate

    basename = Path(filename).name
    if basename and folder.is_dir() and not any(ch in basename for ch in "*?["):
        matches = [p for p in folder.rglob(basename) if p.is_file()]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            options = ", ".join(sorted(str(p.relative_to(folder)) for p in matches)[:5])
            raise HTTPException(
                status_code=404,
                detail=(
                    f"Artifact not found: {category}/{filename}. "
                    f"Several files share that name; use one of: {options}"
                ),
            )
    raise HTTPException(status_code=404, detail=f"Artifact not found: {category}/{filename}")


# ── Read Artifact ────────────────────────────────────────────────────────────
```

### 2. `src/api/routers/artifacts.py` — lines 155–162 — read route: try the resolver before returning 404

**BEFORE** — `src/api/routers/artifacts.py` lines 155–162
```python
    filepath = ARIA_MEMORIES_PATH / category / filename
    if not filepath.exists():
        # Root-level fallback — e.g. /aria_memories/HEARTBEAT.md
        root_filepath = ARIA_MEMORIES_PATH / filename
        if root_filepath.exists() and root_filepath.is_file():
            filepath = root_filepath
        else:
            raise HTTPException(status_code=404, detail=f"Artifact not found: {category}/{filename}")
```

**AFTER**
```python
    filepath = ARIA_MEMORIES_PATH / category / filename
    if not filepath.exists():
        # Root-level fallback — e.g. /aria_memories/HEARTBEAT.md
        root_filepath = ARIA_MEMORIES_PATH / filename
        if root_filepath.exists() and root_filepath.is_file():
            filepath = root_filepath
        else:
            filepath = _resolve_artifact_miss(category, filename)
```

### 3. `src/api/routers/artifacts.py` — lines 187–218 — list route: optional newest-first ordering, `filename` and `total` fields

**BEFORE** — `src/api/routers/artifacts.py` lines 187–218
```python
@router.get("/artifacts")
async def list_artifacts(
    category: str | None = None,
    pattern: str = "*",
    limit: int = 100,
):
    """
    List artifacts. If category provided, list files in that category.
    Otherwise, list all categories with file counts.
    """
    if category:
        _validate_path_segment(category)
        folder = ARIA_MEMORIES_PATH / category
        if not folder.exists():
            return {"category": category, "files": [], "count": 0}

        files = []
        for f in sorted(folder.rglob(pattern)):
            if f.is_file() and f.name != ".gitkeep":
                stat = f.stat()
                files.append({
                    "name": f.name,
                    "path": str(f.relative_to(ARIA_MEMORIES_PATH)),
                    "size": stat.st_size,
                    "modified": datetime.fromtimestamp(
                        stat.st_mtime, tz=timezone.utc
                    ).isoformat(),
                })
                if len(files) >= limit:
                    break

        return {"category": category, "files": files, "count": len(files)}
```

**AFTER**
```python
@router.get("/artifacts")
async def list_artifacts(
    category: str | None = None,
    pattern: str = "*",
    limit: int = 100,
    sort: str = "name",
):
    """
    List artifacts. If category provided, list files in that category.
    Otherwise, list all categories with file counts.

    ``sort=newest`` orders by modification time (newest first) before the
    limit is applied; the default ``name`` keeps the historical path order.
    Each file carries ``filename`` — its path relative to the category, the
    exact value GET /artifacts/{category}/{filename} expects.
    """
    if category:
        _validate_path_segment(category)
        folder = ARIA_MEMORIES_PATH / category
        if not folder.exists():
            return {"category": category, "files": [], "count": 0, "total": 0}

        matched = [f for f in folder.rglob(pattern) if f.is_file() and f.name != ".gitkeep"]
        if sort == "newest":
            matched.sort(key=lambda f: f.stat().st_mtime, reverse=True)
        else:
            matched.sort()

        files = []
        for f in matched[:max(limit, 1)]:
            stat = f.stat()
            files.append({
                "name": f.name,
                "filename": str(f.relative_to(folder)),
                "path": str(f.relative_to(ARIA_MEMORIES_PATH)),
                "size": stat.st_size,
                "modified": datetime.fromtimestamp(
                    stat.st_mtime, tz=timezone.utc
                ).isoformat(),
            })

        return {"category": category, "files": files, "count": len(files), "total": len(matched)}
```

### 4. `aria_skills/api_client/__init__.py` — lines 1792–1798 — accept the same `subfolder` argument write_artifact takes

**BEFORE** — `aria_skills/api_client/__init__.py` lines 1792–1798
```python
    async def read_artifact(self, category: str, filename: str) -> SkillResult:
        """Read a file artifact from aria_memories/<category>/<filename>."""
        try:
            resp = await self._request_with_retry("GET", f"/artifacts/{category}/{filename}")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to read artifact: {e}")
```

**AFTER**
```python
    async def read_artifact(
        self, category: str, filename: str, subfolder: str | None = None
    ) -> SkillResult:
        """Read a file artifact from aria_memories/<category>/[<subfolder>/]<filename>."""
        try:
            if subfolder:
                filename = f"{subfolder.strip('/')}/{filename.lstrip('/')}"
            resp = await self._request_with_retry("GET", f"/artifacts/{category}/{filename}")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to read artifact: {e}")
```

### 5. `aria_skills/api_client/__init__.py` — lines 1818–1834 — agent listings default to newest first

**BEFORE** — `aria_skills/api_client/__init__.py` lines 1818–1834
```python
    async def list_artifacts(
        self,
        category: str | None = None,
        pattern: str | None = None,
        limit: int = 50,
    ) -> SkillResult:
        """List file artifacts in aria_memories/. Optionally filter by category and filename pattern."""
        try:
            params: dict = {"limit": limit}
            if category:
                params["category"] = category
            if pattern:
                params["pattern"] = pattern
            resp = await self._request_with_retry("GET", "/artifacts", params=params)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to list artifacts: {e}")
```

**AFTER**
```python
    async def list_artifacts(
        self,
        category: str | None = None,
        pattern: str | None = None,
        limit: int = 50,
        sort: str = "newest",
    ) -> SkillResult:
        """List file artifacts in aria_memories/, newest first by default."""
        try:
            params: dict = {"limit": limit, "sort": sort}
            if category:
                params["category"] = category
            if pattern:
                params["pattern"] = pattern
            resp = await self._request_with_retry("GET", "/artifacts", params=params)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to list artifacts: {e}")
```

### 6. `aria_skills/api_client/skill.json` — lines 701–737 — advertise `subfolder`, `sort` and the `filename` contract

**BEFORE** — `aria_skills/api_client/skill.json` lines 701–737
```json
      "name": "read_artifact",
      "description": "Read a file artifact from aria_memories/<category>/<filename>. Use this to read back any saved file.",
      "parameters": {
        "type": "object",
        "properties": {
          "category": {
            "type": "string",
            "description": "Category folder (e.g. 'memory', 'plans', 'research')"
          },
          "filename": {
            "type": "string",
            "description": "The filename to read (can include subfolder path like 'sub/file.md')"
          }
        },
        "required": ["category", "filename"]
      }
    },
    {
      "name": "list_artifacts",
      "description": "List file artifacts in aria_memories/. Optionally filter by category and filename pattern.",
      "parameters": {
        "type": "object",
        "properties": {
          "category": {
            "type": "string",
            "description": "Filter by category folder (e.g. 'memory', 'plans')"
          },
          "pattern": {
            "type": "string",
            "description": "Filter by filename pattern (e.g. 'diary_*', '*.md')"
          },
          "limit": {
            "type": "integer",
            "description": "Maximum number of results (default: 50)"
          }
        }
      }
```

**AFTER**
```json
      "name": "read_artifact",
      "description": "Read a file artifact from aria_memories/<category>/<filename>. Pass the `filename` value returned by list_artifacts unchanged, with the same category. Do not guess dated filenames.",
      "parameters": {
        "type": "object",
        "properties": {
          "category": {
            "type": "string",
            "description": "Category folder (e.g. 'memory', 'plans', 'research', 'logs')"
          },
          "filename": {
            "type": "string",
            "description": "Path relative to the category, exactly as returned in `filename` by list_artifacts (may include subfolders, e.g. 'sub/file.md')"
          },
          "subfolder": {
            "type": "string",
            "description": "Optional subfolder within the category, if filename is only the file's base name"
          }
        },
        "required": ["category", "filename"]
      }
    },
    {
      "name": "list_artifacts",
      "description": "List file artifacts in one category of aria_memories/, newest first. Each file has `filename` (pass it to read_artifact with the same category) and the response has `total` (all matches before the limit). Without a category, returns the categories and their file counts.",
      "parameters": {
        "type": "object",
        "properties": {
          "category": {
            "type": "string",
            "description": "Category folder to list (e.g. 'memory', 'plans', 'logs')"
          },
          "pattern": {
            "type": "string",
            "description": "Filter by filename pattern (e.g. 'work_cycle_*.json', '*.md')"
          },
          "limit": {
            "type": "integer",
            "description": "Maximum number of results (default: 50)"
          },
          "sort": {
            "type": "string",
            "enum": ["newest", "name"],
            "description": "Order applied before the limit: 'newest' (default, by modification time) or 'name'"
          }
        }
      }
```

### 7. `aria_mind/HEARTBEAT.md` — lines 92–94 — replace the instruction the API could not satisfy

**BEFORE** — `aria_mind/HEARTBEAT.md` lines 92–94
```markdown
   - If `last_cycle_summary` is missing or stale, read the most recent `work_cycle_*.json`
     from `aria_memories/logs/` (sort by filename descending, take first) and use its
     `progress_after` value for the same `goal_id`.
```

**AFTER**
```markdown
   - If `last_cycle_summary` is missing or stale, call
     `api_client__list_artifacts(category="logs", pattern="work_cycle_*.json", limit=1)` (newest first),
     read that file with `api_client__read_artifact(category="logs", filename=<returned filename>)` and use
     its `progress_after` value for the same `goal_id`. Never construct a dated filename yourself.
```

### Tests — append to `tests/test_artifacts_router.py`

```python
# ---------------------------------------------------------------------------
# E12-S104 — listing order and read resolution
# ---------------------------------------------------------------------------

def _seed_logs(tmp_path):
    logs = tmp_path / "logs"
    (logs / "archive").mkdir(parents=True)
    old = logs / "archive" / "work_cycle_2026-01-01_0000.json"
    new = logs / "work_cycle_2026-12-13_0900.json"
    old.write_text("{}")
    new.write_text("{}")
    os.utime(old, (1_700_000_000, 1_700_000_000))
    os.utime(new, (1_800_000_000, 1_800_000_000))
    return old, new


def test_list_artifacts_newest_first_returns_latest_within_limit(client, tmp_path):
    _seed_logs(tmp_path)
    with patch("routers.artifacts.ARIA_MEMORIES_PATH", tmp_path):
        newest = client.get("/artifacts", params={"category": "logs", "limit": 1, "sort": "newest"}).json()
        by_name = client.get("/artifacts", params={"category": "logs", "limit": 1}).json()
    assert newest["files"][0]["filename"] == "work_cycle_2026-12-13_0900.json"
    assert newest["total"] == 2 and newest["count"] == 1
    assert by_name["files"][0]["filename"] == "archive/work_cycle_2026-01-01_0000.json"


def test_listed_filename_round_trips_through_read(client, tmp_path):
    _seed_logs(tmp_path)
    with patch("routers.artifacts.ARIA_MEMORIES_PATH", tmp_path):
        listed = client.get("/artifacts", params={"category": "logs"}).json()["files"]
        codes = [client.get(f"/artifacts/logs/{f['filename']}").status_code for f in listed]
    assert codes == [200, 200]


def test_read_artifact_resolves_unique_basename_and_root_prefix(client, tmp_path):
    _seed_logs(tmp_path)
    with patch("routers.artifacts.ARIA_MEMORIES_PATH", tmp_path):
        by_name = client.get("/artifacts/logs/work_cycle_2026-01-01_0000.json")
        prefixed = client.get("/artifacts/logs/aria_memories/logs/work_cycle_2026-12-13_0900.json")
    assert by_name.status_code == 200
    assert by_name.json()["path"] == "logs/archive/work_cycle_2026-01-01_0000.json"
    assert prefixed.status_code == 200


def test_read_artifact_ambiguous_basename_stays_404_with_options(client, tmp_path):
    for sub in ("a", "b"):
        (tmp_path / "logs" / sub).mkdir(parents=True)
        (tmp_path / "logs" / sub / "dup.json").write_text("{}")
    with patch("routers.artifacts.ARIA_MEMORIES_PATH", tmp_path):
        resp = client.get("/artifacts/logs/dup.json")
    assert resp.status_code == 404
    assert "a/dup.json" in resp.json()["detail"] and "b/dup.json" in resp.json()["detail"]
```


Validated in a scratch copy with the real artifact tree mounted read-only: `sort=newest&limit=1` returned the 2026-12-13 file in 0.06 s, and 48 of the 50 nested files from the default listing now resolve by `name` (the other 2 have duplicate basenames and correctly stay 404 with the candidates listed).

## Constraints

| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | Skill still reaches files only through `api_client` → `GET /artifacts`. No DB access involved. |
| 2 | .env for secrets (zero in code) | ❌ | No secrets touched. |
| 3 | models.yaml single source of truth | ❌ | No model references. |
| 4 | Docker-first testing | ✅ | Unit tests are network-free; the post-deploy check is a GET through the web proxy. `aria_engine/`, `aria_skills/`, `aria_mind/` and `src/api/` are bind-mounted read-only from this checkout into the running `aria-api` container, so saving a file changes what production will load at its next restart (markdown prompt files may be picked up sooner). |
| 5 | aria_memories only writable path | ✅ | Read and list only; no new write path. As applied (REVIEW-1 R1–R3), read and list cannot reach outside `aria_memories/`: every path argument and `pattern` is validated, and the resolved target must be inside the resolved root. The ticket as drafted did not do this; the read route was open through `%2e%2e` and the list route through `pattern`. |
| 6 | No soul modification | ❌ | `aria_mind/HEARTBEAT.md` is not under `aria_mind/soul/`. |

## Dependencies

- None blocking.
- **S-105** also edits `aria_skills/api_client/skill.json` (it appends entries after `get_memory_stats`; this ticket edits the `read_artifact` and `list_artifacts` entries). Either order works.
- **S-101** is editing `aria_engine/`; this ticket does not touch those files.
- `aria_memories/HEARTBEAT.md` and `aria_memories/memory/HEARTBEAT.md` are divergent copies of `aria_mind/HEARTBEAT.md`. Cron prompts read the `memory` copy. They are Aria-writable data and are deliberately not edited here; the tool descriptions in `skill.json` carry the new contract to the model regardless.

## Verification

Do **not** run `tests/test_engine_chat.py`, `tests/test_skills.py` or any test that uses the `api`/`web` fixtures from `tests/conftest.py`: they send POST/DELETE requests to the live API on `localhost:8000`. Every command below is network-free.

```bash
# 1. New listing/read behaviour
.venv/bin/python -m pytest tests/test_artifacts_router.py -o addopts="" -q -p no:cacheprovider \
  -k "newest_first or round_trips or unique_basename or ambiguous_basename"
# EXPECTED: 4 passed, 16 deselected

# 2. No regression in the router (one test already fails at baseline and is excluded)
.venv/bin/python -m pytest tests/test_artifacts_router.py -o addopts="" -q -p no:cacheprovider \
  --deselect tests/test_artifacts_router.py::test_security_middleware_still_scans_artifact_metadata
# EXPECTED: 19 passed, 1 deselected

# 3. Manifest still matches the handlers, and the api_client unit tests pass
.venv/bin/python -m pytest tests/unit/test_tool_contracts.py tests/skills/test_api_client.py -o addopts="" -q -p no:cacheprovider \
  -k "manifest_required or api_client"
# EXPECTED: all selected tests pass, 0 failed

# 4. The skill accepts the arguments the model already sends
grep -n "subfolder: str | None = None" aria_skills/api_client/__init__.py | wc -l
# EXPECTED: 2   (write_artifact and read_artifact)

# 5. After the owner restarts aria-api (read-only GET):
curl -s 'http://localhost:5050/api/artifacts?category=logs&pattern=work_cycle_*&limit=1&sort=newest' \
  | python3 -c "import sys,json; d=json.load(sys.stdin); print(sorted(d['files'][0])); print(d['total'] > d['count'])"
# EXPECTED: ['filename', 'modified', 'name', 'path', 'size'] then True
```

## Prompt for Agent

You are fixing the artifact list/read contract in the Aria repo at `/Users/najia/aria`. Do not restart containers, do not write to the database, do not edit anything under `aria_memories/`, and do not commit.

**Read first**
- `src/api/routers/artifacts.py` lines 36-41 and 144-232
- `aria_skills/api_client/__init__.py` lines 1773-1842
- `aria_skills/api_client/skill.json` lines 674-755
- `aria_mind/HEARTBEAT.md` lines 86-96
- `tests/test_artifacts_router.py` lines 1-60 (fixtures) and 117-150

**Steps**
1. Apply the seven BEFORE → AFTER blocks in the Fix section exactly, in order. If a BEFORE block does not match byte for byte, stop and report; do not improvise.
2. Append the four tests to `tests/test_artifacts_router.py`.
3. Confirm `aria_skills/api_client/skill.json` is still valid JSON: `python3 -c "import json; json.load(open('aria_skills/api_client/skill.json'))"`.
4. Run Verification commands 1-4 and compare with EXPECTED.

**Constraints that apply:** 1 (skills go through `api_client`), 4 (network-free tests only), 5 (no writes outside the files named above).

Do **not** run `tests/test_engine_chat.py`, `tests/test_skills.py` or any test that uses the `api`/`web` fixtures from `tests/conftest.py`: they send POST/DELETE requests to the live API on `localhost:8000`. Every command below is network-free.

`aria_engine/`, `aria_skills/`, `aria_mind/` and `src/api/` are bind-mounted read-only from this checkout into the running `aria-api` container, so saving a file changes what production will load at its next restart (markdown prompt files may be picked up sooner). Restarting `aria-api` is the owner's decision and is not part of this ticket.

**Done when** commands 1-4 match EXPECTED. Command 5 is for the owner after a restart.

---

## As applied (2026-12-13 20:15 PST)

Not live: no container was restarted. `src/api/routers/artifacts.py` loads at the next `aria-api` start; `aria_skills/api_client/__init__.py` is imported lazily and can load on first use in `aria-engine`. Both orders are safe: the old route ignores `sort`, and the skill changes work against the old route. Restart `aria-api` before or with `aria-engine` (`docker restart aria-api aria-engine`; never `docker compose up -d`, see REVIEW-1 X-2).

### What each Fix became

| Fix | State | As applied |
|---|---|---|
| 1 `_resolve_artifact_miss` | Applied with changes | Same two rescues. Every candidate, including each basename match, must also resolve inside the storage root, so a symlink cannot be rescued into an outside file. |
| 2 read route | Applied, replaced by REVIEW-1 **R1** | `_validate_path_segment(filename)` before the path is built; after the fallbacks, the resolved path must be inside the resolved root or the answer is 404. REVIEW-2 **change 3**: a read served from anywhere other than the requested path returns `"resolved_from": "<category>/<filename as requested>"`; an exact hit has no such key. |
| 3 list route | Applied with REVIEW-1 **R2** | `sort`, `filename`, `total` as written. `pattern` is validated like a path. Files are collected by `_list_matches`, which drops any file or directory symlink that leaves the root (one `lstat` per file, one `resolve` per directory). `newest` sorts by `(mtime, path)` so ties are stable (REVIEW-1 non-blocking). The category overview counts with the same function. An invalid glob is 400, not 500. |
| 4 skill `read_artifact` | Applied, plus REVIEW-2 **change 1** | `subfolder` accepted as written. On failure the skill now returns the API `detail` (httpx's own text drops the body) and, for a 404 without candidates, the next step: `Call api_client__list_artifacts(category='logs', pattern='*work_cycle*') and pass a returned `filename` to api_client__read_artifact unchanged. Do not guess filenames.` The pattern is the base name up to its date stamp. Shared helper `AriaAPIClient._artifact_error`, used by the four artifact methods only. |
| 5 skill `list_artifacts` | Applied as written | `sort="newest"` by default. |
| 6 `skill.json` | **Not applied** | The manifest has another owner tonight. The Fix 6 AFTER block is still correct and still needed: until it lands the model is not told about `filename`, `total`, `sort` or `subfolder` (it already sends `subfolder`, which now works). REVIEW-2 **change 4** (say in the `write_artifact` description that the returned `path` is canonical) belongs to the same edit; S-119 makes that statement true. |
| 7 `aria_mind/HEARTBEAT.md` | **Dropped** (REVIEW-2 **change 2**) | The file is only a seed; the running contract is `aria_mind/cron_jobs.yaml`, owned by S-121. S-121 (20:05) removed the old step 4, so `work_cycle` no longer asks for "the most recent `work_cycle_*.json`". The one instruction left that the old API could not satisfy is `six_hour_review` step 4, `aria_mind/cron_jobs.yaml:136`. Sentence to relay to its owner, replacing "Read the last 6 work_cycle artifacts from aria_memories/logs/.": |

```
4. PROGRESS AUDIT: Call api_client__list_artifacts(category=logs, pattern=work_cycle_*.json, limit=6) (newest first) and read each one with api_client__read_artifact(category=logs, filename=<the returned filename, unchanged>). Never construct a dated filename yourself.
```

### Traversal: what is refused, and by which check

| Check | Where | Refuses |
|---|---|---|
| `_validate_path_segment` on `category`, `filename` and `pattern` | read, list, resolver | `..` anywhere, a `.` component, a leading `/` or `\`, NUL; tested on the value as received and again after percent-decoding until stable (`%2e%2e`, `%252e%252e`) → 400 |
| `_is_inside_root(path)`: `path.resolve().is_relative_to(ARIA_MEMORIES_PATH.resolve())` | read (final path), resolver (each candidate), list (the category folder, each directory, each symlinked file) | anything whose real location is outside the root, including file and directory symlinks → 404 on read, skipped in listings, 400 for a category folder that leaves the root |

REVIEW-1 **R3**: the test is in and extended (double encoding, traversal in the category, absolute paths, directory symlinks, the basename rescue, five patterns). REVIEW-1 **X-3**: rollback below.

### Tests

The ticket said to append to `tests/test_artifacts_router.py`. Top-level `tests/test_*.py` files are not run on this host tonight, so the tests are in two new files instead; the four tests in the ticket are there with the same assertions.

- `tests/unit/test_artifacts_api.py`: router on a minimal FastAPI app, storage root pointed at `tmp_path` by patching `routers.artifacts.ARIA_MEMORIES_PATH` (the module reads that name on every call through `_storage_root()`).
- `tests/skills/test_api_client_artifacts.py`: the skill against real `httpx.Response` objects, asserting on the text the model receives.

```bash
# 1. S-104 and S-119 tests (they share the two files)
.venv/bin/python -m pytest -p no:cacheprovider -q -o addopts="" \
  tests/unit/test_artifacts_api.py tests/skills/test_api_client_artifacts.py
# EXPECTED: 45 passed

# 2. S-104 only
.venv/bin/python -m pytest -p no:cacheprovider -q -o addopts="" \
  tests/unit/test_artifacts_api.py tests/skills/test_api_client_artifacts.py \
  -k "not (protected or canonical or collapses or requires_a_file_name or write_refuses or delete_refuses)"
# EXPECTED: 19 passed, 26 deselected

# 3. Existing api_client and tool-contract tests
.venv/bin/python -m pytest -p no:cacheprovider -q -o addopts="" \
  tests/unit/test_tool_contracts.py tests/skills/test_api_client.py
# EXPECTED: 38 passed

# 4. The skill accepts the argument the model already sends
grep -c "subfolder: str | None = None" aria_skills/api_client/__init__.py
# EXPECTED: 2

# 5. After the owner restarts aria-api (read-only GETs through the web proxy):
curl -s 'http://localhost:5050/api/artifacts?category=logs&pattern=work_cycle_*&limit=1&sort=newest' \
  | python3 -c "import sys,json; d=json.load(sys.stdin); print(sorted(d['files'][0])); print(d['total'] > d['count'])"
# EXPECTED: ['filename', 'modified', 'name', 'path', 'size'] then True
curl -s -o /dev/null -w '%{http_code}\n' 'http://localhost:5050/api/artifacts/logs/%2e%2e/%2e%2e/pyproject.toml'
# EXPECTED: 400
```

Run on the host on 2026-12-13: commands 1–4 match. `tests/unit` + `tests/skills` together: 998 passed, 0 failed at 20:18 (at 20:13 four tests of S-105's in-flight `tests/unit/test_prompt_docs_registered_tools.py` failed; they concern `SKILLS.md`/`TOOLS.md`/`AGENTS.md`, not these files, and pass now). Also checked in-process, read-only, against the real tree: `sort=newest&limit=1` returned the newest `work_cycle` file (total 3,155) in 0.03 s, and all 50 default-listed `filename` values read back exactly.

Not verified: `tests/test_artifacts_router.py` was not run. The expectations of its 14 router tests were re-checked by hand against a temporary directory and hold; its two security-middleware tests were not exercised (the middleware is untouched). Nothing was run inside a container (host is Python 3.14, containers 3.13). Command 5 needs the restart.

### Behaviour changes a caller can notice

- A `filename` or `pattern` with a `.` component (`./x.md`) or with `..` anywhere in a name (`notes..v2.md`) is now 400 on read and list. No file under `aria_memories/` has such a name.
- `GET /artifacts/{category}/{name}` can answer 200 for a path that does not exist when exactly one file of that name exists in the category; `resolved_from` marks it. A verification step that must prove an exact path should treat `resolved_from` as "not at that path".

### Rollback

Never use `git checkout`, `git restore` or `git stash` on these files: `aria_skills/api_client/__init__.py` carries other tickets' uncommitted work. Roll back S-119 first (its write and delete paths use helpers introduced here), then:

1. `aria_skills/api_client/__init__.py`: replace `read_artifact` and `list_artifacts` with the BEFORE blocks of Fix 4 and Fix 5, and delete the `_artifact_error` static method directly under the `# ── File Artifacts` header. Leave `_request_with_retry` and the `# ── Source Read Access` block alone.
2. `src/api/routers/artifacts.py`: this file had no other uncommitted edit, so its pre-ticket text is exactly `git show HEAD:src/api/routers/artifacts.py` (a read-only command). Put back from it: the two import lines, `_validate_path_segment`, the read route and the list route; delete `_storage_root`, `_is_inside_root`, `_resolve_artifact_miss` and `_list_matches`.
3. Delete `tests/unit/test_artifacts_api.py` and `tests/skills/test_api_client_artifacts.py` (after S-119 is rolled back; they cover both tickets).
4. `.venv/bin/python -m pytest -p no:cacheprovider -q -o addopts="" tests/skills/test_api_client.py tests/unit/test_tool_contracts.py` → 38 passed.
