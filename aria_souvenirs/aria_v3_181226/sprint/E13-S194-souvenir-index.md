# S-194: Souvenir index, so that "the latest souvenir" resolves without renaming a folder
**Epic:** E13 — Sprint 12 | **Priority:** P1 | **Points:** 1 | **Phase:** 4 (documents, nothing restarts)
**Status:** Ready, not implemented (written 2026-12-18)

## What this changes for Aria
- None of her tools, arguments, results, prompts or job texts change. Nothing is withdrawn.
- No memory row is added, changed or removed by this ticket. Her 581 stored souvenir memories keep citing paths that exist: no folder and no file is renamed or moved.
- When the souvenir ingest next runs (not before S-159: resolution Z-07), the index becomes one searchable memory: a dated map of her own history, which folder covers which day and which sprint. Aria's seat approved the ticket for that reason ("S-159 needs it").
- The file browser of `aria_souvenirs` on the dashboard (`GET /admin/files/souvenirs`, `src/api/routers/admin.py:240-243`) lists one more file as soon as the file is in the live tree (bind mount, no restart).

Baseline for every line number: tag `pre-s12-programme` (commit `a5456c1`). Source of the finding: `reviews/REVIEW-6-docs-modularity.md`, "Latest souvenir by rule" and ticket D-1; every line re-read on 2026-12-18.

## Problem
1. The latest souvenir cannot be found by name. `ls -d aria_souvenirs/aria_v* | sort | tail -1` prints `aria_souvenirs/aria_v3_280226` (28 February 2026); by date the latest tracked folder is `aria_v3_131226`, and on the host `aria_v3_181226`. Two folders carry 2026-02-21 (`aria_v2_210226`, `aria_v3_210226`).
2. `aria_souvenirs/` has no index: 20 tracked dated folders (21 on the host), 16 Markdown files directly in it, `archive/` with 35 more, `docs/`. Five folders have their own `INDEX.md` (070326, 100326, 120326, 250926, 131226); nothing lists the folders.
3. The session prompt reads sprint state from paths that are gone (`prompts/PO_SCRUM_SPRINT.md:43-44, 92-93, 118, 281`; S-196 repairs it) and the word "souvenir" is not in it (`grep -c souvenir prompts/PO_SCRUM_SPRINT.md` prints 0): nothing tells a session which folder is current.
4. Renaming the folders year-first is closed. Readers by path or by name: the date rule of the memory ingest (`aria_engine/memory_file_ingest.py:60`, used for the age decay at `:92-104`); the stored memory rows, whose key is the path (`:279-286`, written at `:316-324`; 581 rows live, read on 2026-12-18); the mount of the API container (`stacks/brain/docker-compose.yml:575`) and its file browser (`src/api/routers/admin.py:191`); `CHANGELOG.md:11`; `.gitignore:98-103`; and the published articles link to files of these folders by URL (`articles/article_llm_self_awareness_experiment.md:31`, `articles/article_the_midnight_cascade.html:604` and others).

## Root Cause
- The folder name carries its date day first (`aria_v<generation>_DDMMYY`), so name order is date order only inside one month. The rule that reads the date exists once, in code (`SNAPSHOT_DATE_RE`, `aria_engine/memory_file_ingest.py:60`); no document and no check uses it.
- Each session wrote its folder; no step of the method adds the folder to a list.

## What the index means for the memory ingest
Read in `aria_engine/memory_file_ingest.py`; nothing in that file changes.
- The walk takes every `*.md` under the root except under `aria_files` (`:107-111`). `aria_souvenirs/INDEX.md` is one of them: a file directly under the root is class `standalone` (`:78-82`), importance 0.65 (`:64, :89-90`), stored up to 6,000 characters (`:57, :276`). The index has 4,661 characters (4,693 bytes).
- Nothing runs because of this ticket. The only caller is `POST /memories/ingest-souvenirs` (`src/api/routers/memories.py:440-457`); no job, skill or page calls it, and resolution Z-07 keeps it uncalled until S-159 gives it an include list.
- At the first run after that: one new row with `metadata.file_path = 'aria_souvenirs/INDEX.md'`. When a row is later added to the index, the content hash differs and the same memory row is found by its path and updated, not duplicated (`:279-286, :303-314`).
- The 581 existing rows are keyed by their path and are skipped as unchanged (`:288-290`), because this ticket renames and moves nothing. A renamed folder would insert every file again under the new path and leave the old rows.
- The text is written for that reader: no host name, address, path outside the repository, person or open finding (it would be recalled into prompts sent to third-party models). Newest first, so that if it ever passes 6,000 characters before S-159 chunks files, the cut falls on the oldest rows.
- For S-159: name `aria_souvenirs/INDEX.md` in the include list, and decide its class there (an index is not an identity piece; 0.65 is today's rule for any file at the root).

## Fix
Three new files. No existing file is edited.

### 1. NEW FILE `aria_souvenirs/INDEX.md`
```markdown
# Souvenir index

One row per dated folder of `aria_souvenirs/`, newest first. **The latest souvenir is the first row.**

- A dated folder is named `aria_v<generation>_DDMMYY`; the Date column is that date, year first.
- Folders are never renamed or moved: stored memories and other documents cite their paths.
- A new folder gets its row at the top, in the change that creates the folder.
- Sprint is the number in the folder's `SPRINT_<n>_BOARD.md`; a dash when the folder has no board.
- `tests/host/test_souvenir_index.py` fails when a folder has no row, a date or a sprint number
  differs from the folder, the order is not newest first, or a link does not resolve.
- Files directly in `aria_souvenirs/` are Aria's standalone pieces; `archive/` and `docs/` hold
  older material. They have no row here.

| Date | Folder | Sprint | What it holds | Start here |
|---|---|---|---|---|
| 2026-12-18 | `aria_v3_181226` | 12 | Review day after Sprint 11: the reviews, the proposed Sprint 12 board, the review council's resolution, the first tickets | [INDEX.md](aria_v3_181226/INDEX.md) |
| 2026-12-13 | `aria_v3_131226` | 11 | Recovery and hardening after two months unattended: backups, failed scheduled runs, search, guardrails, the work-cycle contract, the social loop | [INDEX.md](aria_v3_131226/INDEX.md) |
| 2026-09-25 | `aria_v3_250926` | 8, 9 | Production recovery, model routing repair, chat on a phone, architecture audit by a swarm of reviewers | [INDEX.md](aria_v3_250926/INDEX.md) |
| 2026-03-12 | `aria_v3_120326` | 7 | Audit of the cognition code and three cognitive improvements | [INDEX.md](aria_v3_120326/INDEX.md) |
| 2026-03-10 | `aria_v3_100326` | 6 | One day of Aria's own work with copies of her files; tickets on the memory pipeline and model routing | [INDEX.md](aria_v3_100326/INDEX.md) |
| 2026-03-08 | `aria_v3_080326` | — | State snapshot taken for a vault backup | [state_snapshot_2026-03-08_vault_backup.md](aria_v3_080326/state_snapshot_2026-03-08_vault_backup.md) |
| 2026-03-07 | `aria_v3_070326` | — | A crash in a chat session and its five tickets: context clean-up, token budget, session pruning, memory compression | [INDEX.md](aria_v3_070326/INDEX.md) |
| 2026-03-06 | `aria_v3_060326` | — | Audit of four days of behaviour and an improvement plan | [DAILY_AUDIT_060326.md](aria_v3_060326/DAILY_AUDIT_060326.md) |
| 2026-02-28 | `aria_v3_280226` | — | Tickets for the focus system (epics E7 and E8) and a copy of the identity files | [SPRINT_OVERVIEW.md](aria_v3_280226/sprint/SPRINT_OVERVIEW.md) |
| 2026-02-27 | `aria_v3_270226` | — | Classification of `aria_memories/`, preserved logs, research and specs, a production review, tickets S-30 to S-52 | [MEMORY_CLASSIFICATION_2026-02-27.md](aria_v3_270226/MEMORY_CLASSIFICATION_2026-02-27.md) |
| 2026-02-25 | `aria_v3_250226` | — | Production audit and the tickets planned from it | [PRODUCTION_AUDIT.md](aria_v3_250226/PRODUCTION_AUDIT.md) |
| 2026-02-24 | `aria_v3_240226` | — | Full system audit (API, code, containers, documents, skills) and the hardening tickets S-100 to S-167 | [SOUVENIR_2026-02-24.md](aria_v3_240226/SOUVENIR_2026-02-24.md) |
| 2026-02-22 | `aria_v3_220226` | — | Health sprint after the v3 launch: roundtable sessions, a role-play campaign, sprint plans | [SOUVENIR_2026-02-22.md](aria_v3_220226/SOUVENIR_2026-02-22.md) |
| 2026-02-21 | `aria_v3_210226` | — | Classification report of a production export | [CLASSIFICATION_REPORT.md](aria_v3_210226/CLASSIFICATION_REPORT.md) |
| 2026-02-21 | `aria_v2_210226` | — | Planning session for a hybrid MCP layer (epic E11) | [SESSION.md](aria_v2_210226/SESSION.md) |
| 2026-02-18 | `aria_v2_180226` | — | Master plan for the standalone engine that replaced the legacy gateway, with its sprint tickets | [MASTER_PLAN.md](aria_v2_180226/plans/MASTER_PLAN.md) |
| 2026-02-16 | `aria_v2_160226` | — | Memory systems sprint: audit of prototypes, API and schema references, tickets | [SPRINT_OVERVIEW.md](aria_v2_160226/SPRINT_OVERVIEW.md) |
| 2026-02-15 | `aria_v2_150226` | — | Knowledge and research notes: memory architecture, pattern recognition, research protocol | [aria_v2_150226/](aria_v2_150226/) |
| 2026-02-13 | `aria_v2_130226` | — | Aria's drafts, research and knowledge notes; a backup inventory | [aria_v2_130226/](aria_v2_130226/) |
| 2026-02-12 | `aria_v2_120226` | — | Final review sprint of v2: plans for four sprints | [SPRINT_MASTER_OVERVIEW.md](aria_v2_120226/plans/SPRINT_MASTER_OVERVIEW.md) |
| 2026-02-11 | `aria_v2_110226` | — | Record of a night session; sprint plans and prompts; research; schema exports | [NIGHT_SESSION_COMPLETE.md](aria_v2_110226/NIGHT_SESSION_COMPLETE.md) |
```

### 2. NEW FILE `tests/host/__init__.py`
Empty (0 bytes), as `tests/unit/__init__.py` and `tests/skills/__init__.py`.

### 3. NEW FILE `tests/host/test_souvenir_index.py`
```python
"""S-194: aria_souvenirs/INDEX.md lists every dated folder, newest first. Reads files only."""
import re
from datetime import date

import pytest

from aria_engine.memory_file_ingest import SNAPSHOT_DATE_RE, SOUVENIRS_ROOT

INDEX = SOUVENIRS_ROOT / "INDEX.md"
# | 2026-12-13 | `aria_v3_131226` | 11 | what it holds | [name](relative/link) |
ROW = re.compile(r"^\| (\d{4}-\d{2}-\d{2}) \| `([^`|]+)` \| ([^|]*) \| [^|]+ \| \[[^\]]+\]\(([^)]+)\) \|$")

pytestmark = pytest.mark.skipif(not SOUVENIRS_ROOT.is_dir(), reason="aria_souvenirs/ is not in this tree")


def _folder_date(name):
    """Date of a dated folder by the rule the memory ingest uses (DDMMYY); None for any other name."""
    match = SNAPSHOT_DATE_RE.match(name)
    if not match:
        return None
    day, month, year = (int(group) for group in match.groups())
    return date(2000 + year, month, day)


def _rows():
    matches = (ROW.match(line) for line in INDEX.read_text(encoding="utf-8").splitlines())
    return [match.groups() for match in matches if match]


def test_every_dated_folder_has_one_row_with_its_own_date():
    rows = _rows()
    listed = [folder for _, folder, _, _ in rows]
    on_disk = sorted(path.name for path in SOUVENIRS_ROOT.iterdir() if path.is_dir() and _folder_date(path.name))
    assert on_disk, "no dated folder found"
    assert [name for name in on_disk if listed.count(name) != 1] == [], "folders without exactly one row"
    wrong = [(day, folder) for day, folder, _, _ in rows
             if _folder_date(folder) is None or _folder_date(folder).isoformat() != day]
    assert wrong == [], "rows whose date is not the date in the folder name"


def test_rows_are_newest_first_so_the_first_row_is_the_latest():
    keys = [(day, folder) for day, folder, _, _ in _rows()]
    assert keys and keys == sorted(keys, reverse=True)


def test_links_and_sprint_numbers_match_the_folders_present():
    for _, folder, sprint, link in _rows():
        root = SOUVENIRS_ROOT / folder
        if not root.is_dir():  # a row may be written before its folder is committed
            continue
        target = (SOUVENIRS_ROOT / link).resolve()
        assert target.exists() and root.resolve() in (target, *target.parents), link
        boards = sorted(int(found.group(1)) for found in
                        (re.fullmatch(r"SPRINT_(\d+)_BOARD\.md", path.name) for path in root.iterdir()) if found)
        assert [int(number) for number in re.findall(r"\d+", sprint)] == boards, folder
```

**Decisions.**
- *Hand-written lines, checked projections.* The list of folders, the dates and the sprint numbers are not facts of the index: they are read from the directory, the folder name and the board file name, and the test fails when the index differs. Only the sentence "what it holds" is typed, once, when a folder is created. An index generated from the folders was rejected: four folders have no file at their top to take a title from (130226, 150226, 180226, 280226).
- *The date rule is not typed again.* The test imports `SNAPSHOT_DATE_RE` and `SOUVENIRS_ROOT`, so "which folder is dated, and what is its date" has one definition for the ingest's age decay and for the index.
- *`tests/host/`.* A new directory for checks that need a whole checkout (documents, `scripts/`, `stacks/`). `aria-engine` mounts `tests/`, `pyproject.toml`, the `aria_*` packages and `src/api` only (`stacks/brain/docker-compose.yml:82-99`) and its nightly job runs `tests/unit` (`aria_mind/cron_jobs.yaml:317`): a document check placed in `tests/unit` would fail or skip there every night. Review 6 names the directory `tests/docs/`; review 11 (section 13) offers `tests/docs/` or `tests/host/`. `tests/host/` is chosen so that the host suite gains one path for every such check: U-13 puts its script test there and S-195 writes the path into the host-suite command.
- *The row of `aria_v3_181226`.* That folder is on the host and not committed (resolution Z-06). Its row is in the index because the next session on the host must find it as the latest. In a clone its link has no target: the test skips the link and sprint check for a row whose folder is absent, and still requires a row for every folder that is present.
- *What is not indexed.* The 16 standalone files, `archive/` and `docs/`: the question this ticket answers is "which dated folder is the latest".
- *Size.* One row per folder, about 150 characters; rows are history and are not removed.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ❌ | No layer is touched. The test reads two constants of `aria_engine/memory_file_ingest.py` and files; it opens no connection. |
| 2 | .env for secrets | ❌ | No secret, no env file. The index holds no address, key path or account. |
| 3 | models.yaml single source of truth | ❌ | No model involved. |
| 4 | Docker-first | ✅ | Nothing to restart or build. The check runs in the host venv with an explicit path; it is not collected by the nightly job in `aria-engine`. |
| 5 | aria_memories only writable path | ❌ | Written by the developer session under `aria_souvenirs/` and `tests/`; Aria writes nothing. |
| 6 | No soul modification | ❌ | No file under `aria_mind/` is touched. |

## Dependencies
- None blocks this ticket. It is the first of the documents package of batch 4; U-13, S-195 and S-196 follow in the same clone.
- **U-13** adds its test to `tests/host/`, created here. **S-195** names `tests/host` in the host-suite command.
- **S-196** uses the rule "the latest souvenir is the first row of `aria_souvenirs/INDEX.md`" and tells a session to add the row when it creates a folder.
- **S-159** (souvenir ingest with an include list) decides whether and in which class the index enters memory, and keeps `SNAPSHOT_DATE_RE` and `SOUVENIRS_ROOT` importable from `aria_engine.memory_file_ingest` or changes the import line of the test.
- **S-197** (documentation map and link guard) lists the index.

## Verification
```bash
# Run from the root of your clone.
# 1. The three files exist:
test -f aria_souvenirs/INDEX.md && test -f tests/host/__init__.py && test -f tests/host/test_souvenir_index.py && echo present
# EXPECTED: present
# 2. Every dated folder of this checkout has exactly one row (shell cross-check, independent of the test):
for d in aria_souvenirs/aria_v*/; do n=$(basename "$d"); [ "$(grep -c "^| [0-9-]* | \`$n\` |" aria_souvenirs/INDEX.md)" = 1 ] || echo "NO ROW: $n"; done
# EXPECTED: no output
# 3. The latest souvenir is the first row:
grep -m1 '^| 20' aria_souvenirs/INDEX.md | cut -d'|' -f2,3
# EXPECTED:  2026-12-18 | `aria_v3_181226`
# 4. Rows, and dated folders in a clone (the folder of 2026-12-18 is on the host only):
grep -c '^| 20' aria_souvenirs/INDEX.md; ls -d aria_souvenirs/aria_v*/ | wc -l
# EXPECTED: 21 then 20   (21 then 21 in the live tree)
# 5. Nothing a recalled memory should not carry, and the size the ingest would keep:
grep -ciE '192\.168|/Users/|ssh|@' aria_souvenirs/INDEX.md; wc -c < aria_souvenirs/INDEX.md
# EXPECTED: 0 then 4693   (bytes; 4,661 characters, below the 6,000 the ingest keeps)
# 6. The check, host venv, explicit path:
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest tests/host/test_souvenir_index.py -o addopts=""
# EXPECTED last line: 3 passed
# 7. The check sees a folder without a row (the folder is removed again on the same line):
mkdir aria_souvenirs/aria_v3_010127; DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest tests/host/test_souvenir_index.py -o addopts="" | tail -1; rmdir aria_souvenirs/aria_v3_010127
# EXPECTED: 1 failed, 2 passed
# 8. Nothing under aria_souvenirs/ was renamed, moved or edited:
git status --short aria_souvenirs | grep -v '^?? aria_souvenirs/INDEX.md$'
# EXPECTED: no output
```
After the fast-forward of the live tree (owner's action; no restart belongs to this ticket): command 6 in `~/aria` prints `3 passed` with 21 folders present, and the stored rows are as before:
```bash
docker exec -e PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=20000" aria-db psql -U admin -d aria_warehouse -P pager=off -c "SELECT count(*) AS souvenir_rows, count(*) FILTER (WHERE metadata->>'file_path' = 'aria_souvenirs/INDEX.md') AS index_rows FROM aria_data.semantic_memories WHERE source = 'aria_souvenirs_file'"
# EXPECTED: 581 | 0   (read on 2026-12-18; this ticket changes neither number)
```

## Rollback
`git rm aria_souvenirs/INDEX.md tests/host/__init__.py tests/host/test_souvenir_index.py` (if U-13 has already added its test, keep `tests/host/__init__.py`). Nothing is stored and nothing restarts. S-196's rule for the latest souvenir then has no file to read and must be rolled back with it.

## Prompt for Agent
You implement S-194 in your own clone of the Aria repository (tag `pre-s12-programme`). You create three files and edit none. Nothing is restarted.

**Read first**
- `aria_engine/memory_file_ingest.py` lines 43-67 (root, date rule, limits) and 70-111 (path, class, importance, the walk).
- `ls aria_souvenirs` (dated folders `aria_v<generation>_DDMMYY`, loose files, `archive/`, `docs/`).
- `tests/unit/__init__.py` (empty) and the header of `tests/conftest.py` lines 19-22.

**Steps**
1. Create `aria_souvenirs/INDEX.md` with exactly the text of Fix 1 (36 lines, 4,693 bytes, ending with one newline). Do not shorten or reword a row.
2. Create the empty file `tests/host/__init__.py`.
3. Create `tests/host/test_souvenir_index.py` with exactly the code of Fix 3.
4. Run Verification 1 to 8 and compare each output with the expected one. Report the outputs.
5. Commit the three files on your branch. The row of `aria_v3_181226` names a folder your clone does not have: that is expected (see Decisions).

**Constraints that apply:** (4) the test runs in the host venv with the explicit path given; never `pytest tests/`, never bare `pytest`. Rename, move or edit nothing else under `aria_souvenirs/`: stored memory rows cite those paths. No docker command, no request to the API or the dashboard, no model call; never read `stacks/brain/.env`. Do not call `POST /memories/ingest-souvenirs`.
