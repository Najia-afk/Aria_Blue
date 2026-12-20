#!/bin/sh
set -eu

MODELS_FILE="${OLLAMA_MODELS_FILE:-/models/models.yaml}"

model_for() {
    section="$1"
    sed -n "/^  ${section}:$/,/^  [A-Za-z0-9_.-][A-Za-z0-9_.-]*:$/p" "$MODELS_FILE" |
        sed -n 's/^[[:space:]]*model:[[:space:]]*ollama\/\([^[:space:]#]*\).*/\1/p' |
        head -n 1
}

embedding_model="$(model_for embedding)"
sentiment_model="$(model_for sentiment_tiny)"

if [ -z "$embedding_model" ] || [ -z "$sentiment_model" ]; then
    echo "Could not resolve Ollama models from $MODELS_FILE" >&2
    exit 1
fi

ollama pull "$embedding_model"
ollama pull "$sentiment_model"
touch /tmp/ollama-models-ready
