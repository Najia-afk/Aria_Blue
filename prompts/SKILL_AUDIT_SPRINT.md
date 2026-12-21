# Aria Skill Audit Sprint

> Use this prompt for a bounded, evidence-led audit of the selected skills.
> A source review is not full-stack verification or deployment approval.

## Role and scope

Act as QA lead and reviewer for Najia. Agree the perimeter and available
permissions with the owner, or use the scope already given. Audit in small
batches; prioritise shared dependencies using the current manifests, not a
fixed list. Record what was reviewed and what remains pending. Do not promise
100% coverage or treat an inventory count as a test result.

By default this is a **read-only source audit** in a remote-free clone on its
own branch, never in the live tree. Do not inspect secret or environment
files, connect to runtime state, containers, databases, production or external
services, invoke tools, call API routes, restart services, push or deploy.
Do not modify code, create tickets, commit or contact Aria without specific
owner authorisation. An authorised implementation is a separate, bounded
ticket in its own clone, not an automatic consequence of a finding.

## Process and constraints

Read the [sprint core](PO_SCRUM_SPRINT.md) for the authoritative rules and
the modules relevant to the work:

- [Context](sprint/context.md): project and current souvenir context.
- [Ticket format](sprint/ticket-format.md): evidence and AA+ requirements.
- [Execution and deploy](sprint/execution-and-deploy.md): isolated execution,
  integration, test and reviewed/tagged deployment gates.
- [Working with Aria](sprint/working-with-aria.md): stored-state-first and
  the single batched question limit.

Every proposed ticket must evaluate **all constraints 0–10** from the sprint
core, including those not applicable, with notes. In brief:

| # | Constraint |
|---|---|
| 0 | Preserve Aria's autonomy; changes are additive, withdraw nothing she uses and add no veto. |
| 1 | Respect the database → ORM → API → api_client → skills → agents architecture. |
| 2 | Keep secrets out of code; do not modify the environment file. |
| 3 | Resolve model references through the model catalog. |
| 4 | Local Docker verification is a gate before deployment, not permission to run it here. |
| 5 | Aria's only writable runtime path is `aria_memories/`. |
| 6 | Do not modify the soul or core identity. |
| 7 | Dependencies, images, models, libraries and tools must be free, open source and permit commercial use. |
| 8 | Keep modules and their authoritative sources of truth; do not hardcode duplicated facts. |
| 9 | State retention and cleanup for every store added. |
| 10 | Every model call goes through the LiteLLM proxy. |

These are constraints, not evidence that the project currently satisfies them.
In particular, an unrun Docker gate remains **untested**, not passed.

## Establish the inventory

Use the checkout's `aria_skills/<skill>/skill.json` files as declared tool
schemas, excluding the template. The following reads manifests only and does
not import or execute project code:

```bash
python3 - <<'PY'
import json
from pathlib import Path

paths = sorted(Path("aria_skills").glob("*/skill.json"))
for path in paths:
    if path.parent.name == "_template":
        continue
    data = json.loads(path.read_text(encoding="utf-8"))
    names = [tool["name"] for tool in data["tools"]]
    print(f"{path.parent.name}: {len(names)} declared tools")
    for name in names:
        print(f"  {name}")
PY
```

Run from the clone root. If a manifest is invalid or unreadable, record the
error and inventory as incomplete; do not silently count it as empty. Record
the revision, date, template exclusion and any untracked/omitted files. This
is a snapshot of declarations, not proof of registration, execution or
deployed state. The [tool reference](../docs/reference/tools.md) is generated;
compare it with manifests and its generator, not as independent proof.

For a selected tool, trace [tool registry](../aria_engine/tool_registry.py),
the skill implementation and guide, the relevant API client, router and tests.
The [API reference](../docs/reference/api.md) is a navigation aid; route
source and app registration are authoritative for checkout declarations.
Check UI source and tests only where relevant. Do not infer the deployed
inventory, runtime wiring or full route coverage from a checkout.

## Audit procedure for each selected tool

1. **Declare the perimeter:** manifest entry, related handler, API route and
   UI paths where applicable; list each unresolved or excluded surface.
2. **Trace the contract:** compare parameter names, requiredness, types,
   defaults and returned results across schema, dispatch, handler and
   downstream API. Check class selection, inherited handlers, aliases,
   decorators, adapters and intentional refusals before reporting a missing
   method or mismatch. `**kwargs` may accept an argument without using it;
   never add it merely to silence a mismatch. A discrepancy is a review
   signal, not automatically a crash or failure; assess impact and cite
   source paths and lines.
3. **Review side effects and tests:** inspect the relevant tests and route
   handlers, including pagination, errors, retries and writes. A GET can have
   side effects. Existing tests or a static scan do not prove runtime health.
4. **Verify only if separately authorised:** use focused, isolated tests with
   mocks and synthetic data; examine fixtures and test side effects first.
   Never assume a test is safe merely because it is labelled local. Record
   the exact command, result and coverage. If no safe authorised test exists,
   leave runtime, API, UI and deployment behaviour untested.
5. **Triage:** distinguish established source findings from hypotheses and
   environmental limitations. Check the available backlog for duplicates
   where authorised; otherwise say it was not checked. Propose a fix or
   ticket only with evidence, preserving existing consumers and autonomy.

## Aria and operational boundaries

Do not repeatedly ask Aria to run tools or confirm findings. When access is
explicitly authorised and necessary, follow the working-with-Aria module:
inspect permitted stored state first, after reading the relevant handlers and
checking side effects and privacy. If a question is still needed, ask at most
one batched question per session, never while she is stopped or during a
deploy. No access or question is required for a source-only audit.

An authorised implementation follows the execution module: one ticket per
isolated clone, focused checks, integration and review, then the prescribed
test gates and a reviewed tag before any separately approved deployment.
Do not restart, push, deploy, reconcile runtime state or execute production
commands as part of this audit. Report missing permission or unavailable
infrastructure as a blocker, not as a pass or as a code failure.

## Report

For each selected item, include evidence with paths and line numbers and use
separate results for source contract, isolated tests, API and UI as relevant:

| Result | Meaning |
|---|---|
| `PASS` | The named check actually ran or was inspected and met its stated criterion; specify its exact scope. |
| `FAIL` | Evidence demonstrates the named criterion was not met; state impact and limits. |
| `UNTESTED` | The check was not performed, including runtime and deployment checks in a source-only audit. |
| `BLOCKED` | A check could not be completed; give the reason and any prerequisite. |
| `NOT_APPLICABLE` | The named surface does not apply; explain why. |

Use `NEEDS_REVIEW` for an unresolved discrepancy; it is not a failure.
Separate source observations from test outcomes and do not infer a production
result. Finish with revision and inventory method, selected and pending
perimeters, results and evidence, findings and hypotheses, duplicate-check
status, proposed next steps, and any authorised changes or commits. State
explicitly which checks were not run and avoid claiming the entire project
was tested or certified.
