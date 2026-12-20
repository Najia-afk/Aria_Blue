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

### litellm_models
List all available models.

```tool
# (no registered tool "litellm__litellm_models" - callable names are in `tools` returned by skill_guide__read)
```

### litellm_health
Check proxy health.

```tool
# (no registered tool "litellm__litellm_health" - callable names are in `tools` returned by skill_guide__read)
```

### litellm_spend
Get spend logs.

```tool
# (no registered tool "litellm__litellm_spend" - callable names are in `tools` returned by skill_guide__read)
```

### litellm_global_spend
Get total spend summary.

```tool
# (no registered tool "litellm__litellm_global_spend" - callable names are in `tools` returned by skill_guide__read)
```

### provider_balances
Get wallet balances from Kimi and OpenRouter.

```tool
# (no registered tool "litellm__provider_balances" - callable names are in `tools` returned by skill_guide__read)
```

Returns:
```json
{
  "<catalog-model-id>": {"provider": "<provider-name>", "status": "ok", "available": 17.72, "cash": 0, "voucher": 17.72},
  "openrouter": {"provider": "OpenRouter", "status": "ok", "limit": 10, "usage": 0.3, "remaining": 9.7}
}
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
