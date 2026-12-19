# Aria Blue ⚡️ — Model Routing

## Strategy

Aria uses a **free-first** strategy: MLX is reserved for sentiment classification; general work goes through OpenRouter's Free Models Router, with a static free-model fallback. Paid Moonshot calls are explicit only.

All routing goes through [LiteLLM](https://github.com/BerriAI/litellm) with automatic failover and spend tracking.

The provider limits the free-model requests of a day. The engine reads that limit and shares it out as an allowance, the `allowance:` block of `aria_models/models.yaml`: [docs/operations/configuration.md](docs/operations/configuration.md#api-keys). The catalog as a table, generated: [docs/reference/models.md](docs/reference/models.md). On the dashboard the models are one page, `/models`, with three tabs.

---

## Tier Priority

| Tier | Strategy | Cost |
|------|----------|------|
| **Local** | MLX sentiment + Ollama embeddings on Apple Silicon | Free |
| **Free** | OpenRouter Free Models Router + a static free fallback (`trinity_backup`) | Free — rate-limited |
| **Paid** | Explicit Moonshot/Kimi skill only | Per-token billing |

The routing priority, fallback chain, and all model definitions are in a single source of truth:

**→ [`aria_models/models.yaml`](aria_models/models.yaml)**

This file defines every model id, provider, tier, context window, and pricing. Nothing else should duplicate this information.

---

## Active Models

The active models, with what each id is for, are listed once, in [`aria_models/README.md`](aria_models/README.md#active-catalog). The product behind an id is named in `models.yaml` only.

## How It Works

```
Aria (or Agent)
     │
     ▼
LiteLLM Router
     ├─► Sentiment: MLX (host:8080)
     └─► General: OpenRouter Free Models Router
             └─► static free fallback (trinity_backup)
```

- LiteLLM receives a model alias (e.g., `litellm/qwen3.5_mlx`)
- Routes to the correct provider based on `models.yaml` configuration
- OpenRouter chooses a currently available free model compatible with request features
- Automatic fallback stays on free models; the daily account quota is not bypassed by model rotation
- The daily quota is shared out by the `allowance:` block of `models.yaml` (reserves for the operator's chat and jobs, the rest for the agent's own work); the limit itself is read from the provider
- Kimi is not part of automatic routing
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
