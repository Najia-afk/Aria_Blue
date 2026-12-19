# Runbook: a running stack

Commands for a stack that is running, given from the repository root. How a change is deployed: [deploy.md](deploy.md). Backups: [backups-and-restore.md](backups-and-restore.md). Services and ports: [services.md](services.md).

## Quick Commands
- Stop stack: `docker compose -f stacks/brain/docker-compose.yml down`
- Tail logs: `docker compose -f stacks/brain/docker-compose.yml logs -f --tail=100`
- Verify deployment: `./tests/e2e/verify_deployment.sh`
- Apply patch: `./scripts/apply_patch.sh <patch_dir>`
- Export an instance: `scripts/aria_export.sh --yes`; uninstall it: `scripts/aria_uninstall.sh --yes`. What each writes or removes is in `docs/OPERATOR_COMMANDS.md`: read it before running either.
- Start: a first start is the [quick start](quickstart.md); on a running host a change goes in service by service, never by a bare `up -d`: [deploy.md](deploy.md#deploying-code-changes)

## Service Recovery
- Restart API: `docker restart aria-api`
- Restart web: `docker restart aria-web`
- Restart brain: `docker restart aria-brain`
- After a code change: `docker restart aria-api aria-engine` (API first)
- Full restart: `docker compose -f stacks/brain/docker-compose.yml restart`

## Health Monitoring
- API health: `curl -s http://localhost:8000/health`
- Web health: `curl -s -o /dev/null -w "%{http_code}\n" http://localhost:5050/`
- Watchdog run: `./scripts/health_watchdog.sh aria-api`
- Watchdog state/log: `aria_memories/logs/health_watchdog.state`, `aria_memories/logs/health_watchdog.log`

## Troubleshooting

### Container won't start

```bash
docker logs <container-name>
docker compose -f stacks/brain/docker-compose.yml ps
```

### Database errors

```bash
docker logs aria-db
docker exec -it aria-db psql -U ${DB_USER:-admin} -d aria_warehouse -c '\dt'
```

### Engine disconnects (WebSocket 1006)

```bash
docker logs aria-engine   # its health: see "Health Checks" below
```

### LiteLLM model errors

```bash
docker logs litellm
```

### Fresh rebuild (deletes every volume)

Only on an instance whose data you can lose.

```bash
docker compose -f stacks/brain/docker-compose.yml down -v   # removes ALL volumes: the database is gone
docker compose -f stacks/brain/docker-compose.yml up -d     # starts again from empty volumes
docker compose -f stacks/brain/docker-compose.yml ps
```

## Health Checks

### Quick Status

```bash
docker compose -f stacks/brain/docker-compose.yml ps
# The engine publishes no port: Docker runs its health check inside the container
docker inspect --format '{{.State.Health.Status}}' aria-engine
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
| Grafana | `https://{HOST}/grafana` | Monitoring dashboards |
| PGAdmin | `https://{HOST}/pgadmin` | Database admin |
| Prometheus | `https://{HOST}/prometheus` | Metrics |
| Traefik | `https://{HOST}/traefik/dashboard` | Proxy dashboard |

## Database access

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

## Rollback Procedure
1. Use latest backup from `aria_memories/exports/patch_backup_*`.
2. Restore files: `rsync -a <backup_dir>/ ./`
3. Restart containers: `docker compose -f stacks/brain/docker-compose.yml restart aria-api aria-web aria-brain`
4. Re-run `./tests/e2e/verify_deployment.sh --quick`.

## Incident Notes
- Keep all runtime logs and alerts in `aria_memories/logs/`.
- Do not store credentials in repo files; use environment variables only.
- Keep writes limited to `aria_memories/` for Aria-generated artifacts.
