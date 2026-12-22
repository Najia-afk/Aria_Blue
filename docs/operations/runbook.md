# Runbook: a running stack

Commands for a stack that is running, given from the repository root. How a change is deployed: [deploy.md](deploy.md). Backups: [backups-and-restore.md](backups-and-restore.md). Services and ports: [services.md](services.md).

## Quick Commands
- Stop stack: `docker compose -f stacks/brain/docker-compose.yml down`
- Tail logs: `docker compose -f stacks/brain/docker-compose.yml logs -f --tail=100`
- Verify deployment: `./tests/e2e/verify_deployment.sh`
- Apply patch: `./scripts/apply_patch.sh <patch_dir>`
- Export an instance: `scripts/aria_export.sh --yes`; uninstall it: `scripts/aria_uninstall.sh --yes`. What each writes or removes is in `docs/OPERATOR_COMMANDS.md`: read it before running either.
- Start: a first start is the [quick start](quickstart.md); on a running host a change goes in service by service, never by a bare `up -d`: [deploy.md](deploy.md#deploying-code-changes)

## Memory v2

`scripts/memory_v2.py` turns tickets, conversations, days, decisions and souvenir sections into short
snippets and hides the raw rows they replace (`aria_engine/memory_v2.py`). Every command reports only,
unless `--apply` is given. Take a backup, run `refresh` without `--apply`, compare the counts, then apply.
`rollback --apply` brings the hidden rows back and removes the snippets. `POST /analysis/seed-memories` runs the
same refresh and applies it at once: it has no dry run. The job `memory_bridge` calls it every three hours.

- A private session, and work it delegated, never becomes a snippet.
- The owner's chats and delegated conversations are class `personal`: agent work and public posts do not receive them.
- Tickets, days and lessons are `internal`; a private ticket makes its snippet and its day `personal`.
- Sources are read again after the vectors are made. What changed meanwhile waits for the next refresh.
- Hidden rows carry `embedding_space: retired-v1`. Search, lists and the memory graph leave them out, and each
  is at least of the class of the snippet that replaced it. Only `purge` deletes them, after exporting them.

## Scheduled jobs

- A change made on the Cron Jobs page reaches the engine within 30 seconds, without a restart. `aria_mind/cron_jobs.yaml`
  is read when `aria-api` starts and by `POST /jobs/sync`.
- Times are UTC. In the weekday field 0 and 7 are Sunday.
- An interval such as `12h` counts from the last run, so a restart does not begin it again.
- A job with `catch_up: true` runs once after a start when its time went by while nothing ran.
- "Run now" also runs a disabled job.

## Interrupted answers

A turn that fails, is cancelled or loses its process ends with the message "This answer was interrupted before it
was finished", and the chat takes the next message. The API closes what a stop left behind at its start and every
30 seconds. Nothing is run again; what a tool had already done stays done.

While a session answers, or work it handed on is not finished, a message to it, ending, archiving or deleting it
answers 409 and changes nothing. Try again when it is done.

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

Replace `YOUR_DB_USER` and `YOUR_DB_NAME` with values verified for the target deployment.
Compose defaults to user `admin` and database `aria_warehouse`, but the deployment may differ.

```bash
docker logs aria-db
docker exec -it aria-db psql -U "YOUR_DB_USER" -d "YOUR_DB_NAME" -c '\dt aria_data.*'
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

Use the database user and name verified for the target deployment:

```bash
docker exec -it aria-db psql -U "YOUR_DB_USER" -d "YOUR_DB_NAME" -c '\dt aria_data.*'
docker exec -it aria-db psql -U "YOUR_DB_USER" -d "YOUR_DB_NAME" -c 'SELECT COUNT(*) FROM aria_data.activity_log'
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

Compose configures LiteLLM to use the `litellm` schema in `DB_NAME`, not a separate
`litellm` database. Verify the target deployment's database name and user before connecting;
the Compose defaults are `aria_warehouse` and `admin`.

```bash
# Replace the placeholders with the verified database user and name
docker exec -it aria-db psql -U "YOUR_DB_USER" -d "YOUR_DB_NAME"

# In psql: list tables by schema
\dt aria_data.*
\dt litellm.*

# Quick row count
SELECT COUNT(*) FROM aria_data.activity_log;
```

## Patch recovery limitations

`scripts/apply_patch.sh` saves pre-existing files it replaces under
`aria_memories/exports/patch_backup_*`. Its automatic rollback copies those saved files back,
but does **not** remove files introduced by the patch. A patch backup alone is not a complete
rollback; a failed patch may also have been only partly applied.

Before any recovery, an operator should identify the specific patch and backup, compare them
with the current files and any independent pre-patch snapshot, and account for changes since
the patch as well as data or configuration effects. Plan and verify recovery for that deployment
without overwriting later work. Follow [deploy.md](deploy.md#deploying-code-changes) for
deployment and restart constraints; do not assume a blanket restart is safe.

## Incident Notes
- Keep all runtime logs and alerts in `aria_memories/logs/`.
- Do not store credentials in repo files; use environment variables only.
- Keep writes limited to `aria_memories/` for Aria-generated artifacts.
