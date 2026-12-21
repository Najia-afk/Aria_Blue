# E13-S305: Let Aria link follow-up tickets to their source
**Epic:** E13 — work tracking | **Priority:** P2 | **Points:** 2 | **Phase:** 2
**Status:** Integrated in the isolated review branch; not deployed. The original
proposal and its review requirements are retained below.

## What this changes for Aria

An additive `tickets__link_ticket` tool lets her explicitly link a follow-up
to the ticket where it was discovered, using existing relation kinds. She
still decides whether a finding merits work, whether to create a child, and
whether to delegate. No follow-up is automatically created.

## Problem

`POST /tickets/{ticket_id}/links` already stores relations and a `link_added`
event (`src/api/routers/tickets.py:588-609`); the catalog includes
`discovered_from` (`aria_engine/tickets/tickets.yaml:350-354`). The ticket
skill exposes ticket creation and reads links in `get_ticket`, but no link
write tool (`aria_skills/tickets/__init__.py:104-105,125-157`). A parent link
and a discovery relation describe different things and both may be useful.

## Root Cause

The API capability has no corresponding registered `tickets` tool or guide
example. Existing relation validation and permission behavior already live in
the route and must remain the authority.

## Fix

Recheck source in the isolated clone. Immediately before
`# ── The executor's queue (S-226)` in
`aria_skills/tickets/__init__.py:200`, insert:

```python
    @logged_method()
    async def link_ticket(self, ticket_id: str, kind: str, target: str) -> SkillResult:
        """Relate a ticket to another using one of the catalog's relation kinds."""
        body = {"kind": kind, "target": target}
        return await self._stored(
            f"The link from ticket {ticket_id}", self._api.post(f"/tickets/{ticket_id}/links", data=body),
        )

```

In `aria_skills/tickets/skill.json`, immediately before the `queue_ticket`
tool object, insert:

```json
    {
      "name": "link_ticket",
      "description": "Link this ticket to another using a relation from the ticket catalog. For a finding's follow-up, use discovered_from on the follow-up and name the source as target.",
      "parameters": {
        "type": "object",
        "properties": {
          "ticket_id": {"type": "string", "description": "The ticket from which the relation starts."},
          "kind": {"type": "string", "description": "A relation kind in the ticket catalog."},
          "target": {"type": "string", "description": "The other ticket's ID."}
        },
        "required": ["ticket_id", "kind", "target"]
      }
    },
```

Add `link_ticket` to the guide's tool table and this optional example after it:

```tool
tickets__link_ticket({"ticket_id": "<follow-up>", "kind": "discovered_from", "target": "<source>"})
```

Use the existing API route to validate kinds, privacy and duplicates. Add
focused tests for the manifest/handler, correct relation direction, a refused
write propagating as failure, and duplicate relation behavior. Regenerate
reference documents; no new relation kind, table, automatic ticket or queue
entry is introduced.

## Constraints

| # | Constraint | Applies | Notes |
|---|---|---|---|
| 0 | Autonomy | Yes | Optional additive tool, no veto or forced follow-up. |
| 1 | Five layers | Yes | Skill calls existing API through its client. |
| 2 | Secrets | Yes | No `.env` access. |
| 3 | Model catalog | No | No model change. |
| 4 | Docker first | Yes | Isolated release validation required. |
| 5 | Writable path | Yes | Existing database/API path; no new Aria file write. |
| 6 | Soul | Yes | No identity changes. |
| 7 | Free/commercial dependencies | Yes | None added. |
| 8 | One source | Yes | Relation kinds remain in the catalog. |
| 9 | Retention | Yes | Reuse existing ticket-link retention; no new store. |
| 10 | LiteLLM | No | No model call. |

## Dependencies

None. Coordinate manifest and guide edits with E13-S303 and E13-S301; integrate tests
and generated reference updates together. Does not depend on E13-S302.

## Verification

In a remote-free isolated clone:

```bash
python -m pytest tests/unit/test_ticket_skill.py tests/unit/test_tickets_core.py -q
# EXPECTED: exit 0; link tool, relation direction, refusal and duplicate tests pass.
python scripts/generate_reference_docs.py
python scripts/generate_reference_docs.py --check
# EXPECTED: exit 0; inspect all generated diffs.
git diff --check
# EXPECTED: exit 0, no whitespace errors.
```

## Prompt for Agent

Work on E13-S305 only in a remote-free clone. Read
`prompts/sprint/execution-and-deploy.md`, `aria_skills/tickets/__init__.py`,
`aria_skills/tickets/skill.json`, `aria_skills/tickets/SKILL.md`,
`src/api/routers/tickets.py:588-609`, `src/api/schemas/requests.py:292-296`,
`aria_engine/tickets/tickets.yaml:350-354`,
`tests/unit/test_ticket_skill.py` and `tests/unit/test_tickets_core.py`.
Recheck the insertion points, add failing focused tests, implement the exact
tool and manifest blocks, update the guide and regenerate references. Run
verification; report skips and refusals. Obey constraints 0–10; do not touch
production, `.env`, identity, model calls, restarts or deployment.
