---
name: aria-pytest
description: Run pytest for the Aria codebase and return structured results.
metadata: {"aria": {"emoji": "🧪"}}
---

# aria-pytest

Run pytest in the aria workspace and return stdout/stderr with exit codes.

## Usage

```tool
# (no registered tool "pytest_runner__run_pytest" - callable names are in `tools` returned by skill_guide__read)
```

## Functions

### run_pytest
Run pytest for the requested paths.

```tool
# (no registered tool "pytest_runner__run_pytest" - callable names are in `tools` returned by skill_guide__read)
```

### collect_pytest
Collect tests without executing them.

```tool
# (no registered tool "pytest_runner__collect_pytest" - callable names are in `tools` returned by skill_guide__read)
```

## Environment

- `PYTEST_WORKSPACE` (default: /app/workspace)
- `PYTEST_TIMEOUT_SEC` (default: 600)
- `PYTEST_DEFAULT_ARGS` (default: -q)

## Python Module

This skill wraps `/app/skills/aria_skills/pytest_runner.py`.
