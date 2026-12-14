# S-119: Artifact write-side hardening — one canonical path per file, operator-controlled files read-only, writes and deletes stay inside aria_memories
**Epic:** E12 - Recovery | **Priority:** P1 | **Points:** 3 | **Phase:** 1

Status: **APPLIED in the working tree on 2026-12-13 20:15 PST, together with S-104. NOT LIVE** (`aria-api` and `aria-engine` were not restarted; nothing committed; no live API or database call; nothing under `aria_memories/` was written or changed). Baseline for "HEAD" line numbers: commit `7267710`. "Now" line numbers are the working tree after the edit. Sources: `ARIA-WORK-REVIEW-2026-12-13.md` governance findings 5 and 6 and needs 8 and 9; `REVIEW-1-security-reliability.md` S-104 non-blocking item 1 (`DELETE` unvalidated); `REVIEW-2-product-aria.md` stubs G2 and G10.

## Problem

Three defects in the write half of `src/api/routers/artifacts.py`, the route behind `api_client__write_artifact` and `api_client__delete_artifact`. Each was reproduced on the HEAD router against a temporary directory (never the real tree).

1. **The same file lands at different paths depending on how the caller splits it.** The write route joins `subfolder` and then `filename` (`src/api/routers/artifacts.py:65-67` and `:97` at HEAD), and `filename` may itself contain directories (the comment at `:105-106` allows it).
   - `category=logs, subfolder=EXP-038, filename=EXP-038/report.md` → `logs/EXP-038/EXP-038/report.md`
   - `category=logs, filename=logs/EXP-038/report.md` → `logs/logs/EXP-038/report.md`
   - On disk today: 139 files sit below a directory path with a repeated segment (`logs/EXP-038/EXP-038/`, `logs/logs/`, `research/research/`, `memory/memory/`, `moltbook/published/published/`, `logs/status/EXP-025c/EXP-025c/`). The work review counted 120 earlier and 348 cycles that re-used a claimed path.
   - The response returns `"filename": body.filename` (`:135`), a base name whenever `subfolder` is used, while the listing's `filename` (S-104) is relative to the category. Same key, two meanings.
2. **Aria can rewrite and delete her own operating contract.** Four cron contracts tell her to read `category=memory, filename=HEARTBEAT.md` as her rules (`aria_mind/cron_jobs.yaml:33,106,140,167` at HEAD; `:33,133,173,203` now, after S-121). The write route accepts that path like any other, and so does the delete route (`:234-250`). She rewrote the file on 2026-12-03 02:06: 85 lines against 281 in tracked `aria_mind/HEARTBEAT.md`, with the consent section gone. Fixes to the tracked file never reach her.
3. **Write and delete can act outside `aria_memories/`.**
   - The delete route validates only `category` (`:237`) and then unlinks `ARIA_MEMORIES_PATH / category / filename` (`:239,246`). `DELETE /artifacts/logs/%2e%2e/%2e%2e/secret.txt` answered 200 and removed a file outside the root. `DELETE /artifacts/README.md/` (empty filename) and `DELETE /artifacts/%2e/HEARTBEAT.md` removed root-level files. The skill refuses `..` segments since tonight (`aria_skills/api_client/__init__.py:1289-1292`), so this needs a direct HTTP caller, but the route itself was open.
   - The write route's guard is a string prefix test, `str(resolved).startswith(str(ARIA_MEMORIES_PATH.resolve()))` (`:101-103`), and it runs after `folder.mkdir` (`:81`). With a category folder symlinked to a sibling directory named `mem-outside` next to a root named `mem`, a write answered 200 and created `new/x.md` in the sibling. There are no symlinks under `aria_memories/` today, so this one is by test only.

## Root Cause

- **Nesting.** `folder = ARIA_MEMORIES_PATH / body.category`, `folder = folder / body.subfolder`, `filepath = folder / body.filename`: three plain joins. Nothing checks whether `filename` already starts with the category or with the directories `subfolder` ends with. The model receives `path` values such as `logs/EXP-038/report.md` from listings and passes them back as `filename`, or repeats the experiment ID in both arguments.
- **Protected files.** `ALLOWED_CATEGORIES` (`:29-34`) is the only authorisation on write, and the delete route has none. There is no notion of a file the agent may read but not change. `src/api/main.py:73-101` seeds `aria_memories/HEARTBEAT.md` from the tracked copy only when it is missing, so nothing ever restores an edited copy.
- **Containment.** `_validate_path_segment` was called on `category` only in `delete_artifact`. In `write_artifact` the check compares strings, not paths (`/data/mem` is a prefix of `/data/mem-outside`), and directories are created before it runs.

What reads which file (checked for the question "protect the IDENTITY and SOUL copies too?"):

| File under `aria_memories/` | Loaded as instructions by | Protected |
|---|---|---|
| `memory/HEARTBEAT.md` | `aria_mind/cron_jobs.yaml` work_cycle, six_hour_review, morning_checkin, daily_reflection (lines above) | **Yes** |
| `HEARTBEAT.md` (root level) | Named as the fallback in the daily_reflection contract (`aria_mind/cron_jobs.yaml:203` now); the read route serves it when the `memory` copy is missing (`read_artifact` root-level fallback); seeded by `src/api/main.py:73-101` | **Yes** |
| `memory/IDENTITY.md`, `memory/SOUL.md` | **Nothing.** The prompt assembler loads `IDENTITY.md` and `SOUL.md` from `aria_mind/soul/` and then `aria_mind/` (`aria_engine/prompts.py:316-336`, `aria_engine/config.py:63-65`); `aria_agents/base.py:48-70` and `aria_mind/AGENTS.md` only name those tracked files; `aria_mind/startup.py:89` and `aria_mind/soul/identity.py:27`, `values.py:27`, `boundaries.py:66` read `aria_mind/`; `cron_jobs.yaml` never mentions them. The only references are descriptive (`aria_mind/IDENTITY.md:77`, `aria_mind/MEMORY.md:61`: she "can write and read more about myself in `aria_memories/memory/`"). | **No**: they are her notes. Her "Impact Log" additions (governance finding 6) change nothing she is instructed by. |

## Fix

All in `src/api/routers/artifacts.py` except Fix 5 and 6. Fix 1 and 2 are insertions into the file as S-104 left it; the BEFORE blocks of Fix 3 and 4 are identical at HEAD and after S-104.

### 1. `src/api/routers/artifacts.py` — now lines 39–49 — the protected list, one constant

**BEFORE**
```python
def _storage_root() -> Path:
```

**AFTER**
```python
# Operator-controlled files, as paths relative to the storage root. The cron
# contracts load memory/HEARTBEAT.md as Aria's operating rules
# (aria_mind/cron_jobs.yaml: "category=memory, filename=HEARTBEAT.md"), and the
# read route falls back to the root-level HEARTBEAT.md when that copy is absent.
# The artifact API serves these read-only: write and delete answer 403 and
# changes go through the operator. Add a file here only when something loads it
# as instructions; this set is the single place the rule lives.
PROTECTED_ARTIFACTS = frozenset({
    "memory/HEARTBEAT.md",
    "HEARTBEAT.md",
})


def _storage_root() -> Path:
```

### 2. `src/api/routers/artifacts.py` — now lines 88–144 — the refusal and the canonical path, above the write route

**BEFORE**
```python
# ── Write Artifact ───────────────────────────────────────────────────────────
```

**AFTER**
```python
def _refuse_if_protected(path: Path) -> None:
    """Raise 403 when ``path`` (already known to be inside the root) is operator-controlled."""
    root = _storage_root()
    resolved = path.resolve()
    relative = resolved.relative_to(root).as_posix()
    for protected in PROTECTED_ARTIFACTS:
        guarded = root / protected
        # Compare by name (the host volume is case-insensitive) and by identity
        # (hard links and any other alias of the same file).
        same = relative.casefold() == protected.casefold()
        if not same:
            try:
                same = guarded.exists() and resolved.exists() and os.path.samefile(guarded, resolved)
            except OSError:
                same = False
        if same:
            raise HTTPException(
                status_code=403,
                detail=(
                    f"'{protected}' is operator-controlled: you can read it, but the artifact API "
                    "will not write or delete it. Do not retry. Write the change you want as a "
                    "proposal instead (a new artifact, for example category='plans') for the "
                    "operator to review."
                ),
            )


def _canonical_artifact_parts(category: str, subfolder: str | None, filename: str) -> list[str]:
    """Path of an artifact below its category, as one canonical list of segments.

    Callers split the same path between ``subfolder`` and ``filename`` in
    different ways, which used to create ``logs/EXP-038/EXP-038/`` and
    ``logs/logs/`` trees. Whatever the split, the same file gets the same path:
    a leading ``aria_memories/`` and a leading ``<category>/`` are dropped from
    both arguments, and directories that end ``subfolder`` and start
    ``filename`` are written once. A repeated directory is kept only when it is
    spelled out inside a single argument.
    """
    def _directories(parts: list[str]) -> list[str]:
        if parts and parts[0] == "aria_memories":
            parts = parts[1:]
        if parts and parts[0] == category:
            parts = parts[1:]
        return parts

    file_parts = [p for p in filename.split("/") if p]
    if not file_parts or filename.endswith("/"):
        raise HTTPException(status_code=400, detail=f"filename must name a file: {filename!r}")
    sub_dirs = _directories([p for p in (subfolder or "").split("/") if p])
    file_dirs = _directories(file_parts[:-1])

    overlap = 0
    for size in range(min(len(sub_dirs), len(file_dirs)), 0, -1):
        if sub_dirs[-size:] == file_dirs[:size]:
            overlap = size
            break
    return sub_dirs + file_dirs[overlap:] + [file_parts[-1]]


# ── Write Artifact ───────────────────────────────────────────────────────────
```

Rules of `_canonical_artifact_parts`, in order:

| Rule | Example (category `logs`) | Lands at |
|---|---|---|
| A leading `aria_memories/` is dropped from `subfolder` and from the directories of `filename` | `filename=aria_memories/logs/EXP-038/report.md` | `logs/EXP-038/report.md` |
| A leading `<category>/` is dropped the same way | `filename=logs/EXP-038/report.md`; `subfolder=logs/EXP-038` | `logs/EXP-038/report.md` |
| Directories that end `subfolder` and start `filename` are written once | `subfolder=EXP-038, filename=EXP-038/report.md`; `subfolder=status/EXP-025c, filename=EXP-025c/note.md` | `logs/EXP-038/report.md`; `logs/status/EXP-025c/note.md` |
| A repeated directory spelled out inside one argument is kept | `category=work, filename=proj/proj/__init__.py` | `work/proj/proj/__init__.py` (a normal Python layout) |
| `filename` must end in a file name | `filename=""`, `"sub/"`, `"logs/"` | 400 |

### 3. `src/api/routers/artifacts.py` — HEAD lines 52–141, now 156–244 — write route

Changes: path built from the canonical parts; containment and protection checked before any directory is created; containment by resolved path, not by string prefix; JSON validation before `mkdir` (a refused write no longer leaves empty folders); `filename` in the response is the category-relative canonical path (what `read_artifact` and the listing use); `normalized_from` is added when the file is not where a plain join would have put it.

**BEFORE**
```python
@router.post("/artifacts")
async def write_artifact(body: ArtifactWriteRequest):
    """Write a file artifact to aria_memories/<category>/<subfolder>/<filename>."""
    if body.category not in ALLOWED_CATEGORIES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid category '{body.category}'. Allowed: {sorted(ALLOWED_CATEGORIES)}",
        )
    _validate_path_segment(body.category)
    _validate_path_segment(body.filename)
    if body.subfolder:
        _validate_path_segment(body.subfolder)

    folder = ARIA_MEMORIES_PATH / body.category
    if body.subfolder:
        folder = folder / body.subfolder

    try:
        # Ensure base path exists and is writable.
        if not ARIA_MEMORIES_PATH.exists():
            logger.error("ARIA_MEMORIES_PATH does not exist: %s", ARIA_MEMORIES_PATH)
            raise HTTPException(
                status_code=500,
                detail=f"Storage path not configured: {ARIA_MEMORIES_PATH}",
            )

        # Create parent directories for category/subfolder.
        logger.debug("Creating folder: %s", folder)
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except (OSError, PermissionError) as e:
            logger.error("Failed to create folder %s: %s", folder, e)
            raise HTTPException(
                status_code=500,
                detail=f"Permission denied creating folder: {folder.relative_to(ARIA_MEMORIES_PATH)}",
            )

        # Verify folder exists before write.
        if not folder.exists():
            logger.error("Folder does not exist after mkdir: %s", folder)
            raise HTTPException(
                status_code=500,
                detail=f"Failed to create storage folder: {folder.relative_to(ARIA_MEMORIES_PATH)}",
            )

        filepath = folder / body.filename
        logger.debug("Writing to filepath: %s", filepath)

        # Guard: resolved path must stay inside aria_memories/
        resolved = filepath.resolve()
        if not str(resolved).startswith(str(ARIA_MEMORIES_PATH.resolve())):
            raise HTTPException(status_code=400, detail="Path escapes storage root")

        # LLMs sometimes pass nested paths as filename (e.g. "sub/dir/file.md").
        # Ensure ALL parent directories exist, not just the category folder.
        try:
            filepath.parent.mkdir(parents=True, exist_ok=True)
        except (OSError, PermissionError) as e:
            logger.error("Failed to create parent dirs %s: %s", filepath.parent, e)
            raise HTTPException(
                status_code=500,
                detail=f"Cannot create directories for: {body.filename}",
            )

        # Validate JSON payloads when filename ends with .json
        if body.filename.lower().endswith(".json"):
            try:
                json.loads(body.content)
            except json.JSONDecodeError as exc:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid JSON content for '{body.filename}': {exc.msg}",
                )

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(body.content)

        rel_path = str(filepath.relative_to(ARIA_MEMORIES_PATH))
        return {
            "success": True,
            "path": rel_path,
            "size": len(body.content),
            "category": body.category,
            "filename": body.filename,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.warning("Artifact write failed: %s", e)
        raise HTTPException(status_code=500, detail=f"Failed to write artifact: {e}")
```

**AFTER**
```python
@router.post("/artifacts")
async def write_artifact(body: ArtifactWriteRequest):
    """Write a file artifact to aria_memories/<category>/<subfolder>/<filename>.

    The returned ``path`` (relative to aria_memories/) and ``filename``
    (relative to the category) are canonical: however the caller splits the
    path between ``subfolder`` and ``filename``, the file lands in one place.
    """
    if body.category not in ALLOWED_CATEGORIES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid category '{body.category}'. Allowed: {sorted(ALLOWED_CATEGORIES)}",
        )
    _validate_path_segment(body.category)
    _validate_path_segment(body.filename)
    if body.subfolder:
        _validate_path_segment(body.subfolder)

    parts = _canonical_artifact_parts(body.category, body.subfolder, body.filename)
    filepath = ARIA_MEMORIES_PATH / body.category / Path(*parts)
    folder = filepath.parent

    try:
        # Ensure base path exists and is writable.
        if not ARIA_MEMORIES_PATH.exists():
            logger.error("ARIA_MEMORIES_PATH does not exist: %s", ARIA_MEMORIES_PATH)
            raise HTTPException(
                status_code=500,
                detail=f"Storage path not configured: {ARIA_MEMORIES_PATH}",
            )

        # Guards run before anything is created: the resolved target (symlinks
        # followed) must stay inside aria_memories/ and must not be protected.
        if not _is_inside_root(filepath):
            raise HTTPException(status_code=400, detail="Path escapes storage root")
        _refuse_if_protected(filepath)

        # Validate JSON payloads when filename ends with .json
        if parts[-1].lower().endswith(".json"):
            try:
                json.loads(body.content)
            except json.JSONDecodeError as exc:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid JSON content for '{body.filename}': {exc.msg}",
                )

        # Create every parent directory (category, subfolder and any
        # directories carried in the filename).
        logger.debug("Creating folder: %s", folder)
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except (OSError, PermissionError) as e:
            logger.error("Failed to create folder %s: %s", folder, e)
            raise HTTPException(
                status_code=500,
                detail=f"Permission denied creating folder: {folder.relative_to(ARIA_MEMORIES_PATH)}",
            )

        # Verify folder exists before write.
        if not folder.exists():
            logger.error("Folder does not exist after mkdir: %s", folder)
            raise HTTPException(
                status_code=500,
                detail=f"Failed to create storage folder: {folder.relative_to(ARIA_MEMORIES_PATH)}",
            )

        logger.debug("Writing to filepath: %s", filepath)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(body.content)

        rel_path = filepath.relative_to(ARIA_MEMORIES_PATH).as_posix()
        result = {
            "success": True,
            "path": rel_path,
            "size": len(body.content),
            "category": body.category,
            "filename": "/".join(parts),
        }
        requested = Path(body.category, body.subfolder or "", body.filename).as_posix()
        if requested != rel_path:
            # Tell the caller the file is not where a plain join would put it.
            result["normalized_from"] = requested
        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.warning("Artifact write failed: %s", e)
        raise HTTPException(status_code=500, detail=f"Failed to write artifact: {e}")
```

### 4. `src/api/routers/artifacts.py` — HEAD lines 234–250, now 439–465 — delete route

**BEFORE**
```python
@router.delete("/artifacts/{category}/{filename:path}")
async def delete_artifact(category: str, filename: str):
    """Delete a file artifact from aria_memories."""
    _validate_path_segment(category)

    filepath = ARIA_MEMORIES_PATH / category / filename
    if not filepath.exists():
        raise HTTPException(status_code=404, detail=f"Artifact not found: {category}/{filename}")
    if not filepath.is_file():
        raise HTTPException(status_code=400, detail="Not a file")

    try:
        filepath.unlink()
        return {"success": True, "deleted": f"{category}/{filename}"}
    except Exception as e:
        logger.warning("Artifact delete failed: %s", e)
        raise HTTPException(status_code=500, detail=f"Failed to delete: {e}")
```

**AFTER**
```python
@router.delete("/artifacts/{category}/{filename:path}")
async def delete_artifact(category: str, filename: str):
    """Delete a file artifact from aria_memories.

    The path is taken exactly as given (no rescue of near misses): a delete
    must never land on a file the caller did not name.
    """
    _validate_path_segment(category)
    _validate_path_segment(filename)
    if not filename.strip("/"):
        raise HTTPException(status_code=400, detail="filename must name a file")

    filepath = ARIA_MEMORIES_PATH / category / filename
    if not _is_inside_root(filepath):
        raise HTTPException(status_code=400, detail="Path escapes storage root")
    _refuse_if_protected(filepath)
    if not filepath.exists():
        raise HTTPException(status_code=404, detail=f"Artifact not found: {category}/{filename}")
    if not filepath.is_file():
        raise HTTPException(status_code=400, detail="Not a file")

    try:
        filepath.unlink()
        return {"success": True, "deleted": f"{category}/{filename}"}
    except Exception as e:
        logger.warning("Artifact delete failed: %s", e)
        raise HTTPException(status_code=500, detail=f"Failed to delete: {e}")
```

### 5. `aria_skills/api_client/__init__.py` — HEAD lines 1775–1790, now 1857–1875 — the refusal text must reach the model

`str(httpx.HTTPStatusError)` carries the status and URL only, so without this the model would see `403 Forbidden` and a link to MDN. `_artifact_error` is the helper S-104 added directly above this method.

**BEFORE**
```python
    async def write_artifact(
        self,
        content: str,
        filename: str,
        category: str = "memory",
        subfolder: str | None = None,
    ) -> SkillResult:
        """Write a file artifact (diary, plan, research, draft, etc.) to persistent storage in aria_memories/."""
        try:
            data: dict = {"content": content, "filename": filename, "category": category}
            if subfolder:
                data["subfolder"] = subfolder
            resp = await self._request_with_retry("POST", "/artifacts", json=data)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to write artifact: {e}")
```

**AFTER**
```python
    async def write_artifact(
        self,
        content: str,
        filename: str,
        category: str = "memory",
        subfolder: str | None = None,
    ) -> SkillResult:
        """Write a file artifact (diary, plan, research, draft, etc.) to persistent storage in aria_memories/.

        The returned ``path`` and ``filename`` are canonical; log and re-read those, not the arguments.
        """
        try:
            data: dict = {"content": content, "filename": filename, "category": category}
            if subfolder:
                data["subfolder"] = subfolder
            resp = await self._request_with_retry("POST", "/artifacts", json=data)
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(self._artifact_error("write artifact", e))
```

### 6. `aria_skills/api_client/__init__.py` — HEAD lines 1836–1842, now 1938–1944

**BEFORE**
```python
    async def delete_artifact(self, category: str, filename: str) -> SkillResult:
        """Delete a file artifact from aria_memories/<category>/<filename>."""
        try:
            resp = await self._request_with_retry("DELETE", f"/artifacts/{category}/{filename}")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(f"Failed to delete artifact: {e}")
```

**AFTER**
```python
    async def delete_artifact(self, category: str, filename: str) -> SkillResult:
        """Delete a file artifact from aria_memories/<category>/<filename>."""
        try:
            resp = await self._request_with_retry("DELETE", f"/artifacts/{category}/{filename}")
            return SkillResult.ok(resp.json())
        except Exception as e:
            return SkillResult.fail(self._artifact_error("delete artifact", e))
```

### What Aria is told

- Write or delete of a protected file, HTTP 403, delivered through the skill as:
  `Failed to write artifact (403): 'memory/HEARTBEAT.md' is operator-controlled: you can read it, but the artifact API will not write or delete it. Do not retry. Write the change you want as a proposal instead (a new artifact, for example category='plans') for the operator to review.`
  The text names no tool, because `api_client__propose_improvement` is not registered today (S-105).
- A write that was normalised succeeds and returns `path`, `filename` and `normalized_from`.
- Reading `memory/HEARTBEAT.md` is unchanged.

### Tests

In `tests/unit/test_artifacts_api.py` (router on a minimal FastAPI app, root pointed at `tmp_path`) and `tests/skills/test_api_client_artifacts.py`, shared with S-104:

| Test | Covers |
|---|---|
| `test_write_lands_every_spelling_at_one_canonical_path` (8 cases) | every split of the same path → `logs/EXP-038/report.md`, one file on disk, returned `filename` reads back exactly, `normalized_from` only when changed |
| `test_write_collapses_partial_overlap_but_keeps_an_explicit_repeat` | `status/EXP-025c` + `EXP-025c/note.md`; `proj/proj/__init__.py` kept |
| `test_write_requires_a_file_name` (4 cases) | 400, nothing created |
| `test_write_to_protected_file_is_refused_with_a_next_step` (8 cases) | default category, every spelling, lower case (the production volume is case-insensitive), a hard link, a symlink → 403 with "operator-controlled" and "proposal"; content unchanged; read still 200 |
| `test_protected_file_cannot_be_created_or_deleted` | delete → 403; root-level copy not deletable; a missing contract cannot be re-created by her; other `memory` files unaffected |
| `test_write_refuses_paths_that_leave_the_root` | `..`, absolute, symlinked directory, symlinked file, symlinked category to a sibling whose name starts with the root's → 400, nothing written outside |
| `test_delete_refuses_paths_that_leave_the_root` | `%2e%2e`, symlinks, absolute, root-level file by empty filename → 400, nothing removed |
| `test_protected_file_refusal_reaches_the_model` (2 cases, skill) | the 403 `detail` is in the skill's error text for write and delete |

On the HEAD router 36 of the 40 router tests fail.

## Constraints

| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | The rule lives in the API router; the skill only relays the API's `detail`. No database access, no skill-to-skill call. |
| 2 | .env for secrets (zero in code) | ❌ | No secrets touched; no `.env` read or written. |
| 3 | models.yaml single source of truth | ❌ | No model references. |
| 4 | Docker-first testing | ✅ | Tests are host-only and network-free by instruction: no container was built, started or restarted tonight (a test container caused a production out-of-memory kill). `src/api/` and `aria_skills/` are bind-mounted into the running containers, so the saved files are what the next restart loads. The in-container check is Verification 5, for the owner after a restart. Host is Python 3.14, containers 3.13; nothing here is version-specific (`Path.is_relative_to` is 3.9+). |
| 5 | aria_memories only writable path | ✅ | Strengthened: write and delete can no longer act outside `aria_memories/`, and two files inside it become read-only to the agent. No file under `aria_memories/` was created, changed or deleted by this ticket. |
| 6 | No soul modification | ✅ | Nothing under `aria_mind/soul/` and none of `aria_mind/SOUL.md`, `IDENTITY.md`, `GOALS.md`, `SECURITY.md` was touched. The ticket narrows what the agent can change about her own rules. |

## Dependencies

- **S-104 must be applied first** (it is). This ticket uses `_storage_root`, `_is_inside_root` and the stricter `_validate_path_segment` from S-104 in the router, and `_artifact_error` in the skill. Roll back in the reverse order: S-119, then S-104.
- **S-121** (work-cycle contract, applied 20:05 in `aria_mind/cron_jobs.yaml`): its step 8 already says `deliverable.path` is the `path` returned by the write call. That is the value this ticket makes canonical; no further prompt change is needed for need 8.
- **Manifest owner (`aria_skills/api_client/skill.json`, S-104 Fix 6 / S-105)**: not edited here. Wanted in the `write_artifact` description: "Returns the canonical `path` and `filename`; use those, not your arguments. `memory/HEARTBEAT.md` is operator-controlled and cannot be written." Until then she learns both from the response and the 403 text.
- **Owner decision G2** (which HEARTBEAT is authoritative): this ticket implements "make `memory/HEARTBEAT.md` unwritable". It does not restore the file: her 85-line rewrite of 2026-12-03 stays in force until the operator replaces it on disk (the API will now refuse to). Decide before or with the restart whether to copy `aria_mind/HEARTBEAT.md` over it.
- **Not covered, follow-ups**:
  - The 139 legacy files in repeated-segment directories are not moved (nothing under `aria_memories/` is edited). They stay readable and deletable by their exact listed path. A write that echoes a legacy listed `filename` such as `logs/EXP-013/x.json` (a file in `logs/logs/EXP-013/`) now lands at `logs/EXP-013/x.json`; the old copy goes stale. Cleanup is an operator task.
  - Writers that do not go through the artifact API are not covered by the protected list and were not audited: `aria_mind/memory.py:796` (`MemoryManager.save_artifact`, same three-way join, called at `:927`) and skills that write below `aria_memories/` directly (`aria_skills/working_memory`, `catalog.py`, `experiment`, `memeothy`, `rpg_*`). `aria_memories` is mounted read-write in three containers (`stacks/brain/docker-compose.yml:82,387,573`).
  - `delete_artifact` still accepts a category outside `ALLOWED_CATEGORIES` (existing top-level folders such as `rpg/` or `experiments/`); unchanged, and the tool is consent-gated.
  - Server-side experiment IDs (need 10) are out of scope.

## Verification

Do **not** run the top-level `tests/test_*.py` files. Every command below is host-only and network-free except 5.

```bash
# 1. S-119 tests
.venv/bin/python -m pytest -p no:cacheprovider -q -o addopts="" \
  tests/unit/test_artifacts_api.py tests/skills/test_api_client_artifacts.py \
  -k "protected or canonical or collapses or requires_a_file_name or write_refuses or delete_refuses"
# EXPECTED: 26 passed, 19 deselected

# 2. Both artifact tickets, plus the existing api_client and tool-contract tests
.venv/bin/python -m pytest -p no:cacheprovider -q -o addopts="" \
  tests/unit/test_artifacts_api.py tests/skills/test_api_client_artifacts.py \
  tests/skills/test_api_client.py tests/unit/test_tool_contracts.py
# EXPECTED: 83 passed

# 3. The protected list is one constant, and write and delete both consult it
grep -n -A3 "^PROTECTED_ARTIFACTS" src/api/routers/artifacts.py
# EXPECTED:
# 46:PROTECTED_ARTIFACTS = frozenset({
# 47-    "memory/HEARTBEAT.md",
# 48-    "HEARTBEAT.md",
# 49-})
grep -c "    _refuse_if_protected(filepath)" src/api/routers/artifacts.py
# EXPECTED: 2
grep -c "HEARTBEAT" src/api/routers/artifacts.py
# EXPECTED: 7   (the constant, its comment, docstrings; no check outside _refuse_if_protected names the file)

# 4. The contract file itself was not touched by this ticket
stat -f '%Sm %z' aria_memories/memory/HEARTBEAT.md
# EXPECTED: Dec  3 02:06:39 2026 4096

# 5. After the owner restarts aria-api: READ-ONLY checks through the web proxy.
#    Do not send a write or delete to production to "test" the 403; tests 1-2 cover it.
curl -s -o /dev/null -w '%{http_code}\n' 'http://localhost:5050/api/artifacts/memory/HEARTBEAT.md'
# EXPECTED: 200
```

Run on the host on 2026-12-13: commands 1–4 match. `tests/unit` + `tests/skills` together: 998 passed, 0 failed at 20:18.

Not verified: nothing was run in a container or against the live API; `tests/test_artifacts_router.py` was not run (its `test_write_artifact_success` asserts `filename == "test.md"`, which still holds because no subfolder is used); behaviour on a case-sensitive volume was reasoned, not run (the name comparison is case-folded either way).

## Prompt for Agent

You are hardening the write side of the artifact API in the Aria repo at `/Users/najia/aria`. This checkout is live production: source is bind-mounted, so every save must leave the file importable. Do not restart, stop, start, build or run any container. No database access. No state-changing call to the live API. Do not create or edit anything under `aria_memories/`. Do not commit.

**Read first**
- `src/api/routers/artifacts.py`, whole file (S-104 must already be applied: `_storage_root`, `_is_inside_root`, `_resolve_artifact_miss` and `_list_matches` exist)
- `aria_skills/api_client/__init__.py`: the block from `# ── File Artifacts` to `delete_artifact` (`_artifact_error` must exist). Other engineers edit other regions of this file: re-read it immediately before each edit, make small targeted edits, never reformat.
- `aria_mind/cron_jobs.yaml` lines 28-90, 128-140, 168-175, 203 (read only; do not edit)
- `tests/unit/test_artifacts_api.py`, `tests/skills/test_api_client_artifacts.py`

**Steps**
1. Apply Fix 1 to Fix 6 in order. Each BEFORE block occurs exactly once in its file; if one does not match byte for byte, stop and report.
2. After each save: `.venv/bin/python -c "import ast,sys; ast.parse(open(sys.argv[1]).read())" <file>`.
3. If the two test files do not contain the tests listed under "Tests", add them there (new test files only; do not append to top-level `tests/test_*.py`).
4. Run Verification 1–4 and compare with EXPECTED.
5. To add a protected file later: add its root-relative path to `PROTECTED_ARTIFACTS` and nothing else. Only add a file that something loads as instructions, and say in the ticket what loads it.

**Constraints that apply:** 1 (rule in the API, skill relays), 4 (host-only tests tonight; saving is deploying), 5 (no writes under `aria_memories/`), 6 (no soul files).

**Do not edit:** `.env` files, `aria_mind/soul/`, `aria_mind/SOUL.md`, `IDENTITY.md`, `GOALS.md`, `SECURITY.md`, `aria_mind/cron_jobs.yaml`, anything under `aria_memories/`, `aria_skills/api_client/skill.json`, `tool_registry.py`, `streaming.py`, `chat_engine.py`, `TOOLS.md`/`SKILLS.md`/`AGENTS.md`.

**Done when** Verification 1–4 match EXPECTED. Restarting `aria-api` and `aria-engine` is the owner's decision (`docker restart aria-api aria-engine`, API first; never `docker compose up -d`).

## Rollback

Never use `git checkout`, `git restore` or `git stash` on these files: `aria_skills/api_client/__init__.py` carries other tickets' uncommitted work, and `src/api/routers/artifacts.py` carries S-104.

1. Reverse-apply Fix 6, 5, 4, 3, 2, 1 (AFTER → BEFORE), in that order. After Fix 2 is reversed, `_refuse_if_protected` and `_canonical_artifact_parts` are gone; after Fix 1, `PROTECTED_ARTIFACTS`.
2. In `tests/unit/test_artifacts_api.py` delete everything from the comment line `# S-119 — one canonical path per file on write` to the end of the file, and in `tests/skills/test_api_client_artifacts.py` delete `test_protected_file_refusal_reaches_the_model`.
3. `.venv/bin/python -m pytest -p no:cacheprovider -q -o addopts="" tests/unit/test_artifacts_api.py tests/skills/test_api_client_artifacts.py` → 19 passed.
4. A rollback saved to disk is live at the next restart, like the change itself. Rolling back makes `memory/HEARTBEAT.md` writable by the agent again.
