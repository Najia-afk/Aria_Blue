# 8. Modular, one source of truth, nothing hardcoded

- **Date:** 2026-12-18
- **Status:** in force
- **Decided by:** the owner, as a standing rule for Sprint 12 and every sprint after it
- **Short form:** hard constraint 8 of the sprint prompt, `prompts/PO_SCRUM_SPRINT.md`

## Decision

Models come from `aria_models/models.yaml`, tools from `skill.json`, agents from `AGENTS.md` and the agent table, jobs from `cron_jobs.yaml`, routes from the FastAPI app. Code, UI, skills, prompts and documents read those sources; no fact is typed twice; a feature is a module that can be added or removed.

## What it asks of a change

- A limit, a list, a share or a path comes from the catalog or from a setting; tunable values live in the configuration modules.
- A document names the owner of a fact instead of copying a count, a version or a list.
- Tickets written before this rule (S-144 to S-167) are checked against it when they are implemented.
