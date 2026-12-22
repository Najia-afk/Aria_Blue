# Aria v3 souvenir — 2026-12-21

> Superseded on 22 December 2026: this work is in use, except archive search by meaning, which is still held (503).

This historical review summarizes a week of work on Aria's memory, scheduling,
configuration, dashboard, documentation, and operational tooling.

The review identified follow-up work in deployment verification, data
protection, model configuration, and reliability. It was not a comprehensive
code review or production sign-off. The review reflects its original time
window; it should not be used as evidence of the current deployment state.

## Historical findings retained

- Committed changes and historical release notes did not establish the exact
  running revision. Preserve uncommitted work and verify the actual landing
  plan before changing bind-mounted source.
- Removing runtime files from a later tree does not remove older Git objects.
  Publication and any possible history remediation are separate owner
  decisions; no rewrite is authorized here.
- A historical cleanup review warned that indiscriminate removal could delete
  live or bind-mounted runtime files. Verify paths and runtime ownership before
  cleanup; this is not a claim of a current defect.
- Embedding-space changes require compatibility checks and a verified recovery
  plan before any migration. Do not infer a current migration requirement from
  this historical review.
- Dashboard exposure depends on actual ingress and access controls, not Compose
  defaults alone. Confirm them before drawing conclusions about access.
- The review raised follow-ups for browser network boundaries, allowance-refusal
  responses and server-side provider balance credentials. Check the current
  code and existing tickets before treating the historical findings as open.

## Reconciliation timeline

- The historical review produced follow-ups; later isolated ticket, chat,
  actor, memory and swarm work was combined with source-test evidence.
- A source-review snapshot was published, not deployed. All 28 concurrent
  worktree originals were preserved, and the later reconciliation accounts
  for their legitimate changes rather than excluding uncommitted work.
- Owner votes resolved the uncertainty-guidance and sanitized-history
  conflicts. Historical implementation evidence was retained separately from
  pending Docker acceptance; votes did not establish technical correctness.
- Publication screening identified private documentation. The two created
  review refs were removed with explicit authorization. The earlier commit
  page remained accessible at the containment check; removal was not a purge.
  Clean-base publication review continues separately from private history.
- Deployment and reviewed backfill remain authorized but unexecuted.
  Runtime, matched-recovery and safe-landing gates remain open; bug checks
  belong after actual deployment, not to the current source-only results.

## Coordination retrospective

The day's consortium brought product, technical, documentation, chat and
memory perspectives together. The discussion became excessively long:
repeated permission and gate recaps, and multiple notice-wording iterations,
delayed delivery without proving the missing notice channel. Scope and candidate
revisions changed as independent reviews found real problems.

### Timeline and decisions

1. A historical review led to isolated documentation, ticket, chat and memory
   work. The consortium compared the 28 preserved local files with the combined
   source rather than treating uncommitted work as disposable. Five ticket
   implementation/test files and 23 documentation files were accounted for;
   this record does not claim their later production landing.
2. The withdrawn source-review candidate was reported with 3,689 passed,
   3 skipped and 61 warnings in each named host and service-lock suite; the
   proxy selection passed separately, 24 each. Architecture reported
   0 errors and 63 warnings, and generator checks passed. Those results are
   specific to that source revision and do not establish runtime acceptance.
3. That candidate was briefly published as a **review-only** snapshot. Its
   review refs were subsequently withdrawn after a privacy concern; at the
   recorded check, a previously accessible commit page remained accessible.
   Removing refs is not proof of erasure. Further publication needs a reviewed
   clean-base history and its own validation. This is not a deployed release.
4. On actual reconciliation conflicts, owners voted to keep E13-S300's
   autonomy-preserving treatment of uncertain lookup results, recording the
   older mandatory-stop proposal only as superseded history. They retained the
   newer isolated E15-S297–S299 evidence and S298 contrast caveats, marked
   Compose acceptance pending, and chose sanitized summaries while preserving
   detailed originals privately. Votes settled intent, not technical proof.
5. Najia accepted the scoped withheld-404 class/count disclosure as a product
   decision, not privacy or PostgreSQL proof. For E18-S309, the owners favored
   an additive archive-only gateway design for investigation; implementation
   and backfill remained held. Source review found both archive-query and
   backfill inference bypassed LiteLLM, and a synthetic redirect test showed a
   pre-dispatch check alone was insufficient.

### Corrected assumptions and pending work

An earlier statement that no evidence of a prior restore could be found was
corrected: a historical successful drill was documented. It did not prove the
current database/files pair or justify repeating its isolation pattern.
An unmounted NAS did not mean its backup contents were unavailable: a later
read-only, on-demand inventory succeeded. Inventory, archive checks and a
verification marker still did not prove a fresh, consistent, restorable pair.
Sequential database and file capture requires a reviewed consistency protocol.

Actual final-image licensing, PostgreSQL/OCR/Compose behavior, matched recovery,
safe landing and rollback, and an authenticated pre-stop notice remained open
in the recorded review. Deployment and the proposed archive backfill had not
been performed at this point; a post-release bug check remains future work, not
a claimed result. Standing authorization is distinct from completing checks.

On-demand NAS inventory and documented prior restore history corrected earlier
assumptions, but did not validate a fresh matched recovery pair. Repeated
notice-format checks did not establish delivery and were not a substitute for
the real operational prerequisites.

Next time, name one coordinator and an exact candidate earlier, assign bounded
parallel ownership, record decisions and evidence once, and separate real
prerequisites from repeated discussion. Review publication safety before
sharing history, preserve current work, and keep Aria's judgment and tools
intact. These are lessons for future work, not a claim that Aria read, learned
or consented to this souvenir.

See the [history summary](COMMIT_LEDGER_211226.md) and
[follow-up summary](SPRINT_FOLLOWUP_211226.md).

## Coordinator execution checkpoint

- The sanitized clean-base source review `369ab29d870dc5138682b77e05cbb2be4ff875ff`
  was published with its own branch and annotated tag. Its parent is the existing
  main revision, not the private 773 review history. The replacement documentation
  reconciliation delta was subsequently merged as content only.
- The existing local backup script completed on December 21 at 13:31, exit 0,
  including its gzip and memory-tar integrity checks. The existing SSH/NAS
  delivery completed at 13:40, exit 0, verifying delivery for eleven runs.
  The fresh run received SHA-256 verification; already-marked older runs use
  the script's size check. Two older incomplete runs were retained.
- `ARIA_BACKUP_RETAIN_ALL=true` was added and tested so this NAS verification
  retained every local recovery asset without deleting the approval marker.
  These are warm backup creation, integrity and delivery results, not proof
  of a restored, matched database/files pair or a production release.
- A native PostgreSQL test detour was stopped following the operator's
  objection; no Aria backup was restored into that test directory.
- Provider-direct embedding dispatch and archive `--apply` are explicitly
  blocked in the prepared source. The approved protected accounting and
  embedding-space contract remains unimplemented; no backfill result is claimed.

### Deployment and post-release checks

- Clean-base candidate `4445db2ad0071a081b76bbddac89e00eb3174aa1` was published
  on its own review branch and exact tag. It descends from the existing main
  revision and does not contain the withdrawn 773 ancestry. Runtime images
  contain the same application code; the later source delta was documentation
  and host-backup error reporting only. Production reused its original database
  volume, memory directory, secrets and instance data; no volume was removed.
- After stopping the app, engine, brain, web and LiteLLM writers, a fresh
  application/all-databases snapshot was captured at 14:42 local. PostgreSQL
  had zero active and zero idle-in-transaction client sessions at the preflight.
  All six SQL gzip files passed integrity checks; the JSON export was real
  export metadata, not fallback; the memory archive listed 23,720 regular
  files and 769 directories, with no links, special entries or unsafe paths.
  SHA-256 values are retained in the private operator record. The existing
  NAS script verified the fresh run at 14:48, reported 13 verified runs,
  retained two older incomplete runs, and kept all local snapshots. The
  scheduled NAS job now passes `ARIA_BACKUP_RETAIN_ALL=true`; its approval
  marker was not removed. This is a verified capture and delivery, not a
  successful restore rehearsal.
- The reviewed API, engine, brain, web, LiteLLM and database containers are
  healthy. The API health endpoint, web home and ticket page returned HTTP 200.
  Authenticated read-only ticket-list and board requests returned HTTP 200;
  the board reported 1,013 tickets, and the first 100 unfiltered tickets were
  newest-first. Ticket content was not copied into this record.
- The archive semantic-search route returned HTTP 503 under the explicit
  pre-inference guard. No provider-direct request or archive backfill ran;
  approved LiteLLM accounting and embedding-space compatibility remain
  unresolved.
- The bounded startup-log review found no API, engine or LiteLLM ERROR entries.
  It found a brain startup call to `MoltbookSkill.post_status`, which is absent
  from the skill implementation, and one permission-marked web ERROR whose
  cause is unclassified. The pre-stop log baseline was not captured, so neither
  is attributed to this release. Database ERROR entries during the window came
  during the coordinator's failed read-only SQL probes; no data-changing query
  was issued. These findings remain follow-up bugs, not a clean-log claim.
- The 28 preserved originals still match their private archive manifest. The
  production code bind mounts point at the reviewed clean-base checkout; the
  original workspace was not reset or overwritten. The operator's earlier
  standalone PostgreSQL test directory was not used to restore this snapshot.

### Startup follow-up

- The brain's obsolete `post_status` startup call was removed; startup now
  states that social publishing uses the saved-draft workflow and sends no
  automatic post. A false missing-database-password warning was corrected to
  check the configured database URL. Neither change authorizes raw publishing.
- The web permission error was Gunicorn 27 attempting its control socket under
  the non-writable service home. The web entrypoint now disables that unused
  control socket; application bindings and read-only mounts are unchanged.
- The fixes were tested in an isolated worktree, then only brain and web were
  rebuilt and recreated using the existing data and memory volumes. Their
  previous release image tags were retained. Actual boot completed, the obsolete
  brain errors and control-socket permission error did not recur, and all core
  services were healthy. Authenticated agent, chat and ticket reads and the
  ticket page succeeded; 12 agents reported idle. This does not prove a live
  model turn or a restored backup.
- API and engine remained on the preceding reviewed release; infrastructure
  images were not rebuilt. The older sandbox and egress workers remained
  running, with their server, entrypoint and proxy file hashes matching the
  reviewed source; they have no Docker healthcheck. The archive inference
  technical hold remains unchanged.

### Public release and backup follow-up

- The sanitized release snapshot `8a5830a9a22fe3f4bca80924efabd252a71641c2`
  was fast-forwarded to public main without changing the live checkout or
  recreating containers. The core services remained healthy after publication.
- One incomplete local backup run was removed after explicit selection; the
  other incomplete run and the latest verified backup were retained. No
  restore rehearsal was performed.
- Archive search remains held with HTTP 503 and archive backfill remains
  disabled. The query path may perform a gateway metadata lookup before
  refusing provider-direct inference; this is not a claim of zero network
  activity or verified embedding-space compatibility.

## Later coordination checkpoint — 2026-12-21

This checkpoint distinguishes the previously published source and observed
deployment above from later isolated candidates. The status below describes
the recorded review, not necessarily the current runtime.

- **Release candidate:** `3a705eea6e2c7cc66647f4213e30f3d43b51e26b`
  adds the historical cleanup caution to `79f6edbc`. The coordinator reported
  3,754 offline tests passed, three skipped and 61 warnings on `79f6edbc`;
  24 proxy tests passed separately. On `3a705eea`, 222 focused Python tests,
  103 documentation tests and 14 Node tests passed separately. The candidate
  was published on a review-only branch, not deployed; GitHub CI remained
  unverified at this checkpoint.
- **Full release — IN PROGRESS:** the review branch is an incomplete first
  slice, not a substitute for the requested sentiment and memory work.
  Sentiment v2 remains off while lifecycle and concurrency fixes are verified;
  the complete memory engine and interface and the production rebuild are
  unfinished. None of those complete outcomes is claimed as shipped.
- **Security and interface:** the candidate clarifies security events and
  advisory information and adds manual collapse for scheduled chat messages.
  A CVE or GHSA identifies a reported vulnerability or advisory, not proof
  of exploitation; the stored inventory may be stale, and affected versions
  and impact require checking the official advisory. No blanket security
  clearance or automatic upgrade is implied.
- **Recall:** the candidate retains available source identifiers when
  combining equal-text search results, improves opening distinct memory search
  sources, and separates embedding topology from recall counts. Identifiers
  are not verified links, revisions or evidence spans. Separate offline
  synthetic fixtures exercise source/revision/span citations, duplicate
  provenance and scope; they are not a live index or production recall.
  Aria's existing memory-weight controls remain distinct from that experiment.
- **Embeddings:** archive semantic search and backfill remain held. Gateway
  accounting, embedding-space compatibility and recovery must be established
  before a migration or backfill; metadata discovery may precede the
  inference guard.
- **Background ticket work — IN PROGRESS:** a separate, unpublished candidate
  uses existing delegation or ticket queuing and adds scoped, paginated queue
  snapshots and final-message metadata. A successor adds up to five seconds
  for an orderly current executor tick before cancellation and lease recovery.
  The author reported four focused synthetic Python 3.14
  tests for that shutdown change; compatible-dependency validation remains
  open. An earlier 134-test run borrowed a Python 3.13 pytest installation
  and is not Python 3.14 environment validation. These candidates are not
  deployed.
  Automatic browser or original-chat notifications, receipt recovery,
  durable replay/deduplication, active cancellation and lease fencing remain
  unimplemented. Browser delivery also needs verified operator authentication
  across every ingress; the queue query needs performance review. Lease retries
  can repeat side effects.

The [planning handoff](SPRINT_FOLLOWUP_211226.md#later-coordination-handoff)
records the remaining decisions without treating them as ready-to-execute
tickets. Preserve original data and Aria's existing tools and judgment.
