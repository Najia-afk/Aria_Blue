# S-143: Nightly tests ran zero tests since 2026-12-14
**Epic:** E13 — Sprint 12 | **Priority:** P1 | **Points:** 1 | **Phase:** 0
**Status:** Done 2026-12-18

## Problem
The scheduled job `nightly_tests` (`aria_mind/cron_jobs.yaml` line 314, agent `devops`, 03:00 UTC) runs
`pytest_runner.run_tests {"path":"tests/unit"}` inside the `aria-engine` container. Since the follow-up
of 2026-12-14 it has ended every night with exit code 2 and `passed: 0`:

```
ERROR collecting tests/unit/test_sandbox_egress_proxy.py
tests/unit/test_sandbox_egress_proxy.py:12: in <module>
    _spec.loader.exec_module(proxy)
E   FileNotFoundError: [Errno 2] No such file or directory: '/app/stacks/sandbox/egress_proxy.py'
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
```

One collection error interrupts the whole run, so no unit test ran in the container for four nights
while the host suite (run by hand) stayed green.

## Root Cause
`tests/unit/test_sandbox_egress_proxy.py` (added in commit `7276a0b`, 2026-12-14) loads the proxy by
path at import time:

```python
_spec = importlib.util.spec_from_file_location(
    "egress_proxy", Path(__file__).resolve().parents[2] / "stacks" / "sandbox" / "egress_proxy.py"
)
proxy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(proxy)
```

`aria-engine` mounts `./tests` at `/app/tests` and the `aria_*` packages, but not `stacks/`
(`docker inspect aria-engine`: no mount for `stacks`). On the host the file exists, so the host suite
never showed it. `tests/unit/test_memory_pipeline_runtime.py:127` already handles the same situation
with a skip ("deployment manifest is not mounted in the unit-only runtime").

## Fix
File `tests/unit/test_sandbox_egress_proxy.py`, lines 8-11.

BEFORE
```python
_spec = importlib.util.spec_from_file_location(
    "egress_proxy", Path(__file__).resolve().parents[2] / "stacks" / "sandbox" / "egress_proxy.py"
)
proxy = importlib.util.module_from_spec(_spec)
```

AFTER
```python
_PROXY_SOURCE = Path(__file__).resolve().parents[2] / "stacks" / "sandbox" / "egress_proxy.py"
if not _PROXY_SOURCE.is_file():
    # The nightly job runs this directory inside aria-engine, where stacks/ is not mounted.
    pytest.skip("stacks/sandbox/egress_proxy.py is not available here", allow_module_level=True)

_spec = importlib.util.spec_from_file_location("egress_proxy", _PROXY_SOURCE)
proxy = importlib.util.module_from_spec(_spec)
```

Not chosen: mounting `stacks/sandbox` into `aria-engine`. It needs a compose change and a container
recreate for a test-only purpose, and the proxy tests already run in the host suite.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ❌ | Test file only |
| 2 | .env for secrets (zero in code) | ❌ | None involved |
| 3 | models.yaml single source of truth | ❌ | None involved |
| 4 | Docker-first testing | ✅ | Verified with the nightly job's own command inside the running `aria-engine`; no new container |
| 5 | aria_memories only writable path | ❌ | Not touched |
| 6 | No soul modification | ❌ | Not touched |

## Dependencies
None. Related: review 6 ("Guards") notes that any future check on root documents placed in `tests/unit`
would fail in the container the same way; such checks belong in a host-only directory or need the same
skip.

## Verification
```bash
# 1. Host: the proxy tests still run (they must not be skipped where the file exists)
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x .venv/bin/python -m pytest tests/unit/test_sandbox_egress_proxy.py -q
# EXPECTED: 24 dots, no skip

# 2. Container: the command the nightly job runs
docker exec -w /app aria-engine python -m pytest tests/unit --tb=short -q -p no:cacheprovider
# EXPECTED: no "ERROR collecting"; two SKIPPED lines
#   tests/unit/test_sandbox_egress_proxy.py:11: stacks/sandbox/egress_proxy.py is not available here
#   tests/unit/test_memory_pipeline_runtime.py:127: deployment manifest is not mounted in the unit-only runtime

# 3. After the next 03:00 UTC run
docker exec -e PGOPTIONS="-c default_transaction_read_only=on" aria-db psql -U admin -d aria_warehouse -Atc \
  "SELECT last_status FROM aria_engine.cron_jobs WHERE id='nightly_tests'"
# EXPECTED: success
```

## As applied (2026-12-18)
- Checks 1 and 2 were run and gave the expected output (host: 24 passed; container: 516 collected, no
  collection error, the two skips above).
- Check 3 is pending: the next scheduled run is 2026-12-19 03:00 UTC.
- No restart was needed: the job starts a new pytest process each night and `tests/` is bind-mounted.

## Lesson
A unit test that passes on the host can still break the nightly job, because the container sees only
part of the repository. After adding a test file, run the nightly command once in `aria-engine`.

## Prompt for Agent
Already applied. To re-verify: read `tests/unit/test_sandbox_egress_proxy.py` lines 1-16, run the three
verification commands above from `~/aria`. Do not start a test container; do not run
`pytest tests/` as a whole (the integration tests there call the live API on `localhost:8000`).
