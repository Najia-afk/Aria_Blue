---
name: aria-health
description: System health monitoring for Aria services. Check database, LLM, and API connectivity.
metadata: {"aria": {"emoji": "💚", "always": true}}
---

# aria-health

System health monitoring for Aria services. Check connectivity to database, LLM, and external APIs.

## Usage

```tool
health__<function>(<json_args>)
```

## Functions

### check_all
Run health checks on all services and return summary.

```tool
# (no registered tool "health__check_all" - callable names are in `tools` returned by skill_guide__read)
```

**Returns:**
```json
{
  "status": "healthy",
  "services": {
    "database": {"status": "up", "latency_ms": 5},
    "litellm": {"status": "up"},
    "moltbook": {"status": "up"}
  }
}
```

### check_service
Check a specific service.

```tool
health__check_service({"service": "database"})
```

**Available services:**
- `database` (aria-db) - PostgreSQL connection
- `litellm` - LLM proxy/router
- `grafana` - Metrics dashboard
- `prometheus` - Metrics collection
- `traefik` - Reverse proxy
- `aria-api` - FastAPI backend
- `aria-web` - Flask frontend
- `aria-brain` - Core brain service
- `aria-browser` - Browserless Chrome
- `pgadmin` - Database admin
- `tor-proxy` - Tor anonymization

### get_metrics
Get system resource usage.

```tool
health__get_metrics({})
```

## API Endpoints

- `GET /health` - Overall health with uptime
- `GET /services` - All service statuses
- `GET /services/{name}` - Specific service status

## Service Endpoints

| Service | Internal URL |
|---------|--------------|
| Database | `postgres://aria_warehouse:5432` |
| LiteLLM | `http://litellm:4000` |
| Moltbook | `https://www.moltbook.com/api/v1` |

## Python Module

This skill wraps `/app/skills/aria_skills/health.py`
