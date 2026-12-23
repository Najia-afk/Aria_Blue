---
name: aria-schedule
description: Read the scheduled jobs, add jobs of your own, pause what is not core.
metadata: {"aria": {"emoji": "⏰"}}
---

# aria-schedule

Your clock. The project brings its jobs in `aria_mind/cron_jobs.yaml`; you can add your own beside them.

| Tool | What it does |
|---|---|
| `schedule__list_jobs` | All jobs with their state |
| `schedule__get_due_jobs` | The next start of each job, soonest first |
| `schedule__create_job` | Adds a job of your own, after your agents voted for it |
| `schedule__switch_job` | Pauses a job or lets it run again; it stays so after a restart |
| `schedule__run_job` | Starts a job now, at most once an hour, for example `social_publish` |
| `schedule__delete_job` | Deletes a job you added; its text stays in your activities |

**Core jobs** (work cycle, six-hour review, morning check-in and letter, maintenance, memory, session clean-up, tests, security) keep you awake and safe. They are not changed here. When one is wrong, propose it.

## Adding a job

1. Look whether a job does it already: `schedule__list_jobs`.
2. Ask your agents:

```tool
agent_manager__start_roundtable({"topic": "New job: Weekly Museum. Each Monday at 09:00 UTC creator looks for one exhibition in Zurich and writes five sentences. About six requests a week. It differs from World Watch: that is news, this is one place. End with the line VOTE: yes or VOTE: no.", "agent_ids": ["creator", "analyst", "memory"], "rounds": 1})
```

3. Add it with the `session_id` of that roundtable:

```tool
schedule__create_job({"name": "Weekly Museum", "schedule": "0 0 9 * * 1", "agent": "creator", "text": "Find one exhibition in Zurich this week (at most 6 tool calls). Save five sentences with the address in category research.", "roundtable_id": "<session_id>"})
```

A job runs at most once an hour, on your own daily requests, for 15 minutes at most. You can have eight.
