#!/bin/sh
set -eu

MODELS_FILE="${OLLAMA_MODELS_FILE:-/models/models.yaml}"

selected_model_for() {
    task="$1"
    sed -n '/^task_models:/,/^[^ ]/p' "$MODELS_FILE" |
        sed -n "s/^[[:space:]]*${task}:[[:space:]]*\\([^[:space:]#]*\\).*/\\1/p" |
        head -n 1
}

ollama_model_for() {
    model_id="$1"
    sed -n "/^  ${model_id}:$/,/^  [A-Za-z0-9_.-][A-Za-z0-9_.-]*:$/p" "$MODELS_FILE" |
        sed -n 's/^[[:space:]]*model:[[:space:]]*ollama\/\([^[:space:]#]*\).*/\1/p' |
        head -n 1
}

pulled=0
for task in sentiment embedding; do
    selected="$(selected_model_for "$task")"
    if [ -z "$selected" ]; then
        echo "Could not resolve task_models.${task} from $MODELS_FILE" >&2
        exit 1
    fi
    model="$(ollama_model_for "$selected")"
    if [ -n "$model" ]; then
        ollama pull "$model"
        pulled=1
    fi
done

if [ "$pulled" -eq 0 ]; then
    echo "No Ollama models are selected in task_models; nothing to pull."
fi
touch /tmp/ollama-models-ready
