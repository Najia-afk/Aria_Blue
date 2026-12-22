"""A sandbox file that was not written or read is a failure."""
import asyncio

import pytest

from aria_skills.base import SkillConfig, SkillResult
from aria_skills.sandbox import SandboxSkill


@pytest.mark.parametrize("call", [lambda s: s.write_file("a.txt", "x"), lambda s: s.read_file("a.txt")])
@pytest.mark.parametrize("exit_code", [0, 1])
def test_the_answer_follows_what_happened_to_the_file(monkeypatch, call, exit_code):
    skill = SandboxSkill(SkillConfig(name="sandbox"))
    skill._client = object()

    async def run_code(code, timeout=30):
        return SkillResult.ok({"stdout": "x", "stderr": "" if exit_code == 0 else "Traceback\nOSError: Read-only file system", "exit_code": exit_code})

    monkeypatch.setattr(skill, "run_code", run_code)
    result = asyncio.run(call(skill))
    assert result.success is (exit_code == 0)
    assert exit_code == 0 or "Read-only file system" in result.error
