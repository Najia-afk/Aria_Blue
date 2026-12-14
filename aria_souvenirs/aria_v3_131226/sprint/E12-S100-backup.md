# S-100: Stop expiring unverified database backups
**Epic:** E12 - Recovery | **Priority:** P0 | **Points:** 5 | **Phase:** 1

Status: **DONE 2026-12-13 19:10 PST.** Local job and NAS job split; both run unattended through launchd with exit 0.
Final design differs from the draft below in three points (the script is authoritative):
1. NAS job is a separate agent `com.aria.nas-backup` (04:00) started through an SSH login to this Mac, because macOS
   denies launchd-spawned shells access to network volumes (TCC `SystemPolicyNetworkVolumes`, attributed to `/bin/bash`).
2. A verified run gets a `.nas-verified` marker; later runs re-check sizes only (daily job ~10 s instead of ~13 min).
3. Rotation age comes from the run name, not directory mtime (writing the marker changes mtime).
Evidence: launchd run 19:07-19:09 copied and SHA-256-verified `20261213_183410` and `20261213_190325`, unmounted, exit 0,
empty stderr; rerun 19:10 verified 11 runs in 10 s. Restore drills: NAS copy of `20261213_031500` and local `20261213_183410`
restored into a network-less pgvector container (36,784 semantic memories, 1,933 chat messages, 0 invalid indexes).
Not yet observed: the real 03:15/04:00 calendar triggers (first occurrence 2026-12-14).

## Problem
At `7267710`, `scripts/aria_backup.sh:174-181` marks local completion and deletes old runs before line 189 checks NAS enablement. On Dec 13 the 03:15 job exited 0 despite `mkdir` and `umount` reporting `Operation not permitted`. Newest visible remote run before intervention: Sep 26. No evidence that all intervening days can be recovered.

## Root Cause
Lines 225-238 set `NAS_SYNC_FAILED` but only log warnings. Lines 246-253 end with a successful echo. This explains the false green, **not** why the scheduler lacked access. Interactive transfer succeeded on the same mounted share. Check the job's network-volume permission and NAS ACL in the scheduled context, not just a terminal. Do not grant blanket disk access.

## Fix
Exact changed operations below; the complete executable change, including logging, is `git diff 7267710 -- scripts/aria_backup.sh`. Do not apply twice.

`scripts/aria_backup.sh:177-178` BEFORE:
```bash
# Cleanup old backup runs (keep last N days)
find "${BACKUP_ROOT}" -mindepth 1 -maxdepth 1 -type d -name "20*" -mtime +${LOCAL_KEEP_DAYS} -exec rm -rf {} + 2>/dev/null || true
```
AFTER: remove both lines. Move expiration after unmount, inside the enabled branch, lines 262-283:
```bash
    if [ "${NAS_VERIFIED}" != "true" ]; then
        echo "[$(date -Iseconds)] ERROR: NAS delivery or unmount failed; retaining local runs." >&2
        exit 1
    fi
    # Operator releases the hold only after an unattended delivery and restore drill.
    if [ ! -f "${BACKUP_ROOT}/.restore-approved" ]; then
        echo "[$(date -Iseconds)] Retention on hold pending restore approval."
        exit 0
    fi
    for local_run in "${verified_runs[@]}"; do
        [ "${local_run}" != "${RUN_DIR}" ] || continue
        [[ "${local_run##*/}" =~ ^20[0-9]{6}_[0-9]{6}$ ]] || continue
        if [ -n "$(find "${local_run}" -maxdepth 0 -type d -mtime +${LOCAL_KEEP_DAYS} -print)" ]; then
            echo "[$(date -Iseconds)] Expiring NAS-verified local DB run: ${local_run}"
            rm "${local_run}"/{postgres_globals,postgres_all_databases,aria_warehouse,aria_data_schema,aria_engine_schema,litellm_schema}.sql.gz \
                "${local_run}/aria_export.json"
            if [ -f "${local_run}/litellm.sql.gz" ]; then
                rm "${local_run}/litellm.sql.gz"
            fi
            rmdir "${local_run}"
        fi
    done
```

`scripts/aria_backup.sh:227` BEFORE:
```bash
                if rsync -a "${local_run}/" "${NAS_MOUNT_DIR}/${run_timestamp}/"; then
```
AFTER (`226-238`):
```bash
                if [ ! -s "${local_run}/aria_export.json" ]; then
                    echo "[$(date -Iseconds)] WARNING: incomplete run ${run_timestamp}; retained for operator review." >&2
                    continue
                fi
                remote_run="${NAS_MOUNT_DIR}/${run_timestamp}"
                if [ ! -L "${remote_run}" ] &&
                    rsync -rt --ignore-existing "${local_run}/" "${remote_run}/" &&
                    (cd "${local_run}" && shasum -a 256 ./*.sql.gz ./aria_export.json) |
                    (cd "${remote_run}" && shasum -a 256 -c - >/dev/null); then
                    if [ "${local_run}" = "${RUN_DIR}" ]; then
                        NAS_VERIFIED=true
                    fi
                    verified_runs+=("${local_run}")
```
Initialize `NAS_VERIFIED=false` and `verified_runs=()` at 186-187. Clear the flag on any failed run or unmount at 246 and 250. A conflicting remote copy needs explicit operator reconciliation, never automatic overwrite. Local-only mode does not prune. Budget about 1.8 GiB/day while blocked. Only the operator may create `.restore-approved` in the host daily backup root after the gate below; removing that marker reinstates the hold.

## Constraints
| # | Constraint | Applies | Notes |
|---|---|---|---|
| 1 | Layers | No | Host backup utility; no new DB access from skills. |
| 2 | Secrets | Yes | No changes to `.env`, no new credentials. |
| 3 | models.yaml | No | No inference changes. |
| 4 | Docker first | Yes | Offline disposable restore; test macOS-specific delivery with fixtures on host. |
| 5 | Memories only | Yes | Operator copies only; no Aria vault write access. |
| 6 | Immutable soul | Yes | Never edit identity. |

## Dependencies
None. Blocks upgrades, production restore and discretionary cleanup. Host approval required if launchd still cannot write the share.

## Verification
```bash
bash -n scripts/aria_backup.sh && git diff --check
# Expected: exit 0, no output.
python3 -m unittest discover -s tests -p test_backup_delivery.py
# Expected: OK; mount, copy, digest and unmount errors preserve old runs; success expires only the old verified fixture.
```
Operational gate: require a fresh unattended run, successful unmount, matching remote SHA-256 for every source file and an isolated restore. A successful manual copy is not a scheduler test.

## Prompt for Agent
1. Read `scripts/aria_backup.sh:1-60,174-279` and `tests/test_backup_delivery.py:1-60`. Respect all six constraints above.
2. Verify the change against `7267710`. Run both commands above in the project root. Never point the fixture at a real vault.
3. Inspect the next scheduled job's exit status and its dated remote files, not `latest` alone. On failure retain all local runs and escalate the exact operation to the operator.
4. Restore only to a fresh offline disposable instance using the same pgvector image. Compare counts to the export, document snapshot timing differences, never restore over production.
