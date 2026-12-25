---
name: aria-health
description: System health monitoring for Aria services. Check database, LLM, and API connectivity.
metadata: {"aria": {"emoji": "💚", "always": true}}
---

# aria-health

Use `health__<function>(<json_args>)` to call the registered tools:

- `check_system`: checks the skill process's Python, memory, disk, network and
  environment; the network check contacts `https://httpbin.org/ip`. This is not
  a check of every Aria service. `backup` says how old the last backup is, here
  and on the NAS, and `provider_keys` whether a provider refuses its key. Both
  are sentences of `GET /health/degraded`, or `not known`; they change neither
  `overall_status` nor `checks`.
- `get_last_check`: returns the last `check_system` result, or fails if none exists.
- `check_service`: reads API `/status` and reports the requested service's
  entry. The manifest offers `database`, `ollama`, `litellm`, and `moltbook`;
  `database` maps to `postgres`. **Moltbook currently maps to `aria-web`**, not
  a Moltbook probe; do not treat that result as Moltbook health. Its intended
  mapping needs a separate design decision. A missing service entry is
  currently reported as `unhealthy`, not as unknown.
- `get_metrics`: the inherited `BaseSkill.get_metrics` reports this skill's
  usage count, errors, last use, status and average latency, not system
  resource metrics.
- `get_full_status`: combines API service status, scheduler counts, agent
  status counts, skill health and heartbeat text. `sources` reports `ok`,
  `partial` or `error` for each input; `completeness` is `sources_complete`
  or `sources_incomplete` and concerns those inputs only, not overall system
  health. If any source fails or is partial, the tool returns failure with
  retained partial `data` and sanitized source reasons in `error` and
  `source_errors`. Unknown counts and values are `null`; `cron.jobs_healthy` is the
  scheduler's `jobs_successful` (last-run success) count, not total minus
  failures. Heartbeat signals search the latest 20 records, with no freshness
  guarantee. They are historical text matches, not current quota or breaker
  state; the retained `llm_quota_exhausted` and
  `llm_circuit_breaker_open` fields are `null` and `llm_current_status` is
  `unknown` because current state is not established by this tool, even if
  sources are complete. Advice is informational, not an execution veto.
  `backup` and `provider_keys` are the same two sentences as in `check_system`;
  they are not counted in `sources`.

## API and service endpoints

The API client uses the configured API base (normally ending in `/api`).
`check_service` uses `GET /status`; `get_full_status` also uses
`GET /schedule`, `/engine/agents`, `/skills/health/dashboard?hours=24`, and
`/heartbeat?limit=20`; both `check_system` and `get_full_status` use
`/health/degraded`. API routes `GET /health` and `GET /status/{service_id}`
also exist, but these tools do not call them.

`/status` probes the service URLs configured in `src/api/config.py` and checks
PostgreSQL separately. HTTP responses, including error responses, are marked
`up` by that route, so `check_service`'s `healthy` label indicates a response,
not necessarily application health. Generic HTTP status semantics require a
separate design decision. URL overrides and deployment configuration can
change endpoints; consult that configuration rather than assuming fixed URLs.

The implementation is `aria_skills/health/__init__.py`.
