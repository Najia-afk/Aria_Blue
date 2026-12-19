# PKG 14-F — Agents, jobs and templates read their source
Points 11 · Budget 100 tool calls · Restart `aria-api`, `aria-engine`, `aria-web` · Review: none · Model: routine

1. **S-255 Agents: one definition, served by the API (3).** Rate limits and name maps read it instead of typing agent names. Review 11, R11-06.
2. **S-256 Job attributes in `cron_jobs.yaml`, not in code or prose (3).** Review 11, R11-07. The request class of a job is already there (S-147).
3. **S-260 Templates read registries (5).** States, focus names, jobs, the API base and the list of services come from the API or from one registry, not from typed lists in templates. Review 11, R11-15. The header registry `NAVIGATION` and the ticket catalog served by `GET /tickets/metadata` are the patterns to follow.

**Rules.** No value changes: this package moves where a fact is written. The isolated publisher holds exactly the tools it holds today. Rules for pages: no new `innerHTML` with server data; no path for which the proxy sends the operator or the admin key.
**Read first.** `REVIEW-11-single-source-of-truth.md` (R11-06, R11-07, R11-15 and their lists), `aria_mind/AGENTS.md`, `aria_mind/cron_jobs.yaml`, `src/api/cron_sync.py`, `src/web/app.py`, `aria_engine/env.py`, `aria_engine/limits.py`.
