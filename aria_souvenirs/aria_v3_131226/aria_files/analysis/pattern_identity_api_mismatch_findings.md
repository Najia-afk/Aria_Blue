# Pattern Identity Updater API Mismatch Findings

## Summary
The `test_integration.py` suite (EXP-005) expects a different API than the current `PatternIdentityUpdater` implementation.

## API Mismatch Details

### DetectedPattern Constructor
- **Test expects**: `DetectedPattern(pattern_id, topic, keywords, occurrence_count, first_seen, last_seen, frequency_per_day, source_distribution, sample_sources, confidence=0.0)`
- **Skill provides**: `DetectedPattern(key, value, frequency=0, first_detected="", last_confirmed="", sources=[])`

### PatternIdentityUpdater Interface
- **Test expects**: 
  - `skill.updater.config` dict with `'confidence_threshold': 0.7`, `'rollback_window_hours': 48`
  - `PIU.calculate_confidence(pattern)` (static or class method)
  - `skill.updater.analyze_patterns(memories)` method
  - `UpdateLog` inner class
- **Skill provides**:
  - Class attributes `CONFIDENCE_AUTO_UPDATE = 0.85`, `CONFIDENCE_REVIEW_QUEUE = 0.5`, `ROLLBACK_WINDOW_HOURS = 48`
  - Instance method `pattern.calculate_confidence(max_frequency=10)`
  - Module-level function `analyze_patterns(memories)` (not method)
  - No `UpdateLog` class

### Environment Limitation
- Sandbox container has read-only filesystem at `/app/aria_memories/` (mounted read-only)
- Tests that write to `aria_memories/memory/context.json` fail with `OSError [Errno 30] Read-only file system`

## Recommended Next Steps
1. Align `DetectedPattern` schema between test and implementation (choose one).
2. Either:
   - Add `config` property to `PatternIdentityUpdater` returning dict with thresholds, OR
   - Update tests to use class attributes `CONFIDENCE_AUTO_UPDATE`, etc.
3. Either:
   - Move `analyze_patterns` to be a method on `PatternIdentityUpdater`, OR
   - Update tests to import and call the module-level function.
4. Either:
   - Implement `UpdateLog` inner class, OR
   - Remove tests requiring it.
5. For filesystem writes: either:
   - Run tests in Aria Engine container (not sandbox) where `/app/aria_memories/` is writable, OR
   - Mock/context-path override in test environment.

## Action Taken
Created `run_tests_sync.py` that bypasses missing `pytest-asyncio` via `asyncio.run()`. Executed in sandbox; 2 tests passed (skill initialization, status), 8 failed due to API mismatch and read-only fs.

## Files Involved
- Test: `/tmp/test_integration.py` (copy from skills/aria_skills/pattern_identity_updater/test_integration.py)
- Runner: `skills/aria_skills/pattern_identity_updater/run_tests_sync.py`
- Skill: `skills/aria_skills/pattern_identity_updater/pattern_identity_updater.py`
