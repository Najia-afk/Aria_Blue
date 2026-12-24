#!/bin/sh
set -eu

MODELS_FILE="${OLLAMA_MODELS_FILE:-/models/models.yaml}"

# A checkout on Windows may end its lines with CRLF.
catalog() { tr -d '\r' < "$MODELS_FILE"; }

SETUP="${ARIA_MODEL_SETUP:-$(catalog | sed -n 's/^default_setup:[[:space:]]*\([^[:space:]#]*\).*/\1/p')}"

# The setup of this installation may name the model of a task; task_models stands otherwise.
selected_model_for() {
    task="$1"
    line="s/^[[:space:]]*${task}:[[:space:]]*\\([^[:space:]#]*\\).*/\\1/p"
    chosen="$(catalog | sed -n '/^setups:/,/^[^ ]/p' | sed -n "/^  ${SETUP}:\$/,/^  [A-Za-z0-9_.-][A-Za-z0-9_.-]*:\$/p" | sed -n "$line" | head -n 1)"
    [ -n "$chosen" ] || chosen="$(catalog | sed -n '/^task_models:/,/^[^ ]/p' | sed -n "$line" | head -n 1)"
    echo "$chosen"
}

ollama_model_for() {
    model_id="$1"
    catalog | sed -n "/^  ${model_id}:\$/,/^  [A-Za-z0-9_.-][A-Za-z0-9_.-]*:\$/p" |
        sed -n 's/^[[:space:]]*model:[[:space:]]*ollama\/\([^[:space:]#]*\).*/\1/p' |
        head -n 1
}

pulled=0
for task in sentiment embedding; do
    selected="$(selected_model_for "$task")"
    if [ -z "$selected" ]; then
        echo "Could not resolve the ${task} model of setup ${SETUP} from $MODELS_FILE" >&2
        exit 1
    fi
    model="$(ollama_model_for "$selected")"
    if [ -n "$model" ]; then
        ollama pull "$model"
        pulled=1
    fi
done

if [ "$pulled" -eq 0 ]; then
    echo "Setup ${SETUP} selects no Ollama model; nothing to pull."
fi
touch /tmp/ollama-models-ready
