#!/bin/sh
# Aria API entrypoint — structured JSON logging configuration (S-24)
set -e

echo "=== Aria API Entrypoint ==="

# Configure structured JSON logging via environment
export LOG_FORMAT="${LOG_FORMAT:-json}"
export LOG_LEVEL="${LOG_LEVEL:-info}"

# S-246: uvicorn's own access line carries the query string, where the chat socket's key is.
# The API writes its own line without it (logger aria.access), so uvicorn's stays off.
export UVICORN_ACCESS_LOG="--no-access-log"
if [ "$LOG_FORMAT" = "json" ]; then
    echo "Structured JSON logging enabled (level=$LOG_LEVEL)"
else
    echo "Plain text logging enabled (level=$LOG_LEVEL)"
fi

# S-245: fewer malloc arenas, so memory the threads freed goes back instead of staying per arena
export MALLOC_ARENA_MAX="${MALLOC_ARENA_MAX:-2}"

echo "Starting Aria API..."
# A chat turn reads nothing while the model thinks. A word of the page that waits unread then keeps the answer to the
# server's ping unread too, and with the default of 20 s each turn over 40 s lost its connection. A dead client is noticed when a send fails.
exec uvicorn main:app \
    --host 0.0.0.0 \
    --port "${API_INTERNAL_PORT:-8000}" \
    --workers "${API_WORKERS:-1}" \
    --timeout-keep-alive 300 \
    --ws-ping-timeout 1800 \
    --log-level "$LOG_LEVEL" \
    $UVICORN_ACCESS_LOG \
    "$@"
