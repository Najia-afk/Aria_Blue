# Conversation, actors and graph sprint review - 2026-12-21

> Superseded on 22 December 2026: this work is in use, except archive search by meaning, which is still held (503).

## PO decision

**Keep the architecture and Aria's autonomy. Improve fidelity and connection
between the good existing parts; do not replace them with a new framework.**

Aria is the silicon familiar and autonomous orchestrator of her goals and
subagents. A future independent collaborator, such as a VS Code Copilot client,
must be a separately attributable peer, not an operator credential, an Aria
focus, a supervisor or a new veto over her judgment.

This is the day's **E15/E16 implementation branch for combined release review**,
not an allocated new numeric sprint or an authorization to deploy. All eleven
tickets are integrated in isolation under the owner-approved policies below.
Expanded-candidate source validation passes; runtime acceptance remains open,
so the backlog is not yet merge-ready.

**Branch evidence:** on `42c6dc9816f877664a26c270ebe31a8db5e6844a`, both full
explicit-path suites passed: **3563 passed, three skipped, 61 warnings and six
subtests passed**, on Python 3.13.11 and 3.14.3. On source-only merge
`04458cf2876c61511302585766ed826e1547df00`, the coordinator reported **3667
passed, three skipped, 61 warnings and six subtests passed** on each interpreter;
the proxy tests passed separately on each, and architecture reported 0 errors
and 63 warnings. These results do not validate later commits or deployment.
Native OCR, PostgreSQL interleaving/schema acceptance, approved local Compose
runtime checks and final-image licence and notice verification remain open.

On the later source-only merge `88df1ebab74a329b6605c1cabe52df8a981139ca`,
the coordinator reported **3689 passed, three skipped, 61 warnings and six
subtests passed** in each named host and service-lock suite. Proxy tests were
excluded from those runs and passed separately, 24 on each interpreter;
architecture reported 0 errors and 63 warnings, and reference and component
inventory checks passed. This does not validate later commits or establish
runtime, licensing, recovery or production acceptance. At that review,
acceptance of withheld-404 class/count disclosure remained open.

On 2026-12-21, Najia explicitly accepted sensitivity-class/count disclosure
for the scoped withheld mutation-404 response. This records product acceptance
only, not independent privacy clearance, PostgreSQL concurrency proof or
release approval. She also authorized a brief bounded writer pause for a matched
backup; its capture, in-flight writer handling, resume and rollback plan must
be reviewed before execution. No pause, matched backup or restore rehearsal
is recorded as completed here.

**Archive embedding gate:** Independent review of `88df1eb` found two separate
inherited direct inference paths. Archive semantic-search queries call
`embed_locally`; archive backfill calls `_request` with a `direct_endpoint`.
Both discover the local endpoint through LiteLLM metadata, then send inference
directly to that endpoint rather than through LiteLLM. The
[E18-S309 query-routing proposal](sprint/E18-S309-route-archive-embeddings-through-gateway.md)
and separate backfill-routing change remain held. Do not claim
global rule-10 compliance: any proposed routing change needs local-only
routing, logging, failure behavior, embedding-space and dimensional compatibility
verification, as well as an explicit release-owner decision on this open gate.

### Owner decisions for backlog execution

The owner authorized implementation of the entire backlog for a later merge,
without merging or deploying now, and approved these decisions:

- Keep ticket numbers; use full epic-qualified IDs (for example **E16-S303**)
  because another concurrent workstream uses E13-S300 through E13-S305.
- **E16-S306:** independently authenticated, scoped task/conversation peers;
  no administrative or private-memory access by default. Aria keeps her
  continuity and shares only explicitly granted task/session context. Only an
  explicit request addressed to Aria starts a turn; status events do not.
  New actor events follow session retention, private content is removed at
  private-session end, and existing content-free usage metrics remain intact.
  An optional client uses an open API; no proprietary SDK becomes mandatory.
- **E15-S301:** include local OCR for scanned PDFs. Preview before explicit
  Send; no provider call on selection and no silent model change. Centrally
  configured defaults: 10 MiB/file, 20 MiB/send, five files/send, 20 megapixels
  per image, 50 pages/PDF and 100,000 extracted text characters/send.
  Unsent uploads expire after one hour, swept every 15 minutes and at startup;
  sent files follow final owning-session purge, and private-session files are
  deleted at private-session end.
- **E16-S307:** after reviewing the initial TTLs, the owner explicitly chose
  **24 hours for both traversal and entity caches**. Invalidate local writes
  immediately, expose cache age and explicit refresh, isolate representations,
  namespaces and directions, and distinguish unavailable reads from confirmed
  empty results. Writes from another process can remain stale until expiry or
  refresh; this bounded-staleness trade-off was disclosed.
- **E15-S300:** repository access remains read-only; selected source/ticket
  context is previewed in an editable draft and never sent automatically.

These are approved requirements, not runtime acceptance. Status tables below
state the isolated implementation evidence and outstanding checks.

## Review team and evidence

| Perspective | Deliverable | Evidence |
|---|---|---|
| Data architect | [Data/graph review](DATA_GRAPH_REVIEW_211226.md) | ORM/API/cache/graph source; 45 focused service-free tests; dependency-edge and cache reproductions |
| Harness expert | [Conversation/harness review](CONVERSATION_HARNESS_REVIEW_211226.md) | Swarm/roundtable/session/run lifecycle; 58 focused service-free tests |
| Aria-autonomy and skills lens | [Skill/autonomy review](SKILL_AUTONOMY_REVIEW_211226.md) | Authored identity and agent definitions; selected manifest/handler AST checks; no invented Aria testimony |
| Integrator / PO / Scrum | This review and sprint board | Real-template offline Chromium reproductions, integration tests, source/caller contracts and readiness review |

These are three independent Copilot subagents plus the integrator, **not an
invocation of Aria's production swarm endpoint**. No review model turn was sent
to Aria, no quota was spent asking repeated questions, and no response is
fabricated or attributed to her. Historical private operational observations
are omitted. These reviews do not establish her preferences or prove a
reasoning loop.

### Requested prompt coverage

All seven linked documents were read in full across the team:

| Prompt | Reader |
|---|---|
| `ARIA_AAA_SYSTEM_REVIEW_SWARM.md` | Harness expert |
| `ARIA_P0_ARCHITECTURE_REVIEW_COMPLETE.md` | Data architect |
| `ARIA_PROJECT_REVIEW_SWARM.md` | Integrator |
| `PO_DOC_IMPLEMENTATION_GAP_ANALYSIS.md` | Harness expert |
| `PO_MEGA_REPO_CLEANUP_PROMPT_V2.md` | Skills/autonomy reviewer |
| `PO_SCRUM_SPRINT.md` and current process modules | Integrator; ticket/execution modules also read by specialists |
| `SKILL_AUDIT_SPRINT.md` | Skills/autonomy reviewer |

Historical counts, old endpoint examples, "RPG not implemented" statements,
cleanup/deletion instructions and deployment shortcuts were not treated as
current facts or authorization. The current sprint modules govern stored-state
first and at most one batched Aria question. Today's explicit request authorizes
these souvenir documents despite an older review prompt's read-only wording.

## What is already good

1. **Keep the five-layer skill boundary.** Skills use the API client; FastAPI
   owns ORM-backed domain persistence. The architecture checker reports
   **0 errors, 63 warnings**, not a blanket clean bill of health.
2. **Keep caller identity separate from ownership.** Verified caller, session
   owner, starter, registered execution agent and run parent already have
   different responsibilities. Do not overload `agent_id` to represent all five.
3. **Keep both collaboration modes.** Roundtable carries discussion through
   rounds and synthesis; swarm performs parallel votes, contribution trails
   and convergence. They are distinct useful tools, not duplicate endpoints.
4. **Keep durable runs and child-session links.** The current harness can relate
   delegated work to its parent, and the dashboard already folds child sessions
   under it. Extend that lineage rather than inventing another task hierarchy.
5. **Keep existing live/stored chat activity.** `exec_trace` and `activity_steps`
   already support graph reconstruction and ordered thinking/tool panels.
   The non-streamed history gap was a producer defect, not a missing framework.
6. **Keep the graphs distinct.** Organic KG, generated skill graph, measured
   architecture flow, per-turn execution graph, swarm recap and RPG story graph
   answer different questions. Their useful paths should link through explicit
   IDs and authorized projections, not be dumped into one graph database.
7. **Keep the implemented RPG skills.** Campaign and Pathfinder handlers exist.
   Campaign files, KG visualization and chat transcripts are different sources;
   do not delete, migrate or join them by a shared display title.
8. **Keep skill manifests and catalogs authoritative.** Graph paths, tools,
   models, jobs and agents should be derived from their existing sources.
   No second hardcoded UI catalog or mandatory paid integration is needed.

## Current stack and conversation contracts

| Layer / surface | Current useful contract | Improvement boundary |
|---|---|---|
| DB / ORM | Session/message metadata, durable runs, independent organic and skill graph tables | Preserve data, FK integrity, archive and privacy lifecycle; do not retrofit actor identity by guessing |
| API / caller guardrails | Verified caller and server-stamped starter; scoped reads and registered agent controls | Keep established protections; an author label or graph edge grants no authority |
| API client / skills | Manifest-driven tools and shared API/cache helpers | Fix misleading cached/failed reads without direct DB access or a second local knowledge store |
| Agents / orchestration | Parent-child work, pooled agents, roundtable and swarm | Decide intentional context continuity versus task scope before introducing outside actors |
| Chat | Interactive stream plus persisted activity, history and child navigation | Preserve recorded participant, chronology, open panels and honest pending/unavailable states |
| Skill graph | Manifest-derived skill/tool/focus paths | Resolve directory-key dependencies in a second pass; UUIDs remain ephemeral across rebuilds |
| Organic KG | Durable knowledge entities, relations, traversal and search | Clarify identity/provenance, cache namespace/direction/freshness and failed-versus-empty reads |
| Architecture `/flow` | Catalog/ORM facts plus measured request paths | Explain measurement limits; this is not proof of every possible tool-to-table path |
| RPG | File-backed campaigns/characters with KG and DB-backed dashboard views | Preserve working gameplay and explicitly design cross-source links before unifying transcripts |
| Swarm recap | Participant and iteration cards, live result and DB fallback | Persist computed outcomes; legacy missing metrics must be marked unavailable |

The source citations and limitations for each row are in the three perspective
reports. One additional direct reader trace was verified by the integrator:

`swarm/roundtable metadata.agent_id` ->
[`NativeSessionManager.get_messages`](../../aria_engine/session_manager.py#L697) ->
[`MessageResponse.agent_id`](../../src/api/routers/engine_sessions.py#L93) ->
chat merge/render. The first three preserve the recorded participant; the
last discarded it in the reviewed baseline. E16-S305 now preserves it.

An offline browser showed two `swarm-0` contributions labelled `Aria`/`Aria`,
and two distinct-agent `assistant` rows collapsed to the second answer.
[E16-S305](sprint/E16-S305-recorded-chat-participants.md) addresses that reader
contract without adding any external identity or authority.

## Prioritized sprint board

Status meanings: **verified in isolation** is not deployed; **proposed** is
not implemented; **design-gated** is not AA+ execution-ready.

### Accepted implementation slice from the earlier chat request

| Ticket | Points | Status / acceptance evidence |
|---|---:|---|
| [E15-S297 Stable agent filter](sprint/E15-S297-stable-chat-agent-filter.md) | 2 | Verified in isolation: explicit filter survives selection/refresh; stale navigation responses rejected |
| [E15-S298 Full-window chat and softer light surfaces](sprint/E15-S298-chat-workspace-surfaces.md) | 3 | Verified in isolation: desktop/phone reachability, both themes, bounded surface luminance and existing contrast |
| [E15-S299 Discover running chats and refresh completion](sprint/E15-S299-observable-running-chat.md) | 5 | Verified in isolation: always-on visibility-aware discovery, honest running notice, guarded completion refresh; unchanged turns/open panels retained |
| [E15-S302 Ordered background history](sprint/E15-S302-ordered-background-history.md) | 3 | Verified in isolation: cumulative stored thinking and iteration boundaries; provider context and call count unchanged |

These four account for **13 points**, not a production acceptance or a measured
velocity. The main worktree and running source were not overwritten.

### Phase 1 - P1, verified fidelity repairs

| Order | Ticket | Points | Original estimate | Dependency / acceptance |
|---|---|---:|---|---|
| 1 | [E16-S303 Restore skill dependency paths](sprint/E16-S303-skill-graph-dependencies.md) | 3 | 2-4h | Verified: forward directory and reverse manifest-name edges; unknown dependency warning; isolated DB doubles |
| 2 | [E16-S305 Preserve recorded chat participants](sprint/E16-S305-recorded-chat-participants.md) | 3 | 2-4h | Verified: six real-template browser cases; participant-local tool IDs/results; preserves legacy merging |
| 3 | [E16-S304 Faithful swarm history](sprint/E16-S304-swarm-archive-fidelity.md) | 5 | 4-8h | Verified: persisted metrics, cache-cold/archive readback, honest legacy UI and real zero/false; 90 focused tests |

**11 implemented points, original estimate 8-16 hours.** These are not observed
delivery times. E16-S304 was implemented in its own remote-free clone and
integrated; the integrator owns E16-S303/E16-S305 and the shared chat template.
No new P0 incident was demonstrated by this review.

### Phase 2 - approved architecture and operator additions

| Priority | Ticket | Points | State / acceptance |
|---|---|---:|---|
| P1 | [E16-S307 Knowledge-read fidelity](sprint/E16-S307-knowledge-read-fidelity.md) | 5 | Verified: 24-hour entity/traversal TTLs, Compose forwarding, age/refresh, race guards, scoped representations and honest failures; 178 focused tests |
| P1 | [E16-S306 Autonomous external-actor contract](sprint/E16-S306-autonomous-actor-contract.md) | 5 | Verified in isolation: app-registered independent auth, scoped discovery/context, replay, cancellation/finalization, retention and distinct peer UI; 302 focused tests |
| P2 | [E15-S300 Read-only repo/ticket context](sprint/E15-S300-chat-context-tray.md) | 3 | Verified: guarded draft-only reads, catalog limits, response guards and lifecycle cancellation; 160 combined chat/source/layout tests |
| P2 | [E15-S301 Text, images and PDF attachments](sprint/E15-S301-chat-attachments.md) | 8 | Integrated: bounded upload/parser, explicit-send multimodal gateway, history/export/privacy/cleanup and responsive previews; 80 combined regressions pass. Native OCR/PostgreSQL/Compose acceptance pending |

**Twenty-one implemented points** in this phase, not a
velocity claim. Attachment limits and retention are approved as recorded above.
Repo access stays read-only. Independent-actor integration must not make a
proprietary client or paid SDK a required Aria dependency.

## Actor/activity direction - scoped peers integrated, projections proposed

```mermaid
flowchart LR
    Aria["Autonomous Aria"] --> Skills["Existing skills / agent manager"]
    Skills --> Client["api_client"]
    Client --> API["FastAPI and verified caller scope"]
    API --> ORM["SQLAlchemy ORM"]
    ORM --> DB["Existing domain stores"]
    Aria --> Harness["Existing chat / roundtable / swarm harness"]
    Harness --> Gateway["LiteLLM gateway"]
    Peer["Optional independent actor"] --> |"scoped attributable task/result contract"| API
    Harness --> Trace["Existing run/session/message evidence"]
    Trace -. "proposed authorized event projection" .-> Views["Chat / child sessions / recap / graph links"]
```

E16-S306 implements the scoped peer API, registry and session-linked task/events
in this isolated branch, initially for active non-private interactive sessions.
Peer turns use Aria's system prompt and only the explicitly granted task context;
normal parent continuity is retained. The dashed activity-projection edge remains
future work, not an implemented graph integration. Nothing here is deployed.

### Product acceptance principles

- **Conversation is a workspace, not a model selector.** Show the conversation,
  active work, recorded participants, draft context and relevant graph links.
  Keep view filtering independent from conversation ownership.
- **Separate observation from control.** Run status, tool results and graph
  paths inform the operator and Aria. Do not add a loop cap, forced tool choice
  or quality approval gate from a graph count.
- **One chronology, multiple projections.** Reuse stable run/session/turn/event
  identifiers. Expand details in place; do not create a second uncorrelated
  activity history or promise token-level visibility from iteration callbacks.
- **Use the VS Code interaction pattern, not its proprietary implementation.**
  Collapsible chronological activity, explicit file/context previews and
  attributable contributions are useful UX ideas. No copied source or paid
  runtime dependency is proposed.
- **Unknown is a real state.** Older rows cannot acquire missing votes,
  authorship or reasoning boundaries retroactively. Label unavailable evidence,
  rather than inventing confidence, divergence, a participant or a loop.
- **Private remains private.** Every future event, upload, derivative and actor
  association needs an explicit owner, lifetime and cleanup path.

Further refinement, not execution tickets yet: optional site-wide workspace
width by page purpose; shared swarm/roundtable launch/context controls; ticket
creation using the existing ticket page; opt-in graph-to-conversation deep links;
loop diagnostics based on demonstrated repeated failures rather than call count.
Do not duplicate the owner's concurrent ticket-page work.

## Validation and release boundary

For the four previously authorized chat fixes, the following explicit-path
suite was run before the expanded branch; its results are historical:

```bash
python -m pytest tests/unit tests/skills tests/test_streaming_activity.py \
  tests/test_chat_activity_dom.py tests/test_backup_delivery.py
```

- **Python 3.13.11 host environment:** 3432 passed, 3 skipped, 58 warnings;
  6 subtests passed.
- **Python 3.14.3 service-lock environment:** 3432 passed, 3 skipped,
  58 warnings; 6 subtests passed. Installed versions match all applicable
  API/engine/web lock entries: 100/98/25 checked, zero mismatches.
- Skips: two missing-PowerShell cases and one absent operator-notice fixture.
  No browser tests were skipped after restoring the missing test dependencies.
- Existing local containers run Python 3.14.11. The candidate chat template
  rendered inside the existing web container and the candidate engine source
  compiled inside the existing engine container, via stdin with no source writes.
- Those two checks are **not full candidate Compose end-to-end acceptance**.
  No restart, new container, source deployment, release tag or push occurred.
- Architecture checker: 0 errors, 63 warnings. Broad Ruff on touched legacy
  files reports pre-existing findings; new test files pass, and added findings
  were checked rather than "fixed" by unrelated cleanup.
- Integration caught and corrected lost open activity/source panels, a
  signature-sensitive old test and a browser test's overly strict scroll
  equality. Native Chromium anchoring was measured at 0-2px when the notice
  changes height; the regression threshold is explicitly two pixels.
- Subsequent backlog implementation: E16-S303/E16-S305 passed their combined
  72-test graph/chat selection; E15-S300 passed a 160-test chat/source/layout
  selection; integrated E16-S304 passed 90 focused tests.
- An earlier expanded host and service-lock full run each reported **3503
  passed, three skipped, 58 warnings, six subtests passed and one failure**:
  the generated tools reference was stale after manifest changes. The existing
  generator repaired it; all 35 reference/cache checks passed afterwards.
  Earlier context-label accessibility failure was also corrected and verified.
  Neither result is a full-suite pass for the expanded backlog.
- Final integrated E16-S307 selection: **178 passed**. Distinct external-peer
  attribution plus chat/layout/context/activity and cache regressions:
  **73 passed**. Missing peer identity is explicitly labelled, never inferred
  as Aria or the operator; stable provenance participates in merge boundaries.
- Integrated E16-S306 actor/auth/schema/private/archive/client/tool/UI selection:
  **302 passed**, two existing warnings. The actual-app auth test verifies the
  peer token is not accidentally gated by the operator API-key dependency.
  Finalization reloads and locks the task after the model call so cancellation
  survives; database failures are not misreported as provider failures.
- Full suites on `42c6dc9816f877664a26c270ebe31a8db5e6844a`, after attachment
  integration corrections:
  **3563 passed, three skipped, 61 warnings, six subtests passed** under both
  host Python 3.13.11 and service-lock Python 3.14.3, approximately 124 seconds
  each. The first complete run exposed seven dependent integration-check failures:
  generated component notices, a signature-sensitive test double, the document
  map, environment defaults, single router registration and an old starter-label
  assertion. Those were corrected; their 128-test selection and both full reruns
  pass. No test was disabled or new skip added.
- Attachment/provider/storage/browser/phone/context selection: **80 passed**;
  exact proxy body limits, parser/storage/browser and references: **103 passed**;
  file-only REST admission, guard telemetry and streaming: **22 passed**.
  Both turn paths emit `FOR KEY SHARE`, not `FOR NO KEY UPDATE`; upload claims
  are nonblocking transaction-scoped PostgreSQL advisory locks. These are
  source/compiled-SQL proofs, not live database interleaving acceptance.
- On isolated commit `180d560d94cd046a196b4d24fec5d29aab2dfe26`, the coordinator
  independently reported **69 related tests passed** for the attachment-session
  HTTP refusal fix and allowance-refusal regression checks. This is not a full
  suite or PostgreSQL acceptance for that commit.
- All newly added Python modules and regression files pass focused Ruff;
  architecture check remains **0 errors, 63 warnings**. Generated references
  and reviewed new dependency notices are current. Warning count includes
  existing fixture AsyncMock warnings plus the actual-app FastAPI deprecation;
  no warning is treated as runtime acceptance.
- New regression files pass Ruff. Final expanded-candidate architecture check:
  0 errors, 63 warnings.
- E15-S298 ownership, its exact commit and the stable four-fix baseline were
  shared with Sprint 17, docs/release and memory sessions. New unreviewed feature
  HEADs are explicitly excluded from release acceptance; live files stay intact.

Full production DB shape, query plans, live swarm execution, provider health,
all skills at runtime and an independent external-actor handshake were **not**
certified. The source/test evidence supports this bounded backlog, not a
whole-system production grade.

The host has neither Tesseract nor native PostgreSQL server tools available.
Do not install into live containers or start additional test containers beside
production to bypass the acceptance gate. The combined release owner must
arrange an approved isolated runtime; until then this is a **source-reviewed
candidate**, not a deployable release. The original four-chat-fix review
reference remains separately preserved.

## Execution and acceptance

1. Owner confirms Phase 1 scope; one ticket per implementer in a remote-free
   clone. Keep the existing dirty production-bound checkout untouched.
2. Establish new regressions before each repair. Integrate and run both
   explicit-path suites; check skip counts and legacy behavior.
3. E15-S300/E15-S301/E16-S306/E16-S307 were integrated in isolation. Reconcile
   the final combined diff and verify the remaining runtime acceptance gates.
4. Complete approved local Compose acceptance without extra test containers
   beside production, following the deploy module. Review and tag only an
   accepted candidate; deployment and Aria's operator notice are separate steps.

**Retro:** isolated ticket ownership and real-browser reproduction worked well.
Static shape tests alone missed message attribution and swarm cache-loss
fidelity. Next sprint should prefer cold-cache/history/legacy cases over more
frameworks or superficial control options.
