# E16-S306: Add an optional scoped external actor
**Epic:** E16 - Conversations and actors | **Priority:** P1 | **Points:** 5 | **Phase:** 2
**Status:** Backend and distinct peer chat attribution integrated; combined validation pending.

## What this changes for Aria

Aria can list owner-scoped optional peers, choose one, send a task with an
explicit context snapshot, reconnect to ordered events, and cancel only that
collaboration. Five `api_client` tools expose this open HTTP/JSON contract. A
peer can send passive activity/results and, only when Aria enabled the grant,
an explicitly addressed message can request an Aria turn.

Aria remains the autonomous agent. Existing local tools, run guardrails,
continuity, and pooled context are unchanged. Peer credentials, labels, and
activity never become local agent identity, operator authority, a supervisor,
or a mandatory handoff.

## Problem

Before this slice, the verified-caller contract in `src/api/deps.py` distinguishes
operator and signed local agent/session but has no separately authenticated
external peer. `src/api/db/models.py` has no durable actor-principal/task/event
records, and `src/api/routers/actors.py` does not exist. Chat messages and
archives identify `agent_id` only (`models.py:1585-1586,1674-1675`); using it
for an external author would conflate the peer with the local execution agent.
The existing archive path in `aria_engine/session_manager.py:1122-1205`
copies chat/session rows before removing live rows; actor history therefore
needs its own session-linked retention without a cascading FK to the live row.

## Root Cause

The existing caller (`verified_caller`, `deps.py:110-149`), owner/session
starter (`EngineChatSession`, `models.py:1538+`), local execution agent
(`EngineAgentState`, `models.py:1880+`), and run (`EngineRun`, `models.py:1739+`)
represent different identities and lifecycles. A display name or `agent_id`
cannot authenticate a peer. Existing session archival deletes the live session
after copying to archive, so actor records must retain the shared UUID as
lineage without depending on the ephemeral live row. Private-session content
must still be deleted by the established `forget_messages` path
(`aria_engine/private_session.py:81-105`).

## Fix

The full HTTP contract, payload examples, event envelope, replay, cancellation,
context limits, privacy, retention, and optional-client behavior are specified
in [`docs/external-actor-contract.md`](../../../docs/external-actor-contract.md).

| File | Before | After |
|---|---|---|
| `src/api/db/models.py:1585-1586,1674-1675,1774-1872` | Chat/archive messages had only the local `agent_id`; no actor persistence. | Add nullable `participant_kind`/`actor_principal_id`; add `ExternalActorPrincipal`, `ExternalActorTask`, and versioned `ExternalActorEvent`. Session UUID columns intentionally have no FK to the live session, so normal archive retains event history; task/event cascade remains internal. |
| `src/api/db/session.py:299-383` | Bootstrap lacked actor tables and chat attribution columns. | Existing `ensure_schema()` creates actor ORM tables; additive `IF NOT EXISTS` migrations add provenance columns to live and archive messages. |
| `src/api/deps.py:151-176` | No peer credential dependency. | `verified_external_actor(request, db)` accepts only a dedicated `X-Aria-Actor-Token`, hashes it for lookup, and refuses missing, unknown, or revoked credentials with 401. |
| `src/api/routers/actors.py:287-599` | No actor routes or task scope. | Add admin-key provisioning/revocation; signed local-turn principal listing/task creation/read/cancel; peer-token task/event/message/cancel routes. Principal ID and explicit task grant control peer access; private, inactive, wrong-owner, and non-interactive sessions are rejected. Status events never invoke Aria. |
| `src/api/routers/engine_chat.py:511-531`; `aria_engine/chat_engine.py:341-443,1660-1675` | Chat inputs had no separate external participant provenance. | `send_actor_message` routes only explicit granted messages through the existing chat engine. The stored user message retains the local `agent_id` and adds external participant kind/principal ID; duplicate client message IDs prevent duplicate turns. |
| `aria_engine/private_session.py:81-105`; `aria_engine/session_manager.py:1326+` | Private purge and empty-session cleanup knew nothing about actor context. | Private purge deletes actor tasks and cascading events in the same transaction as messages. Ghost-session cleanup retains a session with actor tasks. Normal-session task/event records remain while either the live or archive session exists; bounded cleanup removes them only after both are gone. |
| `aria_skills/api_client/__init__.py:1147-1220`, `aria_skills/api_client/skill.json:697-779` | Aria had no optional actor discovery, task, replay, or cancellation tools. | Add five tools. UUID path values are canonicalized; no actor token is sent by Aria's local client. |
| `tests/unit/test_external_actors.py`, `tests/skills/test_api_client.py`, `tests/unit/test_private_session.py`, `tests/unit/test_schema_bootstrap.py` | No scoped actor request/auth/replay/retention coverage. | Add request-level auth/scope/private-context/turn-boundary/dedupe/cancel tests, client contract coverage, and schema/private-cleanup expectations. |

Representative identity boundary:

```python
# Before: no peer identity dependency or actor principal model.

# After: a peer authenticates only with a distinct credential.
token = (request.headers.get("X-Aria-Actor-Token") or "").strip()
digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
```

Representative turn boundary:

```python
# Before: no peer message route.

# After: an Aria turn requires both the stored task grant and an explicit flag.
if body.to_aria and not task.allow_aria_request:
    raise HTTPException(403, "This task does not grant an explicit request to Aria")
```

**App integration:** `src/api/main.py` registers `actors.router` without a
router-wide API-key dependency. Local routes enforce their API/admin key and
signed-turn requirements individually; peer routes use only the scoped token.
The integrated chat UI renders an escaped `External peer` label with the stable
principal UUID, or explicit missing identity, never an operator or Aria focus.
Participant provenance also separates history merge and tool-result boundaries.

## Constraints

| # | Constraint | Applies | Notes |
|---|---|---|---|
| 0 | Autonomous Aria | ✅ | Discovery and delegation are choices; no supervisor, quality gate, compulsory handoff, or new veto. |
| 1 | Five layers | ✅ | DB/ORM → API/auth → `api_client` manifest → Aria tools; no skill-to-skill shortcut. |
| 2 | Secrets | ✅ | Runtime-generated one-time peer token; only a digest is persisted. Never share API/admin keys or signed-turn identity. |
| 3 | `models.yaml` | ✅ | A peer is not a model; Aria's model remains selected through existing LiteLLM routing. |
| 4 | Docker-first | Pending | Local Compose acceptance remains required; service-free tests are not container acceptance. This ticket does not authorize deployment or restart. |
| 5 | Writable path | ✅ | Actor content is stored in the established database only; no new filesystem write path. Aria's writes remain `aria_memories` only. |
| 6 | Soul | ✅ | No identity or soul files changed. |
| 7 | Free/open/commercial | ✅ | Plain HTTPS/JSON; no proprietary SDK, extension, paid service, or new required dependency. |
| 8 | Modular/source of truth | ✅ | One actor principal/task/event API; names do not establish identity or authority. |
| 9 | Retention and cleanup | ✅ | Normal content follows live/archive session lifetime; existing ghost maintenance removes at most 200 orphan tasks per call after both owners are absent. Private end deletes tasks/events and messages. Run lineage and content-free usage metrics remain. |
| 10 | LiteLLM | ✅ | Explicit peer messages use Aria's existing chat engine and model gateway. |

## Dependencies

No blocking dependency. E16-S305's local message attribution is a compatible
precedent, not proof of external identity. E15-S301 attachment storage is
separate and keeps its owning-session authorization; peer credentials do not
grant attachment access. E16-S304/E16-S307 remain distinct recap/read-fidelity
contracts, not evidence of external authority.

## Verification

From the clone root, run the focused service-free suite with the Python 3.14
test environment. Set `TEST_PYTHON` to its executable. This command is a
portable adaptation, not verbatim historical execution evidence:

```bash
env -i HOME="$HOME" PATH="$PATH" PYTHONPATH="$PWD/src/api:$PWD" \
  LITELLM_LOCAL_MODEL_COST_MAP=True \
  "$TEST_PYTHON" \
  -m pytest \
  tests/unit/test_external_actors.py \
  tests/unit/test_private_session.py \
  tests/unit/test_turn_identity.py \
  tests/unit/test_turn_cannot_open_isolated_session.py \
  tests/unit/test_runs.py \
  tests/unit/test_schema_bootstrap.py \
  tests/unit/test_api_path_contract.py \
  tests/unit/test_embed_archive.py \
  tests/unit/test_roundtable_archive.py \
  tests/skills/test_api_client.py \
  tests/unit/test_tool_contracts.py -q
```

**Expected:** exit code 0; all selected tests pass. No live API, external actor,
model provider, database service, container, or production instance is required.
External-actor tests additionally cover actual-app peer auth/registration,
cursor discovery, cancellation during a model turn, model-gateway failure,
database-finalization rollback, context isolation (including overflow
handling), and orphan cleanup only after both session stores are absent.

## Prompt for Agent

Preserve the integrated external-participant attribution and scoped task
context; labels never grant access. Combined validation and local Compose
acceptance remain release gates. No deployment, live model call, `.env` edit or
soul change is part of this ticket.
