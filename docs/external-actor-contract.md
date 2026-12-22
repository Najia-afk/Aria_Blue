# External actor contract (E16-S306)

External peers are optional, separately authenticated participants. They are not
Aria, an `EngineAgentState` row, a run, an owner, or an operator. Their display
label is untrusted presentation text; authorization always uses the stable
principal UUID, the scoped credential, and the task's stored owner/session
association.

## Provisioning and authentication

An operator provisions a peer with
`POST /api/engine/actors/principals`, supplying a label and an active,
non-private `owner_session_id`. The response contains a one-time `credential`;
the API stores only its SHA-256 digest and supports revocation at
`POST /api/engine/actors/principals/{principal_id}/revoke`. Do not put that
credential in Aria's chat, API key, operator key, or signed-turn headers.

Peer requests use only:

```http
X-Aria-Actor-Token: <one-time-provisioned-peer-credential>
```

Peer endpoints do not use the Aria API/admin key, `X-Operator-Key`, or local
turn identity headers. A token authenticates one principal; task routes further
restrict it to tasks explicitly assigned to that principal. Unknown, revoked,
or unassigned principals are refused.

## Local Aria API

The local API client exposes:

- `list_external_actors()` — active principals for the current signed session's
  owner.
- `create_external_actor_task(principal_id, request, context, allow_aria_request)`
  — creates a task for Aria's current verified session. The `context` value is
  the exact snapshot shared with the peer; the server does not read or forward a
  chat transcript.
- `get_external_actor_task(task_id)` and
  `get_external_actor_events(task_id, after_sequence, limit)` — read only tasks
  created by the current signed agent/session.
- `cancel_external_actor_task(task_id, event_id)` — cancel that task, not its
  parent run or session.

Creating a task stamps `owner_id`, initiator agent/session, session ID, and the
current existing run as `parent_run_id` on the server. No local or external
actor can supply those identities in the request body. `run_id` is null because
the peer task is not a local execution run.

## Peer HTTP API

All paths below are under `/api/engine/actors/peer` and require the actor token.

| Method and path | Contract |
|---|---|
| `GET /tasks?limit=50` | Discover tasks for the authenticated principal on its owner's active, non-private interactive sessions. |
| `GET /tasks?after_created_at=...&after_task_id=...&limit=50` | Fetch the next stable page after the returned compound cursor. |
| `GET /tasks/{task_id}` | Read the assigned task and only its explicit request/context snapshot. |
| `GET /tasks/{task_id}/events?after_sequence=N&limit=100` | Replay ordered task events with sequence greater than `N`. |
| `POST /tasks/{task_id}/events` | Append status/activity/result data. This never starts an Aria turn. |
| `POST /tasks/{task_id}/messages` | Append a peer message; default `to_aria=false` is passive. |
| `POST /tasks/{task_id}/cancel` | Cancel only the peer task; parent run/session are unchanged. |

Task discovery is ordered by `(created_at, task_id)`, with `limit` from 1 to
100. A page response contains `tasks`, `has_more`, and `next_cursor`:

```json
{
  "tasks": [],
  "has_more": false,
  "next_cursor": {
    "after_created_at": "2026-12-21T12:00:00+00:00",
    "after_task_id": "9ef24a6a-c3fb-48d0-bf12-25fcba063211"
  }
}
```

Send both cursor fields on the next poll; omit both to begin at the first page.
If there are no new tasks, the returned cursor remains unchanged. Discovery
joins the live owning session and excludes ended, private, missing, archived,
wrong-owner, and non-interactive sessions. It returns only each task's
request/context snapshot and task lineage; it never includes a session
transcript.

An event request has this shape:

```json
{
  "event_id": "8ef24a6a-c3fb-48d0-bf12-25fcba063211",
  "kind": "result",
  "status": "partial",
  "partial": true,
  "payload": {"summary": "First findings"}
}
```

The server returns the durable envelope:

```json
{
  "schema_version": 1,
  "event_id": "8ef24a6a-c3fb-48d0-bf12-25fcba063211",
  "sequence": 3,
  "task_id": "9ef24a6a-c3fb-48d0-bf12-25fcba063211",
  "session_id": "1ef24a6a-c3fb-48d0-bf12-25fcba063211",
  "run_id": "7ef24a6a-c3fb-48d0-bf12-25fcba063211",
  "source": "external_actor",
  "principal_id": "2ef24a6a-c3fb-48d0-bf12-25fcba063211",
  "kind": "result",
  "status": "partial",
  "payload": {"summary": "First findings"},
  "partial": true,
  "turn_status": "not_requested",
  "turn_result": null,
  "timestamp": "2026-12-21T12:00:00+00:00"
}
```

IDs and timestamps above are illustrative. `event_id` is unique within a task;
the persisted envelope carries `schema_version: 1`.
repeating the same ID and body returns the original sequence/envelope, while
reusing it for different content returns `409`. Sequence values are allocated
while locking the owning task, start at one, and increase monotonically.
Reconnect uses `after_sequence`; clients persist the last received sequence and
may safely replay. Events are visible only through the assigned task route.
Context snapshots and event payloads are limited to 64 KiB; request and message
text are limited to 100,000 characters.

A peer message is:

```json
{
  "event_id": "8ef24a6a-c3fb-48d0-bf12-25fcba063212",
  "content": "The release note names the affected versions.",
  "to_aria": false
}
```

Only a message with `to_aria: true` on a task Aria created with
`allow_aria_request: true` invokes the existing chat engine. That request is
stored before the turn and is idempotent by event ID, so a reconnect cannot
start a second turn. The incoming chat message records
`participant_kind="external_actor"` and its `actor_principal_id`; its
`agent_id` remains reserved for the local execution agent. All other peer
messages and all status/activity events are passive records. An actor label
never causes a turn, identifies a local agent, or grants operator authority.

A turn that a peer asks for has no tools, and a slash command in its message is
plain text: the answer goes to the peer, so the peer cannot ask Aria to read or do
anything for it. When the session is busy the event records `unavailable` with the
reason `session_busy`; when the turn fails it records `failed`.

A `result` event is final: with status `pending` or `running` it answers `422`.
Send kind `status` for work that goes on. A result with status `cancelled` ends the
task as cancelled.

Cancellation marks the collaboration task terminal and stops further peer
contributions. It does not cancel the parent `EngineRun`, clear an AgentPool
context, or change Aria's session. A request to Aria already in flight is not
aborted; its result event is recorded without changing the cancelled task state.

## Context, privacy, and retention

The task is tied to the signed initiator session, but the peer API does not
expose that session's transcript, private memory, files, tools, or knowledge
graphs. Only the task request and explicitly supplied `context` snapshot are
visible. Tasks can only be created from an active interactive session owned by
the same owner as the selected principal. Private, ended, missing, or
non-interactive sessions are rejected.
When the peer explicitly addresses a message to Aria, that model turn uses
Aria's existing system prompt plus only the task request, explicit context
snapshot, and peer message. It does not load parent-session transcript or
conversation recall; context-overflow handling also skips the session-memory
compressor so it cannot reintroduce unshared history.
Peer task routes also require the linked session to remain active. Ending a
normal session closes peer access; archival retains its actor records with the
existing session history but does not reopen those routes.

`aria_engine.external_actor_tasks` and
`aria_engine.external_actor_events` follow the owning session's retention.
Normal-session task/event content remains with the existing archived session
history; archived sessions are not available through the peer API. At private
session end, task rows (and their cascading event rows), chat messages, and
explicit actor context are deleted in the same transaction. Principal rows
contain no chat content and remain revocable. Registry rows, including revoked
principals, persist indefinitely for stable attribution; no automatic principal
deletion is introduced. Existing run and content-free
usage metrics are not deleted or rewritten by actor cleanup. The added ORM
tables are created through the repository's `ensure_schema()` bootstrap; the
two chat-message provenance columns are additive `IF NOT EXISTS` migrations.
After final removal from both live and archive session stores, the existing
ghost-session maintenance path deletes one bounded batch of at most 200 orphan
tasks per invocation; their events cascade. Startup and the existing explicit
cleanup endpoint invoke that path. There is no separate age-based expiry or new
background scheduler; archives keep the owning session's existing lifetime.

## Attribution for chat consumers

`MessageResponse` keeps `agent_id` as the local execution identity and adds
nullable `participant_kind` and `actor_principal_id`. A message from an external
peer is not labeled as Aria or as an Aria·Copilot focus. The peer principal
catalog supplies labels only; consumers must render them as escaped text and
must not use them to merge, infer identity, or authorize graph/session access.

The contract uses ordinary HTTPS/JSON and the existing API authentication
helpers. No proprietary SDK, extension, event broker, paid service, or new
cryptographic scheme is required.
