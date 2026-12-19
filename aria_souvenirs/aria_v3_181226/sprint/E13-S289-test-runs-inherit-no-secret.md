# S-289: A test run inherits no key, token or database URL
**Epic:** E13 — Sprint 12 | **Priority:** P0 | **Points:** 1 | **Phase:** 1 (deploy batch 1a)

## What this changes for Aria
Nothing she uses. `pytest_runner__run_tests` keeps its name, arguments and answer. A test process she
or the nightly job starts no longer receives the engine's secrets. Her three calls of the tool in 30
days were refused by the path check before any test ran.

## Problem
- `aria_skills/pytest_runner/__init__.py:140-145` (tag `pre-s12-programme`) starts `python -m pytest` with
  `asyncio.create_subprocess_exec(..., cwd=self._working_dir)` and no `env=`: the test process inherits
  the whole environment of `aria-engine`. That environment holds `DATABASE_URL` (production, as owner),
  `ARIA_API_KEY`, `LITELLM_MASTER_KEY`, `OPEN_ROUTER_KEY`, `OPEN_ROUTER_KEY_DEEP`, `MOONSHOT_KIMI_KEY`,
  `MOLTBOOK_TOKEN`, `TELEGRAM_BOT_TOKEN` and `BROWSERLESS_TOKEN` (names read on 2026-12-18; no value read).
- `tests/conftest.py:22` only sets a default: `os.environ.setdefault("DATABASE_URL", ...)`. Inside the
  container the production URL therefore stays.
- The nightly job (`aria_mind/cron_jobs.yaml:316-317`) runs `tests/unit` this way every night at 03:00 UTC.
  It collected nothing from 12-14 to 12-18 (S-143); from tonight it runs again, with the tests of Sprint
  11 and of this wave, none of which has ever run inside the container.

## Root Cause
The suite is written to pass with no database and no key (the host runs it with an empty environment),
but nothing made that true where it runs every night. One test that expects "connection refused" would
run its statements on production; one un-mocked client would call the live API or a provider.

## Fix
Commit `1c9e735` on the integration branch.
1. `aria_skills/pytest_runner/__init__.py`: a module constant `TEST_ENV_PASSTHROUGH` (`PATH`, `HOME`,
   `LANG`, `LC_ALL`, `TZ`, `TMPDIR`, `PYTHONPATH`, `PYTHONUNBUFFERED`, `ARIA_TEST_ROOT`), overridable by
   the skill's `env_passthrough` configuration; `_test_environment()` returns those names only; the
   subprocess of `run_tests` gets `env=self._test_environment()`.
2. `tests/conftest.py`: the database URL is set, not defaulted:
   `os.environ["DATABASE_URL"] = os.environ.get("ARIA_TEST_DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")`.
   A test that needs a real database names it in `ARIA_TEST_DATABASE_URL`.
3. Tests (`tests/skills/test_pytest_runner.py`): with seven secret-like variables set, the environment
   passed to the subprocess holds none of their names or values; a subprocess that imports the conftest
   with a production-like `DATABASE_URL` ends with the dummy URL.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer | ✅ | Skill and test configuration only |
| 2 | .env for secrets | ✅ | No secret is read; fewer processes receive them |
| 3 | models.yaml single source | ❌ | No model reference |
| 4 | Docker-first testing | ✅ | Rehearsed inside `aria-engine` after the deploy (Verification 2) |
| 5 | aria_memories only writable path | ✅ | The rehearsal compares her workspace before and after |
| 6 | No soul modification | ❌ | Not touched |

## Dependencies
S-288 (the one known test that wrote into her workspace). Follow-up: U-10, a guard for the whole suite
against writes under the real `aria_memories/` and against any network call.

## Verification
```bash
# 1. The skill's tests under the three environments:
~/.aria_clones/run_suite.sh engine <clone> s289
# EXPECTED: 0 failing ids

# 2. After the restart of aria-engine, the nightly command with the same minimal environment,
#    her workspace listed before and after (no file of hers may change):
docker exec aria-engine sh -c 'cd /app && env -i PATH="$PATH" HOME="$HOME" PYTHONPATH="${PYTHONPATH:-}" python -m pytest tests/unit -q -p no:cacheprovider 2>&1 | tail -2'
# EXPECTED: "N passed" (skips allowed), 0 failed; no file under aria_memories/ changed by the run
```

## Rollback
Revert the commit and restart `aria-engine`. No data is involved.

## Prompt for Agent
Done by the lead. To repeat: read `aria_skills/pytest_runner/__init__.py` and `tests/conftest.py:1-25`;
apply Fix 1 to 3; run Verification 1. Constraints 1, 2, 4 and 5 apply. Never run the suite in the live
tree.
