"""Start and supervise a local, resource-limited attachment parser."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import signal
import struct
import sys

from aria_engine.chat_attachments import AttachmentError, limits


async def parse(data: bytes, mime: str) -> dict:
    policy = limits()
    header = json.dumps({"mime": mime, "limits": policy}).encode("utf-8")
    environment = {
        "PATH": os.pathsep.join(os.get_exec_path()),
        "PYTHONPATH": os.pathsep.join(sys.path),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "chat_attachment_worker",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, env=environment, start_new_session=True,
    )
    try:
        output, _ = await asyncio.wait_for(
            process.communicate(struct.pack("!I", len(header)) + header + data),
            timeout=policy["parse_timeout_seconds"],
        )
    except (TimeoutError, asyncio.CancelledError) as exc:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        await process.wait()
        if isinstance(exc, asyncio.CancelledError):
            raise
        raise AttachmentError("Attachment parsing timed out.") from exc
    if process.returncode:
        raise AttachmentError("Attachment parsing failed or exceeded its resource limits.")
    try:
        result = json.loads(output)
        if not result["ok"]:
            raise AttachmentError(result["error"])
        return result["attachment"]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise AttachmentError("Attachment parser returned an invalid response.") from exc
