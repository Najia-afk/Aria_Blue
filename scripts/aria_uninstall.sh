#!/bin/bash
# Aria uninstall (U-12): remove the containers, volumes and images of the stack, and the host units.
#
#   scripts/aria_uninstall.sh [--yes]
#
# Without --yes it prints what it would do and does nothing.
# The database lives in a volume: run `scripts/aria_export.sh --yes` first if you want to keep it.
# Kept in every case: this checkout (with aria_memories/ and stacks/brain/.env) and the backups.
# It acts only on the stack that was started from this checkout: a stack of the same name started
# from another folder is refused, not removed.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ARIA_DIR="$(dirname "$SCRIPT_DIR")"
STACK_DIR="${ARIA_DIR}/stacks/brain"
COMPOSE_FILE="${STACK_DIR}/docker-compose.yml"
YES=false
case "${1:-}" in
    "") ;;
    --yes) YES=true ;;
    *) echo "Usage: aria_uninstall.sh [--yes]" >&2; exit 2 ;;
esac

# The host units are the ones the unit files of this checkout name: the folders are the list.
installed_units() {
    local unit
    for unit in "${ARIA_DIR}"/deploy/templates/launchd/*.plist "${ARIA_DIR}"/deploy/mac/*.plist; do
        if [ -f "${HOME}/Library/LaunchAgents/${unit##*/}" ]; then
            echo "launchd ${HOME}/Library/LaunchAgents/${unit##*/}"
        fi
    done
    for unit in "${ARIA_DIR}"/deploy/templates/systemd/*; do
        if [ -f "${HOME}/.config/systemd/user/${unit##*/}" ]; then
            echo "systemd ${HOME}/.config/systemd/user/${unit##*/}"
        fi
    done
}

compose() { docker compose -f "${COMPOSE_FILE}" --profile '*' "$@"; }

UNITS="$(installed_units)"
echo "Uninstall plan for ${ARIA_DIR}:"
echo "  1. docker compose -f ${COMPOSE_FILE} --profile '*' down --volumes --rmi all --remove-orphans"
echo "       removes the containers, the networks, the named volumes (THE DATABASE is one of them)"
echo "       and the images of the stack; an image another container still uses is left by Docker"
echo "  2. host units stopped and removed:"
if [ -n "${UNITS}" ]; then
    while read -r kind path; do echo "       ${path} (${kind})"; done <<< "${UNITS}"
else
    echo "       none is installed"
fi
echo "Kept: ${ARIA_DIR} (with aria_memories/ and stacks/brain/.env) and your backups."
echo "To keep the data first: bash ${SCRIPT_DIR}/aria_export.sh --yes"
if [ "${YES}" != "true" ]; then
    echo "Nothing was done. Run it again with --yes to do it."
    exit 0
fi

# Compose finds a stack by its name, and the name is the folder name: the same on every checkout.
IDS="$(compose ps -a -q)"
if [ -n "${IDS}" ]; then
    # shellcheck disable=SC2086
    FOREIGN="$(docker inspect --format '{{ index .Config.Labels "com.docker.compose.project.working_dir" }}' ${IDS} |
        sort -u | grep -vxF -e "${STACK_DIR}" -e "$(cd "${STACK_DIR}" && pwd -P)" || true)"
    if [ -n "${FOREIGN}" ]; then
        echo "refused: the running stack was started from ${FOREIGN}, not from this checkout." >&2
        echo "Run the script of that checkout. Nothing was done." >&2
        exit 1
    fi
fi

compose down --volumes --rmi all --remove-orphans
if [ -n "${UNITS}" ]; then
    while read -r kind path; do
        unit="${path##*/}"
        if [ "${kind}" = "launchd" ]; then
            launchctl bootout "gui/$(id -u)/${unit%.plist}" 2>/dev/null || true
        else
            systemctl --user disable --now "${unit}" 2>/dev/null || true
        fi
        rm -f "${path}"
        echo "removed: ${path}"
    done <<< "${UNITS}"
fi
echo "Uninstalled. Kept: ${ARIA_DIR} and your backups."
