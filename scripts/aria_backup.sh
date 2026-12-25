#!/bin/bash
# Aria Database Backup Script
# Backs up all Aria data across all schemas and all databases.
# Stored securely in ~/aria_vault/backups/ (NOT accessible by Aria).
#
# Two independent jobs:
#   (no arguments)  com.aria.daily-backup, 03:15 - local snapshot only (DB dumps + aria_memories)
#   --nas-only      com.aria.nas-backup,   04:00 - copy completed snapshots to the NAS, verify
#                   SHA-256, then rotate NAS-verified local runs older than 7 days.
# The NAS job is started through an SSH login to this Mac (see deploy/mac/com.aria.nas-backup.plist):
# macOS denies launchd-spawned shells access to network volumes, SSH logins have that access.

set -euo pipefail
umask 077
export PATH=/Applications/Docker.app/Contents/Resources/bin:/usr/local/bin:/usr/bin:$PATH

# Self-locate: resolve paths relative to this script
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ARIA_DIR="$(dirname "$SCRIPT_DIR")"
case "${1:-}" in
    "") config_keys='DB_USER|DB_NAME|VAULT_DIR' ;;
    --nas-only) config_keys='NAS_BACKUP_[A-Z_]+|VAULT_DIR' ;;
    *) echo "Usage: aria_backup.sh [--nas-only]" >&2; exit 2 ;;
esac

# Source environment from .env if available
# Uses grep to safely extract KEY=VALUE pairs, skipping values with spaces
ENV_FILE="${ARIA_DIR}/stacks/brain/.env"
db_name_in_environment="${DB_NAME+x}"
if [ -f "${ENV_FILE}" ]; then
    while IFS='=' read -r key value; do
        [[ "$key" =~ ^#.*$ || -z "$key" || "$value" == *" "* ]] && continue
        # Compose gives a shell-provided DB_NAME precedence over the env file.
        if [ "$key" = DB_NAME ] && [ "$db_name_in_environment" = x ]; then
            continue
        fi
        export "$key=$value"
    done < <(grep -E "^(${config_keys})=" "${ENV_FILE}" | sed 's/\r$//')
fi

# Configuration — VAULT_DIR can be overridden via .env
VAULT_DIR="${VAULT_DIR:-${HOME}/aria_vault}"
BACKUP_ROOT="${VAULT_DIR}/backups/postgres_daily"
local_snapshot() {
DB_CONTAINER="aria-db"
DB_NAME="${DB_NAME:-aria_warehouse}"
DB_USER="${DB_USER:-admin}"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
RUN_DIR="${BACKUP_ROOT}/${TIMESTAMP}"
BACKUP_FILE="${RUN_DIR}/aria_warehouse.sql.gz"
LITELLM_BACKUP_FILE="${RUN_DIR}/litellm.sql.gz"
ALL_DB_BACKUP_FILE="${RUN_DIR}/postgres_all_databases.sql.gz"
GLOBAL_OBJECTS_FILE="${RUN_DIR}/postgres_globals.sql.gz"
ARIA_DATA_SCHEMA_FILE="${RUN_DIR}/aria_data_schema.sql.gz"
ARIA_ENGINE_SCHEMA_FILE="${RUN_DIR}/aria_engine_schema.sql.gz"
LITELLM_SCHEMA_FILE="${RUN_DIR}/litellm_schema.sql.gz"
JSON_EXPORT="${RUN_DIR}/aria_export.json"

# Wait for aria-db to actually be up (e.g. this fired right after boot/wake,
# before Docker Desktop finished starting the stack). Without this, the
# first docker exec below fails silently (stderr is discarded per-command)
# and set -e kills the whole run with zero backup content.
DB_WAIT_DEADLINE=$((SECONDS + 300))
until docker exec "${DB_CONTAINER}" pg_isready -U "${DB_USER}" >/dev/null 2>&1; do
    if [ "${SECONDS}" -ge "${DB_WAIT_DEADLINE}" ]; then
        echo "[$(date -Iseconds)] ERROR: ${DB_CONTAINER} not ready after 5m; aborting backup." >&2
        exit 1
    fi
    sleep 5
done

# Ensure backup directory exists
mkdir -p "${BACKUP_ROOT}"
mkdir "${RUN_DIR}"

echo "[$(date -Iseconds)] Starting full DB backup..."

# Global objects (roles/tablespaces) for full-cluster recovery
docker exec "${DB_CONTAINER}" pg_dumpall \
    -U "${DB_USER}" \
    --globals-only \
    --clean \
    --if-exists \
    | gzip > "${GLOBAL_OBJECTS_FILE}"

GLOBAL_SIZE=$(ls -lh "${GLOBAL_OBJECTS_FILE}" | awk '{print $5}')
echo "[$(date -Iseconds)] globals backup: ${GLOBAL_OBJECTS_FILE} (${GLOBAL_SIZE})"

# Full cluster backup (all databases)
docker exec "${DB_CONTAINER}" pg_dumpall \
    -U "${DB_USER}" \
    --clean \
    --if-exists \
    | gzip > "${ALL_DB_BACKUP_FILE}"

ALL_DB_SIZE=$(ls -lh "${ALL_DB_BACKUP_FILE}" | awk '{print $5}')
echo "[$(date -Iseconds)] all-databases backup: ${ALL_DB_BACKUP_FILE} (${ALL_DB_SIZE})"

# Full application database backup (includes all current and future tables)
docker exec "${DB_CONTAINER}" pg_dump \
    -U "${DB_USER}" \
    -d "${DB_NAME}" \
    --no-owner \
    --no-acl \
    --clean \
    --if-exists \
    | gzip > "${BACKUP_FILE}"

BACKUP_SIZE=$(ls -lh "${BACKUP_FILE}" | awk '{print $5}')
echo "[$(date -Iseconds)] ${DB_NAME} backup: ${BACKUP_FILE} (${BACKUP_SIZE})"

# Explicit schema backups inside the application database
docker exec "${DB_CONTAINER}" pg_dump \
    -U "${DB_USER}" \
    -d "${DB_NAME}" \
    --schema=aria_data \
    --no-owner \
    --no-acl \
    --clean \
    --if-exists \
    | gzip > "${ARIA_DATA_SCHEMA_FILE}"

ARIA_DATA_SIZE=$(ls -lh "${ARIA_DATA_SCHEMA_FILE}" | awk '{print $5}')
echo "[$(date -Iseconds)] aria_data schema backup: ${ARIA_DATA_SCHEMA_FILE} (${ARIA_DATA_SIZE})"

docker exec "${DB_CONTAINER}" pg_dump \
    -U "${DB_USER}" \
    -d "${DB_NAME}" \
    --schema=aria_engine \
    --no-owner \
    --no-acl \
    --clean \
    --if-exists \
    | gzip > "${ARIA_ENGINE_SCHEMA_FILE}"

ARIA_ENGINE_SIZE=$(ls -lh "${ARIA_ENGINE_SCHEMA_FILE}" | awk '{print $5}')
echo "[$(date -Iseconds)] aria_engine schema backup: ${ARIA_ENGINE_SCHEMA_FILE} (${ARIA_ENGINE_SIZE})"

docker exec "${DB_CONTAINER}" pg_dump \
    -U "${DB_USER}" \
    -d "${DB_NAME}" \
    --schema=litellm \
    --no-owner \
    --no-acl \
    --clean \
    --if-exists \
    | gzip > "${LITELLM_SCHEMA_FILE}"

LITELLM_SCHEMA_SIZE=$(ls -lh "${LITELLM_SCHEMA_FILE}" | awk '{print $5}')
echo "[$(date -Iseconds)] litellm schema backup: ${LITELLM_SCHEMA_FILE} (${LITELLM_SCHEMA_SIZE})"

# LiteLLM stores its tables in the application's `litellm` schema.
# The separate litellm-schema dump above is the complete LiteLLM-owned object set.

# Archive ignored memory files separately from the database.
tar -czf "${RUN_DIR}/aria_memories.tar.gz" -C "${ARIA_DIR}" aria_memories
tar -tzf "${RUN_DIR}/aria_memories.tar.gz" >/dev/null

# Settings and login tokens, which Git does not hold (the X login was lost for want of this copy).
private=()
for name in stacks/brain/.env stacks/brain/secrets; do
    [ -e "${ARIA_DIR}/${name}" ] && private+=("${name}")
done
if [ "${#private[@]}" -gt 0 ]; then
    (umask 077 && tar -czf "${RUN_DIR}/private_config.tar.gz" --exclude '*.tmp' -C "${ARIA_DIR}" "${private[@]}")
    tar -tzf "${RUN_DIR}/private_config.tar.gz" >/dev/null
    # With a public key beside the backups, only its owner reads this copy: not this Mac, not the NAS account.
    if [ -f "${VAULT_DIR}/backup_public.pem" ]; then
        openssl smime -encrypt -binary -aes256 -outform DER -in "${RUN_DIR}/private_config.tar.gz" \
            -out "${RUN_DIR}/private_config.tar.gz.enc" "${VAULT_DIR}/backup_public.pem"
        [ -s "${RUN_DIR}/private_config.tar.gz.enc" ]
        rm "${RUN_DIR}/private_config.tar.gz"
    else
        echo "[$(date -Iseconds)] NOTE: ${VAULT_DIR}/backup_public.pem is not there; private_config.tar.gz is not encrypted."
    fi
fi

# Also create a lightweight JSON export for quick inspection.
# Keep this schema-safe across table/column changes to avoid backup failures.
if ! docker exec "${DB_CONTAINER}" psql -U "${DB_USER}" -d "${DB_NAME}" -t -A -c "
SELECT json_build_object(
    'timestamp', now()::text,
    'activities_count', (SELECT count(*) FROM aria_data.activity_log),
    'thoughts_count', (SELECT count(*) FROM aria_data.thoughts),
    'memories_count', (SELECT count(*) FROM aria_data.memories),
    'goals_count', (SELECT count(*) FROM aria_data.goals),
    'social_posts_count', (SELECT count(*) FROM aria_data.social_posts),
    'knowledge_entities_count', (SELECT count(*) FROM aria_data.knowledge_entities),
    'knowledge_relations_count', (SELECT count(*) FROM aria_data.knowledge_relations),
    'heartbeats_count', (SELECT count(*) FROM aria_data.heartbeat_log),
    'chat_sessions_count', (SELECT count(*) FROM aria_engine.chat_sessions),
    'chat_messages_count', (SELECT count(*) FROM aria_engine.chat_messages)
);" > "${JSON_EXPORT}" 2>/dev/null; then
    echo "[$(date -Iseconds)] WARNING: JSON export query failed; writing fallback metadata"
    printf '{"timestamp":"%s","json_export_error":true}\n' "$(date -Iseconds)" > "${JSON_EXPORT}"
fi

echo "[$(date -Iseconds)] JSON export: ${JSON_EXPORT}"

# Publish only completed snapshots to the NAS job.
gzip -t "${RUN_DIR}"/*.sql.gz
ln -sfn "${RUN_DIR}" "${BACKUP_ROOT}/latest"

echo "[$(date -Iseconds)] Local DB and memory backup complete. run=${RUN_DIR}"
}

if [ "${1:-}" != "--nas-only" ]; then
    local_snapshot
    exit 0
fi

LOCAL_KEEP_DAYS=7

# Cheap re-check of an already verified run before trusting its marker.
same_sizes() {
    local f
    for f in "$1"/*; do
        [ -f "$f" ] || continue
        [ "$(stat -f %z "$f")" = "$(stat -f %z "$2/${f##*/}" 2>/dev/null)" ] || return 1
    done
}

RUN_DIR=$(readlink "${BACKUP_ROOT}/latest") || {
    echo "No completed local backup to deliver." >&2
    exit 1
}
if [ ! -d "${RUN_DIR}" ] || [ "${RUN_DIR%/*}" != "${BACKUP_ROOT}" ]; then
    echo "Invalid local backup target." >&2
    exit 1
fi

# ── Push this run to the NAS (SMB, dedicated non-admin user) ──────────
# Aria's own containers never have these credentials — this is a Mac-side
# launchd job only. Password lives in stacks/brain/.env (gitignored, not
# referenced by any docker-compose.yml service environment block, so it
# never reaches an Aria container). Keep local copies on any NAS failure.
if [ "${NAS_BACKUP_ENABLED:-false}" = "true" ]; then
    NAS_VERIFIED=false
    verified_runs=()
    NAS_MOUNT_CLEANUP_FAILED=false
    # Clean up any stale mount point left behind by a previous run whose
    # umount failed (network blip, NAS reboot mid-transfer, etc). A single
    # leftover mount to the same remote share silently blocks every future
    # mount_smbfs call with a cryptic "Operation not permitted" on mkdir --
    # this bit us for over a month (last clean run: 2026-08-09) before being
    # found and fixed on 2026-09-25.
    for stale in /tmp/aria_nas_backup.*; do
        [ -d "${stale}" ] || continue
        stale_mount_name="${stale##*/}"
        if mount | grep -Fq "${stale_mount_name}"; then
            if ! umount "${stale}"; then
                echo "[$(date -Iseconds)] WARNING: stale NAS mount ${stale} is still busy; skipping NAS push."
                NAS_MOUNT_CLEANUP_FAILED=true
            fi
        fi
        if [ "${NAS_MOUNT_CLEANUP_FAILED}" != "true" ]; then
            rmdir "${stale}" 2>/dev/null || true
        fi
    done

    NAS_MOUNT_DIR=""
    NAS_PASS="${NAS_BACKUP_PASSWORD:-}"

    if [ -z "${NAS_PASS}" ]; then
        echo "[$(date -Iseconds)] WARNING: NAS_BACKUP_PASSWORD not set in .env; skipping NAS push."
    elif [ "${NAS_MOUNT_CLEANUP_FAILED}" = "true" ]; then
        echo "[$(date -Iseconds)] NAS push skipped because a stale SMB mount could not be cleared."
    else
        NAS_MOUNT_DIR=$(mktemp -d /tmp/aria_nas_backup.XXXXXX)
        NAS_PASS_ENC=$(printf '%s' "${NAS_PASS}" | python3 -c "import sys, urllib.parse; print(urllib.parse.quote(sys.stdin.read(), safe=''))")
        if mount_smbfs "//${NAS_BACKUP_USER}:${NAS_PASS_ENC}@${NAS_BACKUP_HOST}/${NAS_BACKUP_SHARE}" "${NAS_MOUNT_DIR}" 2>&1; then
            NAS_SYNC_FAILED=false
            for local_run in "${BACKUP_ROOT}"/20??????_??????; do
                [ -d "${local_run}" ] && [ ! -L "${local_run}" ] || continue
                run_timestamp="${local_run##*/}"
                [[ "$run_timestamp" =~ ^20[0-9]{6}_[0-9]{6}$ ]] || continue
                [[ "$run_timestamp" > "${RUN_DIR##*/}" ]] && continue
                if [ ! -s "${local_run}/aria_export.json" ]; then
                    echo "[$(date -Iseconds)] WARNING: incomplete run ${run_timestamp}; retained for operator review." >&2
                    continue
                fi
                remote_run="${NAS_MOUNT_DIR}/${run_timestamp}"
                marker="${local_run}/.nas-verified"
                if [ -f "${marker}" ]; then
                    # Hashes were verified by an earlier run; only confirm the copy is still there.
                    if same_sizes "${local_run}" "${remote_run}"; then
                        verified_runs+=("${local_run}")
                        if [ "${local_run}" = "${RUN_DIR}" ]; then
                            NAS_VERIFIED=true
                        fi
                        continue
                    fi
                    rm "${marker}"
                fi
                files=(./aria_export.json)
                if [ -f "${local_run}/aria_memories.tar.gz" ]; then
                    files+=(./aria_memories.tar.gz)
                fi
                for private_copy in private_config.tar.gz private_config.tar.gz.enc; do
                    if [ -f "${local_run}/${private_copy}" ]; then
                        files+=("./${private_copy}")
                    fi
                done
                if [ ! -L "${remote_run}" ] &&
                    rsync -rt --ignore-existing "${local_run}/" "${remote_run}/" &&
                    (cd "${local_run}" && shasum -a 256 ./*.sql.gz "${files[@]}") |
                    (cd "${remote_run}" && shasum -a 256 -c - >/dev/null); then
                    if [ "${local_run}" = "${RUN_DIR}" ]; then
                        NAS_VERIFIED=true
                    fi
                    verified_runs+=("${local_run}")
                    date -Iseconds > "${marker}"
                    echo "[$(date -Iseconds)] NAS push complete: ${NAS_BACKUP_HOST}/${NAS_BACKUP_SHARE}/${run_timestamp}"
                else
                    echo "[$(date -Iseconds)] WARNING: NAS push failed for ${run_timestamp}; local backup is still intact." >&2
                    NAS_SYNC_FAILED=true
                fi
            done
            if [ "${NAS_SYNC_FAILED}" = "true" ]; then
                NAS_VERIFIED=false
                echo "[$(date -Iseconds)] WARNING: one or more local runs were not synchronized to NAS."
            fi
            if ! umount "${NAS_MOUNT_DIR}" 2>&1; then
                NAS_VERIFIED=false
                echo "[$(date -Iseconds)] WARNING: unmount of ${NAS_MOUNT_DIR} failed -- next run will clean it up."
            fi
        else
            echo "[$(date -Iseconds)] WARNING: NAS SMB mount failed; local backup is still intact."
        fi
        NAS_PASS=""
        NAS_PASS_ENC=""
    fi
    if [ -n "${NAS_MOUNT_DIR}" ]; then
        rmdir "${NAS_MOUNT_DIR}" 2>/dev/null || true
    fi
    if [ "${NAS_VERIFIED}" != "true" ]; then
        echo "[$(date -Iseconds)] ERROR: NAS delivery or unmount failed; retaining local runs." >&2
        exit 1
    fi
    if [ "$(readlink "${BACKUP_ROOT}/latest")" != "${RUN_DIR}" ] ||
        [[ "${RUN_DIR##*/}" != "$(date +%Y%m%d)"_* ]]; then
        echo "No current verified snapshot; retaining local runs." >&2
        exit 1
    fi
    echo "[$(date -Iseconds)] NAS delivery verified for ${#verified_runs[@]} run(s); latest=${RUN_DIR##*/}"
    if [ "${ARIA_BACKUP_RETAIN_ALL:-false}" = "true" ]; then
        echo "[$(date -Iseconds)] Retention disabled by ARIA_BACKUP_RETAIN_ALL; all local runs retained."
        exit 0
    fi
    # Operator releases the hold only after an unattended delivery and restore drill.
    if [ ! -f "${BACKUP_ROOT}/.restore-approved" ]; then
        echo "[$(date -Iseconds)] Retention on hold pending restore approval."
        exit 0
    fi
    cutoff="$(date -v-${LOCAL_KEEP_DAYS}d +%Y%m%d)_000000"
    for local_run in "${verified_runs[@]}"; do
        [ "${local_run}" != "${RUN_DIR}" ] || continue
        [[ "${local_run##*/}" =~ ^20[0-9]{6}_[0-9]{6}$ ]] || continue
        # Age comes from the run name: the directory mtime changes when the marker is written.
        if [[ "${local_run##*/}" < "${cutoff}" ]]; then
            echo "[$(date -Iseconds)] Expiring NAS-verified local DB run: ${local_run}"
            rm "${local_run}"/{postgres_globals,postgres_all_databases,aria_warehouse,aria_data_schema,aria_engine_schema,litellm_schema}.sql.gz \
                "${local_run}/aria_export.json"
            if [ -f "${local_run}/litellm.sql.gz" ]; then
                rm "${local_run}/litellm.sql.gz"
            fi
            if [ -f "${local_run}/aria_memories.tar.gz" ]; then
                rm "${local_run}/aria_memories.tar.gz"
            fi
            rm -f "${local_run}/private_config.tar.gz" "${local_run}/private_config.tar.gz.enc"
            rm -f "${local_run}/SHA256SUMS"
            rm "${local_run}/.nas-verified"
            rmdir "${local_run}"
        fi
    done
else
    echo "[$(date -Iseconds)] NAS_BACKUP_ENABLED not true; no NAS delivery." >&2
    exit 1
fi

echo "---"
