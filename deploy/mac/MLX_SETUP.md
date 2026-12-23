# MLX on Apple Silicon

The default catalog runs sentiment classification and semantic-memory embeddings through one
MLX-VLM server on the Mac host. LiteLLM in Docker reaches it through `MLX_API_BASE`. Model IDs,
embedding dimensions, task prompts, and the vector-space identity are owned by
[`aria_models/models.yaml`](../../aria_models/models.yaml).

## Requirements

| Requirement | Minimum |
|---|---|
| macOS | 15.0 |
| Chip | Apple Silicon |
| Python | 3.14 |
| RAM | 16 GB recommended for the chat and embedding models together |

The 4-bit EmbeddingGemma 2 checkpoint is about 1.1 GB on disk; actual unified-memory use is higher.
The sentiment model is also loaded by the same server.

## Install the host runtime

Use a dedicated virtual environment so MLX dependencies stay separate from the Docker services and
the project's main Python environment:

```bash
python3.14 -m venv ~/.venvs/aria-mlx-server
source ~/.venvs/aria-mlx-server/bin/activate
python -m pip install --upgrade pip
python -m pip install -r stacks/brain/locks/aria-mlx-mac.txt
```

The lock is generated from `deploy/mac/requirements-mlx.in`. To update it, change that input and
run `uv pip compile deploy/mac/requirements-mlx.in --python-version 3.14 -o stacks/brain/locks/aria-mlx-mac.txt`
on the supported Apple Silicon host; do not edit the lock by hand.
The lock includes PyTorch and torchvision, which the embedding model's processor requires even
when inference runs through MLX.

## Render and start launchd

From the repository root, render the LaunchAgent. The renderer reads both model IDs from the
catalog; there is no model name to copy into the plist. Use the Python of the environment above: it has
the package `yaml`, which the renderer needs.

```bash
~/.venvs/aria-mlx-server/bin/python deploy/templates/render.py \
  --platform launchd \
  --out ~/.config/aria/launchd \
  --mlx-python ~/.venvs/aria-mlx-server/bin/python3.14
```

The renderer writes files only; it does not install or start services. Follow its printed
`launchctl bootstrap` command to install the generated plist. The service loads the configured
sentiment model with `--model` and the embedding model with `--embedding-model`, on port 8080.
It listens on every network address of the Mac and has no password: switch the macOS firewall on, and use it only in a network you trust.

The first launch downloads the model checkpoints into the Hugging Face cache. Check the service
logs and confirm the model list and embedding response:

```bash
curl -fsS http://127.0.0.1:8080/v1/models
embedding_payload="$(~/.venvs/aria-mlx-server/bin/python - <<'PY'
import json
from aria_models.loader import get_embedding_model, get_embedding_prompt, get_model_entry

entry = get_model_entry(get_embedding_model())
model = entry["litellm"]["model"].removeprefix("openai/")
print(json.dumps({"model": model, "input": get_embedding_prompt("query") + "smoke test"}))
PY
)"
curl -fsS http://127.0.0.1:8080/v1/embeddings \
  -H 'Content-Type: application/json' \
  -d "$embedding_payload"
```

The embedding response must contain 768 finite numbers. The API and ingestion paths also verify the
catalog dimensions before storing a vector.

## Point LiteLLM at the host

`stacks/brain/.env.example` sets `MLX_API_BASE` to
`http://host.docker.internal:8080/v1`. Keep that value on Docker Desktop for Mac, or set
`MLX_API_BASE` to the reachable host address for another Docker runtime. The Compose service adds
the `host.docker.internal` host-gateway mapping for Linux Docker.
Set `MLX_ENABLED=true` in the stack's `.env` if the API should include MLX in its service-health
checks; this flag does not control inference routing.

The embedding model uses the task prefixes in `models.yaml`: search queries, documents, and
sentiment-reference similarity vectors are intentionally different. Do not remove the prefixes or
change the model without updating `embedding_space` and re-embedding stored rows.

## Changing the selected local backend

The default task selection is:

```yaml
task_models:
  sentiment: sentiment_local
  embedding: embedding
```

On a host without Apple MLX, select the optional Ollama entries in `models.yaml` and configure
`OLLAMA_API_BASE`. Changing the embedding selection changes its vector space even when the
dimension remains 768. Before serving retrieval with the new model, back up the database, run
`scripts/reembed_vectors.py` in dry-run mode, review the candidate counts, and schedule a bounded
apply run with a private audit path. The utility writes no vectors unless `--apply` is passed.

Do not run a re-embedding apply against production until the selected endpoint has been verified,
the database backup is complete, and the maintenance plan is approved.
