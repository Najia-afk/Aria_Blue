# aria_skills/sandbox/__init__.py
"""
Sandbox Skill — safe code execution in isolated Docker container.

Provides Aria with the ability to run code, write/read files, and run tests
in an isolated sandbox environment with resource limits.
All sandbox operations are logged via api_client.
"""
import os
import logging
import re
from datetime import datetime, timezone

from aria_skills.base import BaseSkill, SkillConfig, SkillResult, SkillStatus, logged_method
from aria_skills.registry import SkillRegistry

try:
    import httpx
    HAS_HTTPX = True
except ImportError:
    HAS_HTTPX = False

KEY_REFERENCE_RE = re.compile(
    r"(?i)(?:authorization|proxy-authorization|x-api-key|x-operator-key|bearer\s+[A-Za-z0-9_.-]+|"
    r"os\.environ(?:\.get)?\s*\(?\s*[\"'][^\"']*(?:key|token|secret|password)[^\"']*[\"']|"
    r"os\.environ\s*\[\s*[\"'][^\"']*(?:key|token|secret|password)[^\"']*[\"']\s*\]|"
    r"(?:api[_-]?key|access[_-]?token|auth[_-]?token|secret|password)\s*[=:]\s*[\"'][^\"']+[\"'])"
)


@SkillRegistry.register
class SandboxSkill(BaseSkill):
    """
    Executes code in an isolated Docker sandbox.

    The sandbox container (aria-sandbox) runs on aria-net with:
    - No internet access
    - 2 CPU, 2GB RAM limits
    - Python 3.12 + common packages (httpx, pytest, pyyaml)

    Methods:
        run_code(code, timeout) — Execute Python code
        write_file(path, content) — Write file in sandbox
        read_file(path) — Read file from sandbox
        save_file(path, filename, ticket_id) — Copy a file into her files, without its content in the answer
        run_tests(test_path) — Run pytest in sandbox
    """

    def __init__(self, config: SkillConfig):
        super().__init__(config)
        self._client: httpx.AsyncClient | None = None
        self._sandbox_url: str = ""

    @property
    def name(self) -> str:
        return "sandbox"

    @property
    def canonical_name(self) -> str:
        return "aria-sandbox"

    async def initialize(self) -> bool:
        if not HAS_HTTPX:
            self.logger.error("httpx not installed — sandbox unavailable")
            self._status = SkillStatus.UNAVAILABLE
            return False

        self._sandbox_url = self.config.config.get(
            "sandbox_url",
            os.environ.get("SANDBOX_URL", "http://aria-sandbox:9999"),
        )
        self._client = httpx.AsyncClient(
            base_url=self._sandbox_url,
            timeout=120.0,
        )
        self._status = SkillStatus.AVAILABLE
        return True

    async def health_check(self) -> SkillStatus:
        if not self._client:
            return SkillStatus.UNAVAILABLE
        try:
            resp = await self._client.get("/health")
            if resp.status_code == 200:
                self._status = SkillStatus.AVAILABLE
            else:
                self._status = SkillStatus.ERROR
        except Exception:
            self._status = SkillStatus.ERROR
        return self._status

    @staticmethod
    def _sanitize_path(path: str) -> str:
        """S-104: Sanitize file path to prevent code injection."""
        # Remove quotes, semicolons, newlines — prevents breaking out of f-string
        sanitized = path.replace("'", "").replace('"', '').replace(';', '').replace('\n', '').replace('\r', '')
        # Prevent path traversal
        sanitized = sanitized.replace('..', '')
        return sanitized

    @logged_method()
    async def run_code(
        self,
        code: str = "",
        timeout: int = 30,
        input: str = "",
        **kwargs,
    ) -> SkillResult:
        """Execute Python code in the sandbox."""
        if not self._client:
            return SkillResult.fail("Not initialized")

        if not code:
            code = input or kwargs.get("source") or kwargs.get("script") or ""
        if not code:
            return SkillResult.fail("Missing 'code' parameter")

        if KEY_REFERENCE_RE.search(code):
            return SkillResult.fail(
                "Keyed API/provider access is refused in the sandbox; "
                "use Aria API tools and configured server-side credentials"
            )

        try:
            resp = await self._client.post(
                "/exec",
                json={"code": code, "timeout": timeout},
            )
            resp.raise_for_status()
            data = resp.json()

            code_ok = data.get("exit_code", -1) == 0
            # NOTE: "success" here means the sandbox *tool* worked (we got a
            # valid response back), not that the executed code was bug-free.
            # A non-zero exit code is a normal, expected outcome while an
            # agent iterates on code — it must NOT count as a skill/tool
            # failure, or it inflates health-dashboard error rates and trips
            # the per-tool circuit breaker in chat_engine after just 3
            # ordinary debugging attempts. The actual exit_code/stderr is
            # still surfaced in `data`/`error` so the agent can react to it.
            self._log_usage("run_code", True)

            return SkillResult(
                success=True,
                data=data,
                error=data.get("stderr") if not code_ok else None,
            )
        except Exception as e:
            self._log_usage("run_code", False, error=str(e))
            return SkillResult.fail(f"Sandbox execution failed: {e}")

    @logged_method()
    async def write_file(
        self,
        path: str = "",
        content: str = "",
        *,
        file_path: str = "",
        input: str = "",
        **kwargs,
    ) -> SkillResult:
        """Write a file in the sandbox via code execution (S-104: injection-safe)."""
        # Accept both 'path' and 'file_path' — LLMs sometimes hallucinate param names
        path = path or file_path
        if not content:
            content = input or kwargs.get("text") or kwargs.get("data") or ""
        if not path:
            return SkillResult.fail("Missing 'path' parameter")
        if not self._client:
            return SkillResult.fail("Not initialized")

        # S-104: Use base64 encoding to prevent code injection via content/path
        import base64
        encoded_content = base64.b64encode(content.encode()).decode()
        safe_path = self._sanitize_path(path)
        code = (
            f"import pathlib, base64; "
            f"p = pathlib.Path('{safe_path}'); "
            f"p.parent.mkdir(parents=True, exist_ok=True); "
            f"p.write_text(base64.b64decode('{encoded_content}').decode())"
        )

        return self._done(await self.run_code(code, timeout=10), f"{safe_path} was not written")

    @staticmethod
    def _done(result: SkillResult, otherwise: str) -> SkillResult:
        """A file that was not written or read is a failure, whatever the sandbox answered."""
        if result.success and (result.data or {}).get("exit_code") != 0:
            lines = str((result.data or {}).get("stderr") or "").strip().splitlines()
            return SkillResult.fail(f"{otherwise}: {lines[-1] if lines else 'the sandbox gave no reason'}")
        return result

    @logged_method()
    async def read_file(self, path: str = "", *, file_path: str = "") -> SkillResult:
        """Read a file from the sandbox via code execution (S-104: injection-safe)."""
        # Accept both 'path' and 'file_path' — LLMs sometimes hallucinate param names
        path = path or file_path
        if not path:
            return SkillResult.fail("Missing 'path' parameter")
        if not self._client:
            return SkillResult.fail("Not initialized")

        # S-104: Sanitize path to prevent injection
        safe_path = self._sanitize_path(path)
        code = f"import pathlib; print(pathlib.Path('{safe_path}').read_text())"
        result = self._done(await self.run_code(code, timeout=10), f"{safe_path} was not read")

        if result.success and result.data:
            result.data["content"] = result.data.get("stdout", "")

        return result

    @logged_method()
    async def save_file(
        self,
        path: str = "",
        filename: str = "",
        ticket_id: str | None = None,
        category: str = "memory",
        subfolder: str | None = None,
        mode: str | None = None,
        *,
        file_path: str = "",
    ) -> SkillResult:
        """Copy a file of the sandbox, text or picture, into her files. The answer is the receipt of the write, not the content."""
        path = path or file_path
        if not path:
            return SkillResult.fail("Missing 'path' parameter")
        if not self._client:
            return SkillResult.fail("Not initialized")

        from aria_models.workspace import value as workspace_value
        from aria_skills.api_client import get_api_client

        most = workspace_value("artifacts", "encoded_max_bytes")
        # repr() quotes the path, so it stays data and is never code.
        code = (
            "import base64, pathlib\n"
            f"p = pathlib.Path({path!r})\n"
            "size = p.stat().st_size\n"
            f"if size > {most}:\n"
            f"    raise SystemExit(f'the file has {{size}} bytes, at most {most} can be saved')\n"
            "print(base64.b64encode(p.read_bytes()).decode())\n"
        )
        read = self._done(await self.run_code(code, timeout=30), f"{path} was not saved")
        if not read.success:
            return read
        api = await get_api_client()
        return await api.write_artifact(
            content=str((read.data or {}).get("stdout") or "").strip(),
            filename=filename or path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1],
            category=category, subfolder=subfolder, mode=mode, ticket_id=ticket_id, encoding="base64",
        )

    @logged_method()
    async def run_tests(self, test_path: str = "tests/") -> SkillResult:
        """Run pytest in the sandbox."""
        if not self._client:
            return SkillResult.fail("Not initialized")

        # S-104: Sanitize test path
        safe_path = self._sanitize_path(test_path)
        code = (
            f"import subprocess, sys; "
            f"r = subprocess.run([sys.executable, '-m', 'pytest', '{safe_path}', '-v', '--tb=short'], "
            f"capture_output=True, text=True, timeout=60); "
            f"print(r.stdout); print(r.stderr, file=sys.stderr); sys.exit(r.returncode)"
        )

        return await self.run_code(code, timeout=90)

    async def reset(self) -> SkillResult:
        """Reset the sandbox (kill switch — terminate and restart)."""
        if not self._client:
            return SkillResult.fail("Not initialized")

        # Send a cleanup code
        code = (
            "import shutil, os; "
            "[shutil.rmtree(p) if os.path.isdir(p) else os.unlink(p) "
            "for p in (os.path.join('/workspace', n) for n in os.listdir('/workspace'))]; "
            "print('sandbox reset')"
        )
        return await self.run_code(code, timeout=10)
