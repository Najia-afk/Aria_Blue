# Aria Production Runbook

## Quick Commands
- Start stack: `docker compose -f stacks/brain/docker-compose.yml up -d`
- Stop stack: `docker compose -f stacks/brain/docker-compose.yml down`
- Tail logs: `docker compose -f stacks/brain/docker-compose.yml logs -f --tail=100`
- Verify deployment: `./tests/e2e/verify_deployment.sh`
- Apply patch: `./scripts/apply_patch.sh <patch_dir>`

## Service Recovery
- Restart API: `docker restart aria-api`
- Restart web: `docker restart aria-web`
- Restart brain: `docker restart aria-brain`
- Full restart: `docker compose -f stacks/brain/docker-compose.yml restart`

## Health Monitoring
- API health: `curl -s http://localhost:8000/health`
- Web health: `curl -s -o /dev/null -w "%{http_code}\n" http://localhost:5000/`
- Watchdog run: `./scripts/health_watchdog.sh aria-api`
- Watchdog state/log: `aria_memories/logs/health_watchdog.state`, `aria_memories/logs/health_watchdog.log`

## Operator Access

- Open the HTTPS dashboard and sign in with the existing `ARIA_ADMIN_KEY` from
	the local protected environment configuration. Never paste this credential into
	chat, tickets, source files, or logs. No new password is created by the dashboard.
- Sign-in uses CSRF protection and an eight-hour signed session. Sign Out revokes
	that browser session; rotating the operator key invalidates existing sessions.
- Anonymous dashboard requests redirect to sign-in. Protected API and WebSocket
	ingress reject unauthenticated requests. Internal clients retain `X-API-Key`
	authentication and do not need browser sessions.
- Use HTTPS: production session cookies are Secure. A plain HTTP automation probe
	cannot validate cookie-based login. Public health monitoring uses `/healthz`.
- Traefik public API routing must use the guarded portal, not unconditional API-key
	injection. Its WebSocket/status routes use the portal's `/auth/check`.
- If ingress authentication fails, retain SSH/console access and validate the
	local operator key and web service before changing routing. The pre-auth source
	archive is in the production repair backup directory. Do not disable API
	authentication or expose credentials to recover browser access.

## Rollback Procedure
1. Use latest backup from `aria_memories/exports/patch_backup_*`.
2. Restore files: `rsync -a <backup_dir>/ ./`
3. Restart containers: `docker compose -f stacks/brain/docker-compose.yml restart aria-api aria-web aria-brain`
4. Re-run `./tests/e2e/verify_deployment.sh --quick`.

## Incident Notes
- Keep all runtime logs and alerts in `aria_memories/logs/`.
- Do not store credentials in repo files; use environment variables only.
- Keep writes limited to `aria_memories/` for Aria-generated artifacts.
