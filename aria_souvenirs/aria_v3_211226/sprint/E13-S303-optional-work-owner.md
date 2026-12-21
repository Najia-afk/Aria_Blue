# E13-S303: Let Aria name an owner when she creates or updates work
**Epic:** E13 — work tracking | **Priority:** P1 | **Points:** 2 | **Phase:** 1
**Status:** Integrated in the isolated review branch; not deployed. The original
proposal and its review requirements are retained below.

## What this changes for Aria

The existing `api_client__create_goal`, `api_client__update_goal`,
`tickets__create_ticket` and `tickets__update_ticket` tools can advertise an
optional `assigned_to`. Aria may name an owner or leave it unset; no tool is
withdrawn, no owner is imposed and delegation remains her choice. A queued
specialist is not necessarily the work's owner.

## Problem

The goal API accepts `assigned_to` on create and update
(`src/api/schemas/requests.py:37-64`), and the corresponding Python client
forwards it (`aria_skills/api_client/__init__.py:484-519,528-563`). However,
neither model-facing tool schema advertises it
(`aria_skills/api_client/skill.json:299-363`). Likewise the ticket API accepts
the field (`src/api/schemas/requests.py:224-249`), but the create and update
ticket skill methods and manifests omit it
(`aria_skills/tickets/__init__.py:125-146`,
`aria_skills/tickets/skill.json:94-206`).

## Root Cause

`aria_engine/tool_registry.py` supplies the model with the manifest schema,
not every keyword accepted by the Python client. Even though a ticket may be
filtered by `assigned_to`, its skill's `_sent(...)` bodies do not include that
field. Ownership is optional in both API models. A missing owner therefore
means no owner was stored; it does not mean nobody worked on the item.

## Fix

Recheck these exact blocks and line numbers in the isolated implementation
clone. This change intentionally does not set or backfill any owner, create
agents, change the allowed owner namespace, or make ticket writes propagate to
legacy goal rows.

### Goal manifests — `aria_skills/api_client/skill.json:320-323,358-361`

In the `create_goal` properties, replace:

```json
          "due_date": {
            "type": "string",
            "description": "Due date in ISO format"
          }
```

with:

```json
          "due_date": {
            "type": "string",
            "description": "Due date in ISO format"
          },
          "assigned_to": {
            "type": "string",
            "description": "Optional owner chosen for the goal; leave out to keep it unassigned."
          }
```

In the `update_goal` properties, replace:

```json
          "deliverable_path": {
            "type": "string",
            "description": "The path value returned by write_artifact for the file that is the evidence. The API rejects the update if that file does not exist."
          }
```

with:

```json
          "deliverable_path": {
            "type": "string",
            "description": "The path value returned by write_artifact for the file that is the evidence. The API rejects the update if that file does not exist."
          },
          "assigned_to": {
            "type": "string",
            "description": "Optional owner chosen for the goal; leave out to keep the current owner."
          }
```

### Ticket skill — `aria_skills/tickets/__init__.py:124-146`

BEFORE:

```python
    @logged_method()
    async def create_ticket(
        self, title: str, description: str | None = None, kind: str | None = None, priority: int | None = None,
        due_date: str | None = None, parent_id: str | None = None, tags: list[str] | None = None,
        sprint: str | None = None, criteria: list[str] | None = None, private: bool | None = None,
        details: dict | None = None,
    ) -> SkillResult:
        """A new ticket in the catalog's first state; with parent_id, a sub-ticket of that ticket."""
        body = _sent(title=title, description=description, kind=kind, priority=priority, due_date=due_date,
                     parent_id=parent_id, tags=tags, sprint=sprint, criteria=criteria, private=private, details=details)
        return await self._stored(f"Ticket '{title}'", self._api.post("/tickets", data=body))

    @logged_method()
    async def update_ticket(
        self, ticket_id: str, title: str | None = None, description: str | None = None,
        priority: int | None = None, rank: int | None = None, progress: float | None = None,
        tags: list[str] | None = None, sprint: str | None = None, parent_id: str | None = None,
        due_date: str | None = None, met_by_agent: bool | None = None, deliverable_path: str | None = None,
    ) -> SkillResult:
        """Change the fields that are given. The state changes with move_ticket, never here."""
        body = _sent(title=title, description=description, priority=priority, rank=rank, progress=progress,
                     tags=tags, sprint=sprint, parent_id=parent_id, due_date=due_date, met_by_agent=met_by_agent,
                     deliverable_path=deliverable_path)
```

AFTER:

```python
    @logged_method()
    async def create_ticket(
        self, title: str, description: str | None = None, kind: str | None = None, priority: int | None = None,
        due_date: str | None = None, parent_id: str | None = None, tags: list[str] | None = None,
        sprint: str | None = None, criteria: list[str] | None = None, private: bool | None = None,
        details: dict | None = None, assigned_to: str | None = None,
    ) -> SkillResult:
        """A new ticket in the catalog's first state; with parent_id, a sub-ticket of that ticket."""
        body = _sent(title=title, description=description, kind=kind, priority=priority, due_date=due_date,
                     parent_id=parent_id, tags=tags, sprint=sprint, criteria=criteria, private=private, details=details,
                     assigned_to=assigned_to)
        return await self._stored(f"Ticket '{title}'", self._api.post("/tickets", data=body))

    @logged_method()
    async def update_ticket(
        self, ticket_id: str, title: str | None = None, description: str | None = None,
        priority: int | None = None, rank: int | None = None, progress: float | None = None,
        tags: list[str] | None = None, sprint: str | None = None, parent_id: str | None = None,
        due_date: str | None = None, met_by_agent: bool | None = None, deliverable_path: str | None = None,
        assigned_to: str | None = None,
    ) -> SkillResult:
        """Change the fields that are given. The state changes with move_ticket, never here."""
        body = _sent(title=title, description=description, priority=priority, rank=rank, progress=progress,
                     tags=tags, sprint=sprint, parent_id=parent_id, due_date=due_date, met_by_agent=met_by_agent,
                     deliverable_path=deliverable_path, assigned_to=assigned_to)
```

In both ticket manifest property objects insert this optional property after
`due_date` (the existing comma after the block remains):

BEFORE:

```json
          "due_date": {
            "type": "string",
            "description": "ISO 8601 date and time."
          },
```

AFTER:

```json
          "due_date": {
            "type": "string",
            "description": "ISO 8601 date and time."
          },
          "assigned_to": {
            "type": "string",
            "description": "Optional owner chosen for the ticket."
          },
```

The update form's `due_date` is followed by `met_by_agent`; the create form's
is followed by `parent_id`. Preserve both following properties and every
existing required field. Document in `aria_skills/tickets/SKILL.md` that owner
is optional, separate from a run's specialist, and that a ticket-only edit is
not a legacy-goal update. Regenerate the reference from the manifests.

## Acceptance criteria

- Both goal tool manifests declare the optional field and forward an explicit
  value through their existing client paths; omission preserves current behavior.
- Both ticket tool manifests and methods accept and forward an explicit owner;
  omission preserves current behavior and API refusals remain failures.
- A test proves a named owner survives the goal-to-ticket mirror, and another
  documents that changing only the ticket does not update the legacy goal.
  Do not claim a two-way bridge.
- Tests distinguish the assigned owner from the queued specialist. Clearing an
  owner, auto-assignment and syncing existing divergent rows are out of scope.

## Constraints

| # | Constraint | Applies | Notes |
|---|---|---|---|
| 0 | Autonomy | Yes | Optional input; no veto, tool removal or forced assignment. |
| 1 | Five layers | Yes | Use the existing client and API; no SQL in skills. |
| 2 | Secrets | Yes | Do not read or change `.env`. |
| 3 | Model catalog | No | No model selection or names. |
| 4 | Docker first | Yes | Release validation in isolated infrastructure, not this live checkout. |
| 5 | Writable path | Yes | No new Aria file writes. |
| 6 | Soul | Yes | No identity or soul edits. |
| 7 | Free/commercial dependencies | Yes | No new dependencies. |
| 8 | One source of truth | Yes | Manifests declare the existing API field; regenerate references. |
| 9 | Retention | No | No new store or retention change. |
| 10 | LiteLLM | No | No model calls. |

## Dependencies

None. Coordinate manifest edits with E13-S305 and run the combined contract tests
after integration. E13-S304 owns the separate source-of-truth decision.

## Verification

Only in a remote-free isolated clone, with no production connection:

```bash
python -m pytest tests/skills/test_api_client.py tests/unit/test_ticket_skill.py tests/unit/test_ticket_write_through.py -q
# EXPECTED: exit 0; new owner cases and existing cases pass; report skips.
python scripts/generate_reference_docs.py
python scripts/generate_reference_docs.py --check
# EXPECTED: generator succeeds and --check exits 0; inspect all generated diffs.
git diff --check
# EXPECTED: exit 0 and no whitespace errors.
```

The integration lead separately runs the prescribed host and locked-version
suites and local Docker validation before any deployment.

## Prompt for Agent

Work on E13-S303 only in a remote-free isolated clone. Read
`prompts/sprint/execution-and-deploy.md`, `aria_skills/api_client/skill.json:299-363`,
`aria_skills/api_client/__init__.py:484-563`,
`aria_skills/tickets/skill.json:94-206`,
`aria_skills/tickets/__init__.py:121-157`,
`src/api/schemas/requests.py:37-64,224-249`,
`src/api/ticket_mirror.py:51-149`,
`tests/skills/test_api_client.py`, `tests/unit/test_ticket_skill.py` and
`tests/unit/test_ticket_write_through.py`.

1. Recheck the before blocks, schema contracts and current generated files.
2. Add focused behavioral tests for explicit and omitted owners, forwarding,
   mirror direction, refusal propagation and specialist/owner distinction.
3. Apply the specified additive changes; update the ticket guide; regenerate.
4. Run the verification commands. Report failures, skips and all generated
   changes honestly. Respect constraints 0–10; no `.env`, live data, model
   calls, restarts or deploys.
