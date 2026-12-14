#!/usr/bin/env python3
"""
artifact_audit.py — Weekly drift detection for aria_memories/

Flags three classes of filesystem drift:
  (a) Case-duplicate directories (e.g. logs/exp025c vs logs/EXP-025c)
  (b) Same-name-different-content pairs across the tree
  (c) Orphaned nested directories (dirs with no files, or dirs nested >3 deep)

Usage:
  python3 work/artifact_audit.py [--root aria_memories] [--output deep/artifact_audit_report.json]

Output: JSON report with findings list, severity counts, and recommendations.
Exit code: 0 (clean) or 1 (drift found).
"""

import argparse
import hashlib
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

# ── Configuration ──────────────────────────────────────────────────────────

DEFAULT_ROOT = "aria_memories"
DEFAULT_OUTPUT = "deep/artifact_audit_report.json"
MAX_NESTING_DEPTH = 3  # dirs deeper than this are "orphaned nested"
CASE_DUPLICATE_THRESHOLD = 0.85  # similarity for case-insensitive name matching

# ── Helpers ────────────────────────────────────────────────────────────────

def file_hash(path: Path) -> str:
    """Return SHA-256 hex digest of file contents."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def scan_tree(root: Path) -> dict:
    """
    Walk the tree and collect:
      - all_files: list of (relative_path, absolute_path, size, hash)
      - all_dirs: list of (relative_path, depth, file_count)
      - name_index: dict mapping lowercase filename -> list of relative paths
      - dir_name_index: dict mapping lowercase dirname -> list of relative paths
    """
    all_files = []
    all_dirs = []
    name_index = defaultdict(list)
    dir_name_index = defaultdict(list)

    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = os.path.relpath(dirpath, root)
        depth = 0 if rel_dir == "." else rel_dir.count(os.sep) + 1

        # Skip hidden dirs
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]

        file_count = len(filenames)
        all_dirs.append({
            "path": rel_dir,
            "depth": depth,
            "file_count": file_count,
            "abs_path": dirpath,
        })

        # Index directory names (case-insensitive)
        dir_name = os.path.basename(dirpath)
        if dir_name:
            dir_name_index[dir_name.lower()].append(rel_dir)

        for fname in filenames:
            if fname.startswith("."):
                continue
            fpath = os.path.join(dirpath, fname)
            rel_path = os.path.relpath(fpath, root)
            try:
                size = os.path.getsize(fpath)
                fhash = file_hash(Path(fpath))
            except (OSError, PermissionError):
                size = 0
                fhash = "ERROR"
            all_files.append({
                "path": rel_path,
                "abs_path": fpath,
                "size": size,
                "hash": fhash,
            })
            name_index[fname.lower()].append(rel_path)

    return {
        "all_files": all_files,
        "all_dirs": all_dirs,
        "name_index": dict(name_index),
        "dir_name_index": dict(dir_name_index),
    }


# ── Detection functions ────────────────────────────────────────────────────

def detect_case_duplicate_dirs(tree: dict) -> list:
    """
    (a) Flag directories whose names differ only by case.
    e.g. logs/exp025c vs logs/EXP-025c
    """
    findings = []
    dir_name_index = tree["dir_name_index"]

    for lower_name, paths in dir_name_index.items():
        if len(paths) > 1:
            # Check if the actual names differ (not just same dir listed twice)
            actual_names = set()
            for p in paths:
                actual_names.add(os.path.basename(p))
            if len(actual_names) > 1:
                findings.append({
                    "type": "case_duplicate_dir",
                    "severity": "medium",
                    "detail": f"Directories with case-variant names: {actual_names}",
                    "paths": paths,
                    "recommendation": "Consolidate to a single canonical case convention",
                })
    return findings


def detect_same_name_diff_content(tree: dict) -> list:
    """
    (b) Flag files with the same name but different content hashes.
    """
    findings = []
    name_index = tree["name_index"]

    for fname, paths in name_index.items():
        if len(paths) > 1:
            # Group by hash
            hash_groups = defaultdict(list)
            for p in paths:
                # Find the file entry
                for f in tree["all_files"]:
                    if f["path"] == p:
                        hash_groups[f["hash"]].append(p)
                        break

            if len(hash_groups) > 1:
                findings.append({
                    "type": "same_name_diff_content",
                    "severity": "low",
                    "detail": f"File '{fname}' exists in {len(paths)} locations with {len(hash_groups)} distinct contents",
                    "paths": paths,
                    "hash_count": len(hash_groups),
                    "recommendation": "Review if these are intentional copies or drift",
                })
    return findings


def detect_orphaned_nested_dirs(tree: dict) -> list:
    """
    (c) Flag directories that are:
      - Empty (no files, no subdirs with files)
      - Nested deeper than MAX_NESTING_DEPTH
    """
    findings = []
    all_dirs = tree["all_dirs"]

    for d in all_dirs:
        # Empty directory
        if d["file_count"] == 0:
            # Check if it has subdirs with files
            has_files_in_subtree = any(
                f["path"].startswith(d["path"] + os.sep) if d["path"] != "." else True
                for f in tree["all_files"]
            )
            if not has_files_in_subtree:
                findings.append({
                    "type": "orphaned_empty_dir",
                    "severity": "low",
                    "detail": f"Empty directory: {d['path']}",
                    "paths": [d["path"]],
                    "recommendation": "Remove if no longer needed",
                })

        # Too deep
        if d["depth"] > MAX_NESTING_DEPTH:
            findings.append({
                "type": "deeply_nested_dir",
                "severity": "medium",
                "detail": f"Directory nested {d['depth']} levels deep (max {MAX_NESTING_DEPTH}): {d['path']}",
                "paths": [d["path"]],
                "recommendation": "Flatten directory structure if possible",
            })

    return findings


# ── Main ───────────────────────────────────────────────────────────────────

def run_audit(root: str = DEFAULT_ROOT) -> dict:
    """Run all drift detection checks and return a report dict."""
    root_path = Path(root)
    if not root_path.exists():
        return {
            "error": f"Root path does not exist: {root}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    tree = scan_tree(root_path)

    findings = []
    findings.extend(detect_case_duplicate_dirs(tree))
    findings.extend(detect_same_name_diff_content(tree))
    findings.extend(detect_orphaned_nested_dirs(tree))

    # Severity counts
    severity_counts = defaultdict(int)
    for f in findings:
        severity_counts[f["severity"]] += 1

    # Category summary
    category_counts = defaultdict(int)
    for f in tree["all_dirs"]:
        top = f["path"].split(os.sep)[0] if f["path"] != "." else "root"
        category_counts[top] += f["file_count"]

    report = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "root": str(root_path),
        "total_files": len(tree["all_files"]),
        "total_dirs": len(tree["all_dirs"]),
        "findings_count": len(findings),
        "severity_counts": dict(severity_counts),
        "category_file_counts": dict(category_counts),
        "findings": findings,
    }
    return report


def main():
    parser = argparse.ArgumentParser(description="Artifact drift detection for aria_memories/")
    parser.add_argument("--root", default=DEFAULT_ROOT, help=f"Root directory (default: {DEFAULT_ROOT})")
    parser.add_argument("--output", default=DEFAULT_OUTPUT, help=f"Output report path (default: {DEFAULT_OUTPUT})")
    args = parser.parse_args()

    report = run_audit(args.root)

    # Write report
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(report, f, indent=2)

    # Print summary
    print(f"Artifact Audit Report — {report['timestamp']}")
    print(f"  Root: {report['root']}")
    print(f"  Files scanned: {report.get('total_files', 0)}")
    print(f"  Dirs scanned: {report.get('total_dirs', 0)}")
    print(f"  Findings: {report.get('findings_count', 0)}")
    for sev, count in report.get("severity_counts", {}).items():
        print(f"    {sev}: {count}")
    print(f"  Report written to: {output_path}")

    # Exit 1 if drift found
    sys.exit(1 if report.get("findings_count", 0) > 0 else 0)


if __name__ == "__main__":
    main()