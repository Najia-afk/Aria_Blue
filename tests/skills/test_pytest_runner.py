"""
Tests for the pytest_runner skill (Layer 3 — domain).

Covers:
- Path validation (ALLOWED_TEST_DIRS)
- _sanitize_param stripping
- Dangerous path rejection (traversal, metacharacters)
- Mocked subprocess test execution
- Last result retrieval
"""
from __future__ import annotations

import asyncio
from pathlib import Path
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from aria_skills.base import SkillConfig, SkillResult, SkillStatus
from aria_skills.pytest_runner import (
    PytestSkill,
    _validate_path,
    _sanitize_param,
    ALLOWED_TEST_DIRS,
)


def _subprocess_result(proc, xml):
    async def create(*args, **kwargs):
        report = next(arg.split("=", 1)[1] for arg in args if arg.startswith("--junitxml="))
        Path(report).write_text(xml)
        return proc
    return create


# ---------------------------------------------------------------------------
# Path validation tests (S-105)
# ---------------------------------------------------------------------------

def test_validate_path_allowed():
    assert _validate_path("tests/skills/test_foo.py") == "tests/skills/test_foo.py"


def test_validate_path_allowed_dirs():
    for d in ALLOWED_TEST_DIRS:
        result = _validate_path(d)
        assert result  # Should not raise


def test_validate_path_traversal():
    with pytest.raises(ValueError, match="traversal"):
        _validate_path("tests/../etc/passwd")


def test_validate_path_disallowed():
    with pytest.raises(ValueError, match="must start with"):
        _validate_path("/tmp/evil/tests.py")


def test_validate_path_shell_metacharacters():
    with pytest.raises(ValueError, match="illegal characters"):
        _validate_path("tests/; rm -rf /")


def test_validate_path_pipe_injection():
    with pytest.raises(ValueError, match="illegal characters"):
        _validate_path("tests/ | cat /etc/passwd")


def test_validate_path_backtick_injection():
    with pytest.raises(ValueError, match="illegal characters"):
        _validate_path("tests/`whoami`")


def test_validate_path_backslash_to_forward():
    result = _validate_path("tests\\skills\\test_foo.py")
    assert result == "tests/skills/test_foo.py"


# ---------------------------------------------------------------------------
# _sanitize_param tests
# ---------------------------------------------------------------------------

def test_sanitize_param_clean():
    assert _sanitize_param("not slow") == "not slow"


def test_sanitize_param_strips_special():
    assert _sanitize_param("test; rm -rf /") == "test rm -rf "


def test_sanitize_param_allows_markers():
    result = _sanitize_param("integration,smoke-test")
    assert result == "integration,smoke-test"


def test_sanitize_param_removes_shell_chars():
    result = _sanitize_param("$(evil)")
    assert "$" not in result
    assert "(" not in result
    assert ")" not in result


# ---------------------------------------------------------------------------
# PytestSkill lifecycle
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_initialize():
    skill = PytestSkill(SkillConfig(name="pytest_runner"))
    ok = await skill.initialize()
    assert ok is True
    assert skill._status == SkillStatus.AVAILABLE


# ---------------------------------------------------------------------------
# run_tests with mocked subprocess
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_run_tests_success():
    skill = PytestSkill(SkillConfig(name="pytest_runner"))
    await skill.initialize()

    mock_proc = AsyncMock()
    mock_proc.returncode = 0
    mock_proc.communicate = AsyncMock(return_value=(
        b"tests/test_a.py::test_one passed\n1 passed in 0.5s\n",
        b""
    ))

    with patch("asyncio.create_subprocess_exec", side_effect=_subprocess_result(
        mock_proc, '<testsuites><testsuite><testcase name="one"/></testsuite></testsuites>'
    )):
        result = await skill.run_tests(path="tests/")
    assert result.success
    assert result.data["success"] is True


@pytest.mark.asyncio
async def test_run_tests_failure():
    skill = PytestSkill(SkillConfig(name="pytest_runner"))
    await skill.initialize()

    mock_proc = AsyncMock()
    mock_proc.returncode = 1
    mock_proc.communicate = AsyncMock(return_value=(
        b"1 failed, 0 passed\n",
        b""
    ))

    with patch("asyncio.create_subprocess_exec", side_effect=_subprocess_result(
        mock_proc, '<testsuites><testsuite><testcase name="one"><failure/></testcase></testsuite></testsuites>'
    )):
        result = await skill.run_tests(path="tests/")
    assert not result.success
    assert result.data["success"] is False
    assert result.data["failed"] >= 1


@pytest.mark.asyncio
async def test_run_tests_invalid_path():
    skill = PytestSkill(SkillConfig(name="pytest_runner"))
    await skill.initialize()
    result = await skill.run_tests(path="/root/evil")
    assert not result.success
    assert "invalid" in result.error.lower()


@pytest.mark.asyncio
async def test_run_tests_timeout():
    skill = PytestSkill(SkillConfig(name="pytest_runner", config={"timeout": 1}))
    await skill.initialize()

    mock_proc = AsyncMock(pid=12345, returncode=-9)
    mock_proc.communicate = AsyncMock(side_effect=asyncio.TimeoutError)

    with patch("asyncio.create_subprocess_exec", return_value=mock_proc), \
            patch("aria_skills.pytest_runner.os.killpg", create=True):
        result = await skill.run_tests(path="tests/")
    assert not result.success
    assert "timed out" in result.error.lower()
    assert result.data["timed_out"] is True
    assert result.data["path"] == "tests/"
    assert result.data["return_code"] == -9
    assert (result.data["passed"], result.data["failed"],
            result.data["skipped"], result.data["errors"]) == (0, 0, 0, 0)
    assert (await skill.get_last_result()).data == result.data


@pytest.mark.asyncio
async def test_timeout_before_subprocess_starts():
    skill = PytestSkill(SkillConfig(name="pytest_runner"))
    await skill.initialize()

    with patch("asyncio.create_subprocess_exec", side_effect=asyncio.TimeoutError):
        result = await skill.run_tests(path="tests/")

    assert not result.success
    assert result.data["timed_out"] is True
    assert result.data["return_code"] is None


@pytest.mark.asyncio
async def test_get_last_result_none():
    skill = PytestSkill(SkillConfig(name="pytest_runner"))
    await skill.initialize()
    result = await skill.get_last_result()
    assert not result.success


@pytest.mark.asyncio
@pytest.mark.parametrize("exit_code", [0, 4, 5])
async def test_no_tests_is_not_success(exit_code):
    skill = PytestSkill(SkillConfig(name="pytest_runner"))
    await skill.initialize()
    proc = AsyncMock(returncode=exit_code)
    proc.communicate.return_value = (b"no tests ran", b"missing tests")
    with patch("asyncio.create_subprocess_exec", return_value=proc):
        result = await skill.run_tests()
    assert not result.success
    assert result.data["return_code"] == exit_code
    assert result.data["stderr"] == "missing tests"


@pytest.mark.asyncio
async def test_timeout_terminates_subprocess():
    skill = PytestSkill(SkillConfig(name="pytest_runner"))
    await skill.initialize()
    proc = MagicMock(returncode=None, pid=12345)
    proc.communicate = AsyncMock(side_effect=asyncio.TimeoutError)
    proc.wait = AsyncMock()
    with patch("asyncio.create_subprocess_exec", return_value=proc) as started, \
            patch("aria_skills.pytest_runner.os.killpg", create=True) as kill_group:
        result = await skill.run_tests()
    assert not result.success
    if started.call_args.kwargs["start_new_session"]:
        kill_group.assert_called_once_with(proc.pid, 9)
    else:
        proc.kill.assert_called_once()
    proc.wait.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("returncode", [None, 0])
async def test_cancellation_terminates_subprocess_group(returncode):
    skill = PytestSkill(SkillConfig(name="pytest_runner"))
    await skill.initialize()
    proc = MagicMock(returncode=returncode, pid=12345)
    proc.communicate = AsyncMock(side_effect=asyncio.CancelledError)
    proc.wait = AsyncMock()
    with patch("asyncio.create_subprocess_exec", return_value=proc) as started, \
            patch("aria_skills.pytest_runner.os.killpg", create=True) as kill_group:
        with pytest.raises(asyncio.CancelledError):
            await skill.run_tests()
    if started.call_args.kwargs["start_new_session"]:
        kill_group.assert_called_once_with(proc.pid, 9)
    elif returncode is None:
        proc.kill.assert_called_once()
    proc.wait.assert_awaited_once()



# ── S-289: a test run inherits no key, token or database URL ────────────────

@pytest.mark.asyncio
async def test_a_test_run_inherits_only_the_listed_names(monkeypatch):
    from aria_skills.pytest_runner import TEST_ENV_PASSTHROUGH

    secrets = {
        "DATABASE_URL": "postgresql+asyncpg://owner:live@db/production", "ARIA_API_KEY": "live-api-key",
        "OPEN_ROUTER_KEY": "live-provider-key", "LITELLM_MASTER_KEY": "live-master-key",
        "MOLTBOOK_TOKEN": "live-platform-token", "TELEGRAM_BOT_TOKEN": "live-bot-token",
        "SOMETHING_NEW_AND_SECRET": "not-listed-so-not-passed",
    }
    for name, value in secrets.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("PYTHONPATH", "/app")
    skill = PytestSkill(SkillConfig(name="pytest_runner"))
    await skill.initialize()
    proc = AsyncMock()
    proc.communicate.return_value = (b"1 passed", b"")
    proc.returncode = 0
    with patch("asyncio.create_subprocess_exec", return_value=proc) as started:
        await skill.run_tests(path="tests/unit")
    env = started.call_args.kwargs["env"]
    assert set(env) <= set(TEST_ENV_PASSTHROUGH) | {"LITELLM_LOCAL_MODEL_COST_MAP"}
    assert env["LITELLM_LOCAL_MODEL_COST_MAP"] == "True"
    assert env["PYTHONPATH"] == "/app" and "PATH" in env
    assert not set(secrets) & set(env)
    assert not set(secrets.values()) & set(env.values())


@pytest.mark.asyncio
async def test_isolated_suite_runs_each_file_and_accepts_collection_skips(tmp_path):
    root = tmp_path / "tests" / "unit"
    root.mkdir(parents=True)
    (root / "test_pass.py").write_text("def test_pass():\n    assert True\n")
    (root / "test_skip.py").write_text("import pytest\npytest.skip('unavailable', allow_module_level=True)\n")
    (root / "test_skip_case.py").write_text(
        "import pytest\n@pytest.mark.skip(reason='unavailable')\ndef test_skip():\n    pass\n"
    )
    skill = PytestSkill(SkillConfig(name="pytest_runner", config={"working_dir": str(tmp_path)}))
    await skill.initialize()

    result = await skill.run_tests_isolated()

    assert result.success
    assert (result.data["passed"], result.data["skipped"]) == (1, 2)
    assert result.data["files_completed"] == result.data["files_total"] == 3


@pytest.mark.asyncio
async def test_isolated_suite_reports_failure_and_stops_after_killed_process(tmp_path, monkeypatch):
    root = tmp_path / "tests" / "unit"
    root.mkdir(parents=True)
    for name in ("test_a.py", "test_b.py"):
        (root / name).touch()
    skill = PytestSkill(SkillConfig(name="pytest_runner", config={"working_dir": str(tmp_path)}))
    await skill.initialize()
    run = AsyncMock(return_value=SkillResult(
        success=False, error="killed", data={"return_code": -9, "output": ""}
    ))
    monkeypatch.setattr(skill, "run_tests", run)

    result = await skill.run_tests_isolated()

    assert not result.success
    assert result.data["files_completed"] == 1 and result.data["files_total"] == 2
    assert "test_a.py" in result.data["output"]
    run.assert_awaited_once()


@pytest.mark.asyncio
async def test_isolated_suite_stops_on_timeout_and_preserves_earlier_counts(tmp_path, monkeypatch):
    root = tmp_path / "tests" / "unit"
    root.mkdir(parents=True)
    for name in ("test_a.py", "test_b.py", "test_c.py"):
        (root / name).touch()
    skill = PytestSkill(SkillConfig(name="pytest_runner", config={"working_dir": str(tmp_path)}))
    await skill.initialize()
    run = AsyncMock(side_effect=[
        SkillResult(success=True, data={
            "return_code": 0, "passed": 3, "failed": 0, "skipped": 1, "errors": 0,
        }),
        SkillResult(success=False, error="timed out", data={
            "return_code": 1, "timed_out": True, "passed": 0, "failed": 0,
            "skipped": 0, "errors": 0, "output": "", "stderr": "",
        }),
    ])
    monkeypatch.setattr(skill, "run_tests", run)

    result = await skill.run_tests_isolated()

    assert not result.success
    assert result.data["success"] is False
    assert (result.data["passed"], result.data["failed"],
            result.data["skipped"], result.data["errors"]) == (3, 0, 1, 0)
    assert result.data["files_completed"] == 2
    assert result.data["files_total"] == 3
    assert result.data["failed_files"] == ["tests/unit/test_b.py"]
    assert "test_b.py" in result.data["output"]
    assert [call.kwargs["path"] for call in run.await_args_list] == [
        "tests/unit/test_a.py", "tests/unit/test_b.py",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("exit_code", [0, 5])
async def test_isolated_suite_continues_after_collection_skip(tmp_path, monkeypatch, exit_code):
    root = tmp_path / "tests" / "unit"
    root.mkdir(parents=True)
    for name in ("test_a.py", "test_b.py"):
        (root / name).touch()
    skill = PytestSkill(SkillConfig(name="pytest_runner", config={"working_dir": str(tmp_path)}))
    await skill.initialize()
    run = AsyncMock(side_effect=[
        SkillResult(success=False, data={"return_code": exit_code, "skipped": 1}),
        SkillResult(success=True, data={"return_code": 0, "passed": 1}),
    ])
    monkeypatch.setattr(skill, "run_tests", run)

    result = await skill.run_tests_isolated()

    assert result.success
    assert (result.data["passed"], result.data["skipped"]) == (1, 1)
    assert result.data["failed_files"] == []
    assert run.await_count == 2


@pytest.mark.asyncio
async def test_isolated_suite_continues_after_ordinary_failure(tmp_path, monkeypatch):
    root = tmp_path / "tests" / "unit"
    root.mkdir(parents=True)
    for name in ("test_a.py", "test_b.py"):
        (root / name).touch()
    skill = PytestSkill(SkillConfig(name="pytest_runner", config={"working_dir": str(tmp_path)}))
    await skill.initialize()
    run = AsyncMock(side_effect=[
        SkillResult(success=False, error="failed", data={"return_code": 1, "failed": 1}),
        SkillResult(success=True, data={"return_code": 0, "passed": 1}),
    ])
    monkeypatch.setattr(skill, "run_tests", run)

    result = await skill.run_tests_isolated()

    assert not result.success
    assert (result.data["passed"], result.data["failed"]) == (1, 1)
    assert result.data["failed_files"] == ["tests/unit/test_a.py"]
    assert result.data["files_completed"] == 2
    assert run.await_count == 2


def test_the_suite_never_gets_the_database_url_of_its_environment():
    """tests/conftest.py replaces whatever DATABASE_URL the process was started with."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    probe = "import os, tests.conftest; print(os.environ['DATABASE_URL'])"
    env = {name: os.environ[name] for name in ("PATH", "HOME") if name in os.environ}
    env["DATABASE_URL"] = "postgresql+asyncpg://owner:live@db/production"
    out = subprocess.run([sys.executable, "-c", probe], cwd=root, env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-400:]
    assert out.stdout.strip() == "postgresql+asyncpg://test:test@127.0.0.1:1/test"
