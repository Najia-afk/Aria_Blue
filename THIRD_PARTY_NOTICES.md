# Third-party notices

Generated from `src/api/data/stack_components.json` by `scripts/component_inventory.py`; its `--check` mode fails when this page is out of date. Do not edit it. The map of all documents: [docs/index.md](docs/index.md).

Every component the stack is made of, with its version and licence. The policy is `src/api/data/component_policy.yaml`: open source, free, commercial use allowed; a copyleft licence only for a separate service that runs unmodified. A licence is read from the installed package or from what the repository states, never downloaded; what could be read from neither is **to confirm**. Each package carries its own licence text in its installed metadata; a vendored front-end file carries it in its header.

| Standing | Components |
|---|---|
| allowed | 130 |
| separate service | 0 |
| exception | 6 |
| to confirm | 47 |
| not allowed | 0 |

## Exceptions

| Component | Licence | Since | Decision | Reason |
|---|---|---|---|---|
| certifi | MPL-2.0 | 2026-12-19 | to decide | file-level copyleft; imported unmodified, no MPL file is changed |
| psycopg | LGPL-3.0-only | 2026-12-19 | to decide | the database driver of aria-api, loaded unmodified by SQLAlchemy and replaceable as an installed package |
| psycopg-binary | LGPL-3.0-only | 2026-12-19 | to decide | the binary build of psycopg, same use |
| psycopg2-binary | LGPL-3.0-or-later | 2026-12-19 | to decide | installed in aria-web and imported by nothing; leaves with its requirement line |
| tqdm | MPL-2.0 AND MIT | 2026-12-19 | to decide | file-level copyleft; imported unmodified |

## Python packages

| Component | Version | Where | Licence | Read from | Standing |
|---|---|---|---|---|---|
| aiohappyeyeballs | 2.7.1 | aria-api, aria-brain, aria-engine | PSF-2.0 | installed metadata (classifier) | allowed |
| aiohttp | 3.14.4 | aria-brain, aria-engine | Apache-2.0 AND MIT | installed metadata (License-Expression) | allowed |
| aiohttp | 3.14.5 | aria-api | Apache-2.0 AND MIT | installed metadata (License-Expression) | allowed |
| aiosignal | 1.4.0 | aria-api, aria-brain, aria-engine | Apache-2.0 | installed metadata (classifier) | allowed |
| annotated-doc | 0.0.5 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| annotated-types | 0.8.0 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| anyio | 4.12.1 | aria-sandbox | MIT | installed metadata (License-Expression) | allowed |
| anyio | 4.15.1 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| apscheduler | 3.11.3 | aria-api, aria-brain, aria-engine | MIT | installed metadata (classifier) | allowed |
| asyncpg | 0.31.0 | aria-brain, aria-engine | Apache-2.0 | installed metadata (License-Expression) | allowed |
| attrs | 26.1.0 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| blinker | 1.9.0 | aria-web | MIT | installed metadata (classifier) | allowed |
| boto3 | 1.45.5 | aria-api, aria-brain, aria-engine | – | to confirm | to confirm |
| botocore | 1.45.5 | aria-api, aria-brain, aria-engine | – | to confirm | to confirm |
| cachetools | 7.3.6 | aria-api, aria-brain, aria-engine | – | to confirm | to confirm |
| certifi | 2026.11.20 | aria-api, aria-brain, aria-engine | – | to confirm | to confirm |
| certifi | 2026.2.25 | aria-sandbox | MPL-2.0 | installed metadata (classifier) | exception |
| certifi | 2026.7.22 | aria-web | MPL-2.0 | installed metadata (classifier) | exception |
| cffi | 2.1.1 | aria-brain, aria-engine, aria-web | MIT-0 | installed metadata (License-Expression) | allowed |
| charset-normalizer | 3.5.1 | aria-web | MIT | installed metadata (License) | allowed |
| charset-normalizer | 3.5.2 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License) | allowed |
| click | 8.5.0 | aria-api, aria-brain, aria-engine, aria-web | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| cloudpickle | 3.1.2 | aria-api | BSD-3-Clause | installed metadata (classifier) | allowed |
| cross-web | 0.7.0 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| cross-web | 0.9.0 | aria-brain, aria-engine | – | to confirm | to confirm |
| cryptography | 50.0.1 | aria-web | Apache-2.0 OR BSD-3-Clause | installed metadata (License-Expression) | allowed |
| cryptography | 50.0.2 | aria-brain, aria-engine | Apache-2.0 OR BSD-3-Clause | installed metadata (License-Expression) | allowed |
| fastapi | 0.168.3 | aria-api, aria-brain, aria-engine | – | to confirm | to confirm |
| fastuuid | 0.14.0 | aria-api, aria-brain, aria-engine | BSD-3-Clause | installed metadata (classifier) | allowed |
| filelock | 4.0.12 | aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| filelock | 4.2.2 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| flask | 3.1.3 | aria-web | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| flask-cors | 6.0.5 | aria-web | MIT | installed metadata (License-Expression) | allowed |
| flask-wtf | 1.3.0 | aria-web | BSD-3-Clause | installed metadata (classifier) | allowed |
| frozenlist | 1.8.0 | aria-api, aria-brain, aria-engine | Apache-2.0 | installed metadata (License) | allowed |
| fsspec | 2026.9.0 | aria-api, aria-brain, aria-engine | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| gevent | 26.9.0 | aria-web | MIT | installed metadata (License) | allowed |
| graphql-core | 3.3.0 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| graphql-core | 3.3.2 | aria-brain, aria-engine | – | to confirm | to confirm |
| greenlet | 3.5.6 | aria-api, aria-brain, aria-engine, aria-web | MIT AND PSF-2.0 | installed metadata (License-Expression) | allowed |
| gunicorn | 26.2.0 | aria-web | MIT | installed metadata (License-Expression) | allowed |
| h11 | 0.16.0 | aria-api, aria-brain, aria-engine, aria-sandbox | MIT | installed metadata (classifier) | allowed |
| h2 | 4.4.1 | aria-api, aria-brain, aria-engine | – | to confirm | to confirm |
| hf-xet | 1.6.0 | aria-brain, aria-engine | Apache-2.0 | installed metadata (License-Expression) | allowed |
| hf-xet | 1.7.0 | aria-api | Apache-2.0 | installed metadata (License-Expression) | allowed |
| hpack | 4.2.0 | aria-api, aria-brain, aria-engine | – | to confirm | to confirm |
| httpcore | 1.0.9 | aria-api, aria-brain, aria-engine, aria-sandbox | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| httpcore2 | 2.13.1 | aria-brain, aria-engine | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| httpcore2 | 2.14.0 | aria-api | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| httptools | 0.8.0 | aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| httptools | 0.9.0 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| httpx | 0.29.0 | aria-api, aria-brain, aria-engine, aria-sandbox | – | to confirm | to confirm |
| httpx-sse | 0.4.3 | aria-brain, aria-engine | MIT | installed metadata (License) | allowed |
| httpx2 | 2.13.1 | aria-brain, aria-engine | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| httpx2 | 2.14.0 | aria-api | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| huggingface-hub | 1.33.0 | aria-brain, aria-engine | Apache-2.0 | installed metadata (classifier) | allowed |
| huggingface-hub | 2.2.0 | aria-api | Apache-2.0 | installed metadata (classifier) | allowed |
| hyperframe | 6.1.0 | aria-api, aria-brain, aria-engine | – | to confirm | to confirm |
| idna | 3.11 | aria-sandbox | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| idna | 3.20 | aria-api, aria-brain, aria-engine, aria-web | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| importlib-metadata | 8.9.0 | aria-api, aria-brain, aria-engine | – | to confirm | to confirm |
| iniconfig | 2.3.0 | aria-brain, aria-engine, aria-sandbox | MIT | installed metadata (License-Expression) | allowed |
| itsdangerous | 2.2.0 | aria-web | BSD-3-Clause | installed metadata (classifier) | allowed |
| jinja2 | 3.1.6 | aria-api, aria-brain, aria-engine, aria-web | BSD-3-Clause | installed metadata (classifier) | allowed |
| jiter | 0.17.0 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| jmespath | 1.1.0 | aria-api, aria-brain, aria-engine | – | to confirm | to confirm |
| joblib | 1.6.0 | aria-api | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| jsonschema | 4.26.0 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| jsonschema-specifications | 2025.9.1 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| litellm | 1.114.2 | aria-api, aria-brain, aria-engine | – | to confirm | to confirm |
| markupsafe | 3.0.3 | aria-web | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| markupsafe | 3.0.4 | aria-api, aria-brain, aria-engine | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| mcp | 1.30.0 | aria-brain, aria-engine | MIT | installed metadata (classifier) | allowed |
| multidict | 6.9.1 | aria-brain, aria-engine | Apache-2.0 | installed metadata (License) | allowed |
| multidict | 7.1.0 | aria-api | Apache-2.0 | installed metadata (License-Expression) | allowed |
| narwhals | 2.27.1 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| numpy | 2.5.4 | aria-api | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | installed metadata (License-Expression) | allowed |
| openai | 3.24.0 | aria-brain, aria-engine | Apache-2.0 | installed metadata (License-Expression) | allowed |
| openai | 3.35.1 | aria-api | Apache-2.0 | installed metadata (License-Expression) | allowed |
| opentelemetry-api | 1.45.0 | aria-brain, aria-engine | Apache-2.0 | installed metadata (License-Expression) | allowed |
| opentelemetry-api | 1.45.1 | aria-api | Apache-2.0 | installed metadata (License-Expression) | allowed |
| packaging | 26.0 | aria-sandbox | Apache-2.0 OR BSD-2-Clause | installed metadata (License-Expression) | allowed |
| packaging | 26.3 | aria-api, aria-brain, aria-engine | Apache-2.0 OR BSD-2-Clause | installed metadata (License-Expression) | allowed |
| pgvector | 0.5.0 | aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| pgvector | 0.5.1 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| pluggy | 1.6.0 | aria-brain, aria-engine, aria-sandbox | MIT | installed metadata (classifier) | allowed |
| prometheus-client | 0.26.0 | aria-api, aria-brain, aria-engine | Apache-2.0 AND BSD-2-Clause | installed metadata (License-Expression) | allowed |
| prometheus-fastapi-instrumentator | 8.1.0 | aria-api | ISC | installed metadata (License) | allowed |
| prometheus-fastapi-instrumentator | 8.1.1 | aria-brain, aria-engine | – | to confirm | to confirm |
| propcache | 0.5.4 | aria-api, aria-brain, aria-engine | Apache-2.0 | installed metadata (License) | allowed |
| psutil | 7.2.2 | aria-api, aria-brain, aria-engine | BSD-3-Clause | installed metadata (License) | allowed |
| psycopg | 3.3.10 | aria-brain, aria-engine | – | to confirm | to confirm |
| psycopg | 3.3.6 | aria-api | LGPL-3.0-only | installed metadata (License-Expression) | exception |
| psycopg-binary | 3.3.10 | aria-brain, aria-engine | – | to confirm | to confirm |
| psycopg-binary | 3.3.6 | aria-api | LGPL-3.0-only | installed metadata (License-Expression) | exception |
| psycopg2-binary | 2.9.13 | aria-web | LGPL-3.0-or-later | installed metadata (classifier) | exception |
| pycparser | 3.0 | aria-brain, aria-engine, aria-web | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| pydantic | 2.13.5 | aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| pydantic | 2.14.4 | aria-api | – | to confirm | to confirm |
| pydantic-core | 2.46.5 | aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| pydantic-core | 2.50.5 | aria-api | – | to confirm | to confirm |
| pydantic-settings | 2.15.0 | aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| pydantic-settings | 2.16.0 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| pygments | 2.19.2 | aria-sandbox | BSD-3-Clause | installed metadata (classifier) | allowed |
| pygments | 2.21.0 | aria-brain, aria-engine | BSD-2-Clause | installed metadata (License-Expression) | allowed |
| pyjwt | 2.15.1 | aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| pyopenssl | 26.4.0 | aria-web | Apache-2.0 | installed metadata (classifier) | allowed |
| pytest | 9.1.1 | aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| pytest | 9.2.0 | aria-sandbox | – | to confirm | to confirm |
| pytest-asyncio | 1.4.0 | aria-brain, aria-engine | Apache-2.0 | installed metadata (License-Expression) | allowed |
| python-dateutil | 2.9.0.post0 | aria-api | Apache-2.0 AND BSD-3-Clause | installed metadata (classifier) | allowed |
| python-dateutil | 4.0.0 | aria-brain, aria-engine | – | to confirm | to confirm |
| python-dotenv | 1.2.4 | aria-api, aria-brain, aria-engine | BSD-3-Clause | installed metadata (License) | allowed |
| python-multipart | 0.0.32 | aria-api, aria-brain, aria-engine | Apache-2.0 | installed metadata (License-Expression) | allowed |
| pyyaml | 6.0.3 | aria-api, aria-brain, aria-engine | MIT | installed metadata (classifier) | allowed |
| pyyaml | 6.0.5 | aria-sandbox | – | to confirm | to confirm |
| referencing | 0.37.0 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| regex | 2026.9.29 | aria-api, aria-brain, aria-engine | Apache-2.0 AND CNRI-Python | installed metadata (License-Expression) | allowed |
| requests | 2.34.2 | aria-api, aria-brain, aria-engine, aria-web | Apache-2.0 | installed metadata (classifier) | allowed |
| rpds-py | 2026.9.1 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| s3transfer | 0.19.4 | aria-api, aria-brain, aria-engine | – | to confirm | to confirm |
| scikit-learn | 1.9.1 | aria-api | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| scipy | 1.18.1 | aria-api | BSD-3-Clause | installed metadata (classifier) | allowed |
| six | 1.17.0 | aria-api | MIT | installed metadata (classifier) | allowed |
| sniffio | 1.3.1 | aria-api, aria-brain, aria-engine | Apache-2.0 AND MIT | installed metadata (classifier) | allowed |
| sqlalchemy | 2.1.10 | aria-api, aria-brain, aria-engine | – | to confirm | to confirm |
| sse-starlette | 3.5.0 | aria-brain, aria-engine | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| starlette | 1.7.0 | aria-brain, aria-engine | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| starlette | 1.9.0 | aria-api | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| strawberry-graphql | 0.336.0 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| strawberry-graphql | 0.347.3 | aria-brain, aria-engine | – | to confirm | to confirm |
| structlog | 24.4.0 | aria-brain, aria-engine | MIT OR Apache-2.0 | installed metadata (License-Expression) | allowed |
| structlog | 25.5.0 | aria-sandbox | MIT OR Apache-2.0 | installed metadata (License-Expression) | allowed |
| threadpoolctl | 3.7.0 | aria-api | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| tiktoken | 0.14.0 | aria-api, aria-brain, aria-engine | – | to confirm | to confirm |
| tokenizers | 0.23.2 | aria-brain, aria-engine | Apache-2.0 | installed metadata (classifier) | allowed |
| tokenizers | 0.23.3 | aria-api | Apache-2.0 | installed metadata (classifier) | allowed |
| tqdm | 4.70.1 | aria-api, aria-brain, aria-engine | MPL-2.0 AND MIT | installed metadata (License) | exception |
| truststore | 0.10.4 | aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| truststore | 0.10.5 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| typing-extensions | 4.16.0 | aria-api, aria-brain, aria-engine | PSF-2.0 | installed metadata (License-Expression) | allowed |
| typing-inspection | 0.4.4 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| tzdata | 2026.6 | aria-brain, aria-engine | – | to confirm | to confirm |
| tzlocal | 5.4.4 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| urllib3 | 2.8.0 | aria-api, aria-brain, aria-engine, aria-web | MIT | installed metadata (License-Expression) | allowed |
| uvicorn | 0.58.0 | aria-api, aria-brain, aria-engine | – | to confirm | to confirm |
| uvloop | 0.23.0 | aria-api, aria-brain, aria-engine | Apache-2.0 AND MIT | installed metadata (classifier) | allowed |
| watchfiles | 1.3.0 | aria-api, aria-brain, aria-engine | MIT | installed metadata (classifier) | allowed |
| websockets | 14.2 | aria-brain, aria-engine | BSD-3-Clause | installed metadata (classifier) | allowed |
| websockets | 17.2 | aria-api | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| werkzeug | 3.1.8 | aria-web | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| wtforms | 3.2.2 | aria-web | BSD-3-Clause | installed metadata (classifier) | allowed |
| yarl | 1.25.1 | aria-api, aria-brain, aria-engine | Apache-2.0 | installed metadata (License) | allowed |
| zipp | 4.1.1 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| zope-event | 6.2 | aria-web | ZPL-2.1 | installed metadata (License-Expression) | allowed |
| zope-interface | 8.6 | aria-web | ZPL-2.1 | installed metadata (License-Expression) | allowed |

## Images

| Component | Version | Where | Licence | Read from | Standing |
|---|---|---|---|---|---|
| alpine | 3.20.6 | stacks/brain/docker-compose.yml: certs-init | – | to confirm | to confirm |
| dpage/pgadmin4 | 9.20.0 | stacks/brain/docker-compose.yml: pgadmin | – | to confirm | to confirm |
| dperson/torproxy | latest | stacks/brain/docker-compose.yml: tor-proxy | – | to confirm | to confirm |
| ghcr.io/berriai/litellm | v1.114.2 | stacks/brain/docker-compose.yml: litellm | – | to confirm | to confirm |
| ghcr.io/browserless/chromium | v2.66.0 | stacks/brain/docker-compose.yml: aria-browser | – | to confirm | to confirm |
| grafana/grafana | 13.1.0 | stacks/brain/docker-compose.yml: grafana | – | to confirm | to confirm |
| jaegertracing/all-in-one | 1.76.0 | stacks/brain/docker-compose.yml: jaeger | – | to confirm | to confirm |
| pgvector/pgvector | 1.0.0-pg17 | stacks/brain/docker-compose.yml: aria-db | – | to confirm | to confirm |
| prom/prometheus | v3.17.0 | stacks/brain/docker-compose.yml: prometheus | – | to confirm | to confirm |
| python | 3.13-alpine | stacks/sandbox/Dockerfile | – | to confirm | to confirm |
| python | 3.13-slim | Dockerfile, src/api/Dockerfile, src/web/Dockerfile | – | to confirm | to confirm |
| tecnativa/docker-socket-proxy | 0.2.0 | stacks/brain/docker-compose.yml: docker-socket-proxy | – | to confirm | to confirm |
| traefik | v3.8.3 | stacks/brain/docker-compose.yml: traefik | – | to confirm | to confirm |

## Models

| Component | Version | Where | Licence | Read from | Standing |
|---|---|---|---|---|---|
| embedding | ollama/nomic-embed-text | aria_models/models.yaml | – | to confirm | to confirm |
| kimi | moonshot/kimi-k2.5 | aria_models/models.yaml | – | to confirm | to confirm |
| qwen3.5_mlx | openai/mlx-community/Qwen3.5-4B-MLX-4bit | aria_models/models.yaml | – | to confirm | to confirm |
| sentiment_tiny | ollama/qwen2.5:0.5b | aria_models/models.yaml | – | to confirm | to confirm |
| trinity | openrouter/openrouter/free | aria_models/models.yaml | – | to confirm | to confirm |
| trinity_backup | openrouter/nvidia/nemotron-3.5-lightning:free | aria_models/models.yaml | – | to confirm | to confirm |

## Front-end libraries

| Component | Version | Where | Licence | Read from | Standing |
|---|---|---|---|---|---|
| Chart.js | unpinned, 4 and 4.4.1 | src/web/static/vendor/versions.json (remote) | MIT | src/web/static/vendor/versions.json | allowed |
| CodeMirror | 5.65.16 | src/web/static/vendor/versions.json (remote) | MIT | src/web/static/vendor/versions.json | allowed |
| cytoscape | 3.34.3 | src/web/static/vendor/versions.json | MIT | src/web/static/vendor/versions.json | allowed |
| highlight.js | 11.9.0 | src/web/static/vendor/versions.json (remote) | BSD-3-Clause | src/web/static/vendor/versions.json | allowed |
| Inter and JetBrains Mono | unpinned (Google Fonts css2) | src/web/static/vendor/versions.json (remote) | OFL-1.1 | src/web/static/vendor/versions.json | allowed |
| marked | unpinned | src/web/static/vendor/versions.json (remote) | MIT | src/web/static/vendor/versions.json | allowed |
| plotly.js | 2.27.0 | src/web/static/vendor/versions.json (remote) | MIT | src/web/static/vendor/versions.json | allowed |
| vis-network | 10.0.2 | src/web/static/vendor/versions.json | Apache-2.0 OR MIT | src/web/static/vendor/versions.json | allowed |
