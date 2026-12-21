# E13-S304 follow-up — ticket authority: staged proposal

**Decision received:** Najia selected tickets as the eventual authority, with
legacy goal-tool compatibility. This supersedes only the authority question
in [the discovery draft](E13-S304-source-comparison-draft.md); its other
unknowns remain open. The choice does **not** itself authorize migration,
a switch, or deployment. This is a proposed sequence, not an
implementation-ready ticket or a rollout decision.

## Source constraints

* Goal tools use REST goals; GraphQL also reads/writes `Goal`, and the archive
  and board settler read/write it directly. The optional ticket read view
  selects only non-withdrawn `legacy_goal` origins and does not redirect
  writes. Native tickets therefore need more than that switch to become
  compatible (`aria_skills/api_client/__init__.py:467-584`;
  `src/api/routers/goals.py:129-191,224-263,355-377,483-527,564-674`;
  `src/api/gql/resolvers.py:306-349,581-676`;
  `src/api/ticket_mirror.py:158-185`).
* Legacy writes attempt a one-way mirror; failures can leave the goal committed,
  with only a process-local count and warning. Existing compare detects
  legacy-row differences, not native-ticket coverage, structured criteria or
  queue semantics; its reports can contain private values
  (`src/api/ticket_mirror.py:66-108,124-155`;
  `src/api/tickets_migrate.py:102-113,320-356`).
* The work cycle chooses goals and credits description checkboxes; queue
  packets use ticket criteria and are built again on claim. Direct delegation
  and queued runs are distinct (`aria_mind/cron_jobs.yaml:42-47,56-76,90-101`;
  `src/api/routers/ticket_queue.py:192-256,462-512,553-600`;
  `aria_skills/agent_manager/__init__.py:528-552,605-638`).

## Decisions required before implementation is ready

1. **Identity and scope:** Which native ticket kinds appear as goals, by what
   explicit discovery/selection rule, and how are existing goal IDs, UUIDs,
   native IDs and collisions mapped? Decide treatment of deleted/withdrawn
   goals and non-goal tickets; never match solely on title.
2. **Fields and lifecycle:** Decide mappings for status/board versus ticket
   state/block and open runs; goal `position` versus ticket `rank`; owner
   (`assigned_to`), sprint, parent (no goal parent field), priority, due date,
   progress, tags, archive and timestamps. Specify precedence and lossless
   treatment of non-representable values, pagination, filter/order behavior,
   and existing hold/resume and deliverable checks. Ticket schemas and status
   catalog do not by themselves decide these semantics
   (`src/api/db/models.py:118-138,1180-1223`;
   `src/api/schemas/requests.py:37-72,224-259`;
   `aria_engine/tickets/tickets.yaml:149-159`).
3. **Criteria and work:** Decide how description checkbox text, ordering,
   duplicate/reworded criteria, tick marks and percentage progress relate to
   structured criterion IDs, agent marks and server verification; choose how
   conflicts are surfaced and resolved without erasing either form or
   automatically crediting queued/direct results. Decide packet revision
   semantics and handling of queued, claimed and in-flight work during cutover.
4. **Conflict and retention:** Choose revision granularity, how callers see
   accepted-but-unprojected edits, resolution authority and privacy controls.
   The discovery draft proposes preserving both versions, provenance,
   tombstones, ID mappings, events, criteria, evidence, queue and runs
   indefinitely without automatic cleanup; this remains a proposal needing
   retention/privacy approval, not a silently adopted policy. Decide how to
   report a failed durable commit honestly without a new veto on accepted work.
5. **Rollout:** Najia must approve scope, acceptance thresholds, sequencing,
   operator, cutover/rollback window and treatment of unresolved differences.
   Separate operator authorization is required before any production data
   change or switch. **Unknown:** these decisions, current divergence, model
   adherence, actual production configuration and backup/restore health.

## Proposed stages and exit gates

1. **Contract and inventory.** Resolve the decisions above; specify exact
   legacy REST/GraphQL response and mutation contracts, all goal board,
   archive and settler paths, native-ticket discovery and direct/queued work.
   Identify all callers and proposal/activity origins affected by existing
   migration tooling. Exit: reviewed mapping, conflict/retention policy and
   independently scoped implementation tickets; no production action.
2. **Isolated implementation.** Build ticket-backed goal compatibility and
   observable, durable conflict/mirror handling without removing either tool,
   overriding Aria's choices or adding a server veto. Preserve stable IDs,
   unmapped fields and both criterion representations. Direct delegation
   remains available; ticket results remain inspectable and are not assumed
   to satisfy criteria. Exit: reviewed code and deterministic synthetic tests
   for goal create/update/delete, native ticket, mirror failure, simultaneous
   writes, criteria, parent/owner/sprint, state/run and queue retry/rollback.
   Explicitly verify test fixtures cannot reach live services; deny network,
   use fake services, and unset `ARIA_TEST_DATABASE_URL`, `ARIA_TEST_API_URL`
   and `ARIA_TEST_WEB_URL` on **every** pytest invocation. Do not collect live
   integration tests (`prompts/sprint/execution-and-deploy.md:32-40`).
3. **Isolated rehearsal.** With synthetic data, compare all IDs and mapped
   fields, native-only tickets, criteria/marks, missing/withdrawn rows,
   ownership, parent/sprint and open/queued work. Run a rolled-back dry run,
   exercise concurrent writes and failure recovery, then rehearse cutover and
   rollback with post-checkpoint edits. Existing `--compare`/`--dry-run` are
   insufficient alone and also cover proposals and activity origins
   (`src/api/tickets_migrate.py:281-312,334-356`). Exit: reproducible reports,
   resolved discrepancies or explicitly approved disposition, and proven
   no-loss reconciliation; no production data involved.
4. **Release readiness, separately authorized.** Before any production change:
   Najia's explicit rollout decision and operator authorization; reviewed
   integrated code, named test paths passing in isolated host and
   container-package environments with network denial, and a reviewed tag;
   fresh consistent backup covering both stores and related records, integrity
   verification and isolated restore rehearsal with counts, IDs, criteria and
   queue references checked; documented checkpoint, operator ownership,
   monitoring, stop criteria and rollback rehearsal. The sprint process
   requires deploying only the reviewed tag, a fresh dump for schema changes,
   and an operator notice (`prompts/sprint/execution-and-deploy.md:19-30`;
   `docs/operations/backups-and-restore.md:5-21,35-36`).
   No prerequisite is asserted complete here.
5. **Cutover only if separately approved.** With the approved plan, capture a
   consistent comparison at the cutover boundary and account for writes and
   in-flight queue work; do not overwrite unresolved versions. Check old and
   new tools, native discovery, criteria and work-cycle visibility, mirror/
   conflict alerts and counts against the agreed thresholds. Stop and invoke
   the approved rollback plan if evidence is missing or thresholds fail.
   The comparison may contain private values and must stay access-restricted.

## Rollback prerequisites and procedure

Before any switch, demonstrate that the previous release can operate with
the proposed schema and retained data, and that accepted writes after the
checkpoint—including native tickets, criteria, queue results and unresolved
conflicts—are captured and remain visible or can be replayed without loss.
Agree who may trigger rollback, how in-flight writes/claims are bounded or
journaled, how duplicate replay is prevented, and how users see pending work;
these remain **unknown**. A flag reversal or code revert alone is insufficient.

On an authorized rollback: establish a checkpoint, preserve and reconcile
in-flight and post-checkpoint changes using the rehearsed ledger/reverse
projection, restore prior compatible behavior, then compare IDs, field values,
criteria and queue/run outcomes before declaring recovery. Never restore an old
backup over newer work; if no lossless reconciliation is available, retain
both stores and stop for an explicit operator decision rather than discard
work. Keep backups and reports private. Current ticket records have no
automatic row cleanup, while goal deletion and session retention differ
(`aria_engine/tickets/tickets.yaml:6-21`; `src/api/routers/goals.py:517-527`;
`aria_engine/tickets/kept.py:1-6`).

**This follow-up performed no tests, live reads, migration, switch, model call,
Docker operation or deployment.** Source behavior is not proof of production
state or model adherence.
