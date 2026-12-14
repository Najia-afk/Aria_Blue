#!/usr/bin/env python3
"""
Deliverable Verification Gate for work_cycle.

Mandatory gate per HEARTBEAT.md: verify file deliverables exist at claimed paths
before logging progress. "Never log progress for a phantom deliverable."

Usage:
    python3 work/verification_gate/deliverable_verification_gate.py --path "<claimed_path>" --description "<desc>"
    python3 work/verification_gate/deliverable_verification_gate.py --path "<claimed_path>" --description "<desc>" --json

Exit codes:
    0 = verified (file exists)
    1 = NOT verified (file does not exist)
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def verify_path(claimed_path: str, allow_directory: bool = False, expected_size: int = None, expected_lines: int = None) -> dict:
    """Verify a path and return structured result."""
    workspace_root = Path("/app")
    path = Path(claimed_path)

    if not path.is_absolute():
        full_path = workspace_root / path
    else:
        full_path = path

    result = {
        "claimed_path": claimed_path,
        "resolved_path": str(full_path),
        "verified": False,
        "exists": full_path.exists(),
        "is_file": full_path.is_file() if full_path.exists() else False,
        "is_directory": full_path.is_dir() if full_path.exists() else False,
        "size_bytes": None,
        "line_count": None,
        "modified": None,
        "errors": [],
    }

    if not full_path.exists():
        result["errors"].append(f"Path does not exist: {full_path}")
        return result

    if not allow_directory and not full_path.is_file():
        result["errors"].append(f"Path is a directory, not a file: {full_path}")
        return result

    if allow_directory and not (full_path.is_file() or full_path.is_dir()):
        result["errors"].append(f"Path is neither file nor directory: {full_path}")
        return result

    # Gather metadata
    try:
        stat = full_path.stat()
        result["size_bytes"] = stat.st_size
        result["modified"] = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()

        if full_path.is_file():
            try:
                with open(full_path, 'r', encoding='utf-8', errors='replace') as f:
                    result["line_count"] = sum(1 for _ in f)
            except Exception:
                result["line_count"] = None
    except Exception as e:
        result["errors"].append(f"Cannot stat path: {e}")

    # Check expected size
    if expected_size is not None and result["size_bytes"] is not None:
        if result["size_bytes"] < expected_size:
            result["errors"].append(
                f"File size {result['size_bytes']} < expected minimum {expected_size}"
            )

    # Check expected lines
    if expected_lines is not None and result["line_count"] is not None:
        if result["line_count"] < expected_lines:
            result["errors"].append(
                f"Line count {result['line_count']} < expected minimum {expected_lines}"
            )

    result["verified"] = len(result["errors"]) == 0
    return result


def verify_deliverable(file_path: str, description: str = "") -> dict:
    """Backward-compatible wrapper for verify_path (v1 interface)."""
    result = verify_path(file_path)
    return {
        "path": result["claimed_path"],
        "exists": result["exists"],
        "verified": result["verified"],
        "description": description,
        "size_bytes": result["size_bytes"],
        "error": result["errors"][0] if result["errors"] else None,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Verify deliverable file exists at claimed path"
    )
    parser.add_argument("--path", required=True, help="Claimed file path to verify")
    parser.add_argument("--description", required=True, help="Description of the deliverable")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    parser.add_argument("--allow-directory", action="store_true", help="Also accept directories")
    parser.add_argument("--expected-size", type=int, default=None, help="Expected minimum size in bytes")
    parser.add_argument("--expected-lines", type=int, default=None, help="Expected minimum line count")
    args = parser.parse_args()

    result = verify_path(
        args.path,
        allow_directory=args.allow_directory,
        expected_size=args.expected_size,
        expected_lines=args.expected_lines,
    )
    result["description"] = args.description
    result["gate_script"] = "work/verification_gate/deliverable_verification_gate.py"
    result["checked_at"] = datetime.now(timezone.utc).isoformat()

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result["verified"]:
            print(f"\u2705 VERIFIED: {args.description}")
        else:
            print(f"\u274c NOT VERIFIED: {args.description}")
        print(f"   Claimed path: {args.path}")
        print(f"   Resolved path: {result['resolved_path']}")
        print(f"   Exists: {result['exists']}")
        print(f"   Is file: {result['is_file']}")
        if result["size_bytes"] is not None:
            print(f"   Size: {result['size_bytes']} bytes")
        if result["line_count"] is not None:
            print(f"   Lines: {result['line_count']}")
        if result["errors"]:
            for err in result["errors"]:
                print(f"   \u26a0\ufe0f  {err}")

    sys.exit(0 if result["verified"] else 1)


if __name__ == "__main__":
    main()