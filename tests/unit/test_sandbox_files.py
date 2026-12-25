"""A sandbox file that was not written or read is a failure."""
import asyncio
import base64
import contextlib
import io

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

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


PNG = b"\x89PNG\r\n\x1a\n\x00\xff\xfe"


@pytest.fixture
def saved(monkeypatch, tmp_path):
    """The skill with a sandbox that runs its code here, and an API that keeps the files in tmp_path/mem."""
    import aria_skills.api_client as api_client
    from routers import artifacts

    storage = tmp_path / "mem"
    storage.mkdir()
    monkeypatch.setattr(artifacts, "ARIA_MEMORIES_PATH", storage)
    app = FastAPI()
    app.include_router(artifacts.router)
    http = TestClient(app)

    class Api(api_client.AriaAPIClient):
        async def _request_with_retry(self, method, path, **kwargs):
            answer = http.request(method, path, **kwargs)
            answer.raise_for_status()
            return answer

    async def get_api_client():
        return Api(SkillConfig(name="api_client"))

    async def run_code(code, timeout=30):
        out, err, status = io.StringIO(), "", 0
        try:
            with contextlib.redirect_stdout(out):
                exec(compile(code, "<sandbox>", "exec"), {})
        except (Exception, SystemExit) as exc:
            err, status = str(exc), 1
        return SkillResult.ok({"stdout": out.getvalue(), "stderr": err, "exit_code": status})

    monkeypatch.setattr(api_client, "get_api_client", get_api_client)
    skill = SandboxSkill(SkillConfig(name="sandbox"))
    skill._client = object()
    monkeypatch.setattr(skill, "run_code", run_code)
    return lambda *args, **kwargs: asyncio.run(skill.save_file(*args, **kwargs)), storage


@pytest.mark.parametrize("name, data", [
    ("chart.png", PNG), ("it's a \"chart\".svg", "<svg>Zürich 🍫</svg>\r\n".encode()), ("empty.txt", b"")])
def test_a_file_of_the_sandbox_is_kept_byte_for_byte_and_its_content_is_not_answered(saved, tmp_path, name, data):
    save, storage = saved
    (tmp_path / name).write_bytes(data)
    result = save(str(tmp_path / name), category="research")
    assert result.success, result.error
    assert (storage / "research" / name).read_bytes() == data
    assert result.data["path"] == f"research/{name}" and result.data["size"] == len(data)
    assert base64.b64encode(data).decode() not in str(result.data) or not data


def test_a_file_that_cannot_be_kept_is_a_failure_that_says_why(saved, tmp_path, monkeypatch):
    from aria_models import workspace

    save, storage = saved
    assert "was not saved" in save(str(tmp_path / "none.svg")).error
    (tmp_path / "chart.png").write_bytes(PNG)
    assert "cannot be appended" in save(str(tmp_path / "chart.png"), mode="append").error
    assert not save(str(tmp_path / "chart.png"), filename="../../out.png").success
    value = workspace.value
    monkeypatch.setattr(workspace, "value", lambda *keys: 5 if keys == ("artifacts", "encoded_max_bytes") else value(*keys))
    assert f"{len(PNG)} bytes, at most 5" in save(str(tmp_path / "chart.png")).error
    assert not [p for p in storage.rglob("*") if p.is_file()] and not (tmp_path / "out.png").exists()
