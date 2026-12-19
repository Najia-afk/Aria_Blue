> **Retired on 2026-12-19** (the parts of `DEPLOYMENT.md` that did not move to `docs/operations/`: the deploy to a remote host, the variable tables, the script runner and the checklists). A record: nothing here is maintained, and its commands, paths and figures are those of its date. Current documents: [the map](../index.md).

# Aria Blue — Deployment & Operations Guide

> **Version**: 3.0.0 (aria_engine v3, multi-agent + artifact API)
> **Target**: a Mac with Apple Silicon that runs the stack
> **Last updated**: 2026-12
>
> **Host values**: this page writes `<host>` for the address of that machine, `<user>` for its account and `<key>` for an SSH key file. The real values are not written in this page: the operator keeps them in the untracked `stacks/brain/.env` (`MAC_HOST`, `MAC_USER`, `SSH_KEY_PATH`; see [`stacks/brain/ENV.md`](../../stacks/brain/ENV.md)), where the deploy script reads them.

For architecture overview see [ARCHITECTURE.md](../../ARCHITECTURE.md). For model details see [MODELS.md](../../MODELS.md). For skill details see [SKILLS.md](../../SKILLS.md). For rollback see [If Something Goes Wrong](#4-if-something-goes-wrong).

---

## Prerequisites

- For a deploy from another machine: SSH access to the host, `ssh -i <key> <user>@<host>`
- **macOS with Apple Silicon** (M1/M2/M3/M4) for Metal GPU acceleration
- Docker & Docker Compose installed on Mac Mini
- At least 5GB free disk space
- The host suite passes (command: [CONTRIBUTING.md](../../CONTRIBUTING.md#running-tests))

---

## Quick Deploy

```bash
# 1. Run the host suite first: the command is in CONTRIBUTING.md, "Running Tests"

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

# Check metrics (served by the API; the engine publishes no port)
curl http://<host>:8000/api/metrics

# Check Grafana dashboard (monitoring profile)
open http://<host>:3001

# Tail logs (<ARIA_DEPLOY_DIR> is the remote project root of the table above)
ssh -i <key> <user>@<host> \
  "cd <ARIA_DEPLOY_DIR>/stacks/brain && docker compose logs -f aria-brain --tail=50"
```

### 4. If Something Goes Wrong
```bash
# Quick rollback
./scripts/deploy_production.sh --rollback
```

### 5. First-Time Setup

```bash
git clone https://github.com/Najia-afk/Aria_moltbot.git
cd Aria_moltbot

# Option A: Automated (recommended)
bash scripts/first-run.sh
# Generates secrets (DB, API keys, ADMIN_TOKEN, BROWSERLESS_TOKEN),
# randomizes all host ports (20000-60000), and prompts for optional API keys.
# Use --auto for non-interactive (secrets only, default ports).

# Option B: Manual
cp stacks/brain/.env.example stacks/brain/.env
nano stacks/brain/.env  # Fill in REQUIRED fields (marked in .env.example)
```

> **Windows:** Use `.\scripts\first-run.ps1` (supports `-Auto` flag for CI).

### 7. Start Docker Stack

```bash
cd stacks/brain
docker compose up -d
docker compose ps  # All services should be healthy

# Optional profiles
docker compose --profile monitoring up -d   # Prometheus + Grafana + pgAdmin
docker compose --profile tracing up -d      # Jaeger distributed tracing
```

### 8. Verify

```bash
# API health
curl http://localhost:8000/api/health

# aria_engine health: the engine publishes no port, see "Health Checks" below

# Prometheus metrics of the API
curl http://localhost:8000/api/metrics
```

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
SERVICE_HOST=<host>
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

See [SKILLS.md](../../SKILLS.md) for the skill system overview and, under "Source of Truth", the command that lists the skills. The live catalog is `aria_skills/*/skill.json`.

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

### Slow LLM responses

Verify MLX Server is running on the host:
```bash
curl -s http://localhost:8080/v1/models
# If no response, restart: mlx_lm.server --model ... --host 0.0.0.0 --port 8080
```

### Fresh rebuild (nuclear option)

```bash
docker compose down -v   # Remove ALL volumes (data loss!)
docker compose up -d     # Start fresh
docker compose ps        # Verify all services healthy
```

---

## Deployment Checklist

### Initial Setup

- [ ] Repository cloned
- [ ] `.env` configured with all credentials
- [ ] MLX Server running on the Apple Silicon host (optional: sentiment only)
- [ ] Docker stack started (`docker compose up -d`)
- [ ] Services defined as in the [Docker Stack](../operations/services.md#docker-stack) table

### Verification

- [ ] `docker compose ps` — all services healthy
- [ ] The dashboard page `/agents` lists the agents with their models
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

One host runs the compose stack from a checkout of this repository. Services, images, profiles and published ports are stated once, in the [Docker Stack](../operations/services.md#docker-stack) table above; the directory layout is in [STRUCTURE.md](../../STRUCTURE.md).

---

## License

**Source Available License** — Free for educational and personal use. Commercial use requires a license agreement.

See [LICENSE](../../LICENSE) for full terms. For commercial licensing: https://datascience-adventure.xyz/contact

---

*Aria Blue — Deployment & Operations Guide*
