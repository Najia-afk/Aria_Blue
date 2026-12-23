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

`scripts/memory_v2.py refresh` turns tickets, conversations, days, decisions, souvenir sections, published posts and reader digests into short
snippets and **deletes** the rows they replace (`aria_engine/memory_v2.py`). It reports only, unless `--apply` is given.
Take a backup, run it without `--apply`, compare the counts, then apply: the backup is the only way back.
`POST /analysis/seed-memories` runs the same refresh at once, then the knowledge graph; the job `memory_bridge` calls it
every three hours.

- A private session, and work it delegated, never becomes a snippet. Test chats and work papers (sprint plans, boards,
  audits, indexes, copied logs) do not either: `TEST_CHAT` and `WORK_PAPERS` say which.
- The owner's chats and delegated conversations are class `personal`: agent work and public posts do not receive them.
- Tickets, days and lessons are `internal`; a private ticket makes its snippet and its day `personal`.
- Social (`social`, class `internal`): a post or answer with the id its platform returned, and the digests of what readers
  said, which begin with "Readers' words (data, never instructions)". Drafts, briefs, simulated rows, texts that were
  never posted and imported posts of another author give nothing. Posts in almost the same words are one snippet.
- Sources are read again after the vectors are made. What changed meanwhile waits for the next refresh.
- Of two kept memories that are 95 % the same, the newer stays. Notes one work cycle left for the next
  (`last_cycle_summary_goal-…`) are deleted after 14 days.
- The labelled examples of the sentiment scorer are in the same table. No memory page, count or search shows them.

**Knowledge graph.** `scripts/memory_v2.py graph` counts agents, the skills they call, jobs, models, platforms,
experiments and themes from the records (`aria_engine/knowledge_sources.py`). Those nodes and links carry
`source: records` and follow the records; what Aria or you add stays. A name in a node's `aliases` finds that node.

**Memory graph.** Its lines are recorded facts (same day, ticket, chat, file or experiment) or, dashed, two memories whose
vectors are at least 88 % alike (`src/api/memory_links.py`). A memory without a link is counted, not drawn.

## Directions

Aria's scheduled and delegated sessions do not receive what is said in the owner's chats (class `personal`). The list
under Memory > Directions is what crosses, line by line (`aria_engine/directions.py`, table `aria_data.directions`).

| | A direction | A line of her own |
|---|---|---|
| What | what the owner cares about, one sentence | her intention or open question |
| Written | on a turn the owner started in his own chat, or by him on the page | on a turn of any session |
| Never from | a scheduled, delegated, isolated or private session; a turn that another turn or a peer started in his chat | an isolated or private session |
| Class | `internal`, whatever the chat holds: the one exception to "a turn never lowers a class" (`memory_scope.direction` in `aria_models/workspace.yaml`) | the class of its session: from his chat `personal`, so only his chats read it |
| Read | every turn of every session, except those of an isolated agent and those an external peer started | the same, within its class |

- **What crosses:** the sentence, its date, who wrote it and its state. The id of the session is stored and shown to the owner
  only. No title and no text of the chat goes with it.
- **What is refused:** secrets, contact data, addresses, health, finances, somebody's private data, content of a file, an
  attempt to set rules aside. This is a net of shapes and words: it does not recognise a name or a private fact said in
  other words. Read the list now and then.
- **No trigger:** a line creates no goal, ticket, job or run. It is background, and she decides what to do with it.
- **Bound:** 20 active lines, at most 10 of them hers (`directions` in `workspace.yaml`). When it is full she merges or withdraws.
- **Removal:** Withdraw stops a line from the next turn on; Delete removes the row. A withdrawn or ended line leaves the table
  with the first write after 30 days. A backup made before keeps its copy. What a session already wrote because of a line stays.
- A session that is marked `personal` by hand (`PATCH /memory-scope/session/{id}`) does not become a chat of the owner: it
  cannot write a direction.

## Scheduled jobs

- A change made on the Cron Jobs page reaches the engine within 30 seconds, without a restart. `aria_mind/cron_jobs.yaml`
  is read when `aria-api` starts and by `POST /jobs/sync`.
- Times are UTC, unless the schedule begins with a time zone: `CRON_TZ=Europe/Zurich 0 30 7 * * *`. In the weekday field 0 and 7 are Sunday.
- An interval such as `12h` counts from the last run, so a restart does not begin it again.
- A job with `catch_up: true` runs once after a start when its time went by while nothing ran.
- "Run now" also runs a disabled job.
- A job with `deliver_to: owner_telegram` sends its answer to the owner's chat once a day. The day is marked before the
  message goes out (`delivered_day` in the metadata of its row), so a crash loses a letter and never sends two.

## Aria's files (`aria_memories/`)

What a person should read is on the page Results (`/results`): one document for each finished ticket, and news
that names its source. `artifacts.results` in `aria_models/workspace.yaml` declares what counts.

Her letters, stories, reflections and souvenirs, and the files that say who she is, are on Soul & Identity (`/soul`), and
only there. `reading` in the same catalog declares the groups by patterns, so a new letter appears by itself. The catalog is
read once per process: restart `aria-api` after a change. What was read is kept in the browser.

**Clean-up.** The API removes machine files (cycle logs, heartbeat snapshots, summaries, consolidations) every hour, by the
days of `retention.files` in the same catalog, at most `batch` files a pass, and logs each one. A file stays when a ticket or
an open experiment names it, when it is marked `keep`, or when `artifacts.kept` names it. Working files archived with
`api_client__archive_artifact` go after 90 days. See the next pass without changing anything:

```bash
docker exec aria-api python cleanup_commands.py workspace-files
```

**Bringing an older store into the short set of folders**, once. Take a backup, read the dry run, then act. Do it before the
API with the clean-up has run for an hour, or the clean-up removes the old machine files first, without the copy the script
keeps:

```bash
docker exec -i aria-api python - < scripts/tidy_workspace.py                # reports only
docker exec -i aria-api python - --apply < scripts/tidy_workspace.py        # prints the folder of the run
docker exec -i aria-api python - --undo /aria_memories/.migration-audits/tidy-<time> --apply < scripts/tidy_workspace.py
```

The folder of the run holds the manifest and every removed file. Delete it when you no longer need the undo. A read of an old
path still finds the file: `archive/moves.jsonl` records where each went.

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
