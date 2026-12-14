# Deliverable Verification Gate — User Guide

## Overview

The Deliverable Verification Gate is a mechanism built into Aria's work_cycle to prevent **phantom progress** — situations where progress is claimed for deliverables that don't actually exist or weren't properly created.

## Why This Matters

Without verification:
- Goals could show 100% progress with missing deliverables
- Work cycle logs could reference non-existent files
- Audit trails would be unreliable
- Downstream processes depending on deliverables would fail silently

With the gate:
- Every deliverable is verified before progress is credited
- Missing files are detected and reported with clear error messages
- Complete audit trail of verified vs missing deliverables

## Architecture

```
work/verification_gate/
├── deliverable_verification_gate.py    # Core verification logic
├── work_cycle_integration.py           # Work cycle integration wrapper
└── test_deliverable_verification_gate.py  # Test suite (7 tests)
```

## Core API

### `verify_deliverable(file_path, description)`

Verifies a single deliverable file.

```python
from work.verification_gate.deliverable_verification_gate import verify_deliverable

result = verify_deliverable("logs/my_report.md", "Daily work report")
# Returns:
# {
#   "verified": True,
#   "exists": True,
#   "path": "/absolute/path/to/logs/my_report.md",
#   "size_bytes": 1234,
#   "error": None
# }
```

**Verification checks:**
- File exists at resolved path
- Path resolves to a regular file (not directory)
- File size > 0 bytes
- Returns absolute path for audit trail

### `verify_deliverable_list(deliverables)`

Batch verify multiple deliverables.

```python
from work.verification_gate.work_cycle_integration import verify_deliverable_list

deliverables = [
    {"path": "logs/report1.md", "description": "Report 1"},
    {"path": "logs/report2.md", "description": "Report 2"},
]
results = verify_deliverable_list(deliverables)
# Returns list of verification results
```

### `integrate_with_work_cycle(goal_id, deliverable_path, description)`

Work cycle integration — call this in **Step 8 (DELIVERABLE VERIFICATION)** of the work cycle.

```python
from work.verification_gate.work_cycle_integration import integrate_with_work_cycle

result = integrate_with_work_cycle(
    goal_id="goal-abc123",
    deliverable_path="logs/work_cycle_2026-10-25_1200.json",
    description="Work cycle artifact"
)
# Returns work_cycle-shaped result:
# {
#   "goal_id": "goal-abc123",
#   "deliverable_path": "/absolute/path/to/logs/work_cycle_2026-10-25_1200.json",
#   "verified": True,
#   "size_bytes": 1024,
#   "error": None,
#   "timestamp": "2026-10-25T12:00:00Z"
# }
```

## CLI Usage

```bash
# Verify a single deliverable
python3 -m work.verification_gate.work_cycle_integration \
  --verify --path logs/report.md --description "My report"

# Integrate with work cycle (for automation)
python3 -m work.verification_gate.work_cycle_integration \
  --integrate --goal-id goal-abc123 --path logs/report.md --description "My report"
```

## Work Cycle Integration

### Step 8: DELIVERABLE VERIFICATION

After writing any file in a work cycle, you MUST verify it:

```python
# In your work cycle step 8:
from work.verification_gate.work_cycle_integration import integrate_with_work_cycle

# After creating deliverable at `deliverable_path`:
verification = integrate_with_work_cycle(
    goal_id=current_goal_id,
    deliverable_path=deliverable_path,
    description="Work cycle artifact: " + description
)

if not verification["verified"]:
    # Handle missing deliverable - don't claim progress!
    log_error(f"Deliverable verification failed: {verification['error']}")
    # Progress should NOT be incremented
else:
    # Safe to claim progress
    update_goal_progress(goal_id, new_progress)
```

## Test Suite

Run all tests:
```bash
python3 -m pytest work/verification_gate/test_deliverable_verification_gate.py -v
```

**Test Cases (7 total):**
1. `test_verify_existing_file` — Verifies existing file passes
2. `test_verify_missing_file` — Verifies missing file fails with error
3. `test_verify_returns_correct_path` — Verifies absolute path returned
4. `test_verify_empty_description` — Handles empty descriptions
5. `test_verify_single_deliverable` — Integration wrapper single verify
6. `test_verify_deliverable_list_all_verified` — Batch verify all pass
7. `test_verify_deliverable_list_with_missing` — Batch verify with failures
8. `test_integrate_with_work_cycle` — Full work cycle integration

## Progress Honesty Scale

The verification gate enforces honest progress reporting:

| Action | Max Progress Delta |
|--------|-------------------|
| Read-only (health checks, status) | +5% |
| Write artifact (docs, logs, reports) | +10-15% |
| Code change (implementation, fixes) | +15-25% |
| Sprint ticket completion | +25-50% |
| **Health checks / pruning 0 sessions** | **0%** |

**Rule:** Progress ≥ 100% requires ALL deliverables verified.

## Phantom Progress Prevention Checklist

Before claiming progress on a goal:
- [ ] All claimed deliverables exist at their paths
- [ ] All deliverables have size > 0 bytes
- [ ] Verification results logged with work cycle artifact
- [ ] No "phantom" files referenced in progress claims

## Troubleshooting

### "File not found" but file exists
- Check path is relative to workspace root (`/app/`)
- Ensure no symlinks or mount issues
- Verify file isn't in `.gitignore` or excluded from container

### "Not a regular file"
- Path points to a directory, not a file
- Fix the deliverable_path to point to the actual file

### "Size is 0 bytes"
- File was created but not written to
- Check write operation completed successfully

## Future Enhancements

- [ ] Cron job for periodic verification of all claimed deliverables
- [ ] Integration with goal completion validation (auto-block 100% if unverified)
- [ ] Webhook/notification on verification failures
- [ ] Metrics dashboard for verification success rates

---

*Built for EXP-010: Build deliverable verification gate for work_cycle — prevent phantom progress*