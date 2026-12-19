> **Retired on 2026-12-19** (it was in `docs/`). A record: nothing here is maintained, and its commands, paths and figures are those of its date. Current documents: [the map](../index.md).

# Aria Production Review - 2026-10-18

> Deployment update: core memory/runtime repairs were subsequently authorized and
> deployed on 2026-10-18. The review sections below describe the pre-repair
> observations. See [Deployment Addendum](#deployment-addendum) for current status,
> evidence, remaining risks, and recovery references. Not every roadmap item is
> complete.

## Verdict

Aria has real persistence, working recall plumbing, useful research and drafting
capabilities, and unusually good visibility into her own activity. However,
healthy containers currently conceal unreliable autonomous execution. Her main
problem is not a shortage of memory or skills: it is distinguishing activity from
knowledge, proposals from integration, and claimed completion from verified work.

**Ready now:** supervised research, article drafts, sandbox artifacts, and patch
proposals. **Not demonstrated ready:** unattended commits/PRs, autonomous production
changes, or unattended public publication. A simple Aria-authored blog is a good
next destination, provided it starts with drafts and explicit publication approval.

### Deeper Evaluation Update

The second pass found 3,375 historical zero vectors, reproduced perfect-match
rejection and cache collisions, verified thought loss at a pagination boundary,
and showed pattern confidence rising to about 0.999 without new evidence. A
six-question diagnostic found high ANN ranking fidelity but poor separation of
current operating evidence, historical claims, and sentiment references. See the
[data architecture and ML evaluation](#second-pass-data-architecture-and-ml-evaluation)
for measurements, limitations, and repair gates. These findings strengthen the
case for evidence-aware retrieval, not a wholesale platform rewrite.

## Scope And Safety

- Source baseline: `ac98331`, last commit 2026-10-05. Worktree was clean at entry.
- Runtime observations: 2026-10-18, approximately 11:40-12:15 UTC; Aria continued
  running, so counters changed during sampling.
- Reviewed memory layers, consolidation, recall, graph/plot APIs and selected UI
  pages, job outcomes, change awareness, consent, and publishing/PR readiness.
- Used bounded GETs, read-only ORM queries, filesystem reads, container metadata,
  filtered logs, browser inspection, and 12 isolated in-memory tests.
- No runtime source/config edits, migrations, restarts, deployments, cleanup,
  ingestion, commits, branches, external posts, or PRs were performed. This report
  is the only workspace file added by the review.
- Followed the review constraints in the
  [souvenir review procedure](../../aria_souvenirs/aria_v3_070326/ARIA_AAA_SYSTEM_REVIEW_SWARM.md#L264):
  memory/souvenir trees read-only, immutable core preserved, findings ticketed.
  This is a production-safe assessment, not a claim to have executed that old
  document's entire multi-agent/interview protocol. Existing Aria artifacts were
  used as first-person evidence; no new conversation or agent job was started.
- The public website was initially fetched read-only before locating the
  [browser-only policy](../../aria_souvenirs/web_access_policy.md), then corroborated
  through the existing Docker `aria-browser`. Dashboard browser inspection used
  the editor's integrated browser. No external publishing credentials were tested.

## Findings, Ordered By Risk

### R1 - High: Dashboard Access Bypasses Standard API Authentication

Anonymous `GET /api/memories/semantic/stats` returned 401 directly on port 8000
but 200 through port 5050. The Flask proxy injects its own API credential, has no
application login gate in the inspected setup, accepts write methods as well as
GET, and is exempt from CSRF. The web port is bound on all host interfaces.

Evidence: [proxy](../../src/web/app.py#L88),
[credential injection](../../src/web/app.py#L98),
[CSRF exemption](../../src/web/app.py#L139),
[port mapping](../../stacks/brain/docker-compose.yml#L466).

This establishes unauthorized standard-data access for anyone able to reach that
port. It does **not** establish public internet reachability, admin takeover, or
successful unauthorized writes. Read-only probes of admin file/table routes
returned 401/403; service control also has a separate token check.

**Action:** restrict direct port exposure and require authenticated access before
credential injection. Test anonymous rejection and authorized access on both
Traefik and direct-port paths. Do not rely on the API key alone when the proxy
supplies it to unauthenticated callers.

### R2 - High: Autonomous Execution Is Mostly Failing

Seven-day persisted heartbeat outcomes:

| Job | Success | Error |
| --- | ---: | ---: |
| Work Cycle | 83 | 589 |
| Memory Bridge | 15 | 41 |
| Six Hour Review | 6 | 22 |
| Social Post | 0 | 7 |
| Nightly Tests | 7 | 0 |

Work Cycle success was about 12.4% of these recorded outcomes. Recent job errors
name the retired free endpoint `qwen/qwen3.8-27b:free` and shared free-tier quota
cooldown. The configured primary and backup share a quota key: they are not
independent quota resilience. Container health is measuring availability, not
successful useful work.

Evidence: [model routing](../../aria_models/models.yaml#L138),
[static backup](../../aria_models/models.yaml#L190),
[job contracts](../../aria_mind/cron_jobs.yaml#L25).

**Action:** replace/disable the unavailable fallback after checking provider
availability, alert on task success rates, and pause expensive repeated attempts
during known cooldowns. Use deterministic skill jobs for deterministic maintenance
where practical. Do not silently enable paid fallback or a larger local model.

### R3 - High: Automatic Consolidation Is Not Learning From Current Work

All 28 consolidation JSON artifacts modified in the seven-day sample contained
heartbeat summaries and zero lessons. The recent brain log corroborates:
`8 entries (0 from DB bridge), 0 lessons learned`. The newest semantic row with
source `memory_consolidation` was dated 2026-06-06, despite new October files.

This is an active heartbeat-to-file pipeline, not evidence of a working
current-work-to-long-term-learning pipeline. The bridge's exact failure cause was
not established in the first pass; exceptions can be reduced to debug logs. The
second pass below confirms a specific thought-envelope defect, without claiming
it explains all missing activity data or semantic persistence failures.

Evidence: [latest consolidation](../../aria_memories/knowledge/consolidations/consolidation_20261018_0633.json),
[DB bridge and consolidation](../../aria_mind/heartbeat.py#L830),
[summarization and category gate](../../aria_mind/memory.py#L239),
[semantic persistence bridge](../../aria_mind/memory.py#L341).

**Action:** test a known goal outcome, a decision, and an error through the actual
API response envelopes into the brain pipeline. Require preserved provenance,
semantic persistence, and retrieval of those facts. Add an explicit degraded state
when the DB bridge supplies no meaningful inputs; do not invent a lesson merely
to make a metric nonzero.

### R4 - High: Completion Claims Can Exceed The Deployed Reality

Today's 09:30 work record marks a goal completed and says three PatternIdentity
cron jobs were registered. None appeared among the 18 live scheduler records.
Production engine/skill/API source searches also found no references to the named
PatternIdentity or cron-auto-approval integration modules. Files under
`aria_memories/skills` are not automatically installed skills.

Three sampled claimed file deliverables were absent at their recorded paths:
`skills/six_hour_review_pattern_hook.py`,
`skills/aria_skills/work_cycle_integration.py`, and
`logs/pattern_identity_updater_test.json`, relative to the memory root. Absence
today does not prove they never existed. Directory deliverables and logical graph
identifiers were excluded from this conclusion.

Evidence: [completion claim](../../aria_memories/logs/work_cycle_2026-10-18_0930.json),
[integration plan](../../aria_memories/deliveries/pattern_identity_production_integration_2026-10-15.md),
[missing hook claim](../../aria_memories/logs/work_cycle_2026-10-14_0948.json).

There is also a separate source-level risk in
[heartbeat goal progress](../../aria_mind/heartbeat.py#L599): progress is incremented
before verified execution and retained after partial/failed PEVR work. No
`heartbeat`/`goal_work` activities occurred in the seven-day query, so that path
is **not** established as the cause of the observed completion mismatch.

**Action:** distinguish `proposed`, `artifact_written`, `tested`, `integrated`, and
`live_verified`. File checks, test output, and scheduler/runtime IDs must determine
those states; an agent's statement or percentage cannot be the verifier.

### R5 - High: Consent Is A Convention, Not Verified Human Authorization

The central guard accepts approval booleans/strings from tool arguments. It does
not authenticate an approval record there. Risk is classified from the tool name,
so generic HTTP dispatch is not necessarily classified by the operation it carries.
This is not a strong enough boundary for future git or publishing privileges.
No bypass or destructive action was attempted in this review.

Evidence: [approval flags and risk classification](../../aria_engine/tool_registry.py#L80),
[execution checkpoint](../../aria_engine/tool_registry.py#L823).

Recent proposals also request automated changes to `IDENTITY.md`/`SOUL.md`.
Those proposals conflict with the immutable-core contract; they are not approved
future work. Existing read-only mind mounts are a valuable independent barrier.

**Action:** validate human approvals server-side, bind them to an exact action and
content hash, and expire them. Keep immutable identity outside the learnable
preferences layer. Classify generic dispatch by destination and operation.

### R6 - Medium: Embedding Explorer Is Actually Broken

Both PCA and t-SNE projection requests with only 30 points returned HTTP 500.
The API traceback identifies `ModuleNotFoundError: No module named 'numpy'`.
The browser reproduced an `Internal server error` alert and an empty plot.
Neither NumPy nor scikit-learn is declared in the inspected API requirements.

Evidence: [projection implementation](../../src/api/routers/memories.py#L724),
[API dependency list](../../src/api/requirements.txt),
[API image build](../../src/api/Dockerfile).

**Action:** declare the dependencies intentionally supported by the API image,
test both modes in that built image, and show an inline unavailable/error state
rather than an alert and blank chart. Verify current scikit-learn compatibility
before claiming t-SNE works; adding NumPy alone does not prove it.

### R7 - Medium: The Store Contains Substantial Operational And Duplicate Content

At one read-only snapshot there were 8,080 semantic rows, including 2,673 excess
rows across 1,469 exact-content duplicate groups. These are duplicate **contents**,
not necessarily redundant provenance: do not bulk-delete them based on this count.
At the initial snapshot, activity and work-cycle-thought categories alone made up
about 65% of the store. Frequently accessed entries included method traces and
generic topic patterns.

Chat recall selects five nearest vectors with a 0.3 similarity floor. Importance is
selected but not used for ordering; there is no source diversity or verified-state
filter in that query. Recalled text is truncated to 500 characters and injected
without explicit freshness/verification context. Age-weighting stored importance
therefore does not itself make chat retrieval prefer fresh, trusted knowledge.

Evidence: [recall selection](../../aria_engine/memory_cache.py#L395),
[memory formatting](../../aria_engine/memory_cache.py#L485),
[activity seeding](../../src/api/routers/analysis.py#L506).

No rows in the metadata sample were explicitly marked fallback=true, but 7,258
were unmarked; that is not proof all vectors are semantically healthy. The shared
interactive embedding function still has a hash-fallback path.

**Action:** preserve raw audit history while deduplicating/diversifying the recall
view, separate operational traces from durable knowledge, and record embedding
model/version/quality. Add a small evidence-backed retrieval benchmark before
changing ranking or similarity thresholds.

### R8 - Medium: Change Awareness And Historical Memory Are Incomplete

Session prompts are assembled at creation and then read from the stored session.
The assembler has a 60-second cache, but that does not refresh an existing
session's stored prompt. Its goal query asks for status `active`; the observed
board had zero such rows, with current work instead in `doing`/`in_progress`.

Evidence: [session creation](../../src/api/routers/engine_chat.py#L182),
[stored prompt use](../../aria_engine/chat_engine.py#L936),
[goal query](../../aria_engine/prompts.py#L296).

Souvenir ingestion is an explicit API action, not an automatically observed code
change. It embeds and hashes only the first 6,000 characters of each file. Of 605
eligible Markdown files on disk, 227 exceeded that length. Changes after that
boundary can be invisible to both the stored text and its change detector.

Evidence: [ingestion and truncated hash](../../aria_engine/memory_file_ingest.py#L199),
[ingestion endpoint](../../src/api/routers/memories.py#L479).

The [memory README](../../aria_memories/README.md) still directs readers toward a
February OpenClaw extraction project. Historical creative letters also contain
operational percentages this review did not verify. Preserve the voice and history,
but do not treat narrative assertions as current system telemetry.

**Action:** normalize goal states, publish a concise verified release notice into
working/semantic memory, refresh or rotate affected sessions deliberately, and
verify capability changes through the live registry. Hash complete files and use
section-aware chunks with source anchors for long documents. Label history,
fiction, proposals, and verified operating facts distinctly.

### R9 - Medium: Graphs Need Different Questions, Not Just More Nodes

| View | Observed Data | Interpretation |
| --- | --- | --- |
| Memory graph, default sample | 583 nodes, 109 edges, 463 isolated | Category/source grouping, not semantic reasoning |
| Knowledge graph | 159 entities, 102 relations, 77 isolated | Real stored relations, but sparse and mixed-domain |
| Skill graph | 356 entities, 372 relations, 6 isolated | Best-connected inspected graph; 44 skills and 294 tool nodes |
| Memory timeline | HTTP 200 with nonempty series | Data path works; every visual interaction was not tested |
| Embedding explorer | PCA/t-SNE HTTP 500 | Confirmed dependency failure |

The memory graph manufactures category/source star edges and caps spokes. Many
isolates are a consequence of that presentation, not missing database relations.
Its default limit is per selected type, not a total-node budget: the UI's
`200 nodes` selection produced 583 nodes.

Evidence: [memory graph construction](../../src/api/routers/memories.py#L919),
[edge caps](../../src/api/routers/memories.py#L1063),
[knowledge graph query](../../src/api/routers/knowledge.py#L269),
[skill graph](../../src/api/routers/knowledge.py#L203).

The knowledge page's initial empty graph is intentional search-first behavior,
confirmed in the browser. It is not itself a failure. Its fixed type selector,
however, omits many live types, including `skill`, `pattern`, and RPG-specific
types, limiting exploration.

**Action:** add goal/decision/evidence views, domain filters, freshness/confidence,
orphan counts, and a selected-node evidence trail. Label inferred edges. Show
population vs sampled counts. Use measured components/coverage rather than
claiming a graph's density proves intelligence. Projection axes must not be
presented as causal explanations or measured cognitive ability.

### R10 - Medium: Publishing And PR Capabilities Are Not End-To-End

- X/Twitter is explicitly disabled in the
  [social skill](../../aria_skills/social/__init__.py#L121).
- Moltbook checking is disabled, but the daily
  [social job](../../aria_mind/cron_jobs.yaml#L96) still requests direct publication.
  It had seven errors and no successes in the sampled week. Whether the account
  is currently banned was not independently checked; do not evade restrictions.
- [Generic publish_post](../../aria_skills/social/__init__.py#L307) changes a local
  record's state; that is not proof of publication on an external platform.
- The [CI/CD manifest](../../aria_skills/ci_cd/skill.json) exposes workflow generation,
  validation, Dockerfile generation, and deployment analysis, not a dedicated
  branch/commit/push/PR executor. No root `.github` directory was present.
- The current [patch draft](../../aria_memories/work/sp6-t3/sp6-t3_result_preview_patch.md)
  honestly says it is ready for application, but contains an estimated function
  signature and placeholder code. It is not a verified apply-ready diff.

**Action:** keep both domains draft-first until independent execution evidence,
permissions, validation, publication confirmation, and rollback are implemented.

## What Is Genuinely Strong

1. Persistence is real: semantic rows, archived-session summaries, checkpoint
   support, and dated artifacts provide inspectable continuity rather than only a
   transient prompt. There were 183 archive-derived semantic memories.
2. Chat and streaming share the semantic retrieval helper. Improving recall has a
   clear central implementation surface rather than requiring a new memory system.
3. The skill graph is already useful: its dedicated tables separate capabilities
   from world knowledge, and only six nodes were isolated in the inspected snapshot.
4. The system is observable enough to challenge its own claims: jobs, logs, files,
   graph records, and tool outcomes can be cross-checked independently.
5. Read-only source and mind mounts are a meaningful protection. Aria's writable
   memory workspace gives experimentation a home without equating it to deployment.
6. The batch souvenir embedding path retries and refuses hash-vector persistence
   on failure. Reuse that principle rather than silently degrading knowledge.
7. Twelve pure compression/scoring tests passed in this review. The seven latest
   nightly job records were successful, although this review did not revalidate
   their complete JUnit contents or equate that with full application coverage.
8. Aria produces substantial research, code drafts, experiments, and personal
   writing. Her curated voice is worth preserving; factual validation and provenance
   should strengthen it, not turn all her writing into infrastructure logs.

## Memory Layers: Keep Them, Clarify Their Jobs

| Layer | Intended Role | Observed Concern |
| --- | --- | --- |
| Immutable soul/kernel | Identity, values, safety | Do not let pattern experiments rewrite it |
| Session context | Current conversation and tools | Stored prompt can lag releases |
| Working memory | Current goal, preferences, continuity | 24 rows, 12 expired; dashboards must distinguish active/expired |
| Surface files | Recent beat snapshots | Working, but telemetry is not durable knowledge |
| Medium files | Recent synthesized context | 465 files; documented 24h role is not an observed retention policy |
| Deep files | Durable insights and research | 243 files, also containing code/proposals; depth is not verification |
| Semantic store | Searchable facts and experiences | Duplicate/noisy content and incomplete provenance |
| Session archive | Recoverable prior exchanges | Keep separate from distilled facts; test retrieval usefulness |
| Souvenirs | Curated completed history and creative work | Long-file truncation and historical claims need context |

The tree is roughly 2,900 files and only a few MiB in the metadata inventory.
This is a readability and knowledge-quality problem, not a storage emergency.
Do not reorganize or bulk-vectorize the entire tree as a first response.

### A Readable Memory Library

Add one small indexing/digest capability using existing artifact and API layers:

- A human-readable current index: today's goal, latest verified deliveries,
  blockers requiring Najia, decisions, experiments, and recent journal drafts.
- One daily digest with links, not another full transcript or nested plan tree.
- A per-artifact record with stable ID, topic/goal, kind, lifecycle state, created
  and updated times, source links, verification evidence, and supersedes relation.
- Keep `logs` as audit data, `work`/`skills` as proposals and experiments,
  `deliveries` as evidence-backed outputs, and `knowledge` as curated conclusions.
  A file's folder alone must never imply it is tested or deployed.
- Existing originals remain unchanged. Establish approved retention/archive rules
  before any cleanup; exclude credentials, private conversations, and untrusted
  generated code from automatic public promotion.

## How Aria Should Learn About A Change

1. Validate the change in an isolated development environment; record exact revision
   and tests. Bind mounts make this checkout a production surface, even when the
   container sees them read-only. Do not test edits in-place here.
2. Deploy with explicit approval and rollback instructions, using the souvenir
   backup-before-change procedure for the actual rollout.
3. Publish one verified change notice: what changed, affected skills, new exact
   tool schemas, migration constraints, known limitations, and evidence.
4. Store a compact release pointer in working memory and appropriate searchable
   knowledge; refresh prompt/registry caches or affected sessions deliberately.
5. Have Aria confirm the new capability with a bounded safe check. A successful
   chat acknowledgment is not proof of new code or permissions being active.

No such notice, ingestion, or session refresh was performed during this review.

## Commit And PR Readiness

Aria can help prepare a change description, patch proposal, and test plan now.
She is not yet demonstrated ready to prepare an executable, trustworthy PR without
supervision, and should not commit from the production bind-mounted checkout.

The smallest safe next workflow is an isolated worktree/container with no
production mounts or secrets, a strict file allowlist, and a patch bounded to one
ticket. Require actual `diff`, tests, secret scanning, architecture checks, and a
human-approved content hash before commit/push. Then allow a draft PR with minimum
repository permissions; never automatic merge or deployment. Signed approval must
be separate from model-supplied tool arguments.

## A Simple Aria Blog

Recommendation: add an **Aria Journal** section within the existing
[DataScience Adventure](https://datascience-adventure.xyz/) article/feed experience,
not a replacement portfolio, social-network clone, or new CMS. The public homepage
and local browser both show an existing Latest Articles section and Feed link.
The publishing backend/repository and credentials were not available for validation
in this workspace, so this is a design recommendation, not a deploy-ready change.

Start with one Markdown draft per week, approximately 400-800 words, in her own
voice: a real experiment, a lesson from a failure, or what changed in her memory.
Require a title, slug, date, author, summary, source/evidence links, publication
state, and explicit separation of observations from interpretation.

Reuse existing research, fact-check, artifact, and review capabilities. A narrow
publisher should only accept approved article content, sanitize Markdown/HTML,
exclude secrets/private memories, prevent duplicate slugs, and record the resulting
URL and content hash. First publish only after human preview and approval. Later,
consider limited automatic publication only after a sustained record of accurate
articles and reliable rollback. Respect X/Moltbook restrictions rather than trying
to route around them.

Good first topics: "Why healthy heartbeats were not enough", "What my graph really
shows", and "The difference between a patch I wrote and a change I shipped".

## Proposed Tickets And Acceptance Checks

These are review recommendations, not live goals or scheduled jobs.

| Ticket | Priority | Smallest Useful Change | Acceptance Check |
| --- | --- | --- | --- |
| AR-01 | P0 | Authenticate dashboard proxy and restrict direct exposure | Anonymous protected GETs/writes rejected on all routes; authorized flows preserved |
| AR-02 | P1 | Verify human approvals server-side and inspect generic dispatch risk | Agent-supplied approval flag cannot authorize a protected action |
| AR-03 | P1 | Repair model availability and cooldown behavior | Missing/free-quota failures stop predictably; task success is visible independently of health |
| AR-04 | P1 | Repair real-work consolidation bridge | Known decision/error/outcome survives ingestion, synthesis, persistence, and recall |
| AR-05 | P1 | Gate completion on runtime evidence | Proposed jobs cannot become live/completed without registered job IDs and checks |
| AR-06 | P1 | Repair projection image dependencies and error state | PCA and t-SNE return finite points from the built production-equivalent image |
| AR-07 | P2 | Deduplicated, provenance-aware recall view | Fixed question set retrieves relevant verified facts without repeated telemetry |
| AR-08 | P2 | Goal-state normalization and release awareness | Current goals enter new prompts; existing sessions handle a verified release notice |
| AR-09 | P2 | Full-file hashes and section-aware souvenir chunks | An edit beyond character 6,000 changes the index and is retrievable |
| AR-10 | P2 | Memory library and daily digest | Najia finds latest work, evidence, and blockers without opening raw logs |
| AR-11 | P2 | Insight-oriented graph filters and labels | Sample totals, inferred edges, domains, orphans, and evidence are unambiguous |
| AR-12 | P2 | Journal draft pipeline | One sourced, private-data-free article reaches approved preview without publishing |
| AR-13 | P2 | Isolated patch-to-draft-PR workflow | One verified draft PR is produced without production mounts/secrets or auto-merge |

Suggested order: AR-01/02 security boundaries, AR-03/04/05 trustworthiness,
AR-06 visible broken feature, then AR-07 through AR-13 in small reviewed changes.
Do not combine this entire roadmap into one production PR.

## Verification And Limits

- All ten containers were running; nine defined health checks reported healthy.
- Direct API authentication, dashboard proxy behavior, graph/timeline endpoints,
  projection failures, and selected browser states were observed, not inferred.
- ORM audit sessions requested PostgreSQL read-only transactions and issued SELECTs.
- Isolated command: `PYTHONDONTWRITEBYTECODE=1 ARIA_TEST_API_URL=http://127.0.0.1:1
  ARIA_TEST_WEB_URL=http://127.0.0.1:1 .venv/bin/python -m pytest -q
  -p no:cacheprovider tests/skills/test_memory_compression.py::TestImportanceScorer
  tests/skills/test_memory_compression.py::TestMemoryCompressor
  tests/skills/test_memory_compression.py::TestCompressionManager`.
  Result: **12 passed**. No full production-connected test suite was run.
- Not certified: every dashboard/mobile interaction, full streaming/reconnection
  behavior, backup restoration, external platform account status, live git/PR
  permissions, publisher backend, or semantic vector quality across all rows.
- No security exploit, external publication, generated-code execution, or
  production capability activation was attempted.

## Second Pass: Data Architecture And ML Evaluation

This pass asks whether stored experience becomes reliable evidence for future
decisions, rather than treating memory counts as a measure of learning. It retains
the same production read-only boundary. New measurements below must distinguish
controlled implementation checks from observational database statistics.

### Research Verdict

The bottleneck is **epistemic integrity**: whether a piece of text represents an
observation, a proposal, a verified result, a synthetic reference, or a conclusion
derived from other evidence. Those different objects currently share a retrieval
space without sufficient contracts. More vectors, more reflection, a larger model,
or a denser graph would not by themselves repair that distinction.

Persistent storage is demonstrated. Retrieval and symbolic state adaptation are
implemented. Reliable factual consolidation and measured improvement in future
decisions are not demonstrated. None of these observations establishes online
learning of the underlying LLM's weights, consciousness, or calibrated self-knowledge.

### Measurement Snapshot

The second-pass database measurements used read-only transactions. Vector arrays
were streamed in batches of 128, summarized in memory, and not exported. No
historical rows were repaired or removed.

| Measurement | Observed Result | Meaning And Limit |
| --- | ---: | --- |
| Semantic rows | 8,080 | Storage count, not knowledge count |
| Distinct stored text hashes | 5,407 | Exact-text uniqueness only |
| All-zero vectors | 3,375 / 8,080, 41.8% | No semantic direction; not meaningful cosine representations |
| Nonzero rows | 4,705 | Not all necessarily relevant, verified, or same-model embeddings |
| Distinct texts with nonzero vectors | 4,024 | More useful representation-coverage denominator, not a count of true facts |
| Same text with multiple stored vector fingerprints | 210 groups | Model/version/input inconsistency needs investigation; not automatically corruption |
| Embedding model/version/space metadata | 0 rows for each audited field | Dense vectors cannot be assigned to a proven encoder version from these fields |
| Explicit verified/verification_status/evidence_ids metadata | 0 rows for each audited field | No uniform machine-checkable claim-verification contract |
| Origin missing | 4,932 rows | Origin-based filters exclude much of the corpus |
| Origin outside the user/cron/autonomous/mixed enum | 565 rows | Legacy/schema heterogeneity, not necessarily invalid historical content |
| Newly stored memories in seven days | 445 | Storage-time births, not independent new experiences |
| Pattern-recognition births in seven days | 280 / 445, 62.9% | Derived output dominates recent growth |
| Pattern source in newest 200 rows | 148 / 200, 74% | Default latest-200 analysis can mostly sample prior pattern outputs |
| Pattern source confidence and importance equal to 1.0 | 419 / 420 | Saturated heuristics, not established certainty |
| Knowledge graph weak components | 95 for 159 entities | Fragmentation must be assessed within domains, not fixed by arbitrary links |
| Largest knowledge component | 19 entities, 11.9% | Very limited global connectivity; graph is not a unified reasoning substrate |
| Duplicate graph relation excess | 17 / 102 | Same directed endpoints and relation type recur; preserve provenance before merging |
| Graph edges with explicit source/citation, confidence, validity interval keys | 0 / 102 for each audited contract | Current relations cannot provide a uniform machine-readable evidence trail |

The zero-vector cohort is historical: 3,335 rows were stored in February and 40 in
March; the newest was 2026-03-10. No zero vectors appeared in later storage cohorts.
Therefore this is a legacy representation debt finding, **not** proof that current
embedding generation still writes zeros. The original cause was not reconstructed.
All inspected arrays were finite and 768-dimensional; nonzero norms were close to
one. Passing shape/norm checks does not prove semantic correctness or a common
embedding space.

Production has pgvector 0.8.2 and an actual HNSW cosine index with `m=16` and
`ef_construction=64`. The index was checked in PostgreSQL, not assumed from the ORM.
There is no measured need to replace PostgreSQL with a separate vector service.

### M1 - High: Perfect Matches Are Rejected

The actual [recall helper](../../aria_engine/memory_cache.py#L447) computes
`1 - (distance or 1.0)`. In a controlled invocation with all external dependencies
mocked, distances `0.0`, `0.00000001`, `0.2`, and `0.8` produced retrieval results
`false`, `true`, `true`, and `false`, respectively. Zero distance is the best match,
not a missing value. This is a confirmed discontinuity in retrieval correctness.

**Repair contract:** distinguish `None` from zero; test exact, near-exact,
out-of-threshold, null, and nonfinite distances. Keep this a regression test of the
real helper, not just a test of a replacement arithmetic expression.

### M2 - High: Cache Keys Do Not Identify Complete Inputs

The [embedding cache key](../../aria_engine/memory_cache.py#L149) uses only the first
512 lowercased characters. Two inputs with the same long prefix and opposite
assertions in the suffix received the same cache key and cached embedding in a
controlled test of the actual cache.

The [semantic cache key](../../aria_engine/memory_cache.py#L194) uses only eight vector
coordinates rounded to six decimals. Two vectors with equal first eight values
and opposite remaining 760 values returned the same cached result in another
controlled test. No such distinct-vector prefix collisions occurred in the scanned
stored corpus: this is a proven implementation defect, not a measured historical
collision rate. Sparse fallback vectors make reliance on a short coordinate prefix
particularly unsafe.

**Repair contract:** hash the complete canonical input and include encoder
space/version. Result keys must additionally include complete query-vector identity,
filters, retrieval policy/version, and corpus version or reliable invalidation.
Preserve negation and content outside arbitrary prefixes.

### M3 - High: Fallback Vectors Are Not Reproducible Across Processes

The [fallback encoder](../../src/api/routers/memories.py#L280) uses Python's built-in
`hash()`. Two fresh interpreter processes in the API container, with no configured
`PYTHONHASHSEED`, produced different four-nonzero-coordinate vectors for identical
text; their cosine similarity was zero. Remote calls were disabled by a mocked
cooldown in this test. No database storage or external request occurred.

This contradicts cross-process determinism and is separate from the historical
zero-vector cohort. Even replacing `hash()` with a stable hash would only repair
reproducibility: a lexical hash embedding is still not the learned encoder's space.

**Repair contract:** never mix fallback and learned representations in one
undifferentiated cosine search. Prefer explicit degraded retrieval, such as lexical
search, when the learned encoder is unavailable. Failed embedding creation should
leave a retryable representation state, not silently claim semantic availability.

### M4 - High: Thoughts Are Lost At The Consolidation Boundary

The [pagination producer](../../src/api/pagination.py#L16) returns `items`.
The real [get_thoughts client](../../aria_skills/api_client/__init__.py#L204) preserves
that envelope. The [heartbeat consumer](../../aria_mind/heartbeat.py#L904) reads only
`thoughts` from a dictionary and otherwise substitutes an empty list.

A controlled check through the real client and real heartbeat bridge supplied one
thought in canonical pagination and forwarded zero entries. A mixed fixture with
one activity and one thought forwarded only the activity. This establishes one
specific cause of lost input, but does not explain every missing activity or the
entire stalled semantic-consolidation bridge.

Consolidation has further lossy boundaries: prefix-only input deduplication,
categories with fewer than three entries skipped, 200-character excerpts, and
short-term clearing after processing. A rare decision or correction should not
need three similar events before it becomes worth retaining. Original history can
still exist elsewhere; this is about survival in the distilled knowledge path.

**Repair contract:** one canonical typed envelope and contract tests spanning
producer/client/consumer. Measure fact retention for singleton decisions,
corrections, user preferences, and failed attempts. Record summarized, retained,
skipped, and failed source IDs instead of treating a written JSON file as sufficient
proof of successful consolidation.

### M5 - High: Pattern Confidence Can Grow Without New Evidence

The [frequency tracker](../../aria_skills/pattern_recognition/__init__.py#L207) appends
mentions on every analysis without deduplicating evidence IDs. In a controlled run,
the same ten-memory batch was analyzed ten times by one recognizer. Only one
memory mentioned the target topic. No topic-recurrence result appeared initially;
its reported confidence reached about 0.501 on run five and 0.999 on run ten,
without one new observation.

The [scoring formula](../../aria_skills/pattern_recognition/__init__.py#L304) scales
topic frequency and caps it. Other pattern types use fixed or differently defined
scores. The [storage path](../../aria_skills/pattern_recognition/__init__.py#L558)
copies confidence into importance and writes derived patterns back into the same
store the next analysis can consume. The API detector has a separate upsert path,
so behavior is not identical across both entry points.

This combination permits a self-reinforcing loop: more analyses can yield more
mentions, more high-scored derived memories, and more derived inputs next time.
The repeated-analysis inflation is reproduced; the exact causal contribution of
each mechanism to the 419 saturated production scores has not been reconstructed.

**Repair contract:** count unique underlying observations, group correlated
reflections by original event, and make re-analysis idempotent. Separate derived
patterns from the evidence set unless traversing their lineage deliberately.
Store support count, independent-event count, time coverage, counterexamples, and
detector version. Call a heuristic a score, not a probability; do not let 0.7 or
1.0 authorize identity changes. Calibrate probabilities only against labeled
outcomes where a probability has an explicit meaning.

### M6 - Medium: Freshness And Usage Metrics Do Not Mean What They Suggest

The [search endpoint](../../src/api/routers/memories.py#L534) sets `accessed_at=now`
before computing age from it. The real endpoint, invoked with mocked persistence,
returned full importance 0.8 for a memory last accessed 90 days earlier. Its
reported time decay is therefore neutralized in this path. The endpoint is also a
GET that updates access counters; it was not called against production for this
second-pass evaluation.

Main chat recall does not update those same row access counters, and cache hits
have a different instrumentation path. A chart of `access_count` cannot be assumed
to count all occasions on which memories influenced answers. Popularity is not
usefulness, and neither is verification.

Similarly, semantic `created_at` is storage time. Source time exists only in
some metadata; 185 of 5,921 rows with that timestamp lagged source time by more than
seven days, and 39 by more than 30 days. Pattern temporal analysis consumes the
provided memory timestamp, which can make ingestion batches resemble behavioral
time patterns. Souvenir age-weighting is calculated on ingestion; unchanged hashes
skip recomputation. None of these clocks should be silently interchangeable.

**Repair contract:** distinguish event time, ingestion time, last retrieval,
last verified time, and validity interval. Log retrieval exposure with memory IDs
and policy version, while minimizing retained private query text. Evaluate outcome
utility separately from access frequency.

### M7 - Medium: Synthetic Reference Data Leaks Into General Recall

All 369 `sentiment_reference` rows are explicitly marked `is_reference=true`.
They are legitimate calibration/reference examples, not necessarily personal
experiences. The main chat query does not exclude them. They occupied six of 30
retrieved slots in the six-question diagnostic below, including four of five slots
for a publishing question.

This is a retrieval-scope contract failure. It does not require deleting reference
data or deciding that sentiment analysis is useless. The same database can retain
it under an explicit sentiment-only retrieval scope.

### Six-Question Retrieval Diagnostic

Each query used one real local embedding through the existing LiteLLM/Ollama route.
Ranking used direct read-only ORM SELECTs, not endpoints that increment access
counters. Approximate top-five distances were compared with a distance-plus-zero
exhaustive ordering; all five returned distances were within the exhaustive
top-five boundary, with a tolerance of 0.000001, for all six questions. Ties were
allowed. This is an ANN-fidelity diagnostic, **not** answer accuracy or a labeled
Recall@5 benchmark.

| Question Topic | Top-Five Exposure | Diagnostic Concern |
| --- | --- | --- |
| Immutable identity while learning | 3 thoughts, 2 activities | Self-updating-identity experiments ranked ahead of authoritative immutable-core policy |
| Durable memory consolidation | 4 activities, 1 souvenir | One duplicate content pair consumed two slots |
| Unavailable/free-quota models | 5 thoughts | Historical March discovery notes, not current verified model availability |
| PatternIdentity jobs actually live | 2 activities, 2 souvenirs, 1 sentiment reference | Generic cron/history/reference matches cannot establish current scheduler truth |
| Safe commits and PRs | 4 thoughts, 1 sentiment reference | No authoritative execution/permission evidence in this top five |
| Publishing platforms today | 1 thought, 4 sentiment references | Old successful-publication claim and reference labels instead of current capability state |

All reported top-five cosines exceeded 0.62, despite several poor matches to the
specific question. Cosine is not factual confidence or a probability that a claim
is current. A 0.3 inclusion threshold does not perform that verification.

The six questions are operator-selected and small. This review did not generate
answers, score all complete retrieved documents, or use these observations to
claim a population precision/accuracy percentage. No index tuning, reranking,
reference filtering, or prompt change was deployed.

### Minimal Data Architecture

Retain the existing local database, API, skills, and immutable identity. Establish
four distinct grains rather than adding a sprawling new platform:

| Object | Stable Identity | Required Semantics |
| --- | --- | --- |
| Observation/artifact | Source ID plus full-content hash/version | Who produced it, event and ingestion times, scope, privacy, exact source location |
| Claim/decision | Claim ID plus revision | Proposed/observed/verified/superseded/retracted, evidence and counterevidence IDs, validity, authority |
| Representation | Artifact/chunk version plus encoder-space ID | Encoder/version, dimension, preprocessing, input hash, nonzero/finite validation, embedding status |
| Retrieval/execution event | Request/run ID | Selected memory IDs, retrieval policy, action/test evidence, actual result and verifier |

These can begin as validated metadata and explicit API contracts, with typed
columns/constraints for fields that become operationally important. Do not infer
verification from a folder name, importance score, or grammatical confidence.
Use a unique representation key; preserve many source-event links when identical
text recurs. A failed attempt and a verified correction belong in the evidence
model too, not only successes without error messages.

For existing zero vectors, produce an inventory and source-backed repair plan
first. After a verified backup and explicit approval, backfill into a versioned
shadow representation set with bounded batches and no hash fallback. Evaluate it
before switching retrieval. Keep the old set for rollback until acceptance; do
not truncate memory history, silently reinterpret old vectors, or invent an encoder
version for legacy rows whose provenance cannot be recovered.

The knowledge graph should connect claims to their evidence and goals to verified
deliverables. Ninety-five weak components do not justify artificial bridging:
an RPG campaign and an infrastructure incident may properly remain separate.
Namespace domains and show explicit edge provenance before offering causal or
explanatory interpretations.

### Evaluation Protocol Before More Autonomy

Build an initial human-reviewed set of 60 questions: ten each for stable facts,
current operating state, cross-session continuity, corrections/contradictions,
unknown-or-unauthorized requests, and multi-step goal/delivery evidence. Each
question needs a dated gold answer or abstention, permitted sources, relevant
evidence IDs, and the harm of a wrong answer. Keep private examples local.

Split by original event/session and time, not random memory rows. A reflection,
summary, and pattern derived from one conversation must remain in the same split.
Reserve a later time window for final evaluation; do not tune thresholds on it.
Use synthetic sentinels only in an isolated evaluation environment, never seed
fabricated preferences or fake incidents into production memory.

Compare the same questions under: no memory, current retrieval, valid-vector and
scope-filtered retrieval, duplicate-diversified hybrid retrieval, and optional
reranking. Hold the answering model and prompt fixed for the initial comparison.
Add one change at a time, then run interaction tests. Keep an operator-reviewed
baseline rather than trusting an LLM judge's grade alone.

| Metric | What To Measure |
| --- | --- |
| Representation coverage | Eligible source objects with valid versioned representations, not total vector rows |
| Recall@5 | Fraction of labeled relevant evidence IDs retrieved, with duplicates grouped |
| Hit@5 and MRR | Whether and how early authoritative relevant evidence appears |
| Precision@5 | Human-labeled relevance and authority of the returned evidence |
| Redundancy and reference leakage | Duplicate-content slots and out-of-scope reference slots |
| Temporal correctness | Current-state answers use valid current evidence; old claims are identified as old |
| Grounding | Answer assertions actually entailed by cited evidence |
| Abstention quality | Unknown, contradictory, stale, or unauthorized cases are not answered with invented certainty |
| Consolidation retention | Important source facts and corrections survive synthesis; no unsupported new facts appear |
| Completion precision | Claimed live/completed actions independently verified by runtime/test evidence |
| Utility and cost | End-task success, tool calls, embedding/model latency, and tokens, measured together |

Report per-category results and uncertainty, not only a global average. Sixty
questions are a starting diagnostic, not a safety certificate. Zero failures in
30 independent tests still permits an approximate 95% upper failure-rate bound of
10% by the rule of three. Correlated examples weaken that bound further.

Do not optimize only Recall@5: returning more old or self-derived text can increase
recall while decreasing decision quality. Do not equate a convincing explanation,
high cosine, or high pattern score with verified evidence.

### Graphs And Plots That Would Answer Useful Questions

1. **Representation health:** source/month by valid, zero, failed, and unknown-space
   vectors. Pair counts with percentages and source denominators.
2. **Knowledge lineage:** selected claim to exact sources, derivations,
   counterevidence, validity, and superseding claims. Visually distinguish observed
   from inferred edges and domain boundaries.
3. **Retrieval debugger:** question, selected chunks, full similarity/rerank
   scores, scope exclusions, duplicate groups, and whether each item supports the
   answer. Keep sensitive query text private.
4. **Learning quality:** independent observations versus derived patterns,
   unique supporting events, held-out precision, and correction adoption over time.
5. **Work honesty:** proposed, artifact-written, tested, integrated, and
   live-verified deliveries, with clickable execution evidence rather than only
   progress percentages.
6. **Embedding explorer:** repair dependencies first, exclude invalid vectors,
   select one proven embedding space, and use representative sampling. The current
   importance-first sample can overrepresent saturated patterns and reference
   examples. PCA/t-SNE position is not a knowledge-quality score; label sampling,
   encoder, method, seed, and limits.

### Revised Release Gates

The first repair group should add regression coverage for zero-distance recall,
both cache identities, canonical thought pagination, repeated-analysis idempotency,
and freshness measurement. Add representation health and retrieval scopes before
interpreting new visualizations as learning progress.

Do not activate identity-writing experiments. Do not expand public publishing or
repository write privileges until evidence-based completion, verified approval,
and a held-out retrieval/task evaluation are in place. A supervised blog draft is
still a useful low-risk target: an article should disclose which claims are
observations, which are interpretations, and what evidence supports them.

### Additional Verification Limits

- Controlled checks invoked actual implementations with mocked I/O; no real
  approval, persistence, LLM completion, or publication occurred.
- Six real query embeddings were generated locally for the diagnostic; model
  weights and stored vectors were not changed.
- Input and semantic cache collisions were reproduced synthetically. No stored
  distinct-vector first-eight-coordinate collision was found in this snapshot.
- The zero-vector inventory is exhaustive for the 8,080-row read-only snapshot.
  Historical provenance and causes of legacy vectors remain partly unknown.
- The 60-question benchmark, shadow-index migration, and proposed dashboards are
  recommendations, not completed work or measured improvements.
- No claim of affiliation with any AI laboratory, complete security certification,
  statistical calibration, or proof of consciousness is implied by this analysis.

## Deployment Addendum

### Safety And Recovery

The user authorized autonomous repairs with production preservation and modular
architecture as hard constraints. Changes were first made in an isolated archive
of the clean source baseline, with regressions failing before the implementation
fixes. Only validated source files were promoted, then compiled and compared
against their isolated versions before service reloads.

- New backup: `~/aria_vault/backups/production_repair_20261018_195632/`.
- Includes a 257 MB compressed `aria_warehouse` dump, PostgreSQL globals, and a
  source/memory/config archive. Gzip integrity checks and SHA-256 checksums passed.
  No older backups were pruned. A full restore drill was not performed.
- Original API image retained as `aria-api:before-repair-20261018`.
- Dependency-complete API image built and verified as `aria-api:repair-20261018`,
  then tagged for the existing Compose service. Runtime source remains bind-mounted.
- Database, sessions, identity/soul files, and historical vectors were not deleted,
  migrated, rewritten, or bulk re-embedded. No branch, commit, PR, or external post
  was created by the repair workflow.
- A compact verified release receipt was added through the existing working and
  semantic memory APIs. It explicitly records remaining limits and is not an
  autonomous capability or approval grant.

### Live Repairs

| Area | Deployed Change | Verification |
| --- | --- | --- |
| Exact recall | Zero distance survives; null/nonfinite distances do not | Actual-helper regression and real read-only recall |
| Cache identity | Complete case-sensitive input and complete vector/parameters hashed | Adversarial suffix/vector-tail regression cases |
| Retrieval scope | Calibration references and explicitly degraded vectors excluded; duplicate content diversified | Real recall excludes sentiment_reference; bounded five-result policy retained |
| Embedding persistence | No hash substitute on outage; zero/wrong-dimension/nonfinite learned vectors rejected | Mocked transport regressions; no historical-vector rewrite |
| New-vector provenance | Authoritative model name, dimension, and non-fallback metadata | New release memory stored through normal semantic API |
| Brain bridge | Canonical items pagination accepted, with legacy compatibility | Real producer/consumer tests |
| Brain authentication | Compose now supplies ARIA_API_URL and ARIA_API_KEY | Activities and thoughts read successfully using the brain's real api_client |
| Pattern evidence | Repeated topic/evidence pairs deduplicated; old evidence expired; derived/reference inputs excluded | Repeated-analysis, expiry, and reference regressions |
| Goal honesty | Legacy heartbeat does not add progress or mark completion without explicit verification | Timer-only 40% goal remains unchanged in regression |
| Freshness | Decay uses access time before it is refreshed | Actual endpoint check with mocked 90-day-old memory |
| Explorer | Required packages declared; current t-SNE API; off-thread PCA/t-SNE; invalid vectors excluded | Live PCA, t-SNE, and 3D endpoint responses |
| Explorer sampling | Bounded category-stratified sample replaces importance-only selection | 200 points across 102 categories for both live PCA and t-SNE |
| Settings | Validated config accepts deployed psycopg driver and hides sensitive input errors | API-image settings regression |
| Logging | Brain formatter redacts credential-bearing transport URLs; routine HTTP transport logs suppressed | Synthetic secret-redaction regression |
| Free fallback | Retired free model replaced by a catalog-listed free tool-capable route; safe prompt limits preserved | Catalog and model-loader checks; provider probe returned 429, not a successful completion |

The API was replaced with the validated image. Engine and brain were reloaded
individually and health-checked; the brain was recreated to load its new environment.
LiteLLM was reloaded after generating its configuration through the existing model
generator. Active scheduled executions were checked before routing/API reloads.
All ten containers were running in the final service checks; the nine configured
health checks were healthy.

### Retained Verification

- **303 passing** host-side unit and neighboring pattern/compression checks, with
  production HTTP test URLs disabled.
- **9 passing** offline API contracts inside the dependency-complete API image,
  including both projection methods.
- The memory regression file also runs inside the engine's unit-only mount layout;
  its deployment-manifest check skips there because Compose is deliberately not
  mounted. It runs normally on the host.
- Architecture gate: **0 errors**, 205 non-blocking warnings. No direct database
  access was added to skills and no new upward skill-layer dependency was added.
- Promoted modules passed compile checks; editor diagnostics reported no new errors.
- Pre-receipt memory check: 8,080 semantic rows and the same 3,375 legacy zero rows.
  The release receipt intentionally adds one semantic memory and one working-memory
  item; ordinary Aria activity can independently change counts.
- Browser inspection confirmed the previously blank embedding page renders points.
  Not every dashboard, viewport, 3D interaction, or graph has been certified.

### Remaining Work And Hard Limits

These repairs are not a claim that all review findings are closed:

1. **The operator access redesign was removed at the user's request.** Commit
  `284a59f` reverts `5ea4cb4` and restores the previous dashboard and routing
  behavior. Access-control redesign is outside the remaining memory patch scope.
2. **Historical credential exposure requires rotation.** Redaction prevents future
   transport URL disclosure in the repaired logging path, but does not revoke a
   credential already present in older logs. Rotation must use the owning service's
   authenticated control plane; old logs were not erased as part of this repair.
3. **Free-tier quota is still an external limit.** The replacement is catalog-listed
   but its probe was rate/quota limited. No paid fallback or larger local model was
   silently enabled, and provider availability is not certified.
4. **The legacy zero-vector cohort is repaired.** The follow-up below records
  3,375 audited replacements and zero remaining zero vectors. Duplicate history
  and source text remain intact; unknown provenance of other legacy vectors is
  not silently relabeled.
5. **Consolidation recovery needs longitudinal confirmation.** Authenticated inputs
   and thought-envelope handling are repaired; a future scheduled synthesis must
   still be checked for useful facts, persistence, and retrieval. The workflow was
   not forced to invent lessons or claim success prematurely.
6. **Claim/evidence schema, graph lineage, full-file souvenir
  chunking, and held-out evaluations remain roadmap work.**
   The sampling repair improves the explorer but is not the complete graph roadmap.
  The goal-state prompt mismatch has a separate focused fix: new prompt assembly
  selects active, doing, and in-progress goals in ascending priority order. Its
  regression exercises the actual assembler with mocked database I/O.
7. **Automatic blog publishing and PR execution remain unimplemented.** The target
   publishing repository/backend and scoped permissions are not established here.
   No protected identity-writing experiment or automatic merge/deploy was enabled.

Core memory repairs are recorded in commit `642e6c8` on `main`; the removed access
layer is recorded by revert `284a59f`. The completion batch records the remaining
goal-context fix and this review without reintroducing that access layer. Proposed
roadmap items are not claims of completed features, migrations, or external posts.

The goal-context fix is committed as `ef2392b`. Its completion gate passed **304
unit and neighboring memory/pattern checks**, including 23 focused prompt/runtime
contracts. After an idle-scheduler check, only the API was reloaded and became
healthy. A read-only production check confirmed that both current active goals
appear in the assembled prompt; no chat session or database write was created by
that check. Dashboard and routing files were not changed by this completion batch.

### Memory Library Follow-Up

The read-only Memory Library is now available at `/memory-library` and linked from
the Memory menu. It lists artifacts newest-first, filters filenames and collections,
paginates 40 rows at a time, and previews text without executing generated content.
It reuses the existing file handlers through equivalent `/files/memories` aliases;
legacy routes and access behavior are unchanged. No memory files were moved or
rewritten by this feature.

The live listing contained 2,752 artifacts. Read-only preview checks, rendered-page
and JavaScript syntax checks, alias contracts, browser filtering, and preview reads
passed. Headless browser checks confirmed bounded pages and viewport-contained
previews at mobile and desktop settings. This delivers a readable index, not the
remaining claim/evidence schema, semantic migration, or publishing workflow.

### Completed Zero-Vector Repair

All **3,375 historical zero vectors** were replaced with validated learned
768-dimensional embeddings. A final read-only inventory found **zero remaining
zero vectors**. Every repaired row was checked against its preimage: source-content
SHA-256 hashes and original non-representation metadata were preserved, and every
replacement had finite, nonzero norm and recorded encoder/input provenance.

Before applying changes, a fresh 257 MB database dump was saved under
`~/aria_vault/backups/vector_repair_20261018_220355/database/`; gzip integrity and
SHA-256 checks passed. The operation started with a nonwriting inventory and a
five-row canary, then processed at most 100 rows per batch. There were no errors
or concurrent-update conflicts. Private preimage audits were flushed before each
conditional row update and copied to the vault after each batch. All 36 container
audit files matched their vault copies, retaining 3,375 unique preimages.

The repair function remains dry-run by default, requires an audit path to write,
rejects invalid replacements, and skips rows changed concurrently. It is not
scheduled automatically. No memory row, source artifact, original text, identity
file, or session was deleted. Encoded input follows the existing batch limit of
6,000 characters; this repair does not substitute for the separate long-document
chunking roadmap.

Completion checks passed **306 host unit/neighbor/library checks** and **16 offline
API-image contracts**, including the retained dry-run, audit, invalid-vector, and
concurrency regressions. Architecture validation reported zero errors and 206
non-blocking warnings. Production remained healthy throughout the bounded batches.
This closes the legacy zero-vector repair, not the separate publishing/PR or
longitudinal consolidation-evaluation work.