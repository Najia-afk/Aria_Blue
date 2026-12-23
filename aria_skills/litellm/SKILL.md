---
name: aria-litellm
description: Manage LiteLLM proxy, models, and API spend tracking.
metadata: {"aria": {"emoji": "âš¡"}}
---

# aria-litellm

Manage LiteLLM proxy, query available models, track API spend and provider balances.

## Usage

```tool
litellm__<function>(<json_args>)
```

## Functions

### get_metrics
Return local LiteLLM skill usage metrics, not API spend logs or model usage.
The response contains `name`, `status`, `last_used`, `use_count`, `error_count`,
`error_rate`, and `avg_latency_ms`. The optional `limit` and `model` parameters
are accepted but ignored; they do not limit or filter the response.

```tool
litellm__get_metrics({})
```

## API Endpoints

- `GET /litellm/models` - List models
- `GET /litellm/health` - Health check
- `GET /litellm/spend` - Spend logs
- `GET /litellm/global-spend` - Global summary
- `GET /providers/balances` - Provider wallets

## Provider Configuration

| Provider | Env Variable | Currency |
|----------|-------------|----------|
| Kimi/Moonshot | `MOONSHOT_KIMI_KEY` | USD |
| OpenRouter | `OPEN_ROUTER_KEY` | USD |
| Local (MLX) | N/A | Free |
