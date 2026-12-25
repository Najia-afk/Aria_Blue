# Container images

Generated from `src/api/data/stack_components.json` by `scripts/component_inventory.py`. Edit the inventory owners, not this file.

| Component | Version | Where | Licence | Read from | Standing |
|---|---|---|---|---|---|
| alpine | 3.20.6 | stacks/brain/docker-compose.yml: aria-images-models, stacks/brain/docker-compose.yml: certs-init | – | to confirm | to confirm |
| dpage/pgadmin4 | 9.20.0 | stacks/brain/docker-compose.yml: pgadmin | – | to confirm | to confirm |
| dperson/torproxy | latest | stacks/brain/docker-compose.yml: tor-proxy | – | to confirm | to confirm |
| ghcr.io/berriai/litellm | v1.114.2 | stacks/brain/docker-compose.yml: litellm | – | to confirm | to confirm |
| ghcr.io/browserless/chromium | v2.66.0 | stacks/brain/docker-compose.yml: aria-browser | – | to confirm | to confirm |
| ghcr.io/leejet/stable-diffusion.cpp | master-vulkan | stacks/brain/docker-compose.yml: aria-images | MIT | src/api/data/component_policy.yaml: https://github.com/leejet/stable-diffusion.cpp/blob/master/LICENSE (2026-12-25) | allowed |
| ghcr.io/niko1221/strata | 0.2.41-cuda13 | stacks/brain/docker-compose.yml: aria-strata | MIT | src/api/data/component_policy.yaml: https://github.com/Niko1221/Strata/blob/main/LICENSE (2026-12-24) | allowed |
| grafana/grafana | 13.1.0 | stacks/brain/docker-compose.yml: grafana | – | to confirm | to confirm |
| jaegertracing/all-in-one | 1.76.0 | stacks/brain/docker-compose.yml: jaeger | – | to confirm | to confirm |
| ollama/ollama | 0.17.7 | stacks/brain/docker-compose.yml: aria-ollama, stacks/brain/docker-compose.yml: aria-ollama-models | – | to confirm | to confirm |
| pgvector/pgvector | 1.0.0-pg17 | stacks/brain/docker-compose.yml: aria-db | – | to confirm | to confirm |
| prom/prometheus | v3.17.0 | stacks/brain/docker-compose.yml: prometheus | – | to confirm | to confirm |
| python | 3.14-slim | Dockerfile, src/api/Dockerfile, src/web/Dockerfile, stacks/sandbox/Dockerfile | – | to confirm | to confirm |
| tecnativa/docker-socket-proxy | 0.2.0 | stacks/brain/docker-compose.yml: docker-socket-proxy | – | to confirm | to confirm |
| traefik | v3.8.3 | stacks/brain/docker-compose.yml: traefik | – | to confirm | to confirm |
