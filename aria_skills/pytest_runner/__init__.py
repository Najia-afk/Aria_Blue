# aria_skills/pytest_runner.py
"""
Pytest runner skill.

Executes and reports on pytest test runs.
S-105: Input validation and sanitization for command injection prevention.
"""
from __future__ import annotations

import asyncio
import os
import re
import signal
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aria_skills.base import BaseSkill, SkillConfig, SkillResult, SkillStatus
from aria_skills.registry import SkillRegistry

# S-105: Allowlisted test directories — only these paths can be tested
ALLOWED_TEST_DIRS = ["tests/", "tests", "src/api/tests/", "aria_skills/"]

# S-289: what a test process inherits from the process that starts it. Nothing else: the
# engine's environment holds the database URL, the API key and the provider and platform
# tokens, and a test must not be able to reach any of them.
TEST_ENV_PASSTHROUGH = (
    "PATH", "HOME", "LANG", "LC_ALL", "TZ", "TMPDIR", "PYTHONPATH", "PYTHONUNBUFFERED", "ARIA_TEST_ROOT",
)


def _validate_path(path: str) -> str:
    """S-105: Validate test path against allowlist to prevent injection."""
    path = path.strip().replace("\\", "/")
    if ".." in path:
        raise ValueError("Path traversal not allowed")
    if not any(path.startswith(d) or path == d.rstrip("/") for d in ALLOWED_TEST_DIRS):
        raise ValueError(f"Test path must start with one of: {ALLOWED_TEST_DIRS}")
    # Remove shell metacharacters
    if re.search(r'[;&|`$\n\r]', path):
        raise ValueError("Path contains illegal characters")
    return path


def _sanitize_param(value: str) -> str:
    """S-105: Sanitize pytest parameter (markers/keywords) to safe characters."""
    return re.sub(r'[^a-zA-Z0-9_\-\s,]', '', value)


@SkillRegistry.register
class PytestSkill(BaseSkill):
    """
    Pytest test runner.
    
    Config:
        test_dir: Default test directory
        timeout: Test run timeout in seconds
    """
    
    @property
    def name(self) -> str:
        """Return skill name matching directory."""
        return "pytest_runner"
    
    def __init__(self, config: SkillConfig):
        super().__init__(config)
        self._last_result: dict | None = None
    
    @property
    def name(self) -> str:
        return "pytest_runner"
    
    async def initialize(self) -> bool:
        """Initialize pytest runner."""
        self._test_dir = self.config.config.get("test_dir", "tests")
        self._timeout = self.config.config.get("timeout", 300)
        self._working_dir = Path(self.config.config.get(
            "working_dir", os.getenv("ARIA_TEST_ROOT", str(Path(__file__).resolve().parents[2]))
        ))
        self._env_passthrough = tuple(self.config.config.get("env_passthrough", TEST_ENV_PASSTHROUGH))
        self._status = SkillStatus.AVAILABLE
        self.logger.info("Pytest runner initialized")
        return True

    def _test_environment(self) -> dict[str, str]:
        """The environment of a test run: the listed names only (S-289)."""
        passthrough = getattr(self, "_env_passthrough", TEST_ENV_PASSTHROUGH)
        environment = {name: os.environ[name] for name in passthrough if name in os.environ}
        environment["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
        return environment
    
    async def health_check(self) -> SkillStatus:
        """Check pytest availability."""
        try:
            proc = await asyncio.create_subprocess_exec(
                sys.executable, "-m", "pytest", "--version",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await proc.wait()
            self._status = SkillStatus.AVAILABLE if proc.returncode == 0 else SkillStatus.UNAVAILABLE
        except Exception:
            self._status = SkillStatus.UNAVAILABLE
        
        return self._status
    
    async def run_tests(
        self,
        path: str | None = None,
        markers: str | None = None,
        keywords: str | None = None,
        verbose: bool = True,
    ) -> SkillResult:
        """
        Run pytest tests.
        
        Args:
            path: Test path (file or directory)
            markers: Pytest markers to filter (e.g., "not slow")
            keywords: Keyword expression (-k)
            verbose: Enable verbose output
            
        Returns:
            SkillResult with test results
        """
        cmd = [sys.executable, "-m", "pytest"]
        
        # S-105: Validate and sanitize all user inputs
        try:
            test_path = _validate_path(path or self._test_dir)
        except ValueError as e:
            return SkillResult.fail(f"Invalid test path: {e}")
        cmd.append(test_path)
        
        if verbose:
            cmd.append("-v")
        
        if markers:
            cmd.extend(["-m", _sanitize_param(markers)])
        
        if keywords:
            cmd.extend(["-k", _sanitize_param(keywords)])
        
        # Add summary flags
        cmd.append("--tb=short")
        
        proc = None
        try:
            with tempfile.TemporaryDirectory(prefix="aria-pytest-") as report_dir:
                report_path = Path(report_dir) / "results.xml"
                cmd.append(f"--junitxml={report_path}")
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    cwd=self._working_dir,
                    env=self._test_environment(),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    start_new_session=os.name == "posix",
                )
                stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=self._timeout)
                counts = {"passed": 0, "failed": 0, "skipped": 0, "errors": 0}
                if report_path.exists():
                    for case in ET.parse(report_path).getroot().iter("testcase"):
                        if case.find("failure") is not None:
                            counts["failed"] += 1
                        elif case.find("error") is not None:
                            counts["errors"] += 1
                        elif case.find("skipped") is not None:
                            counts["skipped"] += 1
                        else:
                            counts["passed"] += 1
                succeeded = proc.returncode == 0 and counts["passed"] > 0
                self._last_result = {
                    "path": test_path,
                    "return_code": proc.returncode,
                    **counts,
                    "success": succeeded,
                    "output": stdout.decode(errors="replace")[-5000:],
                    "stderr": stderr.decode(errors="replace")[-5000:],
                    "run_at": datetime.now(timezone.utc).isoformat(),
                }
                return SkillResult(
                    success=succeeded,
                    data=self._last_result,
                    error=None if succeeded else f"Pytest did not pass (exit code {proc.returncode})",
                )
        except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
            if proc is not None:
                try:
                    if os.name == "posix":
                        os.killpg(proc.pid, signal.SIGKILL)
                    elif proc.returncode is None:
                        proc.kill()
                except ProcessLookupError:
                    pass
                await proc.wait()
            if isinstance(exc, asyncio.CancelledError):
                raise
            self._last_result = {
                "path": test_path,
                "return_code": proc.returncode if proc is not None else None,
                "passed": 0,
                "failed": 0,
                "skipped": 0,
                "errors": 0,
                "timed_out": True,
                "success": False,
                "output": "",
                "stderr": "",
                "run_at": datetime.now(timezone.utc).isoformat(),
            }
            return SkillResult(
                success=False,
                data=self._last_result,
                error=f"Test run timed out after {self._timeout}s",
            )
        except Exception as exc:
            return SkillResult.fail(f"Test run failed: {exc}")

    async def run_tests_isolated(self, path: str = "tests/unit") -> SkillResult:
        """Run each test file in a fresh process and combine the measured results."""
        self._last_result = None
        try:
            test_path = _validate_path(path)
            root = (self._working_dir / test_path).resolve()
            if not root.is_relative_to(self._working_dir.resolve()) or not root.is_dir():
                return SkillResult.fail("The isolated test path must be a directory inside the test root")
            files = sorted(
                file for file in root.rglob("*.py")
                if file.name.startswith("test_") or file.name.endswith("_test.py")
            )
            if any(not file.resolve().is_relative_to(root) for file in files):
                return SkillResult.fail("A test file resolves outside the isolated test directory")
        except (OSError, ValueError) as exc:
            return SkillResult.fail(f"Cannot discover isolated tests: {exc}")
        if not files:
            return SkillResult.fail(f"No test files found in {test_path}")

        counts = {"passed": 0, "failed": 0, "skipped": 0, "errors": 0}
        failures: list[str] = []
        failed_files: list[str] = []
        completed = 0
        for file in files:
            self._last_result = {
                "path": test_path, **counts, "files_completed": completed,
                "files_total": len(files), "success": False, "output": "Suite in progress",
            }
            relative = file.relative_to(self._working_dir.resolve()).as_posix()
            self.logger.info("Running isolated test file %s (%d/%d)", relative, completed + 1, len(files))
            result = await self.run_tests(path=relative, verbose=False)
            data = result.data or {}
            for key in counts:
                counts[key] += data.get(key, 0)
            completed += 1
            skipped_only = (data.get("return_code") in (0, 5) and data.get("skipped", 0) > 0
                            and data.get("passed", 0) == data.get("failed", 0) == data.get("errors", 0) == 0)
            if not result.success and not skipped_only:
                failed_files.append(relative)
                detail = data.get("output", "") + data.get("stderr", "")
                failures.append(f"{relative}: {result.error or 'test process failed'}\n{detail[-2000:]}")
                if data.get("timed_out") or data.get("return_code") in (-9, 137):
                    break

        succeeded = not failures and completed == len(files) and counts["passed"] > 0
        self._last_result = {
            "path": test_path,
            "return_code": 0 if succeeded else 1,
            **counts,
            "files_completed": completed,
            "files_total": len(files),
            "failed_files": failed_files,
            "success": succeeded,
            "output": "\n".join(failures)[-5000:],
            "stderr": "",
            "run_at": datetime.now(timezone.utc).isoformat(),
        }
        return SkillResult(
            success=succeeded,
            data=self._last_result,
            error=None if succeeded else "Isolated test suite did not pass; see output and file counts",
        )
    
    async def get_last_result(self) -> SkillResult:
        """Get results of last test run."""
        if not self._last_result:
            return SkillResult.fail("No test run yet")
        
        return SkillResult.ok(self._last_result)
