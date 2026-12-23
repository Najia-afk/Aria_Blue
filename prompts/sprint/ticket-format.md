# Sprint Module — Ticket Format

> Process module of `prompts/PO_SCRUM_SPRINT.md` (the core). Read it before writing, grading or executing a ticket.

## Ticket Format — AA+ Standard (for new tickets)

Every ticket MUST follow this AA+ template. Tickets missing mandatory sections will be rejected.

````markdown
# S-XX: [Title]
**Epic:** EX — [Name] | **Priority:** PX | **Points:** X | **Phase:** X

## What this changes for Aria
[What she will notice: tools, arguments, answers, prompts. What stays the same.
Nothing she uses is withdrawn. A ticket that changes nothing for her says so.]

## Problem
[What is broken or missing. MUST include file:line references verified against actual source.
Example: "`aria_skills/input_guard/__init__.py` line 97 calls `os.environ.get(...)` but `os` is not imported."]

## Root Cause
[WHY it's broken. MUST include code evidence — actual variable names, line numbers, function
signatures from the real codebase. Not speculation — verified facts.]

## Fix
[Exact before/after code diffs. Every change MUST specify:
- File path
- Line numbers (verified)
- BEFORE block (exact current code)
- AFTER block (exact replacement code)]

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 0 | Aria stays autonomous (additive, nothing withdrawn, no new veto) | ✅/❌ | [How it applies] |
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅/❌ | [How it applies] |
| 2 | .env for secrets (zero in code) | ✅/❌ | [How it applies] |
| 3 | models.yaml single source of truth | ✅/❌ | [How it applies] |
| 4 | Docker-first testing | ✅/❌ | [How it applies] |
| 5 | aria_memories only writable path | ✅/❌ | [How it applies] |
| 6 | No soul modification | ✅/❌ | [How it applies] |
| 7 | Open source and free, commercial use possible | ✅/❌ | [How it applies] |
| 8 | Modular, one source of truth, nothing hardcoded | ✅/❌ | [How it applies] |
| 9 | Every store states its retention and clean-up | ✅/❌ | [How it applies] |
| 10 | Every model call through the LiteLLM proxy | ✅/❌ | [How it applies] |
| 11 | Apache-2.0 | ✅/❌ | Work of others comes in only with a licence that fits, and its notice is kept |

## Dependencies
[Explicit list of ticket IDs that must complete before/after this one, with reason.
Example: "S-08 must complete first — this ticket's fix uses api_client methods added in S-08."]

## Verification
[Bash commands that an agent can run, with EXPECTED output. Must be CI-friendly — no
"watch logs for 1 hour" or manual observation. Every command shows exact expected output.]
```bash
# 1. Verify the fix applied:
grep -n "import os" aria_skills/input_guard/__init__.py
# EXPECTED: line 16: import os

# 2. Tests pass:
python -m pytest tests/skills/test_input_guard.py -v
# EXPECTED: all tests pass
```

## Prompt for Agent
[Complete, autonomous, copy-paste prompt. An agent with NO prior context must be able to
execute this ticket by following these instructions exactly. MUST include:
- **Files to read first** (with line ranges)
- **Exact steps** to execute (numbered)
- **Constraints** to obey (which of 0 to 11 apply)
- **Verification commands** to run after completion]
````

### AA+ Quality Criteria

| Criterion | Requirement |
|-----------|-------------|
| **What this changes for Aria** | First section after the title line: what she will notice, what stays the same, nothing withdrawn |
| **Problem** | File:line references verified against actual source |
| **Root Cause** | Code evidence (variable names, line numbers, function signatures) |
| **Fix** | Exact before/after diffs with file paths and line numbers |
| **Constraints** | All constraints, 0 to 11, evaluated (✅ or ❌ with notes) |
| **Dependencies** | Explicit ticket IDs with blocking reason |
| **Verification** | Bash commands with expected output, CI-friendly |
| **Prompt** | Autonomous — files to read, steps, constraints, verification |

Tickets graded below AA+ are returned for revision. Common failures:
- Missing Constraints table (most common)
- "Watch logs for 1 hour" instead of CI-friendly verification
- Prompt that says "fix the bug" instead of specifying exact files and line numbers
- Factual errors (referencing variables/methods that don't exist in the codebase)

### Ticket Quality Checklist

Before marking a ticket as ready:
- [ ] What this changes for Aria is the first section after the title line
- [ ] Problem cites specific file:line references (verified against source)
- [ ] Root Cause explains WHY, not just WHAT
- [ ] Fix has before/after code diffs (not pseudocode comments)
- [ ] Constraints table evaluates all hard constraints, 0 to 11
- [ ] Dependencies lists specific ticket IDs or "None"
- [ ] Verification has bash commands with EXPECTED output (CI-friendly)
- [ ] Prompt for Agent is self-contained (files to read, constraints, steps, verification)
- [ ] Points and Phase are assigned
