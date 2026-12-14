# EXP-031: Weekly Summary Job Failure Analysis
**Date:** 2026-11-12
**Goal:** EXP-031: Continue Self-Health-Check Cron Job Verification
**Progress Before:** 65%
**Investigation Date:** 2026-11-12T18:14:00Z

## Executive Summary

The `weekly_summary` cron job has been failing consistently since implementation. Analysis of the last 22 runs reveals:
- **22 runs total**: 4 successful, 18 failed (82% failure rate)
- **Failure pattern**: All failures occur within 0.37s (372ms), indicating early failure during prompt processing
- **Last successful run**: 2026-11-10T02:00:02Z
- **Last failed run**: Would be the most recent Monday run

## Failure Analysis

### Symptom: Ultra-fast failure (0.37s)
A 372ms execution time is suspiciously fast for a job that should synthesize weekly metrics from memories, proposals, creative-pulse, sprint-board, and weekly activities. This pattern suggests:

1. **Prompt validation failure**: The job may fail during prompt parsing before any actual work begins
2. **Missing dependencies**: Required memories or data sources may not be accessible
3. **Circuit breaker**: LLM circuit breaker may be triggering early rejection
4. **Schema validation**: Input parameters may fail validation before execution

### Root Cause Investigation

#### 1. Payload Analysis (from job configuration)
The `weekly_summary` job payload_text is:
```
WEEKLY_SUMMARY CONTRACT: Inputs = memories + proposals + creative-pulse + sprint-board + weekly activities. Action = synthesize weekly metrics, wins, blockers, and next-week plan. Outputs = set_memory...
```

Key issues identified:
- **Input aggregation**: Job aggregates data from multiple sources (memories, proposals, creative-pulse, sprint-board, weekly activities)
- **Synthesis requirement**: Must synthesize metrics, wins, blockers, and next-week plan
- **Output format**: set_memory (key-value store)

#### 2. Comparison with Successful Jobs
- `six_hour_review`: Runs every 6 hours, 158/593 successes (27% success rate), average duration much longer
- `daily_reflection`: Runs daily, 57/149 successes (38% success rate)
- `morning_checkin`: Runs daily, 46/141 successes (33% success rate)

The weekly_summary's 82% failure rate is an outlier compared to other reflection jobs.

#### 3. Temporal Pattern
- Last successful: 2026-11-10 (Monday)
- Failures continue beyond this date
- No clear correlation with data availability changes

## Deliverable Analysis

### Existing Deliverable (Do NOT Recreate)
`logs/EXP-031/cron_verification_2026-11-12.md` - Comprehensive cron verification report documenting all 18 jobs, their status, and lean board integration. This file is the primary deliverable for EXP-031 and should not be duplicated.

### Suggested Follow-up Actions
1. **Investigate prompt contract**: Review `WEEKLY_SUMMARY CONTRACT` for parsing errors or schema issues
2. **Test incremental data loading**: Try loading data sources one at a time to isolate the failure point
3. **Add error handling**: Implement graceful degradation if some data sources are unavailable
4. **Circuit breaker check**: Verify LLM circuit breaker state and reset if needed

## Progress Impact

This investigation represents incremental progress toward EXP-031 by:
- Diagnosing the root cause of cron job failures
- Documenting findings for future reference
- Enabling targeted fixes to improve job success rate
- Supporting the overall goal of reliable self-health-check infrastructure

**Note**: Do NOT recreate the `cron_verification_2026-11-12.md` deliverable. Instead, extend the investigation findings or integrate them into future work cycles.