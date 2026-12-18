# Aria Model Catalog

Single source of truth for model definitions and routing.

> Last updated: 2026-12-18
> User-facing routing guide: [MODELS.md](../MODELS.md)

- Catalog: `aria_models/models.yaml` (YAML, JSON-compatible)
- Loader: `aria_models/loader.py`
- Generated LiteLLM config: `stacks/brain/litellm-config.yaml`

## Active catalog

The repo keeps a small curated set of active models. This list says what each id is for; the product behind an id is named in `models.yaml` only:

- `qwen3.5_mlx` — local MLX sentiment classifier only
- `sentiment_tiny` — local Ollama model kept for explicit use; not routed automatically
- `embedding` — local Ollama embedding model
- `trinity` — OpenRouter Free Models Router, selects a compatible free model per request
- `trinity_backup` — static free fallback
- `kimi` — paid Moonshot model for explicit Moonshot skill calls only

## Quick read (Python)

```python
from aria_models.loader import load_catalog

catalog = load_catalog()
models = catalog["models"].keys()
```

## Shape (derived views)

```yaml
schema_version: 5
routing:
  primary: litellm/trinity
criteria:
  tiers:
    local: [qwen3.5_mlx, sentiment_tiny, embedding]
    free: [trinity, trinity_backup]
    paid: [kimi]
tasks:
  primary: trinity
  embedding: embedding
```
