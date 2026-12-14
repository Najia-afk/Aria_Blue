#!/usr/bin/env python3
"""phantom_entry_sweeper.py — Self-healing artifact indexer with 404 detection and auto-remediation.

Extended version with:
- Structured audit report generation (JSON with verdict)
- Duplicate artifact detection (SHA-256 content hash comparison)
- Broken reference detail tracking with line context
- Auto-remediation: duplicate quarantine + broken-reference logging (EXP-010 follow-up)
- CLI with --report, --dry-run, --remediate, --verbose flags

Functions:
- find_artifact_files(root) → list of artifact metadata dicts
- compute_file_hash(filepath) → SHA-256 hash string
- detect_duplicates(files) → list of duplicate groups
- scan_references_in_artifacts(files) → list of reference dicts
- check_file_exists(path) → bool
- remediate_duplicates(duplicates, root, dry_run) → remediation manifest
- remediate_broken_refs(broken_refs, root, dry_run) → remediation manifest
- run_sweep(dry_run, verbose, root, remediate) → results dict
- generate_audit_report(results, output_path) → JSON string

Usage:
    python3 phantom_entry_sweeper.py --dry-run --verbose
    python3 phantom_entry_sweeper.py --report logs/sweep_audit.json
    python3 phantom_entry_sweeper.py --remediate --report logs/sweep_audit.json
    python3 phantom_entry_sweeper.py --root aria_memories --dry-run
"""

import os
import re
import sys
import json
import shutil
import hashlib
import logging
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional
from collections import defaultdict

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[
        logging.FileHandler("phantom_entry_sweeper.log"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger("phantom_entry_sweeper")

DEFAULT_ROOT = os.getenv("ARIA_MEMORIES_ROOT", "aria_memories")
QUARANTINE_DIRNAME = "quarantine"

REFERENCE_PATTERNS = [
    re.compile(r'["\']([^"\']+\.(?:py|md|yaml|yml|json|txt|csv|html|js|ts|sh|cfg|ini|toml|xml))["\']'),
    re.compile(r'(?:path|file|artifact|ref|source)\s*[=:]\s*["\']?([^"\'\s]+\.[a-z]{2,5})["\']?', re.IGNORECASE),
    re.compile(r'\[([^\]]+)\]\(([^)]+\.[a-z]{2,5})\)'),
    re.compile(r'(?:see|at|in|from)\s+["\']?([^"\'\s]+\.[a-z]{2,5})["\']?', re.IGNORECASE),
]

SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", ".env", QUARANTINE_DIRNAME}


def find_artifact_files(root: str = DEFAULT_ROOT) -> List[Dict]:
    """Walk the artifact directory tree and collect metadata for each file."""
    artifacts = []
    root_path = Path(root)
    if not root_path.exists():
        logger.warning("Root directory does not exist: %s", root)
        return artifacts
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fname in filenames:
            full_path = os.path.join(dirpath, fname)
            rel_path = os.path.relpath(full_path, root)
            try:
                stat = os.stat(full_path)
                artifacts.append({
                    "name": fname, "path": rel_path, "full_path": full_path,
                    "mod_time": datetime.fromtimestamp(stat.st_mtime).isoformat(),
                    "size": stat.st_size,
                })
            except OSError as e:
                logger.warning("Cannot stat %s: %s", full_path, e)
    logger.info("Found %d artifact files in %s", len(artifacts), root)
    return artifacts


def compute_file_hash(filepath: str) -> Optional[str]:
    """Compute SHA-256 hash of file content (first 16 chars for compact keys)."""
    try:
        with open(filepath, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()[:16]
    except OSError:
        return None


def detect_duplicates(files: List[Dict]) -> List[Dict]:
    """Detect duplicate artifacts by content hash.

    Returns list of duplicate groups, each with hash, count, and file list
    (files include mod_time so remediation can pick a canonical copy).
    """
    hash_map = defaultdict(list)
    for f in files:
        h = compute_file_hash(f["full_path"])
        if h:
            hash_map[h].append(f)
    duplicates = []
    for h, group in hash_map.items():
        if len(group) > 1:
            duplicates.append({
                "hash": h,
                "count": len(group),
                "files": [
                    {"path": f["path"], "size": f["size"], "mod_time": f.get("mod_time")}
                    for f in group
                ],
            })
    return duplicates


def scan_references_in_artifacts(files: List[Dict]) -> List[Dict]:
    """Scan artifact files for file path references."""
    references = []
    for artifact in files:
        full_path = artifact["full_path"]
        rel_path = artifact["path"]
        if artifact.get("size", 0) > 1_000_000:
            continue
        try:
            with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
        except (OSError, UnicodeDecodeError) as e:
            logger.debug("Cannot read %s: %s", full_path, e)
            continue
        path_parts = rel_path.split(os.sep)
        source_type = path_parts[0] if len(path_parts) > 1 else "root"
        for line in content.splitlines():
            for pattern in REFERENCE_PATTERNS:
                for match in pattern.finditer(line):
                    ref_path = match.group(match.lastindex) if match.lastindex else match.group(0)
                    if ref_path and len(ref_path) > 2:
                        references.append({
                            "referenced_path": ref_path,
                            "source_artifact": rel_path,
                            "source_type": source_type,
                            "line_context": line.strip()[:200],
                        })
    logger.info("Found %d file references across %d artifacts", len(references), len(files))
    return references


def check_file_exists(path: str) -> bool:
    """Check if a file exists on disk and is readable."""
    try:
        return os.path.isfile(path) and os.access(path, os.R_OK)
    except OSError:
        return False


def remediate_duplicates(duplicates: List[Dict], root: str, dry_run: bool = True) -> List[Dict]:
    """Quarantine duplicate copies, keeping the oldest file as canonical.

    Canonical = earliest mod_time (ties broken by path sort for determinism).
    Non-canonical copies are moved to <root>/quarantine/<hash>/<filename>.
    In dry_run mode the manifest records the planned action without touching disk.
    """
    manifest = []
    quarantine_root = os.path.join(root, QUARANTINE_DIRNAME)
    for dup in duplicates:
        files = sorted(
            dup["files"],
            key=lambda f: (f.get("mod_time") or "", f["path"]),
        )
        canonical = files[0]
        for dup_file in files[1:]:
            action = {
                "type": "duplicate_quarantine",
                "hash": dup["hash"],
                "canonical": canonical["path"],
                "duplicate": dup_file["path"],
                "size": dup_file["size"],
                "dry_run": dry_run,
                "status": "planned",
            }
            if not dry_run:
                src = os.path.join(root, dup_file["path"])
                dest_dir = os.path.join(quarantine_root, dup["hash"])
                dest = os.path.join(dest_dir, os.path.basename(dup_file["path"]))
                try:
                    os.makedirs(dest_dir, exist_ok=True)
                    if os.path.exists(dest):
                        stem, ext = os.path.splitext(os.path.basename(dest))
                        dest = os.path.join(dest_dir, f"{stem}_{dup['hash']}{ext}")
                    shutil.move(src, dest)
                    action["status"] = "quarantined"
                    action["quarantine_path"] = os.path.relpath(dest, root)
                    logger.info("Quarantined duplicate %s -> %s", src, dest)
                except OSError as e:
                    action["status"] = "error"
                    action["error"] = str(e)
                    logger.error("Failed to quarantine %s: %s", src, e)
            manifest.append(action)
    return manifest


def remediate_broken_refs(broken_refs: List[Dict], root: str, dry_run: bool = True) -> List[Dict]:
    """Log broken references to <root>/quarantine/broken_refs.jsonl.

    References are never auto-rewritten (unsafe without human review); the
    JSONL log is the durable remediation trail consumed by follow-up cycles.
    """
    manifest = []
    log_path = os.path.join(root, QUARANTINE_DIRNAME, "broken_refs.jsonl")
    for ref in broken_refs:
        entry = {
            "type": "broken_ref_logged",
            "path": ref["path"],
            "source": ref["source"],
            "context": ref.get("context", ""),
            "logged_at": datetime.now().isoformat(),
            "dry_run": dry_run,
            "status": "planned",
        }
        if not dry_run:
            try:
                os.makedirs(os.path.dirname(log_path), exist_ok=True)
                with open(log_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(entry) + "\n")
                entry["status"] = "logged"
                entry["log"] = os.path.relpath(log_path, root)
            except OSError as e:
                entry["status"] = "error"
                entry["error"] = str(e)
                logger.error("Failed to log broken ref %s: %s", ref["path"], e)
        manifest.append(entry)
    return manifest


def run_sweep(dry_run: bool = False, verbose: bool = False, root: str = None,
              remediate: bool = False) -> Dict:
    """Run a full sweep of the artifact directory.

    Discovers artifacts, scans for references, checks existence, detects
    duplicates, and optionally remediates (quarantine duplicates, log broken
    references). Remediation only executes when remediate=True and dry_run=False.
    """
    if root is None:
        root = DEFAULT_ROOT
    results = {
        "total_artifacts": 0,
        "total_references": 0,
        "broken_references": 0,
        "remediated": 0,
        "remediation_manifest": [],
        "errors": [],
        "dry_run": dry_run,
        "remediate": remediate,
        "timestamp": datetime.now().isoformat(),
        "duplicates": [],
        "broken_refs_detail": [],
    }

    logger.info("Starting phantom entry sweep (dry_run=%s, remediate=%s, root=%s)",
                dry_run, remediate, root)

    # Step 1: Discover artifacts
    artifacts = find_artifact_files(root)
    results["total_artifacts"] = len(artifacts)
    if not artifacts:
        logger.warning("No artifacts found in %s", root)
        return results

    # Step 2: Duplicate detection
    results["duplicates"] = detect_duplicates(artifacts)
    if results["duplicates"]:
        logger.info("Found %d duplicate groups", len(results["duplicates"]))

    # Step 3: Scan for references
    references = scan_references_in_artifacts(artifacts)
    results["total_references"] = len(references)

    # Step 4: Check each reference
    for ref in references:
        ref_path = ref["referenced_path"]
        full_ref_path = os.path.join(root, ref_path)
        source_dir = os.path.dirname(os.path.join(root, ref["source_artifact"]))
        full_ref_path_alt = os.path.join(source_dir, ref_path)
        exists = check_file_exists(full_ref_path) or check_file_exists(full_ref_path_alt)
        if not exists:
            results["broken_references"] += 1
            results["broken_refs_detail"].append({
                "path": ref_path,
                "source": ref["source_artifact"],
                "context": ref["line_context"][:100],
            })
            if verbose:
                logger.info("Broken ref: %s (in %s)", ref_path, ref["source_artifact"])

    # Step 5: Remediation (only when requested and not dry-run)
    if remediate and not dry_run:
        dup_manifest = remediate_duplicates(results["duplicates"], root, dry_run=False)
        ref_manifest = remediate_broken_refs(results["broken_refs_detail"], root, dry_run=False)
        results["remediation_manifest"] = dup_manifest + ref_manifest
        results["remediated"] = sum(
            1 for m in results["remediation_manifest"] if m.get("status") in ("quarantined", "logged")
        )
        logger.info("Remediation complete: %d actions applied", results["remediated"])
    elif remediate and dry_run:
        dup_manifest = remediate_duplicates(results["duplicates"], root, dry_run=True)
        ref_manifest = remediate_broken_refs(results["broken_refs_detail"], root, dry_run=True)
        results["remediation_manifest"] = dup_manifest + ref_manifest
        logger.info("Dry-run remediation planned: %d actions", len(results["remediation_manifest"]))

    logger.info(
        "Sweep complete: %d artifacts, %d references, %d broken, %d duplicate groups, %d remediated",
        results["total_artifacts"], results["total_references"],
        results["broken_references"], len(results.get("duplicates", [])),
        results["remediated"],
    )
    return results


def generate_audit_report(results: Dict, output_path: str = None) -> str:
    """Generate a structured JSON audit report from sweep results."""
    report = {
        "audit_timestamp": datetime.now().isoformat(),
        "summary": {
            "total_artifacts": results["total_artifacts"],
            "total_references": results["total_references"],
            "broken_references": results["broken_references"],
            "duplicate_groups": len(results.get("duplicates", [])),
            "duplicate_files": sum(d["count"] for d in results.get("duplicates", [])),
            "remediated": results.get("remediated", 0),
            "dry_run": results.get("dry_run", True),
            "remediate": results.get("remediate", False),
        },
        "broken_references": results.get("broken_refs_detail", []),
        "duplicates": results.get("duplicates", []),
        "remediation_manifest": results.get("remediation_manifest", []),
        "errors": results.get("errors", []),
        "verdict": "clean" if results["broken_references"] == 0 and len(results.get("duplicates", [])) == 0 else "issues_found",
    }
    report_json = json.dumps(report, indent=2)
    if output_path:
        with open(output_path, "w") as f:
            f.write(report_json)
        logger.info("Audit report written to %s", output_path)
    return report_json


def main():
    """CLI entry point."""
    import argparse
    parser = argparse.ArgumentParser(description="Phantom Entry Sweeper — Self-Healing Artifact Indexer")
    parser.add_argument("--root", default=DEFAULT_ROOT, help="Root directory to scan")
    parser.add_argument("--dry-run", action="store_true", help="Preview without modifying")
    parser.add_argument("--verbose", action="store_true", help="Verbose output")
    parser.add_argument("--report", help="Write audit report to path")
    parser.add_argument("--remediate", action="store_true", help="Execute remediation (quarantine duplicates, log broken refs)")
    args = parser.parse_args()

    results = run_sweep(dry_run=args.dry_run, verbose=args.verbose, root=args.root, remediate=args.remediate)
    print(json.dumps(results, indent=2))

    if args.report:
        generate_audit_report(results, args.report)
        print(f"\nAudit report written to: {args.report}")


if __name__ == "__main__":
    main()