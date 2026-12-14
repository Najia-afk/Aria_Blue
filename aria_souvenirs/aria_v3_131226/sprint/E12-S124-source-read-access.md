# S-124: Read-only access to her own source code (`list_source` / `read_source`)
**Epic:** E12 - Recovery | **Priority:** P1 | **Points:** 5 | **Phase:** 1

Status: **APPLIED IN THE WORKING TREE, NOT DEPLOYED.** Baseline: HEAD `7267710` plus the working tree as read on 2026-12-13 20:10 PST. Nothing was restarted, built or committed. The running `aria-api` (started 2026-12-14 03:44 UTC) still answers `404` on `GET /api/source/tree`; the routes and the two tools appear at the next operator restart of `aria-api` and `aria-engine`. Other tickets were editing `aria_skills/api_client/__init__.py`, `aria_engine/tool_registry.py` and `tests/unit/test_tool_contracts.py` during this work, so if a line number has drifted, match the BEFORE block by its text (each occurs once).

## Problem

Aria is asked to improve code she cannot read.

- Her own spec says so: "Source files (`aria_skills/...`) are NOT reachable from the work-cycle sandbox/artifact store" (`aria_souvenirs/aria_v3_131226/aria_files/bugs/SP6-T5_skillresult_serialization_fix.md:139`).
- The work review ranks it fourth of ten blockers: "Every wrong patch above follows from this: guessed function bodies, three non-existent target files, wrong dimensions" (`aria_souvenirs/aria_v3_131226/sprint/ARIA-WORK-REVIEW-2026-12-13.md:253-256`).
- The source is already inside the API container, read-only: `stacks/brain/docker-compose.yml:561` (`../../src/api:/app:ro`), `:565` (`/aria_models`), `:567` (`/aria_mind`), `:569` (`/aria_engine`), `:571` (`/aria_skills`), `:575` (`/aria_agents`). `docker inspect aria-api` confirms the same mounts on the running container.
- No tool reaches it. The only file tools in `aria_skills/api_client/skill.json` are the artifact tools, and the artifact router is rooted at `aria_memories` only (`src/api/routers/artifacts.py:23`). The dashboard file browser knows four roots, none of them code under `aria_skills`, `aria_engine` or `src/api` (`src/api/routers/admin.py:187-192`), and no skill calls it (`grep -rn "admin/files" aria_skills` returns nothing).

## Root Cause

The API layer has no endpoint that serves source files, so the 5-layer rule (`Skills → api_client → API`) leaves a skill no legal way to read one. The capability was never built; nothing is broken.

It was not built because the obvious implementation is unsafe. The existing browser checks `".." in os.path.normpath(path)` and then opens `f"{root}/{safe}"` (`src/api/routers/admin.py:202-208`): no real-path check, no symlink check, no deny list, no size cap. Copying that pattern onto a tool the model drives would be a file-read primitive with a string filter in front of it.

## Fix

Three layers, GET only: router → `api_client` method → tool. No skill touches the filesystem.

### 1. New file `src/api/routers/source.py` (497 lines)

| Endpoint | Returns |
|---|---|
| `GET /source/tree?path=<dir>` | `{path, entries:[{name, type: dir\|file\|symlink, size (files), path}], count, truncated, hidden}`; one level, at most 500 entries; `path=""` lists the roots |
| `GET /source/file?path=<file>&start_line=1&max_lines=400` | `{path, size, total_lines, start_line, end_line, returned_lines, truncated, next_start_line, redacted_lines, content}`; `content` is `"<n>\t<text>"` per line |

Allowlist (`source.py:56-63`), logical root → directory:

| Logical root | In `aria-api` | Local/dev fallback |
|---|---|---|
| `aria_skills`, `aria_engine`, `aria_agents`, `aria_models`, `aria_mind` | `/<name>` | `<repo>/<name>` |
| `src/api` | directory that contains the running router package (`/app`) | `<repo>/src/api` |

Resolution (`_source_roots`, `source.py:72-93`) follows `cron_sync._resolve_yaml_path` (`src/api/cron_sync.py:25`): env override, Docker mount, repo-relative. `ARIA_SOURCE_REPO_ROOT` moves only the base directory; the six names are fixed in code, so no environment value can add a root.

Order of checks in `_resolve` (`source.py:177-228`); each one stops the request:

```python
parts = _split_logical(path)            # 400: NUL, control char, backslash, leading / or ~, "..", charset
# 403 unless parts start with one of SOURCE_ROOTS
if any(_is_denied_name(part) for part in rel_parts): ...          # 403, before any filesystem access
target_real = os.path.realpath(os.path.join(root_real, *rel_parts))
if target_real != root_real and not target_real.startswith(root_real + os.sep): ...   # 403
resolved_parts = os.path.relpath(target_real, root_real).split(os.sep)
if any(_is_denied_name(part) for part in resolved_parts): ...     # 403: symlink to a denied name
```

The file is then opened by walking the resolved components from the root descriptor, never following a link (`_open_beneath`, `source.py:235-251`):

```python
flags = os.O_RDONLY | os.O_NOFOLLOW
flags |= os.O_DIRECTORY if (want_dir or not is_last) else os.O_NONBLOCK
next_fd = os.open(part, flags, dir_fd=fd)
```

Deny rules (`source.py:99-107`), case-insensitive, applied to every component:

- required: `.env*`, `*.pem`, `*.key`, `*.crt`, `*.p12`, `id_*`, `*secret*`, `*credential*`, `*.sqlite*`, `*.db`; directories `.git`, `__pycache__`, `certs`, `node_modules`
- added: `.*` (every hidden name), `*.pfx`, `*.jks`, `*.keystore`, `*.kdbx`; directory `aria_memories` (two nested copies exist under `aria_mind/`)

Limits (`source.py:43-50`): 500 entries, 800 lines per call, 1 MB per file, 1,000 characters per line, 100,000 characters per response, 512 characters of path.

### 2. `src/api/main.py`: register behind the standard API key

**BEFORE** (both import blocks; second one without the leading dot)
```python
    from .routers.artifacts import router as artifacts_router
    from .routers.rpg import router as rpg_router
```
**AFTER** (`main.py:596` and `:633`)
```python
    from .routers.artifacts import router as artifacts_router
    from .routers.source import router as source_code_router
    from .routers.rpg import router as rpg_router
```
**BEFORE**
```python
app.include_router(artifacts_router, dependencies=_api_deps)
app.include_router(rpg_router, dependencies=_api_deps)
```
**AFTER** (`main.py:672`)
```python
app.include_router(artifacts_router, dependencies=_api_deps)
app.include_router(source_code_router, dependencies=_api_deps)  # E12-S124: read-only source access
app.include_router(rpg_router, dependencies=_api_deps)
```
The name is `source_code_router` because `sources_router` (website sources, `main.py:612`) already exists.

### 3. `aria_skills/api_client/__init__.py`: one block after the generic `delete` (`:1382-1434`)

**BEFORE**
```python
            return SkillResult.fail(f"DELETE {path} failed: {e}")

    # ── Batch Operations (S-167) ────────────────────────────────────
```
**AFTER** (block inserted between those two lines)
```python
    # ── Source Read Access (E12-S124) — read-only, GET only ─────────

    @staticmethod
    def _source_error(action: str, path: str, exc: Exception) -> str: ...   # API detail → next step

    async def list_source(self, path: str = "") -> SkillResult:
        resp = await self._request_with_retry("GET", "/source/tree", params={"path": path or ""})

    async def read_source(self, path: str, start_line: int = 1, max_lines: int = 400) -> SkillResult:
        resp = await self._request_with_retry("GET", "/source/file", params=params)
```
The path travels as a query parameter and is never interpolated into the URL. Failures carry the API's `detail`, which names the next step, e.g. `Path not found: 'aria_skills/focus/guessed.py'. Do not guess file names: call list_source with path='aria_skills/focus' to see what exists there.` A bare `404 Not Found` (API older than this ticket) is reported as "needs an operator restart", not as a missing file.

### 4. `aria_skills/api_client/skill.json`: two tools before `seed_memories` (`:757-791`)

`list_source` (no required parameter) and `read_source` (`path` required; `start_line`, `max_lines` optional). Both descriptions start with "Read-only", state the argument format with an example path, and list the returned keys. `ToolRegistry._is_high_impact` returns `(False, "safe")` for `api_client__list_source` and `api_client__read_source` (`aria_engine/tool_registry.py:99-162`; neither name contains a consent token).

### 5. Tests: `tests/unit/test_source_access.py` (new, 113 cases)

Temporary tree, `TestClient` on a minimal app that mounts only this router. No database, no network.

### Threat model

**Who can call it.** Anything holding the standard `ARIA_API_KEY`: Aria's tools, the engine, the web dashboard. The same audience already reads `aria_mind`, `aria_agents`, `aria_memories` and `aria_souvenirs` through `/admin/files/*` (`src/api/routers/admin.py:221-268`). This ticket does not change that older surface.

**What she can read now.** Text files up to 1 MB under `aria_skills`, `aria_engine`, `aria_agents`, `aria_models`, `aria_mind` and `src/api`. On today's checkout that is 320 files in 65 directories; the largest response is 49.5 KB. That includes `aria_mind/security.py`, `src/api/auth.py` and `src/api/security_middleware.py`: she can see how the guards work.

**What she still cannot read.** `.env` and `stacks/brain/.env`; `stacks/`, `deploy/`, `scripts/`, `tests/`, `src/web`, `src/database`, `pyproject.toml`; `aria_memories` (artifact API) and `aria_souvenirs`; anything hidden or matching the deny rules; any file outside a root, however it is addressed; binaries; files over 1 MB. She cannot write, delete or run anything through it, and environment variables are not reachable.

| Protection | Stops |
|---|---|
| Fixed allowlist, names in code | Reading `stacks/`, `.env`, the host filesystem; an env var widening scope |
| Reject absolute paths, `~`, NUL, control characters, backslash, `..`; component charset `[A-Za-z0-9._-]` | Traversal, C-string truncation (`x.py\0.png`), log injection, Unicode look-alikes that fold to a denied name on a case-insensitive volume |
| Deny by name before any filesystem access | Secrets and keys that land in a source tree; the refusal is identical whether or not the file exists |
| Deny again on the resolved name | An innocently named symlink pointing at `.env` inside the root |
| `realpath` containment, per root | Symlink escape, including into another allowlisted root or `aria_memories` |
| `O_NOFOLLOW` walk from the root descriptor | A path swapped for a symlink between check and open. Holds on its own: with `realpath` disabled in a mutation run the escape tests still returned no outside content |
| `fstat` regular-file check, `O_NONBLOCK` | Hanging a worker on a FIFO, reading a device |
| Size, line, line-length, response and entry caps; bounded read | Memory pressure on a container that was OOM-killed tonight; flooding her context |
| NUL / strict UTF-8 check | Binary data in a tool result |
| Token-shaped values replaced, private-key files refused | A credential hard-coded against constraint 2. Best effort: a pattern match, not a guarantee |
| GET only, sync handlers, audit log line per read and per refusal | Any write path; event-loop blocking; unreviewable use |

**Residual risk, accepted.** (1) Source is not confidential from the operator, but a prompt-injected Aria can now quote it outward, including the injection patterns in `aria_mind/security.py`. (2) Secrets are excluded by file name and by a short list of value shapes; a credential in an ordinary `.py` file in an unusual format would be served. A scan of the six roots on 2026-12-13 found none. (3) `id_*` and `*secret*` will also hide innocent files with those names; none exist today. (4) `src/api/.dockerignore` is hidden by the dotfile rule.

## Constraints

| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | Filesystem access lives in the API router only. The tool is an `api_client` method using `_request_with_retry`. No skill opens a file; no database is involved. |
| 2 | .env for secrets (zero in code) | ✅ | No secret added. `.env*` is denied by name and lies outside every root. Auth reuses `require_api_key`; the key is never logged or returned. |
| 3 | models.yaml single source of truth | ❌ | No model reference. `aria_models/models.yaml` becomes readable; it holds `os.environ/...` references, not keys. |
| 4 | Docker-first testing | ⚠️ | **Not met tonight by instruction**: no container may be started or restarted on this host. Verified on the host only, against a temp tree and the real checkout. Container paths were checked against `docker inspect` mounts, not exercised. Verification step 6 closes this after the operator restart. |
| 5 | aria_memories only writable path | ✅ | The router has no write, create, rename or delete call; a test pins the `os` functions and open flags it uses. Every mount it reads is `:ro`. |
| 6 | No soul modification | ✅ | `aria_mind/soul/` becomes readable, not writable. No file under `aria_mind/` was edited. |

## Dependencies

- None blocking.
- **Operator action required before it works:** restart `aria-api` (loads the route and the tools) and `aria-engine` (loads the new `api_client`). If only the engine restarts, the tool reports "needs an operator restart".
- **Follow-up for the owner of `aria_mind/TOOLS.md`:** add the two lines from the report, so she knows the tools exist.
- Related: S-104 (artifact read contract) and S-105 (advertised tools not registered) cover the same "read before you write" habit for `aria_memories`.
- Suggested follow-up, not in scope: bring `/admin/files/*` (`src/api/routers/admin.py:202-218`) up to the same path checks.

## Verification

Do **not** run the top-level `tests/test_*.py` files: they call the live API. Commands 1-5 are network-free and start no container.

```bash
cd /Users/najia/aria

# 1. Protections and both endpoints
.venv/bin/python -m pytest -p no:cacheprovider -q -o addopts="" tests/unit/test_source_access.py
# EXPECTED: 113 passed

# 2. Manifest matches handlers; skills suite unaffected
.venv/bin/python -m pytest -p no:cacheprovider -q -o addopts="" tests/unit/test_tool_contracts.py
# EXPECTED: 20 passed, 0 failed
.venv/bin/python -m pytest -p no:cacheprovider -q -o addopts="" tests/skills
# EXPECTED: 518 passed, 0 failed
# (Counts as of 2026-12-13 20:15 PST. Other tickets were adding cases to both that evening:
#  16 and 512 an hour earlier. The requirement is zero failures.)

# 3. Router registered once, behind the API key
grep -n "source_code_router" src/api/main.py
# EXPECTED:
# 596:    from .routers.source import router as source_code_router
# 633:    from routers.source import router as source_code_router
# 672:app.include_router(source_code_router, dependencies=_api_deps)  # E12-S124: read-only source access

# 4. Tools declared
grep -n -E '"name": "(list_source|read_source)"' aria_skills/api_client/skill.json
# EXPECTED:
# 758:      "name": "list_source",
# 771:      "name": "read_source",

# 5. Real checkout, in process (no network)
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -c "
import sys, logging; sys.path[:0] = ['.', 'src/api']; logging.disable(logging.CRITICAL)
from fastapi import FastAPI; from fastapi.testclient import TestClient
from routers import source
app = FastAPI(); app.include_router(source.router); c = TestClient(app)
print([e['path'] for e in c.get('/source/tree').json()['entries']])
r = c.get('/source/file', params={'path': 'aria_skills/focus/__init__.py', 'max_lines': 2}).json()
print(r['total_lines'] > 2, r['start_line'], r['end_line'], r['next_start_line'], repr(r['content'][:5]))
for p in ('.env', 'stacks/brain/.env', 'aria_memories/memory/HEARTBEAT.md', 'aria_mind/aria_memories/memory/context.json', 'src/api/.dockerignore', 'aria_skills/../.env', '/etc/passwd', 'aria_skills/nope.py'):
    print(c.get('/source/file', params={'path': p}).status_code, p)
"
# EXPECTED:
# ['aria_skills', 'aria_engine', 'aria_agents', 'aria_models', 'aria_mind', 'src/api']
# True 1 2 3 '1\t"""'
# 403 .env
# 403 stacks/brain/.env
# 403 aria_memories/memory/HEARTBEAT.md
# 403 aria_mind/aria_memories/memory/context.json
# 403 src/api/.dockerignore
# 400 aria_skills/../.env
# 400 /etc/passwd
# 404 aria_skills/nope.py

# 6. AFTER the operator restarts aria-api (plain GETs; ARIA_API_KEY exported in the shell, never echoed)
curl -s -o /dev/null -w "%{http_code}\n" "http://localhost:8000/api/source/tree"
# EXPECTED: 401        (before the restart: 404)
curl -s -H "X-API-Key: $ARIA_API_KEY" "http://localhost:8000/api/source/tree" | .venv/bin/python -c "import sys, json; print([e['path'] for e in json.load(sys.stdin)['entries']])"
# EXPECTED: ['aria_skills', 'aria_engine', 'aria_agents', 'aria_models', 'aria_mind', 'src/api']
curl -s -o /dev/null -w "%{http_code}\n" -H "X-API-Key: $ARIA_API_KEY" "http://localhost:8000/api/source/file?path=src/api/main.py&max_lines=5"
# EXPECTED: 200
curl -s -o /dev/null -w "%{http_code}\n" -H "X-API-Key: $ARIA_API_KEY" "http://localhost:8000/api/source/file?path=aria_memories/memory/HEARTBEAT.md"
# EXPECTED: 403
```

## Prompt for Agent

You are verifying or re-applying read-only source access for Aria in the checkout `/Users/najia/aria`. This checkout is live production. Do not start, stop, restart, build or run any container. Do not touch the database. Do not commit. Never print `ARIA_API_KEY`. Do not edit `.env` files, `aria_mind/`, `aria_memories/` or `aria_souvenirs/aria_v3_131226/aria_files/`.

**Read first**
- `src/api/routers/source.py` (whole file; the module docstring lists the six rules)
- `stacks/brain/docker-compose.yml` lines 559-577 (what is mounted where in `aria-api`)
- `src/api/main.py` lines 590-600, 628-636, 637-675 (imports and registration with `_api_deps`)
- `aria_skills/api_client/__init__.py` lines 1285-1327 (`_request_with_retry`) and 1374-1434 (generic `delete`, then the source block)
- `aria_skills/api_client/skill.json` lines 757-791
- `aria_engine/tool_registry.py` lines 99-162 (`_is_high_impact`)
- `tests/unit/test_source_access.py`

**Steps**
1. Run Verification commands 1-5. If all match EXPECTED, the ticket is applied; stop and report.
2. If the router is missing, recreate it from the Fix section: two sync GET handlers, the allowlist and deny tables exactly as listed, the check order shown for `_resolve`, and the `O_NOFOLLOW` descriptor walk. Do not add a recursive listing, a search endpoint, a write path or a new root.
3. If a registration line is missing in `src/api/main.py`, apply the BEFORE → AFTER blocks. Keep `dependencies=_api_deps`.
4. If the `api_client` block is missing, re-read the file immediately before editing (others edit it), insert the block directly after the generic `delete`, and change nothing else. Keep the path in `params`, never in the URL.
5. If a tool is missing in `skill.json`, add it before `seed_memories`. Tool names must not contain `delete`, `remove`, `drop`, `truncate`, `wipe`, `purge`, `destroy`, `reset`, `cleanup`, `set_config`, `update_config`, `apply_config`, `sync_jobs`, `create_task`, `update_job`.
6. Any change to a rule in `source.py` needs a test in `tests/unit/test_source_access.py` that fails without it.
7. Leave the restart and Verification command 6 to the operator.

**Constraints that apply:** 1 (router → `api_client` → tool; no skill reads files), 2 (no secret in code, `.env` untouched), 5 (no write path anywhere in this feature), 6 (read `aria_mind/soul/`, never edit it). Constraint 4 is deferred to the operator restart.

**Done when** commands 1-5 match EXPECTED and `git status --short` shows no change outside `src/api/routers/source.py`, `src/api/main.py`, `aria_skills/api_client/__init__.py`, `aria_skills/api_client/skill.json`, `tests/unit/test_source_access.py` and this ticket.
