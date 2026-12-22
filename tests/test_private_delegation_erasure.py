"""Run real-ORM erasure cases apart from tests that globally stub DB modules."""

import os
import subprocess
import sys
from pathlib import Path


def test_private_delegation_erasure_in_isolated_process():
    cases = Path(__file__).with_name("private_delegation_erasure_cases.py")
    env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONDONTWRITEBYTECODE="1")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider", str(cases)],
        capture_output=True, text=True, env=env, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
