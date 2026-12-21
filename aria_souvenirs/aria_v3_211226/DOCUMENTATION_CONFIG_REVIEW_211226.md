# Documentation and configuration review — 2026-12-21

This was a first review loop, not a complete project audit or deployment
certification. It compared selected documentation and configuration with their
consumers and checked generated-reference freshness.

Follow-up areas include aligning guidance with implementation, clarifying
recovery procedures, and checking configuration and tool contracts. A passing
generated-reference check does not establish semantic or runtime correctness.

## Historical scope and findings

The first loop inspected selected documentation consumers, manifests, guides
and configuration; it did not read every historical document or exhaustively
trace every skill and engine path. A later static inventory counted 46
non-template manifests and 358 declared tools; that is not runtime validation.
Some read-only observations were separately authorized. They are historical
and do not establish the running revision or present runtime state. No private
observation or credential is reproduced here.

| Area | Finding or follow-up at the time |
|---|---|
| Archive embeddings | Query search and backfill used direct local inference after endpoint discovery. A local-only gateway route needs routing, logging, failure and embedding-space review. Both routing changes remain held; see [E18-S309](sprint/E18-S309-route-archive-embeddings-through-gateway.md). |
| Recovery | The backup script's application database-name handling and partial file-patch rollback needed review. The isolated candidate corrects database-name selection; a matched backup and rehearsed recovery remain separate gates. |
| Autonomy guidance | Conflicting heartbeat and work-cycle instructions could confuse an agent even where the work-cycle override was explicit. Reconcile actual source provenance without overwriting runtime state or adding a veto. |
| Goal contracts | The historical review found goal-ID schema, date and paginated-result questions. Preserve accepted callers and check current source and backlog before asserting any issue remains or is fixed. |
| Goal guide and prompt reference | The guide and generated prompt reference made claims not established by their consumers. Their corrections are integrated in isolation as [E13-S296](sprint/E13-S296-goals-guide-stale-contract.md) and [E13-S295](sprint/E13-S295-mind-reference-assembly.md). |
| Operations and model guidance | Service inventory, database examples and catalog-related wording needed source-based reconciliation, not assumptions about a running host. |
| Other guide signals | The original review flagged additional rate-limit and contributor-reference wording for verification; it did not establish a current rate-limit violation. |
| Health and metrics | Historical source review found possible misleading health defaults and inherited metrics-description mismatches. Isolated changes clarified some responses and documentation; verify actual current behavior before further work. |

The historical literal-name scan was a coverage signal, not a count of broken
tools: guides can summarize while the guide reader lists registered names.
Likewise, source-level risks and failed-dependency paths are not proof of a
live outage.

## Golden-rule coverage boundary

The review did not certify all eleven rules. It sampled the skill/API boundary,
model declarations and documentation sources, but did not exhaustively verify
all call paths, secrets, write boundaries, dependencies, stores or retention.
Docker/Compose acceptance was not established. Soul files were not changed.
The archive paths above are a source-level exception to the all-model-calls
gateway rule, so global rule-10 compliance must not be claimed.

## Later isolated work and test evidence

Subsequent isolated implementation addressed E13-S293–S296, selected goal and
health behavior, documentation, and backup database-name handling. The
historical targeted selections reported 239, 14 and 41 passes under each of
two interpreter environments; they were not full-suite or runtime acceptance.
The initial bounded full-suite attempts exited nonzero: host 3,120 passed,
9 failed and 23 skipped; locked environment 3,123 passed, 9 failed and 20
skipped. Affected shell and proxy selections passed separately under narrowly
relaxed boundaries. Do not recast those nonzero full runs as passes.

Later exact-revision source-suite evidence, product decisions and the
outstanding runtime, licensing and recovery gates are recorded in the
[chat/actor review](SPRINT_CHAT_ACTORS_211226.md). Ticket-skill declarations
are not proof that existing agent records have received those skills; no
authority cutover or propagation is implied. Review current code and backlog
before opening duplicates or acting on historical proposals.
