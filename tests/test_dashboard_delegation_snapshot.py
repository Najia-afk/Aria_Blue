"""Run projection cases without other suites' global db/SQLAlchemy stubs."""

import os
import subprocess
import sys
from pathlib import Path


def test_projection_in_isolated_process():
    cases = Path(__file__).with_name("dashboard_delegation_snapshot_cases.py")
    env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONDONTWRITEBYTECODE="1")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider", str(cases)],
        capture_output=True, text=True, env=env, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
