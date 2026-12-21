# E13-S296: Correct stale statements in the goals skill guide
**Epic:** E13 — documentation accuracy | **Priority:** P2 | **Points:** 1

**Status:** Fix integrated in the isolated review branch; not deployed.

## Historical problem and resolution

The original guide advertised a category filter, reminders, milestones and
storage fields not established by the registered goal-tool contract. The
isolated correction aligns the guide and manifest description with registered
tools and schemas and regenerates the tool reference. It does not remove tools
or change the intentionally unavailable subtask behavior.

The historical proposal did not resolve the separate integer/string goal-ID
schema compatibility question. Do not infer that this guide correction fixes
that issue.

## Verification and limits

Check the guide reader/list output and generated reference using
`tests/skills/test_skill_guide.py` and `scripts/generate_reference_docs.py --check`.
Registration and freshness alone do not prove the guide's prose is semantically
correct. This source/documentation evidence is not deployment or runtime
acceptance.

## Constraints

| Rule | Evaluation |
|---|---|
| 0 | Existing tools and arguments remain available. |
| 1 | Guide describes the existing API-client path. |
| 2 | No secret access. |
| 3 | No model selection change. |
| 4 | Isolated Compose acceptance remains a release gate. |
| 5 | No Aria runtime writes. |
| 6 | No soul changes. |
| 7 | No new dependency. |
| 8 | Registered schemas remain the tool-contract source. |
| 9 | No persistent store added. |
| 10 | No model call added. |
