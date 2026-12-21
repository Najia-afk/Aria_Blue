# E13-S304 — Goal and ticket source: decision draft

**Decision, 2026-12-21:** Najia chose ticket authority with legacy goal
compatibility (option B). Field and criteria mappings, migration and rollout
remain undecided; this choice does not authorize a switch or production data
change. The comparison is
of repository source in this clone, not a live-data investigation. **Unknown:**
actual setting, divergence, data volumes, backup condition, model adherence and
production behavior. The ticket's historical snapshot is not evidence that a
particular row diverged now.

## What the current paths actually do

* `api_client` goal tools call `/goals` (including create/update);
  `tickets` tools call `/tickets` and its criteria, transition and queue
  endpoints. Direct `spawn_focused_agent` sends a task to a specialist session,
  returning its response; it does not itself establish a ticket/run linkage
  (`aria_skills/api_client/__init__.py:467-584`,
  `aria_skills/tickets/__init__.py:93-155,169-209`,
  `aria_skills/agent_manager/__init__.py:528-552,605-666`).
* REST goal creation/update writes `Goal`, then attempts its ticket before
  commit; delete deletes the old row and attempts to withdraw its ticket.
  GraphQL mutations also write goals and mirror; GraphQL goal queries select
  `Goal` directly. REST list/get use the optional read projection, but the
  archive route and board settler use `Goal` directly
  (`src/api/routers/goals.py:129-191,224-263,355-377,483-527,564-674`;
  `src/api/gql/resolvers.py:306-349,581-676`).
* A mirror uses the goal UUID and goal_id for its ticket ID and ticket_id,
  copies shared columns, puts other legacy columns in `details`, and derives
  ticket state from status/board. After ticket-side writes it normally applies
  the legacy fields changed, but may also move state/marks based on the
  status/board mapping; it does not preserve a competing version.
  Mirror exceptions after the goal flush roll back the savepoint, log the
  exception class and increment a **process-local** counter, while the goal
  transaction may commit. A failed initial SQLAlchemy flush propagates
  (`src/api/tickets_migrate.py:60-99`;
  `src/api/ticket_mirror.py:32-35,66-108,124-155`).
* `GOALS_READ_FROM_TICKETS` defaults off in source; when on, the REST
  projection selects only non-withdrawn `legacy_goal` ticket origins, not
  native tickets. It changes reads, not goal writes; it is not a complete
  migration or reverse bridge (`src/api/ticket_mirror.py:158-185`).
  Native ticket create assigns agent/operator/API origin and writes the ticket
  and structured criteria, not a goal; ticket edit, transitions, criteria
  and run endpoints likewise write ticket-side records
  (`src/api/routers/tickets.py:339-377,462-584,656-718`).
* `Goal` has `assigned_to`, status, board column and sprint, but no parent
  column. Ticket has those, `parent_id`, state, separate agent/server marks,
  and structured criteria (`src/api/db/models.py:118-138,1180-1249`).
  The work-cycle contract selects a goal and credits checkboxes in its
  description; a queue packet instead supplies ticket description and
  structured criteria. Direct delegation receives the task authored by the
  caller; the queue opens a ticket run and stores a result event, possibly
  moving the ticket, not the legacy goal (`aria_mind/cron_jobs.yaml:42-47,
  56-76,90-101`; `src/api/routers/ticket_queue.py:192-256,462-512,522-600`).
  The queue builds a fresh packet at claim, rather than pinning a revision at
  enqueue; changes between those moments can change what the specialist sees.
  **Unknown:** whether a model follows any of those instructions in practice.
* The existing `--compare` is read-only and reports legacy-origin missing,
  withdrawn, orphaned and differing old-row fields; it also covers proposals
  and selected activity origins. It does **not** compare native ticket
  coverage, structured criteria, parent, queue/run semantics, or every
  ticket-only state; a later ticket timestamp suppresses an `updated_at`
  difference. Its output can include stored field values, so treat reports as
  private. `--dry-run` performs the copy in a transaction and rolls it back;
  count equality alone is not field or workflow equivalence
  (`src/api/tickets_migrate.py:102-113,281-312,315-356`;
  `tests/unit/test_ticket_write_through.py:342-377,421-455`).

## Common design requirements, not existing guarantees

The following are proposed conditions for *any* option, not claims about the
current system. Preserve old and new tools and Aria's choice of work; add no
new server veto. Existing unrelated validations and operator-only hold-resume
rules remain distinct (`src/api/routers/goals.py:545-561`;
`src/api/routers/tickets.py:491-521`).

**Conflict protocol.** Give each mapped work item a stable identity and each
field or atomic field group a revision/base version. On a stale or concurrent
write, durably retain the full proposed value, source, actor if known,
timestamp, base revision, and current value before responding; never infer a
winner from clocks alone. Preserve the last agreed projection and show both
versions and an unresolved marker to Aria, without refusing her accepted
write or blocking unrelated work. Provide an explicit, attributable choice to
resolve or keep both and an append-only resolution record. Duplicate retries
must be idempotent. Include delete versus edit, status/board/state and
checkbox/criterion conflicts, and unknown actors. **Unknown:** actual
revision representation, conflict UI/tool, access control, and how best to
acknowledge a retained-but-unprojected edit without misleading callers.
**Unknown:** how to guarantee durable acceptance during ledger/storage
failure without adding a veto; the implementation must distinguish a failed
commit from an accepted edit, and must not claim unsaved work was preserved.
This protocol requires implementation; today's event field names and logs do
not capture both values (`src/api/ticket_mirror.py:60-95,124-141`).

**Visibility.** Surface mirror-pending, failed and conflicting items in both
goal and ticket views/tool responses with identity, affected fields, last
successful revision and a safe retry/reconcile path. A failure must not
prevent the originating action; distinguish a committed edit from an
incomplete projection. Do not expose private ticket data to an unauthorized
reader. Logs/counters and the current comparison alone are not this feature
(`src/api/ticket_mirror.py:124-141`; `src/api/routers/tickets.py:306-336`).

**Retention proposed for every option.** Indefinitely retain both original
stores, stable ID mappings, pre/post images and every conflicting revision,
resolution, tombstone, criteria and marks, parent/sprint/owner, queue entries,
runs, events and evidence, including work produced after a switch or rollback.
No automatic cleanup or TTL, including for resolved conflicts; any later
deletion/retention policy needs a separate explicit decision, privacy review,
restore proof and authorization. Keep private comparison reports and backups
under restricted access; **unknown:** owner, encryption, location, and future
legal/privacy retention requirements. Do not promise transcripts indefinitely:
their separate session policy applies unless separately changed.

Current retention differs: ticket catalog says tickets, events, criteria,
links, runs, queue, schedules, sprints, checks and register are kept with no
row cleanup (`aria_engine/tickets/tickets.yaml:6-21`). A goal may be deleted
by its REST/GraphQL route; successful mirroring marks its ticket withdrawn,
not deleted. Completed/cancelled goal board entries archive after 24 hours,
not row deletion (`src/api/routers/goals.py:194-208,224-263,517-527`;
`src/api/ticket_mirror.py:111-121`). Executor transcripts are protected from
bulk archiving while their ticket is open, but explicit session operations
and later archive/purge remain possible; run rows remain
(`aria_engine/tickets/kept.py:1-22`; `src/api/db/models.py:1272-1276`).
The documented backup policy says daily DB dumps and memories, gzip check;
NAS copies checked against SHA-256, local copies older than seven days removed
only when NAS-verified and rotation approved, NAS copies not pruned. A checksum
is not a restore rehearsal (`docs/operations/backups-and-restore.md:5-21,35-36`).

## Options for Najia to compare

### A. Legacy goal authority, explicit ticket discovery

* **Behavior/ownership:** Goal tools and GraphQL remain authoritative for
  goal fields and goal-description checkbox text/marks; mirrored tickets
  are a projection for shared fields. Native tickets stay native and visible
  via ticket tools; the work cycle may *discover and choose* one explicitly,
  without silently making it a goal. A ticket-to-goal link/conversion, if
  chosen by Aria, must preserve both identities and content; do not assume
  every ticket is a goal. Ticket-only structured criteria, parent and
  ticket-run metadata stay ticket-owned until explicitly mapped. Shared
  owner (`assigned_to`), sprint and status/board are goal-owned on linked
  work; ticket state/run lifecycle remains ticket-owned, with a documented
  mapping and a conflict if it cannot represent the goal state. Ticket edits
  to shared fields become accepted revision proposals visible at the goal,
  not silent reverse writes. Direct delegation remains caller-authored;
  queue packets use the ticket revision and structured criteria, and results
  are shown beside the goal for Aria to inspect, not auto-credit checkboxes.
  This would change current ticket edits and visibility; it is not present.
* **Conflict/failure:** Apply the common protocol and visibility to shared
  fields, queue results and criteria; preserve ticket-only changes even if the
  goal projection remains last agreed. Never silently replace a native ticket
  or equate matching titles. Explicit linking and reconciliation are needed.
* **Transition/rollback:** No authority change for existing goal callers,
  but discovery and conflict handling still need implementation and the
  common approval gates below. Keep all data under the common retention rule.
  Roll back the discovery/projection code to its prior version only after
  capturing all accepted revisions and native ticket work; keep an accessible
  reconciliation ledger and expose work the old goal view cannot show.
* **Tests:** In addition to common cases below, test native-ticket discovery
  without implicit conversion, explicit link identity, ticket-side shared-field
  proposal, parent preservation, and queue result not ticking goal criteria.

### B. Ticket authority, legacy compatibility

* **Behavior/ownership:** Make tickets the authoritative store for shared
  work, structured criteria, assigned owner, status/state, parent and sprint;
  legacy REST **and GraphQL** goal reads/writes become adapters to the same
  ticket identity. Support existing IDs, pagination/status semantics and
  the board/archive/settler paths, including existing holds, without relying
  on the current origin-filtered read switch. Native goal-kind tickets need
  explicit compatible goal discovery; non-goal tickets remain tickets unless
  Aria chooses otherwise. Preserve legacy checkbox text and marks alongside
  structured criterion IDs; propose explicit mapping/choice for duplicates,
  edits and progress, not lossy parsing. Direct delegation stays available
  and caller-authored; queue runs retain packet revisions and return results
  to the ticket. Aria decides when results satisfy criteria. Legacy callers
  must see any unresolved conversion rather than an invented equivalent.
* **Conflict/failure:** Apply the common protocol across old/new callers,
  including simultaneous checkbox versus structured criterion changes and
  status versus an open ticket run; never assume `running`, `review` and
  legacy `active` are interchangeable. An adapter failure must preserve
  the accepted old-tool edit and make incomplete projection visible.
* **Transition/rollback:** Compare and rehearse a mapping of all existing
  goals, native tickets, parents, criteria and active/queued runs before any
  authorized switch. Keep old rows and all ticket-side post-switch edits.
  Reverting reads alone would hide new tickets and changes: prepare a tested
  reverse compatibility projection or a durable export/replay ledger, reconcile
  conflicts and verify counts/fields before returning old callers to goals.
  Preserve both stores and all versions indefinitely under the common rule;
  never restore an old snapshot over newer work.
* **Tests:** In addition to common cases, test REST/GraphQL/board/archive
  parity, native-ticket visibility, stable IDs, old writes to the canonical
  ticket, active queued runs, non-isomorphic state mapping, and reverse
  projection retaining post-switch work.

### C. Two-way bridge

* **Behavior/ownership:** Old and new tools continue writing their own stores;
  Aria chooses work through either. Propose a per-field/group authority table:
  checkbox text and legacy progress on goal side, structured criterion IDs
  and marks, parent, runs and events on ticket side; shared title, description,
  assigned owner, sprint, and status/board/state require an explicitly
  versioned reconciliation rule. This is a multi-writer bridge, **not** a
  single authority for shared fields until that rule is chosen. Native tickets
  remain visible as tickets; goal promotion/linking is explicit and preserves
  IDs. Direct delegation is unchanged; queued packets must identify their
  ticket revision, criteria and source, and result changes are proposed to
  the other side without automatically claiming a criterion met.
* **Conflict/failure:** Common protocol is mandatory in both directions:
  record both proposals before any projection, compare base revisions,
  prevent echo loops with origin/idempotency tokens, preserve last agreed
  state and report pending/conflicting changes in both views. Includes
  simultaneous owner/sprint changes, parent without goal equivalent,
  deletion versus edit and queue transitions. Neither store silently wins.
* **Transition/rollback:** Start only after mapping, isolated reconciliation
  and approved gates. Keep both stores and revision ledger indefinitely.
  Rollback stops bridge propagation only after recording an explicit
  checkpoint and preserving in-flight messages and post-checkpoint writes;
  reconcile both sides manually or by a separately tested replay plan before
  any later switch. A simple code revert is not a data rollback.
* **Tests:** In addition to common cases, use deterministic simultaneous
  writes in both orders, duplicate/out-of-order delivery, crash/retry,
  no echo loop, tombstone/edit conflict, and rollback with pending entries.

## Future migration and rollback gates (all options)

1. Najia has chosen ticket authority, but field/criteria ownership, native
   discovery and rollout still need decisions; identify the operator and obtain
   explicit approval separately for any switch or production data change.
   **Unknown:** scope, operator, rollout window and acceptance threshold.
2. Inventory all read/write paths, including GraphQL, settle/archive,
   direct/queued work and other proposal/activity origins affected by the
   current migration command. On a synthetic isolated copy, perform a
   read-only comparison and a rolled-back dry run: report totals, IDs and
   per-field differences, native-only items, criteria/marks, owner, status,
   parent/sprint, missing/withdrawn rows and open/queued work. Review each
   ambiguity without copying private data into the repository. Existing
   `--compare` and `--dry-run` are useful but insufficient as described above.
3. Before any authorized change, obtain a fresh consistent backup covering
   both stores and related records, verify integrity and rehearse restore into
   an isolated non-production target; validate counts, identities and sample
   fields/criteria/queue references. Record backup identity, scope, check and
   restore evidence; verify the rollback plan can retain writes after the
   checkpoint. Backup/restore status is **unknown**; no backup was taken here.
4. Rehearse cutover and rollback with concurrent edits, failures and queued
   work in isolation; preserve checkpoint and post-checkpoint revisions.
   Stop on unexplained differences or missing evidence; do not erase them or
   infer approval. Only after separate operator authorization may any later
   implementation perform production work, with its own deployment procedure.

## Isolated deterministic test plan, not results

The existing stand-in tests exercise create, update, preserve-some-fields,
mirror failure, delete and comparison, but do not prove real transaction
isolation, all races or live behavior
(`tests/unit/test_ticket_write_through.py:36-144,186-227,248-278,342-377`).
For a later implementation, add focused deterministic tests using synthetic
IDs/data, fake sessions, fixed clocks and fake executor/model responses:

1. Goal REST and GraphQL create/update, status/board/assigned owner/sprint,
   stable IDs, legacy read compatibility, delete/withdraw and board settling.
2. Native ticket create/update, parent/sprint/owner, goal discovery or
   explicit linkage according to the chosen option; direct delegation remains
   available and does not fabricate a run. Verify queue packet revision and
   criteria, run/result idempotency, and no automatic goal credit.
3. Inject mirror failure after goal flush; assert goal success, durable pending
   notice and retained edit, later retry, no secret values in logs; separately
   assert an actual rejected goal flush is not claimed successful.
4. Controlled stale/simultaneous edits from both tools, including same-field,
   delete/edit, active run/status, owner, sprint and parent; assert both values,
   revision/actor when known, visible unresolved marker, explicit resolution,
   retries and no silent overwrite or added veto.
5. Checkbox versus structured criterion edits/marks and progress, ambiguous
   matching, duplicate criterion text, failed verification, and rollback with
   post-checkpoint edits. Verify both original forms and evidence survive.

Run only named isolated unit paths, never the full integration suite. For
every future pytest invocation explicitly unset `ARIA_TEST_DATABASE_URL`,
`ARIA_TEST_API_URL`, and `ARIA_TEST_WEB_URL`, e.g.
`env -u ARIA_TEST_DATABASE_URL -u ARIA_TEST_API_URL -u ARIA_TEST_WEB_URL python -m pytest tests/unit/test_ticket_write_through.py`.
Before running any selected tests, verify their fixtures/dependency overrides
and imports cannot contact live services; enforce network denial and fake
database/model dependencies, and use only synthetic data. The example is a
future candidate, **not** a test result or a claim that the entire suite is
network-isolated. No pytest, model call, backup, live read, migration, flag
change, Docker operation or deployment was performed for this discovery.

**Decisions still needed:** field/criteria and native-ticket discovery rules
and separate approval for any rollout. **Unresolved risks:** unseen divergence, ambiguous criteria and
identity mappings, native tickets hidden by legacy views, queued/in-flight
work and concurrent writes, incomplete mirror observability, private report
handling, and unverified backup/restore and model adherence.
