---
name: aria-schedule
description: Manage Aria's scheduled jobs, tasks, and background operations.
metadata: {"aria": {"emoji": "📅", "requires": {"env": ["DATABASE_URL"]}}}
---

# aria-schedule

Manage scheduled jobs, background tasks, and complex pending operations.

> **Read-only for Aria.** The registered tools are `schedule__list_jobs` and `schedule__get_due_jobs`.
> Cron jobs are registered by the operator: there is no tool to create, update, enable, disable
> or delete a job. To request a new or changed job, write a proposal
> (`api_client__write_artifact`, category `plans`) and stop; do not retry.
>
> Times are UTC and weekday 0 or 7 is Sunday. An interval counts from the last run. A job with
> `catch_up: true` runs once after a start when its time was missed; for other jobs with a fixed
> time a missed run is lost.

## Usage

```tool
schedule__<function>(<json_args>)
```

## Functions

## API Endpoints

- `GET /schedule` - Current tick status
- `POST /schedule/tick` - Trigger tick
- `GET /jobs` - List jobs from DB
- `GET /jobs/live` - Jobs from aria
- `POST /jobs/sync` - Sync jobs
- `GET /tasks` - List pending tasks
- `POST /tasks` - Create task
- `PATCH /tasks/{id}` - Update task

## Database Schema

**scheduled_jobs:**
| Column | Type | Description |
|--------|------|-------------|
| id | SERIAL | Primary key |
| name | TEXT | Job name |
| schedule | TEXT | Cron expression |
| command | TEXT | Command to execute |
| status | TEXT | active/paused |
| last_run | TIMESTAMP | Last execution |
| next_run | TIMESTAMP | Next scheduled |

**pending_tasks:**
| Column | Type | Description |
|--------|------|-------------|
| id | SERIAL | Primary key |
| type | TEXT | Task type |
| prompt | TEXT | Task prompt |
| priority | TEXT | Priority level |
| status | TEXT | pending/in_progress/completed/failed |
| context | JSONB | Additional context |
| result | TEXT | Task result |
| created_at | TIMESTAMP | Creation time |
