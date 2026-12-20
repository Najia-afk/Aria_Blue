#!/bin/bash
# Aria backup rotation (U-7): copy completed snapshots to a destination and remove old ones.
# It runs after scripts/aria_backup.sh (the local snapshot) and needs no NAS.
#
# Settings, read from stacks/brain/.env like aria_backup.sh:
#   BACKUP_DEST_DIR         a directory on any mounted path; empty = no copy
#   KEEP_DAYS               days a local snapshot is kept (default 7). With a destination only
#                           snapshots verified there are removed. The newest one always stays.
#   BACKUP_DEST_KEEP_DAYS   days a copy stays at the destination; empty = it is never removed
#   VAULT_DIR               where aria_backup.sh writes (default ~/aria_vault)
#
# --dry-run prints what would be copied and removed, and changes nothing.
# Where the NAS job is enabled (NAS_BACKUP_ENABLED=true), `aria_backup.sh --nas-only` delivers
# and rotates: this script refuses, so the two never remove each other's snapshots.

set -euo pipefail
umask 077

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ARIA_DIR="$(dirname "$SCRIPT_DIR")"
DRY_RUN=false
case "${1:-}" in
    "") ;;
    --dry-run) DRY_RUN=true ;;
    *) echo "Usage: aria_backup_rotate.sh [--dry-run]" >&2; exit 2 ;;
esac

ENV_FILE="${ARIA_DIR}/stacks/brain/.env"
if [ -f "${ENV_FILE}" ]; then
    while IFS='=' read -r key value; do
        [ -n "$key" ] || continue
        value="${value%\"}"
        export "$key=${value#\"}"
    done < <(grep -E "^(KEEP_DAYS|BACKUP_DEST_DIR|BACKUP_DEST_KEEP_DAYS|NAS_BACKUP_ENABLED|VAULT_DIR)=" "${ENV_FILE}" | sed 's/\r$//')
fi

VAULT_DIR="${VAULT_DIR:-${HOME}/aria_vault}"
BACKUP_ROOT="${VAULT_DIR}/backups/postgres_daily"
DEST="${BACKUP_DEST_DIR:-}"
DEST_KEEP_DAYS="${BACKUP_DEST_KEEP_DAYS:-}"

WORKSPACE_CONFIG="${ARIA_DIR}/aria_models/workspace.yaml"
retention_value() {
    python3 - "$WORKSPACE_CONFIG" "$1" <<'PY'
import sys
import yaml
path, dotted = sys.argv[1:3]
try:
    catalog = yaml.safe_load(open(path, encoding="utf-8")) or {}
    value = catalog
    for key in dotted.split("."):
        value = value[key]
    print(value)
except Exception:
    raise SystemExit(1)
PY
}
if [ -z "${KEEP_DAYS:-}" ]; then
    KEEP_DAYS="$(retention_value "retention.backups.local_keep_days" 2>/dev/null || echo 7)"
fi
if [ -z "${DEST_KEEP_DAYS:-}" ]; then
    DEST_KEEP_DAYS="$(retention_value "retention.backups.destination_keep_days" 2>/dev/null || echo 30)"
fi
RUN_NAME='^20[0-9]{6}_[0-9]{6}$'
FAILED=false

say() { echo "[$(date -Iseconds)] $*"; }

for days in "${KEEP_DAYS}" "${DEST_KEEP_DAYS:-1}"; do
    if ! [[ "$days" =~ ^[1-9][0-9]*$ ]]; then
        echo "KEEP_DAYS and BACKUP_DEST_KEEP_DAYS are whole days, 1 or more; nothing done." >&2
        exit 2
    fi
done
if [ "${NAS_BACKUP_ENABLED:-false}" = "true" ]; then
    echo "NAS_BACKUP_ENABLED=true: aria_backup.sh --nas-only delivers and rotates here; nothing done." >&2
    exit 1
fi
LATEST=$(readlink "${BACKUP_ROOT}/latest" 2>/dev/null) || {
    echo "No completed local backup under ${BACKUP_ROOT}; nothing done." >&2
    exit 1
}
if [ -n "${DEST}" ] && [ ! -d "${DEST}" ]; then
    echo "BACKUP_DEST_DIR is not a directory (not mounted?); nothing copied, nothing removed." >&2
    exit 1
fi
if command -v shasum >/dev/null 2>&1; then SHA="shasum -a 256"; else SHA="sha256sum"; fi

# The first run name that is young enough to stay. The age comes from the name, as in aria_backup.sh.
cutoff() { echo "$(date -v-"$1"d +%Y%m%d 2>/dev/null || date -d "$1 days ago" +%Y%m%d)_000000"; }

# A snapshot directory by its name: no link, no other folder.
is_run() { [ -d "$1" ] && [ ! -L "$1" ] && [[ "${1##*/}" =~ $RUN_NAME ]]; }

# Cheap re-check of a copy that was verified before, so its marker is not trusted blindly:
# the same files with the same sizes. A copy that fails it is made and compared again.
same_sizes() {
    local f
    for f in "$1"/*; do
        [ -f "$f" ] || continue
        [ "$(wc -c < "$f")" = "$(wc -c < "$2/${f##*/}" 2>/dev/null)" ] || return 1
    done
}

# Copy every completed run the destination does not hold yet, and compare SHA-256.
deliver() {
    local run name
    for run in "${BACKUP_ROOT}"/20??????_??????; do
        is_run "$run" || continue
        name="${run##*/}"
        [[ "$name" > "${LATEST##*/}" ]] && continue
        if [ ! -s "${run}/aria_export.json" ]; then
            say "WARNING: incomplete run ${name}; kept, not copied." >&2
            continue
        fi
        if [ -f "${run}/.dest-verified" ] && same_sizes "${run}" "${DEST}/${name}"; then continue; fi
        if [ "${DRY_RUN}" = "true" ]; then say "would copy ${name} to ${DEST}"; continue; fi
        mkdir -p "${DEST}/${name}"
        if cp -p "${run}"/* "${DEST}/${name}/" &&
            (cd "${run}" && $SHA ./*) | (cd "${DEST}/${name}" && $SHA -c - >/dev/null); then
            date -Iseconds > "${run}/.dest-verified"
            say "copied and verified: ${DEST}/${name}"
        else
            say "WARNING: copy of ${name} failed; the local run is kept." >&2
            FAILED=true
        fi
    done
}

# The files a snapshot holds, by name, then the empty directory: never a recursive delete.
remove_run() {
    rm -f "$1"/*.sql.gz "$1/aria_export.json" "$1/aria_memories.tar.gz" "$1/.dest-verified" "$1/.nas-verified"
    rmdir "$1" 2>/dev/null || say "WARNING: $1 holds other files; they are kept." >&2
}

# $1 directory of runs, $2 days, $3 "verified" = remove only runs with a verified copy.
prune() {
    local limit run name
    limit="$(cutoff "$2")"
    for run in "$1"/20??????_??????; do
        is_run "$run" || continue
        name="${run##*/}"
        [[ "$name" < "$limit" ]] || continue
        [ "$name" != "${LATEST##*/}" ] || continue
        if [ "$3" = "verified" ] && [ ! -f "${run}/.dest-verified" ]; then
            say "kept: ${name} is older than $2 days but has no verified copy yet."
        elif [ "${DRY_RUN}" = "true" ]; then
            say "would remove ${run}"
        else
            say "removing ${run}"
            remove_run "$run"
        fi
    done
}

if [ -z "${DEST}" ]; then
    prune "${BACKUP_ROOT}" "${KEEP_DAYS}" any
else
    deliver
    if [ "${FAILED}" = "true" ]; then
        echo "A copy failed; local runs are kept." >&2
        exit 1
    fi
    prune "${BACKUP_ROOT}" "${KEEP_DAYS}" verified
    if [ -n "${DEST_KEEP_DAYS}" ]; then prune "${DEST}" "${DEST_KEEP_DAYS}" any; fi
fi
say "Rotation complete. keep=${KEEP_DAYS}d destination=${DEST:-none}"
