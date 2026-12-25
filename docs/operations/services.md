# Services, images and ports

The owner of these facts is `stacks/brain/docker-compose.yml`. The table below is kept by hand.

## Docker Stack

| Service | Image | Port (host) | Profile | Description |
|---------|-------|-------------|---------|-------------|
| **aria-db** | pgvector/pgvector:1.0.0-pg17 | — (internal) | default | PostgreSQL 17 + pgvector; application and LiteLLM use separate schemas |
| **aria-browser** | ghcr.io/browserless/chromium:v2.66.0 | — (internal) | default | Headless browser automation |
| **aria-engine** | Custom (Python) | — (internal) | default | Aria Engine AI gateway (health on :8081 inside the container) |
| **tor-proxy** | dperson/torproxy:latest | 9050, 9051 | tor | Privacy proxy |
| **certs-init** | alpine:3.20.6 | — | default | TLS certificate generation (oneshot) |
| **traefik** | traefik:v3.8.3 | 8088, 8443, 8081 | default | HTTPS reverse proxy + dashboard |
| **litellm** | ghcr.io/berriai/litellm:v1.114.2 | — (internal) | default | LLM model router |
| **aria-ollama** | ollama/ollama:0.17.7 | — (internal) | local-models | Optional containerized Ollama server |
| **aria-ollama-models** | ollama/ollama:0.17.7 | — | local-models | One-shot pull job for selected Ollama models |
| **aria-strata** | ghcr.io/niko1221/strata:0.2.41-cuda13 | 8083 | strata | Optional chat model on an NVIDIA card |
| **aria-images** | ghcr.io/leejet/stable-diffusion.cpp:master-vulkan, by digest | — (internal) | images | Optional model that draws, on the processor ([pictures.md](pictures.md)) |
| **aria-images-models** | alpine:3.20.6 | — | images | One-shot download of its files, checked by SHA-256 |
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

> **22 services defined**: 12 without a profile (`certs-init` runs once and exits) + 1 tor + 3 monitoring + 1 tracing + 2 local-models + 1 strata + 2 images. Optional profiles need not be active; see [host-services.md](host-services.md) for local-model choices.
> Ports are changed on the Settings page. Traefik uses `TRAEFIK_HTTP_PORT` (8088 in a new settings file; the compose file falls back to 8080), `TRAEFIK_HTTPS_PORT` (default 8443), `TRAEFIK_DASH_PORT` (default 8081).
> aria-web port uses `ARIA_WEB_PORT` (default 5050; macOS reserves 5000).

**Volumes:** `aria_pg_data` · `aria_ollama_models` · `aria_strata_data` · `aria_image_models` · `prometheus_data` · `grafana_data` · `aria_data` · `aria_logs`

**Networks:** `frontend` · `backend` · `data` · `monitoring` · `sandbox-net` · `sandbox-egress` · `docker-api` (all bridge; `sandbox-net` and `docker-api` are internal)

### Dependency Chain

```
certs-init (completed) ──► traefik
aria-db (healthy) ──► aria-api (healthy) ──► aria-brain
litellm ──► aria-engine, aria-brain, aria-api, aria-web
MLX-VLM Server (host:8080 by default) ◄── LiteLLM (default sentiment and embedding selections)
```
