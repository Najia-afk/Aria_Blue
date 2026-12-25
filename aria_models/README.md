# Aria Model Catalog

Single source of truth for model definitions and routing.

> User-facing routing guide: [MODELS.md](../MODELS.md)

- Catalog: `aria_models/models.yaml` (YAML, JSON-compatible)
- Loader: `aria_models/loader.py`
- Generated LiteLLM config: `stacks/brain/litellm-config.yaml`
- Active implementations: `task_models` in `models.yaml`

The other lists of this folder: `modules.yaml` (the optional parts), `settings.yaml` (what the Settings page offers, with
defaults), `workspace.yaml` (rules and periods for her files) and `api_access.yaml` (what Aria may call of the API).

The selected embedding model owns its dimensions, task prompts, and `embedding_space` identity. If
the model or prompts change, re-embed stored vectors before using semantic retrieval:
`python scripts/reembed_vectors.py` reports candidates without writing; `--apply` requires a
private audit path.

## Active catalog

Model IDs, display names, provider targets, tasks, tiers, and routes are defined in
[`models.yaml`](models.yaml). The generated [model reference](../docs/reference/models.md)
shows the active catalog without duplicating those definitions here.

## Quick read (Python)

```python
from aria_models.loader import load_catalog

catalog = load_catalog()
models = catalog["models"].keys()
```

## Read the derived routing

```python
from aria_models.loader import get_fallback_chain, get_primary_model_full, get_task_model

primary = get_primary_model_full()
sentiment = get_task_model("sentiment")
fallbacks = get_fallback_chain()
```
