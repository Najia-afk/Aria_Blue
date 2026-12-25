#!/usr/bin/env bash
# Installs Aria on macOS or Linux with Docker. Needs nothing else on the host.
#
#   ./install.sh                         asks on a page in your browser, then builds and starts
#   ./install.sh --terminal              asks here instead (also without a screen)
#   ./install.sh --setup strata --yes    asks nothing
#   ./install.sh --setup own-server --server http://192.168.1.50:1234/v1 --server-model NAME --yes
#   ./install.sh --check                 says what fits this computer, changes nothing
#
# Other options: --server-context 128k  --modules a,b  --pictures on|off  --name NAME  --timezone ZONE  --jobs on|off  --no-start
# Keys are read from the environment: OPEN_ROUTER_KEY, OWN_MODEL_API_KEY.
# Run it again at any time to choose other models or extras: secrets and data are kept.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
COMPOSE="$ROOT/stacks/brain/docker-compose.yml"
PYTHON="python:3.14-slim"
START=true
ASK=true
PAGE=true
SETUP_PAGE=aria-setup
ARGS=()
for arg in "$@"; do
    case "$arg" in
        --no-start) START=false ;;
        --terminal) PAGE=false ;;
        --check) START=false; ASK=false; PAGE=false; ARGS+=(--yes --dry-run) ;;
        --yes) ASK=false; PAGE=false; ARGS+=(--yes) ;;
        *) PAGE=false; ARGS+=("$arg") ;;
    esac
done

say() { printf '\033[0;36m%s\033[0m\n' "$*"; }
stop() { printf '\033[0;31m%s\033[0m\n' "$*" >&2; exit 1; }
setting() { sed -n "s/^$1=//p" "$ROOT/stacks/brain/.env" 2>/dev/null | tail -n 1; }

command -v docker >/dev/null || stop "Docker is not installed: https://docs.docker.com/get-started/get-docker/"
MEMORY="$(docker info --format '{{.MemTotal}}' 2>/dev/null)" || stop "Docker is installed but not running. Start it and try again."
docker compose version >/dev/null 2>&1 || stop "Docker Compose version 2 is missing."

say "Looking at this computer..."
docker image inspect "$PYTHON" >/dev/null 2>&1 || docker pull --quiet "$PYTHON"

OS="$(uname -s | tr '[:upper:]' '[:lower:]')"
DISK="$(df -Pk "$ROOT" | awk 'NR==2 {print int($4 / 1048576)}')"
if [ "$OS" = darwin ]; then
    BUSY="$(netstat -an -p tcp 2>/dev/null | awk '/LISTEN/ {n = split($4, a, "."); print a[n]}' | sort -un | paste -sd, - || true)"
    ZONE="$(readlink /etc/localtime | sed 's|.*zoneinfo/||' || true)"
else
    BUSY="$(ss -Hltn 2>/dev/null | awk '{n = split($4, a, ":"); print a[n]}' | sort -un | paste -sd, - || true)"
    ZONE="$(timedatectl show -p Timezone --value 2>/dev/null || cat /etc/timezone 2>/dev/null || true)"
fi
GPU=null
if command -v nvidia-smi >/dev/null; then
    CARD="$(nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits 2>/dev/null | head -n 1 || true)"
    # The card counts only when a container sees it.
    if [ -n "$CARD" ] && docker run --rm --gpus all "$PYTHON" true >/dev/null 2>&1; then
        GPU="$(printf '%s' "$CARD" | awk -F', *' '{split($3, d, "."); printf "{\"name\": \"%s\", \"vram_gb\": %d, \"driver\": %d}", $1, $2 / 1024 + 0.5, d[1]}')"
    fi
fi
OLD=false
docker volume inspect brain_aria_pg_data >/dev/null 2>&1 && OLD=true
FACTS="$(printf '{"os": "%s", "arch": "%s", "docker_ram_gb": %d, "disk_gb": %d, "busy_ports": [%s], "gpu": %s, "old_database": %s, "timezone": "%s"}' \
    "$OS" "$(uname -m)" "$((MEMORY / 1073741824))" "$DISK" "$BUSY" "$GPU" "$OLD" "$ZONE")"
echo "  Docker: $((MEMORY / 1073741824)) GB of memory. Disk: $DISK GB free. Card: $GPU"

PROFILES_BEFORE="$(setting COMPOSE_PROFILES || true)"
# The files belong to the person who installs, not to root.
QUESTIONS=(-v "$ROOT:/aria" -w /aria --user "$(id -u):$(id -g)" --add-host host.docker.internal:host-gateway
    -e HOME=/tmp -e OPEN_ROUTER_KEY -e OWN_MODEL_API_KEY -e SETUP_TOKEN "$PYTHON"
    sh -c 'pip install -q --disable-pip-version-check --target /tmp/lib "pyyaml>=6,<7" && PYTHONPATH=/tmp/lib exec python scripts/aria_install.py "$@"'
    install --facts "$FACTS")
# Over SSH or without a screen the browser would open nowhere.
if [ "$PAGE" = true ] && [ "$OS" = linux ] && [ -z "${DISPLAY:-}${WAYLAND_DISPLAY:-}${WSL_DISTRO_NAME:-}" ]; then PAGE=false; fi
if [ "$PAGE" = true ]; then
    # The page: published on this computer only, and it answers nobody without the token in its address.
    PORT=8099
    while case ",$BUSY," in *",$PORT,"*) true ;; *) false ;; esac; do PORT=$((PORT + 1)); done
    SETUP_TOKEN="$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')"
    export SETUP_TOKEN
    docker rm -f "$SETUP_PAGE" >/dev/null 2>&1 || true
    trap 'docker rm -f "$SETUP_PAGE" >/dev/null 2>&1 || true' EXIT
    docker run -d --name "$SETUP_PAGE" -p "127.0.0.1:$PORT:8099" "${QUESTIONS[@]}" --page 8099 >/dev/null
    for _ in $(seq 60); do
        curl -fsS -o /dev/null "http://127.0.0.1:$PORT/" 2>/dev/null && break
        [ "$(docker inspect -f '{{.State.Running}}' "$SETUP_PAGE")" = true ] || break
        sleep 1
    done
    ADDRESS="http://127.0.0.1:$PORT/#$SETUP_TOKEN"
    say "Choose on the page in your browser. If it did not open:"
    echo "  $ADDRESS"
    { if [ "$OS" = darwin ]; then open "$ADDRESS"; elif [ -n "${WSL_DISTRO_NAME:-}" ]; then explorer.exe "$ADDRESS"; else xdg-open "$ADDRESS"; fi; } >/dev/null 2>&1 || true
    echo "Waiting for your choice (Ctrl+C stops the installer)..."
    CODE="$(docker wait "$SETUP_PAGE")"
    docker logs "$SETUP_PAGE"
    docker rm -f "$SETUP_PAGE" >/dev/null 2>&1 || true
    trap - EXIT
    unset SETUP_TOKEN
    [ "$CODE" = 0 ] || exit "$CODE"
else
    TERMINAL=()
    [ "$ASK" = true ] && TERMINAL=(-it)
    docker run --rm ${TERMINAL[@]+"${TERMINAL[@]}"} "${QUESTIONS[@]}" ${ARGS[@]+"${ARGS[@]}"}
fi
[ "$START" = true ] || exit 0

if [ "$OS" = linux ] && [ "$(id -u)" != 1001 ]; then
    say "The containers write as user 1001. This gives them the folders they write to:"
    docker run --rm -v "$ROOT:/aria" "$PYTHON" chown -R 1001 /aria/aria_memories /aria/stacks/brain/secrets
fi

say "Building. The first time this downloads several gigabytes."
docker compose -f "$COMPOSE" build
say "Starting."
docker compose -f "$COMPOSE" up -d

# Containers of a choice that was dropped would keep running, and a model server would keep the card. Their data stays.
WANTED="$(docker compose -f "$COMPOSE" config --services)"
for dropped in $(printf '%s' "$PROFILES_BEFORE" | tr ',' ' '); do
    case ",$(setting COMPOSE_PROFILES)," in *",$dropped,"*) continue ;; esac
    LEFT="$(COMPOSE_PROFILES="$dropped" docker compose -f "$COMPOSE" config --services | grep -vxF "$WANTED" || true)"
    [ -n "$LEFT" ] || continue
    say "No longer chosen: $(echo $LEFT)"
    # shellcheck disable=SC2086
    COMPOSE_PROFILES="$dropped" docker compose -f "$COMPOSE" rm --stop --force $LEFT
done

WEB="http://localhost:$(setting ARIA_WEB_PORT)"
printf 'Waiting for the dashboard and the API'
READY=false
for _ in $(seq 60); do
    if curl -fsS -o /dev/null "$WEB/" 2>/dev/null && curl -fsS -o /dev/null "http://localhost:$(setting ARIA_API_PORT)/health" 2>/dev/null; then READY=true; break; fi
    printf '.'; sleep 5
done
echo
docker run --rm -v "$ROOT:/aria" -w /aria --user "$(id -u):$(id -g)" "$PYTHON" \
    python scripts/aria_doctor.py check --report instance/doctor_report.json | tail -n 2 || true
[ "$READY" = true ] || stop "She does not answer yet. Look at: docker compose -f $COMPOSE ps"
say "Aria is there: $WEB/chat/"
case "$(setting COMPOSE_PROFILES)" in *strata*)
    echo "Her local model loads now, about a minute. The very first time it is downloaded before that: 28 GB. Follow it: docker logs -f aria-strata" ;;
esac
case ",$(setting COMPOSE_PROFILES)," in *,images,*)
    echo "The model that draws is downloaded once, 5.2 GB. Follow it: docker logs -f aria-images-models" ;;
esac
echo "  Models: $WEB/models#manage   Extras: $WEB/modules   Her schedule: $WEB/operations/cron/"
