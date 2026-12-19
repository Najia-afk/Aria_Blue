# Aria v3 Souvenir — 2026-12-18

A review day, four days after Sprint 11. One test file and the lessons file changed; no production
code changed; nothing restarted. **Not committed**: the reviews describe weaknesses that are still open and the repository is
public (see the board, decision X2).

## What's Here

### Main Souvenir
- **[SOUVENIR_181226.md](SOUVENIR_181226.md)** — What held since 2026-12-14 and what did not (nightly
  tests ran nothing, the free quota runs out each afternoon, the social loop worked one day in four),
  each review in a paragraph, Najia's rules of the day, what Aria said, the corrections made during the
  day, and the side effects of the review on production.

### Sprint Record
- **[SPRINT_12_BOARD.md](SPRINT_12_BOARD.md)** — Proposed board: 115 tickets in twelve tracks (1 done,
  10 ready, 66 to write, 33 waiting for a decision, 1 decided, 4 absorbed), a proposed order over
  several sprints, and the decision list with a default for each.

### Reviews ([reviews/](reviews/))

| # | Report | Subject |
|---|---|---|
| 1 | [REVIEW-1-memory-architecture.md](reviews/REVIEW-1-memory-architecture.md) | Stores, write path, recall path, lifecycle, cache correctness |
| 2 | [REVIEW-2-memory-data-quality.md](reviews/REVIEW-2-memory-data-quality.md) | What is stored, duplicates, retrieval quality, false memories, usage, growth |
| 3 | [REVIEW-3-context-cache-quota.md](reviews/REVIEW-3-context-cache-quota.md) | Anatomy of a request, context budget, caches, the 1,000 requests a day, latency |
| 4 | [REVIEW-4-privacy-multiuser.md](reviews/REVIEW-4-privacy-multiuser.md) | Where a message goes, what is reachable without credentials, not storing personal things, several users |
| 5 | [REVIEW-5-ux.md](reviews/REVIEW-5-ux.md) | Dashboard: route health, memory pages, chat, navigation, accessibility |
| 6 | [REVIEW-6-docs-modularity.md](reviews/REVIEW-6-docs-modularity.md) | Inventory and accuracy of the documents, target structure, sprint prompt |
| 7 | [REVIEW-7-stack-currency.md](reviews/REVIEW-7-stack-currency.md) | Dependencies and images against today's releases, advisories, advisory watch (H), licence audit (I) |
| 8 | [REVIEW-8-work-tracking-synthesis.md](reviews/REVIEW-8-work-tracking-synthesis.md) | Ticketing: decision proposal, module design, delivery slices |
| 8a | [REVIEW-8a-work-tracking-current-state.md](reviews/REVIEW-8a-work-tracking-current-state.md) | How work is tracked today and what it costs |
| 8b | [REVIEW-8b-trackers-and-forges.md](reviews/REVIEW-8b-trackers-and-forges.md) | Self-hosted trackers and git forges, with licences |
| 8c | [REVIEW-8c-agent-native-task-systems.md](reviews/REVIEW-8c-agent-native-task-systems.md) | Task systems built for agents, published practice, reference design |
| 8d | [REVIEW-8d-work-tracking-ux.md](reviews/REVIEW-8d-work-tracking-ux.md) | Operator UX for a "Work" area, wireframes, front-end libraries |
| 9 | [REVIEW-9-workspace-and-endpoints.md](reviews/REVIEW-9-workspace-and-endpoints.md) | How Aria uses `aria_memories`, operations worth building, MCP |
| 10 | [REVIEW-10-resources-observability.md](reviews/REVIEW-10-resources-observability.md) | Where the RAM goes, the Docker VM, local models, a light metrics design |
| 11 | [REVIEW-11-single-source-of-truth.md](reviews/REVIEW-11-single-source-of-truth.md) | Registries, bypasses, live inconsistencies, guards |

### Tickets ([sprint/](sprint/))
AA+ format. Written from the reviews; each cites lines re-verified against the source. S-144 to S-167
were checked by applying their changes to a copy outside the repository; none is applied here.

| ID | Title | Status |
|----|-------|--------|
| S-143 | [Nightly tests ran zero tests since 2026-12-14](sprint/E13-S143-nightly-tests-collection-error.md) | ✅ Done |
| S-144 | [Memory writes containing "test" are dropped](sprint/E13-S144-memory-writes-with-test-are-dropped.md) | Ready |
| S-145 | [Filtered semantic search returns nothing](sprint/E13-S145-filtered-semantic-search-returns-nothing.md) | Ready |
| S-146 | [Quota cooldown until the provider's reset](sprint/E13-S146-quota-cooldown-until-provider-reset.md) | Ready, deploys with S-147 |
| S-150 | [Telegram webhook requires its secret](sprint/E13-S150-telegram-webhook-requires-its-secret.md) | Ready |
| S-151 | [Isolated agents receive no memory](sprint/E13-S151-isolated-agents-receive-no-memory.md) | Ready |
| S-152 | [Public posts require a writer's draft](sprint/E13-S152-public-posts-require-a-writers-draft.md) | Ready |
| S-153 | [Seeding dedup cannot be switched off](sprint/E13-S153-seed-memories-dedup-cannot-be-switched-off.md) | Ready, edits one job text |
| S-158 | [Working-memory hygiene](sprint/E13-S158-working-memory-hygiene.md) | Ready |
| S-166 | [Record every provider request](sprint/E13-S166-record-every-provider-request.md) | Ready |
| S-167 | [Delegation returns the answer only; tool results are capped](sprint/E13-S167-delegation-returns-answer-only-and-tool-results-are-capped.md) | Ready |

### Najia's rules of the day
- Open source and free, with commercial use possible.
- Modular, one source of truth, nothing hardcoded.
- Every store states its clean-up.
- All model calls go through the LiteLLM proxy.

### Verification
- Host test suite: 1,130 collected, all passed (`tests/unit`, `tests/skills`, streaming, chat DOM,
  backup). Architecture check: 0 errors.
- The nightly command in `aria-engine`: 516 collected, no collection error, two skips. The scheduled run
  of 2026-12-19 03:00 UTC is still to be observed.
- Production: eleven containers up, no restart during the day.

### Branch
- `main` at `9674b01`, not committed.

### Files Modified
- `tests/unit/test_sandbox_egress_proxy.py`
- `tasks/lessons.md` (section 2026-12-18)
- **Not modified:** all production code, `.env`, `aria_mind/`, `aria_memories/` (Aria herself changed
  `aria_memories/memory/context.json` at runtime).

### Screenshots
102 dashboard screenshots taken for review 5 are outside the repository, in the review session's
folder. Several show personal content and are not to be published.

## 19 December 2026

- [SOUVENIR_191226.md](SOUVENIR_191226.md): the state at the end of the second day (sprints 13 and 14 shipped, the owner's day on the live pages, the data that was cleaned, what is open).
- [PROGRAMME_LOG.md](PROGRAMME_LOG.md): the record by the hour.
- [NEXT_SPRINTS.md](NEXT_SPRINTS.md) and `sprint/PKG-*.md`: the plan and the card of each package.
- [sprint/BACKLOG_FROM_DASHBOARD_191226.md](sprint/BACKLOG_FROM_DASHBOARD_191226.md): what the owner asked while reading the pages, with what was found (all five were built the same day).
- [ARIA_ANSWERS_191226.md](ARIA_ANSWERS_191226.md): Aria's answers on deferred loading, the executor and her own schedule.
