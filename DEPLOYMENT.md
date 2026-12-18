# Autonomous Check Runtime

The engine's nightly check uses the `pytest_runner` skill directly with the
isolated `tests/unit` suite. It does not run live API integration tests or rely
on model availability. The image installs the `checks` dependency group, and
Compose mounts tests and project metadata read-only beneath `/app`.

After changes to runner dependencies or mounts, rebuild and recreate the engine:

```sh
docker compose -f stacks/brain/docker-compose.yml up -d --build aria-engine
```

Skill code is mounted at both `/aria_skills` and `/app/aria_skills` to prevent
the baked image from shadowing updated handlers. Reload the API after tool
manifest changes so its in-memory registry and YAML-backed cron configuration
are refreshed. Nonzero pytest exits and missing or uncollected tests are job
failures; test counts are derived from JUnit XML rather than agent claims.

# Aria Blue — Deployment & Operations Guide

> **Version**: 3.0.0 (aria_engine v3, multi-agent + artifact API)
> **Target**: Mac Mini — najia@192.168.1.53
> **Last updated**: 2026-02

For architecture overview see [ARCHITECTURE.md](ARCHITECTURE.md). For model details see [MODELS.md](MODELS.md). For skill details see [SKILLS.md](SKILLS.md). For rollback procedures see [ROLLBACK.md](ROLLBACK.md).

---

## Prerequisites

- SSH access: `ssh -i ~/.ssh/najia_mac_key najia@192.168.1.53`
- **macOS with Apple Silicon** (M1/M2/M3/M4) for Metal GPU acceleration
- Docker & Docker Compose installed on Mac Mini
- At least 5GB free disk space
- All Sprint 13 tests passing

---

## Quick Deploy

```bash
# 1. Run all tests first
pytest tests/ -v --timeout=60

# 2. Deploy (with automatic backup and rollback)
# Requires ARIA_DEPLOY_* vars in stacks/brain/.env (see .env.example)
./scripts/deploy_production.sh

# 3. Verify
./scripts/health_check.sh
```

The deploy script reads config from `stacks/brain/.env`:

| Variable | Purpose | Fallback |
|----------|---------|----------|
| `ARIA_DEPLOY_USER` | SSH user | `MAC_USER` |
| `ARIA_DEPLOY_HOST` | SSH host | `MAC_HOST` |
| `ARIA_DEPLOY_SSH_KEY` | SSH key path | `SSH_KEY_PATH` |
| `ARIA_DEPLOY_DIR` | Remote project root | *(required)* |
| `ARIA_DEPLOY_COMPOSE_FILE` | Compose file path | `stacks/brain/docker-compose.yml` |

Flags: `--dry-run` (preview), `--skip-backup`, `--rollback`.

## Detailed Steps

### 1. Pre-Deploy Checklist
- [ ] All unit tests pass: `pytest tests/unit/ -v`
- [ ] All integration tests pass: `pytest tests/integration/ -v`
- [ ] No legacy gateway references: `pytest tests/unit/test_no_openclaw.py -v`
- [ ] Load test acceptable: `bash tests/load/run_load_test.sh`
- [ ] Memory profile clean: `python tests/profiling/memory_profile.py --quick`
- [ ] Version bumped in pyproject.toml

### 2. Deploy
```bash
./scripts/deploy_production.sh
```

### 3. Post-Deploy Verification
```bash
# Health check
./scripts/health_check.sh

# Check metrics
curl http://192.168.1.53:8081/metrics | grep aria_build_info

# Check Grafana dashboard
open http://192.168.1.53:3000

# Tail logs
ssh -i ~/.ssh/najia_mac_key najia@192.168.1.53 \
  "cd /Users/najia/aria/stacks/brain && docker compose logs -f aria-brain --tail=50"
```

### 4. If Something Goes Wrong
See [ROLLBACK.md](ROLLBACK.md) for detailed rollback procedures.

```bash
# Quick rollback
./scripts/deploy_production.sh --rollback
```

### 5. First-Time Setup

```bash
git clone https://github.com/Najia-afk/Aria_moltbot.git
cd Aria_moltbot

# Option A: Automated (recommended)
./scripts/first-run.sh
# Generates secrets (DB, API keys, ADMIN_TOKEN, BROWSERLESS_TOKEN),
# randomizes all host ports (20000-60000), and prompts for optional API keys.
# Use --auto for non-interactive (secrets only, default ports).

# Option B: Manual
cp stacks/brain/.env.example stacks/brain/.env
nano stacks/brain/.env  # Fill in REQUIRED fields (marked in .env.example)
```

> **Windows:** Use `.\scripts\first-run.ps1` (supports `-Auto` flag for CI).

### 6. Start MLX Server (Metal GPU)

On macOS with Apple Silicon, MLX runs natively for GPU acceleration:

```bash
pip install mlx-lm
mlx_lm.server --model nightmedia/Qwen3-VLTO-8B-Instruct-qx86x-hi-mlx \
  --host 0.0.0.0 --port 8080 &
```

**Performance:** ~25-35 tokens/second on Metal GPU.

### 7. Start Docker Stack

```bash
cd stacks/brain
docker compose up -d
docker compose ps  # All services should be healthy

# Optional profiles
docker compose --profile monitoring up -d   # Prometheus + Grafana + pgAdmin
docker compose --profile sandbox up -d      # Isolated code execution sandbox
docker compose --profile tracing up -d      # Jaeger distributed tracing
```

### 8. Verify

```bash
# API health
curl http://localhost:8000/api/health

# aria_engine health
curl http://localhost:8081/health

# Prometheus metrics
curl http://localhost:8081/metrics | grep aria_
```

---

## API Keys

Configure in `.env`:

### OpenRouter (FREE models — recommended fallback)
1. Go to https://openrouter.ai/
2. Get free API key
3. Add to `.env`: `OPEN_ROUTER_KEY=sk-or-v1-...`

Curated free models in this repo:
- `trinity` — OpenRouter Free Models Router; selects a compatible free model per request
- `trinity_backup` — Qwen 3.8 27B, static free fallback

OpenRouter's free request quota is account-wide, not per key or model. As of 2026-09, it is 20 requests/minute and 50 or 1,000 requests/day depending on all-time credits purchased. Rotation improves availability, but cannot bypass that daily cap; monitor `GET /api/v1/key`.

### Moonshot/Kimi (Paid — explicit use only)
1. Go to https://platform.moonshot.cn/
2. Register and get API key
3. Add to `.env`: `MOONSHOT_KIMI_KEY=your_key_here`

---

## Environment Configuration (.env)

> **Canonical reference**: `stacks/brain/.env.example` (~65 variables, fully commented).
> The stack runs with defaults baked into `docker-compose.yml`. Override only what you need.

### Required Variables (must set before first deploy)

| Variable | Purpose | Example |
|----------|---------|---------|
| `DB_PASSWORD` | PostgreSQL password | `your_secure_password` |
| `LITELLM_MASTER_KEY` | LiteLLM admin key | `sk-litellm-...` |
| `WEB_SECRET_KEY` | Flask session secret | `openssl rand -hex 32` |
| `GRAFANA_PASSWORD` | Grafana admin password | `your_grafana_password` |
| `PGADMIN_PASSWORD` | pgAdmin login password | `your_pgadmin_password` |
| `ARIA_API_KEY` | API authentication key | `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `ARIA_ADMIN_KEY` | Admin API key | `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `ARIA_ADMIN_TOKEN` | Service control token | (auto-generated by `first-run.sh`) |
| `BROWSERLESS_TOKEN` | Headless Chrome auth | (auto-generated by `first-run.sh`) |

### Optional Variables by Category

| Category | Key Variables | Count |
|----------|--------------|-------|
| **Database** | `DB_USER`, `DB_NAME` | 3 |
| **CORS** | `CORS_ALLOWED_ORIGINS` | 1 |
| **API Routing** | `SERVICE_HOST`, `API_BASE_URL` | 2 |
| **Service URLs** | `ARIA_API_URL`, `ARIA_WEB_URL`, `LITELLM_URL`, `MLX_URL`, `MLX_ENABLED` | 5 |
| **Web** | `API_INTERNAL_URL` | 1 |
| **API Keys** | `OPEN_ROUTER_KEY`, `OPEN_ROUTER_KEY_DEEP`, `MOONSHOT_KIMI_KEY` | 3 |
| **Moltbook** | `MOLTBOOK_API_URL`, `MOLTBOOK_API_KEY`, `MOLTBOOK_TOKEN` | 3 |
| **Molt Church** | `MOLT_CHURCH_API_KEY`, `MOLT_CHURCH_URL`, `MOLT_CHURCH_AGENT` | 3 |
| **Monitoring** | `PGADMIN_EMAIL` | 1 |
| **Tracing** | `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_SERVICE_NAME` | 2 |
| **Browserless** | `BROWSERLESS_TOKEN` | 1 |
| **Traefik** | `TRAEFIK_DASHBOARD_USER`, `TRAEFIK_DASHBOARD_PASSWORD_HASH` | 2 |
| **Ports** | 16 port vars (`API_PORT`, `ARIA_WEB_PORT`, `LITELLM_PORT`, etc.) | 16 |
| **Network** | `MAC_LAN_IP`, `MAC_TAILSCALE_IP`, `NUC_HOST`, `NUC_USER`, `NUC_PASSWORD` | 5 |
| **Social** | Telegram (`BOT_TOKEN`, `CHAT_ID`), X/Twitter (7 vars) | 10 |
| **Tor** | `TOR_PROXY` | 1 |
| **Ollama** | `OLLAMA_URL`, `OLLAMA_MODEL` | 2 |
| **Email** | `ARIA_EMAIL`, SMTP config (6 vars) | 6 |
| **Engine** | `ENGINE_DEBUG`, `ENGINE_MEM_LIMIT`, `ENGINE_CPU_LIMIT`, `SKILL_BACKFILL_ON_STARTUP` | 4 |
| **Logging** | `LOG_FORMAT`, `LOG_LEVEL`, `API_WORKERS` | 3 |
| **Resources** | Per-service `*_MEM_LIMIT` / `*_CPU_LIMIT` (8 services) | 16 |
| **Auth** | `ARIA_ADMIN_KEY`, `ARIA_ADMIN_TOKEN` | 2 |
| **Service Control** | `ARIA_SERVICE_CONTROL_ENABLED`, restart/stop commands | 15 |
| **Deployment** | `ARIA_DEPLOY_USER`, `ARIA_DEPLOY_HOST`, `ARIA_DEPLOY_SSH_KEY`, `ARIA_DEPLOY_DIR` | 8 |
| **Sentiment** | `SENTIMENT_METHOD`, `SENTIMENT_MODEL` | 2 |
| **Internal URLs** | `GRAFANA_URL`, `PGADMIN_URL`, `PROMETHEUS_URL`, `WS_BASE_URL` | 4 |
| **Docker** | `DOCKER_SOCKET_PATH` | 1 |

### Ollama on macOS (persistent auto-start)

In this stack, Ollama is host-native on macOS (not a Docker Compose service), so Docker `restart:` policies do not manage it.
Use `launchd` (not `systemctl`) for auto-start and auto-restart.

1. Create `~/Library/LaunchAgents/com.najia.ollama.plist`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.najia.ollama</string>

  <key>ProgramArguments</key>
  <array>
    <string>/opt/homebrew/bin/ollama</string>
    <string>serve</string>
  </array>

  <key>EnvironmentVariables</key>
  <dict>
    <key>OLLAMA_HOST</key>
    <string>0.0.0.0:11434</string>
  </dict>

  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>

  <key>WorkingDirectory</key>
  <string>/Users/najia</string>
  <key>StandardOutPath</key>
  <string>/Users/najia/Library/Logs/ollama-launchd.out.log</string>
  <key>StandardErrorPath</key>
  <string>/Users/najia/Library/Logs/ollama-launchd.err.log</string>
</dict>
</plist>
```

2. Load and start the job:

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.najia.ollama.plist
launchctl enable gui/$(id -u)/com.najia.ollama
launchctl kickstart -k gui/$(id -u)/com.najia.ollama
```

3. Verify:

```bash
launchctl print gui/$(id -u)/com.najia.ollama | grep -E 'state =|program ='
curl -sS http://localhost:11434/api/tags
curl -sS http://localhost:8000/api/status/ollama
```

4. Disable/remove later (if needed):

```bash
launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/com.najia.ollama.plist
launchctl disable gui/$(id -u)/com.najia.ollama
```

<details>
<summary>Quick-start example (.env minimal)</summary>

```env
# Database
DB_PASSWORD=your_secure_password

# LiteLLM
LITELLM_MASTER_KEY=your_litellm_master_key

# Cloud Fallbacks
OPEN_ROUTER_KEY=sk-or-v1-...
MOONSHOT_KIMI_KEY=your_kimi_key

# Web
WEB_SECRET_KEY=your_flask_secret

# Monitoring
GRAFANA_PASSWORD=your_grafana_password
PGADMIN_PASSWORD=your_pgadmin_password

# API Auth
ARIA_API_KEY=your_api_key

# Host (your LAN IP)
SERVICE_HOST=192.168.1.x
```

</details>

---

## Database Architecture

**CRITICAL**: Aria and LiteLLM use **separate PostgreSQL databases** to prevent schema conflicts.

| Database | Purpose | Tables |
|----------|---------|--------|
| `aria_warehouse` | Aria's operational data | **26 tables** in `aria_data` schema (memories, goals, activities, knowledge, social, etc.) + **13 tables** in `aria_engine` schema (chat sessions, messages, cron, agent state, config, LLM models) |
| `litellm` | LiteLLM internals | LiteLLM_* tables (Prisma-managed) |

> 39 ORM models total. See `src/api/db/models.py` for complete schema definitions.

> LiteLLM's Prisma migrations can drop unrecognized tables. Separate databases prevent data loss.

### Initialization

The `init-scripts/` folder runs on first PostgreSQL startup:

1. `00-create-litellm-db.sh` — Creates the separate `litellm` database
2. `01-schema.sql` — Creates Aria's dual-schema tables (aria_data + aria_engine) with seed data

### Manual Access

```bash
# Connect to aria_warehouse (default DB_USER is 'admin')
docker exec -it aria-db psql -U ${DB_USER:-admin} -d aria_warehouse

# Connect to litellm
docker exec -it aria-db psql -U ${DB_USER:-admin} -d litellm

# List tables
\dt

# Quick row count
SELECT COUNT(*) FROM activity_log;
```

---

## Docker Stack

| Service | Image | Port (host) | Profile | Description |
|---------|-------|-------------|---------|-------------|
| **aria-db** | pgvector/pgvector:0.8.2-pg17 | — (internal) | default | PostgreSQL 17 + pgvector (dual database) |
| **aria-browser** | ghcr.io/browserless/chromium:v2.42.0 | 3000 | default | Headless browser automation |
| **aria-engine** | Custom (Python) | — (internal) | default | Aria Engine AI gateway (health on :8081) |
| **tor-proxy** | dperson/torproxy:latest | 9050, 9051 | tor | Privacy proxy |
| **certs-init** | alpine:3.20 | — | default | TLS certificate generation (oneshot) |
| **traefik** | traefik:v3.1 | 8080, 8443, 8081 | default | HTTPS reverse proxy + dashboard |
| **litellm** | ghcr.io/berriai/litellm:main-v1.81.12-stable | 18793 | default | LLM model router |
| **aria-brain** | Custom (Python) | — | default | Agent runtime |
| **aria-web** | Custom (Flask) | 5050 | default | Dashboard UI |
| **aria-api** | Custom (FastAPI) | 8000 | default | REST API backend |
| **docker-socket-proxy** | tecnativa/docker-socket-proxy:0.2 | — (internal) | default | Restricted Docker API proxy |
| **prometheus** | prom/prometheus:v2.51.0 | 9090 | monitoring | Metrics collection |
| **grafana** | grafana/grafana:11.4.0 | 3001 | monitoring | Monitoring dashboards |
| **pgadmin** | dpage/pgadmin4:8.14 | 5051 | monitoring | Database admin UI |
| **aria-sandbox** | Custom (Python) | — (internal) | default | Isolated code execution (S-29) |
| **jaeger** | jaegertracing/all-in-one:1.62 | 16686, 4317 | tracing | Distributed tracing |

> **16 services total**: 11 default (incl. aria-sandbox) + 1 tor profile + 3 monitoring profile + 1 tracing profile.
> Traefik ports use env vars: `TRAEFIK_HTTP_PORT` (default 8080), `TRAEFIK_HTTPS_PORT` (default 8443), `TRAEFIK_DASH_PORT` (default 8081).
> aria-web port uses `ARIA_WEB_PORT` (default 5050; macOS reserves 5000).

**Volumes:** `aria_pg_data` · `prometheus_data` · `grafana_data` · `aria_data` · `aria_logs`

**Networks:** `frontend` · `backend` · `data` · `monitoring` · `sandbox-net` (all bridge)

### Dependency Chain

```
certs-init (completed) ──► traefik
aria-db (healthy) ──► aria-api (healthy) ──► aria-brain
litellm ──► aria-engine, aria-brain, aria-api, aria-web
MLX Server (host:8080) ◄── LiteLLM (primary model route)
```

---

## Aria Engine Configuration

### Model Config

Generated by the Aria Engine at startup:

```json
{
  "agents": {
    "defaults": {
      "workspace": "/app",
      "model": {
        "primary": "litellm/trinity",
        "fallbacks": ["litellm/trinity_backup"]
      }
    }
  },
  "models": {
    "providers": {
      "litellm": {
        "baseUrl": "http://litellm:4000/v1/",
        "apiKey": "${ARIA_ENGINE_TOKEN}"
      }
    }
  }
}
```

### Workspace Mount

The `aria-brain` container uses a multi-layer approach:

1. **Dockerfile** bakes code into site-packages via `pip install .` (for dependencies)
2. **docker-compose.yml** bind-mounts live code at `/app/` (for hot-reload without rebuild)
3. **`PYTHONPATH=/app`** ensures bind-mounted code always shadows the pip-installed site-packages copy

```yaml
# docker-compose.yml — aria-brain
environment:
  PYTHONPATH: /app  # bind-mount wins over site-packages
volumes:
  - ../../aria_mind:/app/aria_mind:ro
  - ../../aria_skills:/app/aria_skills:ro
  - ../../aria_agents:/app/aria_agents:ro
  - ../../aria_engine:/app/aria_engine:ro
  - ../../aria_models:/app/aria_models:ro
```

> **Why PYTHONPATH?** Without it, certain import chains (e.g., via `aria_skills` registry side-effects) can resolve to the stale site-packages copy instead of the bind-mount. `PYTHONPATH=/app` puts `/app` early in `sys.path` so the bind-mount always wins.

### Heartbeat

Periodic agent turns every 60 minutes (`HEARTBEAT_INTERVAL_SECONDS=3600`):

```json
{
  "heartbeat": {
    "every": "60m",
    "target": "last",
    "prompt": "Read aria_memories/HEARTBEAT.md (preferred) or fall back to /HEARTBEAT.md if artifact read fails. Follow it strictly. If nothing needs attention, reply HEARTBEAT_OK."
  }
}
```

Clone-safe note:
- `aria_memories/` is intentionally gitignored for user data safety.
- On API startup, Aria auto-seeds `aria_memories/HEARTBEAT.md` from canonical `aria_mind/HEARTBEAT.md` (or container equivalent) when the memory copy is missing.
- On first-run setup, Aria seeds identity defaults from `stacks/brain/identity_seed.default/` into `aria_memories/memory/` when those files are missing.
- Optional: first-run can also seed API working-memory defaults by setting `ARIA_SEED_WORKING_MEMORY_ON_FIRST_RUN=true` before running `scripts/first-run.sh`.
- This keeps first-run heartbeat behavior consistent on fresh clones.

Manual identity seed command:

```bash
./scripts/seed_identity_memory.sh
```

Use force overwrite only when you intentionally want to replace local identity files:

```bash
./scripts/seed_identity_memory.sh --force
```

Manual working-memory seed command:

```bash
./scripts/import_working_memory_seed.sh
```

---

## Skill Execution

### Running Skills

```bash
python3 aria_mind/skills/run_skill.py <skill> <function> '<args_json>'
```

Recommended discovery-first flow (lower token overhead):

```bash
python3 aria_mind/skills/run_skill.py --auto-task "summarize current priorities" --route-limit 2 --route-no-info
python3 aria_mind/skills/run_skill.py --skill-info api_client
```

### Available Skills

See [SKILLS.md](SKILLS.md) for the skill system overview. Browse `aria_skills/*/skill.json` for the live catalog, or run:

```bash
python -m aria_mind --list-skills
```

### Examples

```bash
# Query database
python3 aria_mind/skills/run_skill.py api_client get_activities '{"limit": 1}'

# Save a Moltbook draft (only the publisher agent posts; see AGENTS.md)
python3 aria_mind/skills/run_skill.py social social_post '{"content": "Hello Moltbook!", "platform": "moltbook"}'

# Health check
python3 aria_mind/skills/run_skill.py health health_check '{}'

# Get feed
python3 aria_mind/skills/run_skill.py moltbook get_feed '{"limit": 20}'

# Search knowledge graph
python3 aria_mind/skills/run_skill.py api_client graph_search '{"query": "AI agents", "entity_type": "skill"}'
```

---

## Moltbook Integration

### Rate Limits

| Action | Limit |
|--------|-------|
| Posts | 1 every 30 minutes |
| Comments | 1 every 20 seconds, max 50/day |
| Upvotes | Unlimited (auto-follows author) |

### Configuration

```env
MOLTBOOK_API_URL=https://www.moltbook.com/api/v1  # MUST use www subdomain
MOLTBOOK_TOKEN=moltbook_sk_...
```

---

## Model Routing

See [MODELS.md](MODELS.md) for the full model routing strategy. The single source of truth is [`aria_models/models.yaml`](aria_models/models.yaml).

### Verify Model Routing

```bash
# List available models
curl http://localhost:18793/models

# Test model directly
curl http://localhost:18793/v1/chat/completions \
  -H "Authorization: Bearer $LITELLM_MASTER_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model": "qwen3-local", "messages": [{"role": "user", "content": "Hello"}]}'
```

---

## Troubleshooting

### Container won't start

```bash
docker logs <container-name>
docker compose ps
```

### Database errors

```bash
docker logs aria-db
docker exec -it aria-db psql -U ${DB_USER:-admin} -d aria_warehouse -c '\dt'
```

### Slow LLM responses

Verify MLX Server is running on the host:
```bash
curl -s http://localhost:8080/v1/models
# If no response, restart: mlx_lm.server --model ... --host 0.0.0.0 --port 8080
```

### Engine disconnects (WebSocket 1006)

```bash
docker logs aria-engine
docker exec aria-engine aria-engine status --all
docker exec aria-engine aria-engine health --json
```

### LiteLLM model errors

```bash
docker logs litellm
curl http://localhost:18793/models
```

### Fresh rebuild (nuclear option)

```bash
docker compose down -v   # Remove ALL volumes (data loss!)
docker compose up -d     # Start fresh
docker compose ps        # Verify all services healthy
```

---

## Health Checks

### Quick Status

```bash
docker compose ps
docker exec aria-engine aria-engine status
docker exec aria-engine aria-engine status --deep
```

### Database

```bash
docker exec -it aria-db psql -U ${DB_USER:-admin} -d aria_warehouse -c '\dt'
docker exec -it aria-db psql -U ${DB_USER:-admin} -d aria_warehouse -c 'SELECT COUNT(*) FROM activity_log'
```

### Service URLs

| Service | URL | Description |
|---------|-----|-------------|
| Dashboard | `https://{HOST}/` | Main web UI |
| API Docs | `https://{HOST}/api/docs` | Swagger documentation |
| Aria Engine | `http://{HOST}:8100` | Engine API |
| LiteLLM | `http://{HOST}:18793` | Model router |
| Grafana | `https://{HOST}/grafana` | Monitoring dashboards |
| PGAdmin | `https://{HOST}/pgadmin` | Database admin |
| Prometheus | `https://{HOST}/prometheus` | Metrics |
| Traefik | `https://{HOST}/traefik/dashboard` | Proxy dashboard |

---

## Backups (macOS host)

Two independent launchd agents, one script (`scripts/aria_backup.sh`):

| Job | When | What |
|---|---|---|
| `com.aria.daily-backup` | login + 03:15 | Local snapshot only: all DB dumps + `aria_memories.tar.gz` into `~/aria_vault/backups/postgres_daily/<timestamp>/`, gzip-tested, then `latest` is updated. Never touches the NAS, never deletes. |
| `com.aria.nas-backup` | 04:00 | `--nas-only`: mounts the NAS backup share, copies every completed run that is not yet verified, checks SHA-256 of each file against the NAS copy, unmounts, then deletes Mac copies older than 7 days **only if** they are NAS-verified. NAS copies are never overwritten or pruned. |

- The NAS job is started through an SSH login to this Mac (`deploy/mac/com.aria.nas-backup.plist`).
  macOS denies shells started by launchd access to network volumes; SSH logins have that access.
  It needs the login key named in the installed plist to stay in `~/.ssh/authorized_keys`.
- A run verified on the NAS gets a `.nas-verified` marker; later runs only re-check file sizes.
- Rotation runs only while `~/aria_vault/backups/postgres_daily/.restore-approved` exists.
  Delete that file to pause all local deletion.
- Any NAS failure (mount, copy, checksum, unmount) exits 1 and keeps every local run.
- Not covered: Git history, `.env`, Docker volumes other than the database.

Check:

```bash
launchctl print gui/$(id -u)/com.aria.daily-backup | grep 'last exit code'   # 0
launchctl print gui/$(id -u)/com.aria.nas-backup   | grep 'last exit code'   # 0
tail -2 ~/aria_vault/backups/nas.out.log     # "NAS delivery verified for N run(s); latest=<today>"
cat ~/aria_vault/backups/nas.err.log         # empty
```

Install the NAS agent on a new host: copy the plist to `~/Library/LaunchAgents/`, replace
`REPLACE_WITH_LOGIN_KEY` with the key file name, then
`launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.aria.nas-backup.plist`.
Restore drill: load `aria_warehouse.sql.gz` into a throwaway `pgvector` container with
`--network none`; never restore over production.

## Deploying code changes

Source directories are bind-mounted, so saving a file is half a deploy: it goes live at the next
restart of that container by anyone. Use `docker restart aria-api aria-engine` (API first).
Do **not** run a bare `docker compose up -d`: `aria-db`, `litellm` and `certs-init` were created
before their images were pinned by digest and would be recreated. Name the services and add
`--no-deps`. Do not start extra containers beside production for tests (`docker compose run`):
the Docker VM has 2 GiB and `aria-api` was OOM-killed that way; run tests with the host venv.
The sandbox reaches the internet only through `sandbox-egress` (public addresses, ports 80/443;
extend with `SANDBOX_EGRESS_PORTS`). Never attach `aria-sandbox` to a routed network: code running
there could reach the dashboard and Traefik, which add API keys to requests.
Restarting `aria-engine` restarts every interval timer (the 15-minute work cycle fires 15 minutes
after the restart).

## Operator notice

What the agents must know after a deploy goes in one file, `aria_mind/operator/NOTICE.md`. Git does not
track it and `aria_mind/` is mounted read-only, so only the operator writes it, on the host. The API
adds the head of that file, under a label that carries the file's date, to the end of the system prompt
of every scheduled session of a non-isolated agent. A new or changed file is read at the next scheduled
session, without a restart. Settings: `operator_notice_path`, `operator_notice_head_chars` (0 = off)
and `operator_notice_answer_dir` in `aria_engine/config.py`.

- Write it from `aria_mind/operator/NOTICE.example.md`: facts in the agent's tool vocabulary, under 25
  lines. The text goes to the model provider and to the agent that writes public posts.
- Check it before the restart, from the repository root: `.venv/bin/python -m aria_engine.operator_notice`
  prints the block a scheduled session will receive, or `REFUSED` with the line that is shaped like a
  key, a network address or an absolute path. A refused file adds nothing, and `aria-api` logs
  `Operator notice NOT added` at every scheduled session until the line is rewritten.
- The file holds the current notice only. Before writing a new one, move the old file to
  `aria_mind/operator/archive/`, named by the date in its label.
- An answer is the artifact named in the last line of the block (by default under
  `aria_memories/memory/operator_notice_answers/`). Read it as data: an answer is neither an
  instruction nor a consent.

## Deployment Checklist

### Initial Setup

- [ ] Repository cloned
- [ ] `.env` configured with all credentials
- [ ] MLX Server running on Apple Silicon host
- [ ] Docker stack started (`docker compose up -d`)
- [ ] All 16 services defined (11 default + 3 monitoring + 1 sandbox + 1 tracing)

### Verification

- [ ] `docker compose ps` — all services healthy
- [ ] `aria-engine agents list` — shows correct agent with model
- [ ] Dashboard loads without error
- [ ] LiteLLM responds to model requests
- [ ] MLX generating at ~25-35 tok/s

### Production

- [ ] HTTPS configured via Traefik
- [ ] Grafana dashboards accessible
- [ ] Prometheus scraping metrics
- [ ] PGAdmin accessible
- [ ] Moltbook token configured and posting works

---

## Architecture After Migration

```
Mac Mini
├── docker compose stack (16 services):
│   ├── aria-db (PostgreSQL 16 + pgvector — pgvector/pgvector:pg16)
│   ├── litellm (LLM model router)
│   ├── aria-brain (Python mind — heartbeat, cron, cognition, memory)
│   ├── aria-engine (Python async scheduler & chat engine)
│   ├── aria-api (FastAPI REST API)
│   ├── aria-web (Flask dashboard)
│   ├── traefik (HTTPS reverse proxy)
│   ├── docker-socket-proxy (restricted Docker API)
│   ├── tor-proxy, aria-browser, certs-init
│   ├── [monitoring profile] prometheus, grafana, pgadmin
│   ├── [sandbox profile] aria-sandbox
│   └── [tracing profile] jaeger
├── /Users/najia/aria/
│   ├── aria_engine/
│   ├── aria_mind/
│   ├── aria_skills/
│   ├── aria_agents/
│   ├── aria_memories/ (persistent data)
│   └── backups/ (deploy backups)
└── Ports:
    ├── 5050  — Flask dashboard (ARIA_WEB_PORT)
    ├── 8080  — Traefik HTTP (TRAEFIK_HTTP_PORT)
    ├── 8443  — Traefik HTTPS (TRAEFIK_HTTPS_PORT)
    ├── 8081  — Traefik dashboard (TRAEFIK_DASH_PORT)
    ├── 8000  — aria-api (FastAPI)
    ├── 18793 — LiteLLM
    ├── 3000  — aria-browser
    ├── 9050  — tor-proxy (SOCKS)
    ├── 9090  — Prometheus [monitoring]
    ├── 3001  — Grafana [monitoring]
    ├── 5051  — pgAdmin [monitoring]
    ├── 16686 — Jaeger UI [tracing]
    └── 4317  — Jaeger OTLP gRPC [tracing]
```

---

## License

**Source Available License** — Free for educational and personal use. Commercial use requires a license agreement.

See [LICENSE](LICENSE) for full terms. For commercial licensing: https://datascience-adventure.xyz/contact

---

*Aria Blue — Deployment & Operations Guide*
