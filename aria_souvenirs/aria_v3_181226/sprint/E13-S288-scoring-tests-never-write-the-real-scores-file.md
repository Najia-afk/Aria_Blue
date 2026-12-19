# S-288: The scoring tests never write the agent's real scores file
**Epic:** E13 — Sprint 12 | **Priority:** P0 | **Points:** 1 | **Phase:** 1 (deploy batch 1, tests only)

## What this changes for Aria
Her agent scores stop being replaced by test data. Nothing changes in her tools, prompts or answers.
Her scores file was restored on 2026-12-18 from the backup of that night (70 invocations, her 50
records); the scores of a test agent named `agent-a`, present since the restart of 2026-12-14, are still
in the file and are hers to keep or to ask to have removed.

## Problem
- `aria_agents/scoring.py:176` saves the tracker every tenth recorded invocation; `save()` (`:244-266`)
  writes `<ARIA_MEMORIES_PATH>/knowledge/pheromone_scores.json`, or, when that folder does not exist,
  `aria_memories/knowledge/pheromone_scores.json` beside the package (`:248-251`).
- `tests/unit/test_agent_scoring.py:120-121` builds the tracker without redirecting that path. Two
  tests record ten invocations: `test_record_trims_to_max_records_per_agent` and
  `test_get_agent_stats_status_proven_after_10_records`. Each run writes the real file.
- On the host, a run in the live tree writes Aria's workspace (seen on 2026-12-18 at 13:39 UTC: 70
  invocations replaced by 10 of a test agent). In `aria-engine`, the nightly job
  (`aria_mind/cron_jobs.yaml:316-317`, `pytest_runner.run_tests {"path":"tests/unit"}`) runs the same
  file with `/app/aria_memories` as the real writable mount, every night at 03:00 UTC.
- The engine keeps the real state in memory and saves it again at its next tenth invocation, so the
  damage shows only when a process restarts in between: it then loads the test data
  (`scoring.py:276-300`). That happened at the restart of 2026-12-14.

## Root Cause
Only the three tests that test `save()` and `load()` redirect the path
(`tests/unit/test_agent_scoring.py:209-245`). The auto-save inside `record()` was not considered: any
test that records ten invocations saves to the real location.

## Fix
`tests/unit/test_agent_scoring.py` only (commit `84fc093` on the integration branch).

BEFORE (lines 119-121):
```python
@pytest.fixture
def tracker():
    return PerformanceTracker()
```
AFTER:
```python
@pytest.fixture(autouse=True)
def _scores_in_tmp(tmp_path, monkeypatch):
    # record() saves every 10th invocation: without this, a test that records ten
    # writes test data over the agent's real scores file (aria_memories/knowledge/).
    import aria_agents.scoring as scoring_mod

    monkeypatch.setattr(scoring_mod, "_MEMORIES_PATH", str(tmp_path))
    monkeypatch.setattr(scoring_mod, "__file__", str(tmp_path / "_pkg" / "aria_agents" / "scoring.py"))


@pytest.fixture
def tracker():
    return PerformanceTracker()
```
New test `test_tenth_record_saves_inside_tmp_only`: ten records; the file exists under `tmp_path`; the
bytes of the real file (or its absence) are the same before and after. One import added
(`from pathlib import Path`).

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer | ❌ | Test file only |
| 2 | .env for secrets | ❌ | None involved |
| 3 | models.yaml single source | ❌ | No model reference |
| 4 | Docker-first testing | ✅ | The nightly run in `aria-engine` uses the same file |
| 5 | aria_memories only writable path | ✅ | The point of the ticket: tests no longer write there |
| 6 | No soul modification | ❌ | Not touched |

## Dependencies
None. Must be live before the nightly run of 03:00 UTC that follows S-143.

## Verification
```bash
# 1. In a clean clone, the suite leaves no file behind (ignored files included):
git status --short --ignored | grep -v __pycache__
# EXPECTED: no output

# 2. The file's tests pass under the three environments:
~/.aria_clones/run_suite.sh host <clone> s288
# EXPECTED: 0 failing ids (24 tests in the file)

# 3. After the nightly run in production, her file still holds her agent:
docker exec aria-engine python -c "import json; d=json.load(open('/app/aria_memories/knowledge/pheromone_scores.json')); print('aria' in d['scores'])"
# EXPECTED: True
```

## Rollback
Revert the commit. Her file is not touched by the change; the copy overwritten on 2026-12-18 and the
restored version are kept in the backup folder of the programme.

## Prompt for Agent
Done by the lead. To repeat: read `aria_agents/scoring.py:170-300` and
`tests/unit/test_agent_scoring.py:115-250`; make every test of the file save under `tmp_path` with one
autouse fixture; add the test above; run Verification 1 and 2. Constraints 4 and 5 apply. Follow-up
(not in this ticket): a guard for the whole suite so that no test can write under the real
`aria_memories/` (adopter's ticket U-10).
