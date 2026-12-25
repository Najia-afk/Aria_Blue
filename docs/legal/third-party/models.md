# Models

Generated from `src/api/data/stack_components.json` by `scripts/component_inventory.py`. Edit the inventory owners, not this file.

| Component | Version | Where | Licence | Read from | Standing |
|---|---|---|---|---|---|
| embedding | openai/mlx-community/embeddinggemma-2-4bit | aria_models/models.yaml | Apache-2.0 | src/api/data/component_policy.yaml: https://huggingface.co/google/embeddinggemma-2 (2026-12-19) | allowed |
| home_image | openai/flux2-klein-4b | aria_models/models.yaml | Apache-2.0 | src/api/data/component_policy.yaml: https://huggingface.co/black-forest-labs/FLUX.2-klein-4B, https://huggingface.co/Qwen/Qwen3-4B, https://huggingface.co/black-forest-labs/FLUX.2-small-decoder (2026-12-25) | allowed |
| ollama_embedding | ollama/qwen3-embedding:0.6b | aria_models/models.yaml | Apache-2.0 | src/api/data/component_policy.yaml: https://huggingface.co/Qwen/Qwen3-Embedding-0.6B (2026-12-19) | allowed |
| ollama_sentiment | ollama/qwen2.5:0.5b | aria_models/models.yaml | – | to confirm | to confirm |
| openrouter_free | openrouter/openrouter/free | aria_models/models.yaml | – | to confirm | to confirm |
| own_chat | os.environ/OWN_MODEL_ROUTE | aria_models/models.yaml | – | to confirm | to confirm |
| sentiment_local | openai/mlx-community/Qwen3.5-4B-MLX-4bit | aria_models/models.yaml | – | to confirm | to confirm |
| strata_chat | openai/qwen4-35b-a3b | aria_models/models.yaml | Apache-2.0 | src/api/data/component_policy.yaml: https://huggingface.co/Qwen/Qwen4-35B-A3B (2026-12-24) | allowed |
