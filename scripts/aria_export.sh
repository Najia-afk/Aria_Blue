#!/bin/bash
# Aria export (U-12): one archive with the database dumps and aria_memories/.
#
#   scripts/aria_export.sh [--out FILE] [--yes]
#
# Without --yes it prints what it would do and does nothing.
# It runs the local snapshot (scripts/aria_backup.sh, the one place that knows how the database
# is dumped) and packs the snapshot that run made into one .tar file, mode 0600.
# stacks/brain/.env is not part of the archive: keep your keys apart from your data.

set -euo pipefail
umask 077

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ARIA_DIR="$(dirname "$SCRIPT_DIR")"
OUT="${HOME}/aria-export-$(date +%Y%m%d_%H%M%S).tar"
YES=false
while [ $# -gt 0 ]; do
    case "$1" in
        --yes) YES=true ;;
        --out) OUT="${2:?--out needs a file name}"; shift ;;
        *) echo "Usage: aria_export.sh [--out FILE] [--yes]" >&2; exit 2 ;;
    esac
    shift
done

# Where aria_backup.sh writes: VAULT_DIR of stacks/brain/.env, of the environment, or ~/aria_vault.
ENV_FILE="${ARIA_DIR}/stacks/brain/.env"
if [ -f "${ENV_FILE}" ]; then
    while IFS='=' read -r key value; do
        [ -n "$key" ] && export "$key=$value"
    done < <(grep -E "^VAULT_DIR=" "${ENV_FILE}" | sed 's/\r$//')
fi
BACKUP_ROOT="${VAULT_DIR:-${HOME}/aria_vault}/backups/postgres_daily"

echo "Export plan:"
echo "  1. bash ${SCRIPT_DIR}/aria_backup.sh"
echo "       dumps every database of the aria-db container and archives ${ARIA_DIR}/aria_memories"
echo "       into a new folder under ${BACKUP_ROOT} (with your keys, in private_config.tar.gz)"
echo "  2. tar -cf ${OUT} -C ${BACKUP_ROOT} <that folder>"
echo "Not in the archive: your keys (${ENV_FILE} and private_config.tar.gz). Keep them apart."
if [ "${YES}" != "true" ]; then
    echo "Nothing was done. Run it again with --yes to do it."
    exit 0
fi
if [ -e "${OUT}" ]; then
    echo "refused: ${OUT} exists. Nothing was done." >&2
    exit 1
fi

bash "${SCRIPT_DIR}/aria_backup.sh"
RUN_DIR=$(readlink "${BACKUP_ROOT}/latest") || {
    echo "The snapshot left no completed run; nothing was exported." >&2
    exit 1
}
if [ ! -d "${RUN_DIR}" ] || [ "${RUN_DIR%/*}" != "${BACKUP_ROOT}" ]; then
    echo "The snapshot left no completed run; nothing was exported." >&2
    exit 1
fi
# COPYFILE_DISABLE: macOS tar then adds no ._ entries, so the archive unpacks the same everywhere.
# private_config.tar.gz holds the keys and stays in the snapshot: an export may be handed on.
COPYFILE_DISABLE=1 tar -cf "${OUT}" --exclude 'private_config.tar.gz*' -C "${BACKUP_ROOT}" "${RUN_DIR##*/}"
tar -tf "${OUT}" >/dev/null
echo "Exported: ${OUT}"
