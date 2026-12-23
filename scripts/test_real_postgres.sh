#!/bin/bash
# The tests that need a real PostgreSQL: chat turns, handed-on work, private erasure, memory and graph, tickets with their goals.
#
#   scripts/test_real_postgres.sh [pytest arguments]
#   ARIA_PG_FILES="test_orchestration_postgres" scripts/test_real_postgres.sh   # only these
#
# Makes a throw-away cluster in .aria-pg-fixture of this checkout, reachable through a socket only,
# runs the tests and removes the cluster. No running instance is needed or touched. Needs the
# PostgreSQL server programs with pgvector; PG_BIN names their folder when it is not found.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
DIR="${ROOT}/.aria-pg-fixture"
PYTHON="${PYTHON:-python3}"
export LC_ALL="${LC_ALL:-C.UTF-8}"

if [ -z "${PG_BIN:-}" ]; then
    for folder in /usr/lib/postgresql/*/bin /opt/homebrew/opt/postgresql@17/bin "$(dirname "$(command -v initdb 2>/dev/null || echo /none)")"; do
        [ -x "${folder}/initdb" ] && PG_BIN="${folder}"
    done
fi
[ -x "${PG_BIN:-/none}/initdb" ] || { echo "initdb was not found; set PG_BIN." >&2; exit 2; }
if [ -e "${DIR}" ]; then
    echo "refused: ${DIR} exists. A run is under way or was cut off; remove it." >&2
    exit 1
fi

cleanup() {
    "${PG_BIN}/pg_ctl" -D "${DIR}/data" -m immediate stop >/dev/null 2>&1 || true
    rm -rf "${DIR}"
}
trap cleanup EXIT
mkdir -p "${DIR}/socket"
export PGHOST="${DIR}/socket" PGPORT=56479 PGUSER=aria_fixture_admin PGDATABASE=aria_provenance_fixture
"${PG_BIN}/initdb" -D "${DIR}/data" -U "${PGUSER}" --auth=trust -E UTF8 >/dev/null
"${PG_BIN}/pg_ctl" -D "${DIR}/data" -w -l "${DIR}/server.log" \
    -o "-p ${PGPORT} -c listen_addresses= -c unix_socket_directories='${DIR}/socket'" start >/dev/null
"${PG_BIN}/createdb" "${PGDATABASE}"
"${PG_BIN}/psql" -qc "COMMENT ON DATABASE ${PGDATABASE} IS 'aria-disposable-provenance-test'"

cd "${ROOT}"
export ARIA_PROVENANCE_TEST_SOCKET="${DIR}/socket" PYTHONDONTWRITEBYTECODE=1
# --noconftest: the conftest of the host suite puts stand-ins in the place of the database package.
FILES="test_chat_turn_provenance_postgres test_chat_delegation_queue_postgres test_chat_delegation_real_postgres test_memory_refresh_postgres test_conversations_postgres test_conversation_summary_postgres test_memory_flow_postgres test_directions_postgres test_team_postgres test_one_list_postgres test_orchestration_postgres test_editor_postgres"
for file in ${ARIA_PG_FILES:-${FILES}}; do
    "${PYTHON}" -m pytest -q --noconftest -p no:cacheprovider -W ignore "tests/unit/${file}.py" "$@"
done
