# Aria Blue ⚡️ — Model Routing

## Strategy

Aria uses a **free-first** strategy: MLX handles local sentiment and semantic embeddings on Apple Silicon; general work goes through OpenRouter's Free Models Router. No paid model is configured by default.

All routing goes through [LiteLLM](https://github.com/BerriAI/litellm) with spend tracking.

The provider limits the free-model requests of a day. The engine reads that limit and shares it out as an allowance, the `allowance:` block of `aria_models/models.yaml`: [docs/operations/configuration.md](docs/operations/configuration.md#api-keys). The catalog as a table, generated: [docs/reference/models.md](docs/reference/models.md). On the dashboard the models are one page, `/models`, with three tabs.

---

## Tier Priority

| Tier | Strategy | Cost |
|------|----------|------|
| **Local** | MLX sentiment and embeddings on Apple Silicon; Ollama examples for other hosts | Free |
| **Free** | OpenRouter Free Models Router | Free — rate-limited |
| **Paid** | Optional Moonshot example; not configured by default | Per-token billing |

The routing priority, fallback chain, and all model definitions are in a single source of truth:

**→ [`aria_models/models.yaml`](aria_models/models.yaml)**

This file defines every model id, provider, tier, context window, and pricing. Nothing else should duplicate this information.

---

## Active Models

The active IDs, configured names, provider targets, and task assignments are listed in the generated [model reference](docs/reference/models.md). Their source is [`aria_models/models.yaml`](aria_models/models.yaml).

Usage reports show the model returned by the provider when it is available. If the provider does not report it, the dashboard uses the configured catalog name; it does not invent an alias-to-name mapping.

## How It Works

```
Aria (or Agent)
     │
     ▼
LiteLLM Router
     ├─► Sentiment + semantic embeddings: MLX (host:8080)
     └─► General: OpenRouter Free Models Router
```

- LiteLLM receives a catalog model alias (for example, `litellm/<model-id>`)
- Routes to the correct provider based on `models.yaml` configuration
- OpenRouter chooses a currently available free model compatible with request features
- No fixed fallback is active by default; the catalog includes an optional example
- The daily quota is shared out by the `allowance:` block of `models.yaml` (reserves for the operator's chat and jobs, the rest for the agent's own work); the limit itself is read from the provider
- The Moonshot skill needs a configured model before it can be used
- The selected local implementation for sentiment and embeddings is configured by `task_models` in `models.yaml`
- All usage is tracked for cost monitoring

---

## Focus-to-Model Mapping

Each focus persona has a model hint for optimal routing. These mappings are defined in `aria_mind/soul/focus.py` with the canonical model names from `models.yaml`.

---

## Configuration

- Model catalog and routing: [`aria_models/models.yaml`](aria_models/models.yaml)
- Model loader: [`aria_models/loader.py`](aria_models/loader.py)
- LiteLLM proxy config: [`stacks/brain/litellm-config.yaml`](stacks/brain/litellm-config.yaml)
- Model documentation: [`aria_models/README.md`](aria_models/README.md)

To regenerate LiteLLM config from models.yaml:

```bash
python scripts/generate_litellm_config.py
```

To benchmark local models:

```bash
python tests/load/benchmark_models.py
```

---

## Related

- [ARCHITECTURE.md](ARCHITECTURE.md) — System design overview
- [DEPLOYMENT.md](DEPLOYMENT.md) — How to set up MLX server and configure API keys
