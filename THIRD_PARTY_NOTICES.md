# Third-party notices

Generated from `src/api/data/stack_components.json` by `scripts/component_inventory.py`; its `--check` mode fails when this page is out of date. Do not edit it. The map of all documents: [docs/index.md](docs/index.md).

Every component the stack is made of, with its version and licence. The policy is `src/api/data/component_policy.yaml`: open source, free, commercial use allowed; a copyleft licence only for a separate service that runs unmodified. A licence is read from the installed package or from what the repository states, never downloaded; what could be read from neither is **to confirm**. Each package carries its own licence text in its installed metadata; a vendored front-end file carries it in its header.

| Standing | Components |
|---|---|
| allowed | 135 |
| separate service | 0 |
| exception | 6 |
| to confirm | 41 |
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
| aiohttp | 3.14.3 | aria-brain | – | to confirm | to confirm |
| aiohttp | 3.14.4 | aria-engine | Apache-2.0 AND MIT | installed metadata (License-Expression) | allowed |
| aiohttp | 3.14.5 | aria-api | Apache-2.0 AND MIT | installed metadata (License-Expression) | allowed |
| aiosignal | 1.4.0 | aria-api, aria-brain, aria-engine | Apache-2.0 | installed metadata (classifier) | allowed |
| annotated-doc | 0.0.5 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| annotated-types | 0.8.0 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| anyio | 4.12.1 | aria-sandbox | – | to confirm | to confirm |
| anyio | 4.15.1 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| APScheduler | 3.11.3 | aria-api, aria-brain, aria-engine | MIT | installed metadata (classifier) | allowed |
| asyncpg | 0.31.0 | aria-brain, aria-engine | Apache-2.0 | installed metadata (License-Expression) | allowed |
| attrs | 26.1.0 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| blinker | 1.9.0 | aria-web | MIT | installed metadata (classifier) | allowed |
| certifi | 2026.10.18 | aria-api | MPL-2.0 | installed metadata (classifier) | exception |
| certifi | 2026.2.25 | aria-sandbox | – | to confirm | to confirm |
| certifi | 2026.7.22 | aria-brain, aria-engine, aria-web | MPL-2.0 | installed metadata (classifier) | exception |
| cffi | 2.1.1 | aria-brain, aria-engine, aria-web | MIT-0 | installed metadata (License-Expression) | allowed |
| charset-normalizer | 3.5.1 | aria-brain, aria-web | MIT | installed metadata (License) | allowed |
| charset-normalizer | 3.5.2 | aria-api, aria-engine | MIT | installed metadata (License) | allowed |
| click | 8.5.0 | aria-api, aria-brain, aria-engine, aria-web | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| cloudpickle | 3.1.2 | aria-api | BSD-3-Clause | installed metadata (classifier) | allowed |
| cross-web | 0.7.0 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| cryptography | 50.0.1 | aria-brain, aria-web | Apache-2.0 OR BSD-3-Clause | installed metadata (License-Expression) | allowed |
| cryptography | 50.0.2 | aria-engine | Apache-2.0 OR BSD-3-Clause | installed metadata (License-Expression) | allowed |
| fastapi | 0.141.1 | aria-brain | – | to confirm | to confirm |
| fastapi | 0.142.2 | aria-engine | MIT | installed metadata (License-Expression) | allowed |
| fastapi | 0.146.0 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| fastuuid | 0.14.0 | aria-api, aria-brain, aria-engine | BSD-3-Clause | installed metadata (classifier) | allowed |
| filelock | 4.0.12 | aria-engine | MIT | installed metadata (License-Expression) | allowed |
| filelock | 4.0.3 | aria-brain | – | to confirm | to confirm |
| filelock | 4.2.2 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| Flask | 3.1.3 | aria-web | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| flask-cors | 6.0.5 | aria-web | MIT | installed metadata (License-Expression) | allowed |
| Flask-WTF | 1.3.0 | aria-web | BSD-3-Clause | installed metadata (classifier) | allowed |
| frozenlist | 1.8.0 | aria-api, aria-brain, aria-engine | Apache-2.0 | installed metadata (License) | allowed |
| fsspec | 2026.9.0 | aria-api, aria-brain, aria-engine | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| gevent | 26.9.0 | aria-web | MIT | installed metadata (License) | allowed |
| graphql-core | 3.3.0 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| greenlet | 3.5.6 | aria-api, aria-brain, aria-engine, aria-web | MIT AND PSF-2.0 | installed metadata (License-Expression) | allowed |
| gunicorn | 26.2.0 | aria-web | MIT | installed metadata (License-Expression) | allowed |
| h11 | 0.16.0 | aria-api, aria-brain, aria-engine, aria-sandbox | MIT | installed metadata (classifier) | allowed |
| hf-xet | 1.6.0 | aria-brain, aria-engine | Apache-2.0 | installed metadata (License-Expression) | allowed |
| hf-xet | 1.7.0 | aria-api | Apache-2.0 | installed metadata (License-Expression) | allowed |
| httpcore | 1.0.9 | aria-api, aria-brain, aria-engine, aria-sandbox | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| httpcore2 | 2.13.1 | aria-brain, aria-engine | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| httpcore2 | 2.14.0 | aria-api | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| httptools | 0.8.0 | aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| httptools | 0.9.0 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| httpx | 0.28.1 | aria-api, aria-brain, aria-engine, aria-sandbox | BSD-3-Clause | installed metadata (classifier) | allowed |
| httpx-sse | 0.4.3 | aria-brain, aria-engine | MIT | installed metadata (License) | allowed |
| httpx2 | 2.13.1 | aria-brain, aria-engine | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| httpx2 | 2.14.0 | aria-api | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| huggingface_hub | 1.33.0 | aria-brain, aria-engine | Apache-2.0 | installed metadata (classifier) | allowed |
| huggingface_hub | 2.2.0 | aria-api | Apache-2.0 | installed metadata (classifier) | allowed |
| idna | 3.11 | aria-sandbox | – | to confirm | to confirm |
| idna | 3.20 | aria-api, aria-brain, aria-engine, aria-web | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| importlib_metadata | 9.0.1 | aria-api, aria-brain, aria-engine | Apache-2.0 | installed metadata (License-Expression) | allowed |
| iniconfig | 2.3.0 | aria-engine, aria-sandbox | MIT | installed metadata (License-Expression) | allowed |
| itsdangerous | 2.2.0 | aria-web | BSD-3-Clause | installed metadata (classifier) | allowed |
| Jinja2 | 3.1.6 | aria-api, aria-brain, aria-engine, aria-web | BSD-3-Clause | installed metadata (classifier) | allowed |
| jiter | 0.17.0 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| joblib | 1.6.0 | aria-api | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| jsonschema | 4.26.0 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| jsonschema-specifications | 2025.9.1 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| litellm | 1.82.0 | aria-api, aria-brain, aria-engine | MIT | installed metadata (classifier) | allowed |
| MarkupSafe | 3.0.3 | aria-brain, aria-web | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| MarkupSafe | 3.0.4 | aria-api, aria-engine | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| mcp | 1.30.0 | aria-brain, aria-engine | MIT | installed metadata (classifier) | allowed |
| multidict | 6.9.1 | aria-brain, aria-engine | Apache-2.0 | installed metadata (License) | allowed |
| multidict | 7.1.0 | aria-api | Apache-2.0 | installed metadata (License-Expression) | allowed |
| narwhals | 2.27.1 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| numpy | 2.5.4 | aria-api | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | installed metadata (License-Expression) | allowed |
| openai | 3.19.2 | aria-brain | – | to confirm | to confirm |
| openai | 3.24.0 | aria-engine | Apache-2.0 | installed metadata (License-Expression) | allowed |
| openai | 3.35.1 | aria-api | Apache-2.0 | installed metadata (License-Expression) | allowed |
| opentelemetry-api | 1.45.0 | aria-engine | Apache-2.0 | installed metadata (License-Expression) | allowed |
| opentelemetry-api | 1.45.1 | aria-api | Apache-2.0 | installed metadata (License-Expression) | allowed |
| packaging | 26.0 | aria-sandbox | – | to confirm | to confirm |
| packaging | 26.3 | aria-api, aria-brain, aria-engine | Apache-2.0 OR BSD-2-Clause | installed metadata (License-Expression) | allowed |
| pgvector | 0.5.0 | aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| pgvector | 0.5.1 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| pip | 25.3 | aria-sandbox | – | to confirm | to confirm |
| pip | 26.2.1 | aria-api, aria-brain, aria-engine, aria-web | – | to confirm | to confirm |
| pluggy | 1.6.0 | aria-engine, aria-sandbox | MIT | installed metadata (classifier) | allowed |
| prometheus_client | 0.26.0 | aria-api, aria-brain, aria-engine | Apache-2.0 AND BSD-2-Clause | installed metadata (License-Expression) | allowed |
| prometheus-fastapi-instrumentator | 8.1.0 | aria-api | ISC | installed metadata (License) | allowed |
| propcache | 0.5.4 | aria-api, aria-brain, aria-engine | Apache-2.0 | installed metadata (License) | allowed |
| psutil | 7.2.2 | aria-api | BSD-3-Clause | installed metadata (License) | allowed |
| psycopg | 3.3.6 | aria-api | LGPL-3.0-only | installed metadata (License-Expression) | exception |
| psycopg-binary | 3.3.6 | aria-api | LGPL-3.0-only | installed metadata (License-Expression) | exception |
| psycopg2-binary | 2.9.13 | aria-web | LGPL-3.0-or-later | installed metadata (classifier) | exception |
| pycparser | 3.0 | aria-brain, aria-engine, aria-web | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| pydantic | 2.13.5 | aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| pydantic | 2.14.1 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| pydantic_core | 2.46.5 | aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| pydantic_core | 2.50.1 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| pydantic-settings | 2.15.0 | aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| pydantic-settings | 2.16.0 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| Pygments | 2.19.2 | aria-sandbox | – | to confirm | to confirm |
| Pygments | 2.21.0 | aria-engine | BSD-2-Clause | installed metadata (License-Expression) | allowed |
| PyJWT | 2.15.0 | aria-brain | – | to confirm | to confirm |
| PyJWT | 2.15.1 | aria-engine | MIT | installed metadata (License-Expression) | allowed |
| pyOpenSSL | 26.4.0 | aria-web | Apache-2.0 | installed metadata (classifier) | allowed |
| pytest | 9.0.2 | aria-sandbox | – | to confirm | to confirm |
| pytest | 9.1.1 | aria-engine | MIT | installed metadata (License-Expression) | allowed |
| pytest-asyncio | 1.4.0 | aria-engine | Apache-2.0 | installed metadata (License-Expression) | allowed |
| python-dateutil | 2.9.0.post0 | aria-api | Apache-2.0 AND BSD-3-Clause | installed metadata (classifier) | allowed |
| python-dotenv | 1.2.3 | aria-brain | – | to confirm | to confirm |
| python-dotenv | 1.2.4 | aria-api, aria-engine | BSD-3-Clause | installed metadata (License) | allowed |
| python-multipart | 0.0.32 | aria-api, aria-brain, aria-engine | Apache-2.0 | installed metadata (License-Expression) | allowed |
| PyYAML | 6.0.3 | aria-api, aria-brain, aria-engine, aria-sandbox | MIT | installed metadata (classifier) | allowed |
| referencing | 0.37.0 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| regex | 2026.9.10 | aria-brain | – | to confirm | to confirm |
| regex | 2026.9.29 | aria-api, aria-engine | Apache-2.0 AND CNRI-Python | installed metadata (License-Expression) | allowed |
| requests | 2.34.2 | aria-api, aria-brain, aria-engine, aria-web | Apache-2.0 | installed metadata (classifier) | allowed |
| rpds-py | 2026.6.3 | aria-brain | – | to confirm | to confirm |
| rpds-py | 2026.9.1 | aria-api, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| scikit-learn | 1.9.1 | aria-api | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| scipy | 1.18.1 | aria-api | BSD-3-Clause | installed metadata (classifier) | allowed |
| six | 1.17.0 | aria-api | MIT | installed metadata (classifier) | allowed |
| sniffio | 1.3.1 | aria-api, aria-brain, aria-engine | Apache-2.0 AND MIT | installed metadata (classifier) | allowed |
| SQLAlchemy | 2.1.1 | aria-brain | – | to confirm | to confirm |
| SQLAlchemy | 2.1.3 | aria-engine | MIT | installed metadata (License-Expression) | allowed |
| SQLAlchemy | 2.1.5 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| sse-starlette | 3.4.11 | aria-brain | – | to confirm | to confirm |
| sse-starlette | 3.5.0 | aria-engine | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| starlette | 1.7.0 | aria-brain, aria-engine | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| starlette | 1.9.0 | aria-api | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| strawberry-graphql | 0.336.0 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| structlog | 24.4.0 | aria-brain, aria-engine | MIT OR Apache-2.0 | installed metadata (License-Expression) | allowed |
| structlog | 25.5.0 | aria-sandbox | – | to confirm | to confirm |
| threadpoolctl | 3.7.0 | aria-api | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| tiktoken | 0.14.0 | aria-api, aria-brain, aria-engine | – | to confirm | to confirm |
| tokenizers | 0.23.2 | aria-brain, aria-engine | Apache-2.0 | installed metadata (classifier) | allowed |
| tokenizers | 0.23.3 | aria-api | Apache-2.0 | installed metadata (classifier) | allowed |
| tqdm | 4.70.1 | aria-api, aria-brain, aria-engine | MPL-2.0 AND MIT | installed metadata (License) | exception |
| truststore | 0.10.4 | aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| truststore | 0.10.5 | aria-api | MIT | installed metadata (License-Expression) | allowed |
| typing_extensions | 4.16.0 | aria-api, aria-brain, aria-engine | PSF-2.0 | installed metadata (License-Expression) | allowed |
| typing-inspection | 0.4.4 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| tzlocal | 5.4.4 | aria-api, aria-brain, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| urllib3 | 2.8.0 | aria-api, aria-brain, aria-engine, aria-web | MIT | installed metadata (License-Expression) | allowed |
| uvicorn | 0.54.0 | aria-api, aria-brain, aria-engine | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| uvloop | 0.22.1 | aria-brain | – | to confirm | to confirm |
| uvloop | 0.23.0 | aria-api, aria-engine | Apache-2.0 AND MIT | installed metadata (classifier) | allowed |
| watchfiles | 1.3.0 | aria-api, aria-brain, aria-engine | MIT | installed metadata (classifier) | allowed |
| websockets | 14.2 | aria-brain, aria-engine | BSD-3-Clause | installed metadata (classifier) | allowed |
| websockets | 17.2 | aria-api | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| Werkzeug | 3.1.8 | aria-web | BSD-3-Clause | installed metadata (License-Expression) | allowed |
| WTForms | 3.2.2 | aria-web | BSD-3-Clause | installed metadata (classifier) | allowed |
| yarl | 1.25.1 | aria-api, aria-brain, aria-engine | Apache-2.0 | installed metadata (License) | allowed |
| zipp | 4.1.0 | aria-brain | – | to confirm | to confirm |
| zipp | 4.1.1 | aria-api, aria-engine | MIT | installed metadata (License-Expression) | allowed |
| zope.event | 6.2 | aria-web | ZPL-2.1 | installed metadata (License-Expression) | allowed |
| zope.interface | 8.6 | aria-web | ZPL-2.1 | installed metadata (License-Expression) | allowed |

## Images

| Component | Version | Where | Licence | Read from | Standing |
|---|---|---|---|---|---|
| alpine | 3.20.6 | stacks/brain/docker-compose.yml: certs-init | – | to confirm | to confirm |
| dpage/pgadmin4 | 8.14 | stacks/brain/docker-compose.yml: pgadmin | – | to confirm | to confirm |
| dperson/torproxy | latest | stacks/brain/docker-compose.yml: tor-proxy | – | to confirm | to confirm |
| ghcr.io/berriai/litellm | main-v1.81.12-stable | stacks/brain/docker-compose.yml: litellm | – | to confirm | to confirm |
| ghcr.io/browserless/chromium | v2.66.0 | stacks/brain/docker-compose.yml: aria-browser | – | to confirm | to confirm |
| grafana/grafana | 11.4.0 | stacks/brain/docker-compose.yml: grafana | – | to confirm | to confirm |
| jaegertracing/all-in-one | 1.62 | stacks/brain/docker-compose.yml: jaeger | – | to confirm | to confirm |
| pgvector/pgvector | 0.8.2-pg17 | stacks/brain/docker-compose.yml: aria-db | – | to confirm | to confirm |
| prom/prometheus | v2.51.0 | stacks/brain/docker-compose.yml: prometheus | – | to confirm | to confirm |
| python | 3.13-alpine | stacks/sandbox/Dockerfile | – | to confirm | to confirm |
| python | 3.13-slim | Dockerfile, src/api/Dockerfile, src/web/Dockerfile | – | to confirm | to confirm |
| tecnativa/docker-socket-proxy | 0.2.0 | stacks/brain/docker-compose.yml: docker-socket-proxy | – | to confirm | to confirm |
| traefik | v3.8.2 | stacks/brain/docker-compose.yml: traefik | – | to confirm | to confirm |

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
