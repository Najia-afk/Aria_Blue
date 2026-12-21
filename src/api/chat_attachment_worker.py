"""Isolated local parser worker. The protocol is a JSON header and raw file on stdin."""
from __future__ import annotations

import dataclasses
import json
import resource
import struct
import sys


def main() -> None:
    size = struct.unpack("!I", sys.stdin.buffer.read(4))[0]
    header = json.loads(sys.stdin.buffer.read(size))
    policy = header["limits"]
    # macOS does not support RLIMIT_AS; the production Linux API image does.
    if sys.platform != "darwin":
        resource.setrlimit(resource.RLIMIT_AS, (policy["parse_memory_bytes"], policy["parse_memory_bytes"]))
    resource.setrlimit(resource.RLIMIT_CPU, (policy["parse_cpu_seconds"], policy["parse_cpu_seconds"]))
    from chat_attachment_parser import AttachmentError, parse_attachment

    try:
        parsed = parse_attachment(sys.stdin.buffer.read(policy["max_file_bytes"] + 1), header["mime"], policy)
        result = {"ok": True, "attachment": dataclasses.asdict(parsed)}
    except AttachmentError as exc:
        result = {"ok": False, "error": str(exc)}
    sys.stdout.write(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
