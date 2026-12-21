# Services, images and ports

The owner of these facts is `stacks/brain/docker-compose.yml`. The table below is kept by hand until a page generated from that file replaces it.

## Docker Stack

| Service | Image | Port (host) | Profile | Description |
|---------|-------|-------------|---------|-------------|
| **aria-db** | pgvector/pgvector:1.0.0-pg17 | — (internal) | default | PostgreSQL 17 + pgvector (dual database) |
| **aria-browser** | ghcr.io/browserless/chromium:v2.66.0 | — (internal) | default | Headless browser automation |
| **aria-engine** | Custom (Python) | — (internal) | default | Aria Engine AI gateway (health on :8081 inside the container) |
| **tor-proxy** | dperson/torproxy:latest | 9050, 9051 | tor | Privacy proxy |
| **certs-init** | alpine:3.20.6 | — | default | TLS certificate generation (oneshot) |
| **traefik** | traefik:v3.8.3 | 8080, 8443, 8081 | default | HTTPS reverse proxy + dashboard |
| **litellm** | ghcr.io/berriai/litellm:v1.114.2 | — (internal) | default | LLM model router |
| **aria-brain** | Custom (Python) | — | default | Agent runtime |
| **aria-web** | Custom (Flask) | 5050 | default | Dashboard UI |
| **aria-api** | Custom (FastAPI) | 8000 | default | REST API backend |
| **docker-socket-proxy** | tecnativa/docker-socket-proxy:0.2.0 | — (internal) | default | Restricted Docker API proxy |
| **prometheus** | prom/prometheus:v3.17.0 | 9090 | monitoring | Metrics collection |
| **grafana** | grafana/grafana:13.1.0 | 3001 | monitoring | Monitoring dashboards |
| **pgadmin** | dpage/pgadmin4:9.20.0 | 5051 | monitoring | Database admin UI |
| **aria-sandbox** | Custom (Python) | — (internal) | default | Isolated code execution (S-29) |
| **sandbox-egress** | Custom (Python) | — (internal) | default | Filtering proxy, the sandbox's only route to the internet |
| **jaeger** | jaegertracing/all-in-one:1.76.0 | 16686, 4317 | tracing | Distributed tracing |

> **17 services**: 12 without a profile (`certs-init` runs once and exits) + 1 tor profile + 3 monitoring profile + 1 tracing profile. The source of this table is `stacks/brain/docker-compose.yml`; other pages point here.
> Traefik ports use env vars: `TRAEFIK_HTTP_PORT` (default 8080), `TRAEFIK_HTTPS_PORT` (default 8443), `TRAEFIK_DASH_PORT` (default 8081).
> aria-web port uses `ARIA_WEB_PORT` (default 5050; macOS reserves 5000).

**Volumes:** `aria_pg_data` · `prometheus_data` · `grafana_data` · `aria_data` · `aria_logs`

**Networks:** `frontend` · `backend` · `data` · `monitoring` · `sandbox-net` · `sandbox-egress` · `docker-api` (all bridge; `sandbox-net` and `docker-api` are internal)

### Dependency Chain

```
certs-init (completed) ──► traefik
aria-db (healthy) ──► aria-api (healthy) ──► aria-brain
litellm ──► aria-engine, aria-brain, aria-api, aria-web
MLX-VLM Server (host:8080) ◄── LiteLLM (selected sentiment and embedding tasks)
```
