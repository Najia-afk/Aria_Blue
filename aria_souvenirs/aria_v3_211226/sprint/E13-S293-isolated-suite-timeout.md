# E13-S293: Stop an isolated suite when a file times out
**Epic:** E13 — test-runner reliability | **Priority:** P1 | **Points:** 2

**Status:** Fix integrated in the isolated review branch; not deployed.

## Historical problem and resolution

The original proposal described a runner that killed and reaped a timed-out
child but returned no structured timeout marker. The isolated-suite aggregator
recorded the failure yet could launch the next file because it stopped only
for particular process return codes.

The isolated implementation records `timed_out`, reports the failed file,
retains earlier counts and stops launching subsequent files. Cancellation
continues to propagate after the child is reaped. The existing runner tool and
arguments remain available. This is a timeout handling change, not a new veto
over Aria's work.

## Verification and limits

The original acceptance criteria included a timeout whose return code does not
itself trigger the killed-process condition, preserved earlier counts, an
unstarted next file, and cancellation cleanup. See
`tests/skills/test_pytest_runner.py` and the isolated nightly-runner guidance in
`docs/operations/deploy.md`. Branch-specific test results and outstanding
release gates are recorded on the [review board](../SPRINT_CHAT_ACTORS_211226.md);
this ticket does not establish a deployed or Docker-accepted runner.

## Constraints

| Rule | Evaluation |
|---|---|
| 0 | Existing tool retained; no new work veto. |
| 1 | Change stays within the runner skill and tests. |
| 2 | Preserve the test environment allow-list; do not read secrets. |
| 3 | No model selection change. |
| 4 | Isolated Compose acceptance remains a release gate. |
| 5 | No new Aria runtime file writes. |
| 6 | No soul changes. |
| 7 | No new dependency. |
| 8 | Preserve manifest and cron sources of truth. |
| 9 | No persistent store added. |
| 10 | No model call added. |
