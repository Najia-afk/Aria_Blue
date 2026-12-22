# Aria v3 Souvenir — 2026-12-21

> Superseded on 22 December 2026: this work is in use, except archive search by meaning, which is still held (503).

## What's here

- **[SPRINT_17_BOARD.md](SPRINT_17_BOARD.md)** — goal-to-ticket work integrated in isolation and its remaining release gates.
- **[SPRINT_CHAT_ACTORS_211226.md](SPRINT_CHAT_ACTORS_211226.md)** — eleven integrated E15/E16 tickets, branch-specific source evidence and outstanding native/runtime release gates.
- **[DATA_GRAPH_REVIEW_211226.md](DATA_GRAPH_REVIEW_211226.md)** — independent data-architect review of ORM/API, KG, RPG and skill/architecture graph contracts.
- **[CONVERSATION_HARNESS_REVIEW_211226.md](CONVERSATION_HARNESS_REVIEW_211226.md)** — independent swarm, roundtable, conversation/run and future-actor review.
- **[SKILL_AUTONOMY_REVIEW_211226.md](SKILL_AUTONOMY_REVIEW_211226.md)** — skill and autonomy perspective inferred from authored identity and source, not direct Aria testimony.
- **[SOUVENIR_211226.md](SOUVENIR_211226.md)** — historical overview, [consortium lessons](SOUVENIR_211226.md#coordination-retrospective) and [later candidate checkpoint](SOUVENIR_211226.md#later-coordination-checkpoint--2026-12-21).
- **[COMMIT_LEDGER_211226.md](COMMIT_LEDGER_211226.md)** — summary of the reviewed history window.
- **[SPRINT_FOLLOWUP_211226.md](SPRINT_FOLLOWUP_211226.md)** — high-level follow-up proposals.
- **[DOCUMENTATION_CONFIG_REVIEW_211226.md](DOCUMENTATION_CONFIG_REVIEW_211226.md)** — first documentation/configuration review loop and its limitations.
- **[sprint/E13-S293-isolated-suite-timeout.md](sprint/E13-S293-isolated-suite-timeout.md)** — historical timeout follow-up; a fix is integrated in isolation.
- **[sprint/E13-S294-allowance-refusal-status.md](sprint/E13-S294-allowance-refusal-status.md)** — historical allowance response follow-up; a fix is integrated in isolation.
- **[sprint/E13-S295-mind-reference-assembly.md](sprint/E13-S295-mind-reference-assembly.md)** — historical prompt-assembly reference follow-up; a fix is integrated in isolation.
- **[sprint/E13-S296-goals-guide-stale-contract.md](sprint/E13-S296-goals-guide-stale-contract.md)** — historical goals guide follow-up; a fix is integrated in isolation.
- **[sprint/E15-S297-stable-chat-agent-filter.md](sprint/E15-S297-stable-chat-agent-filter.md)** — isolated filter and stale-navigation fix.
- **[sprint/E15-S298-chat-workspace-surfaces.md](sprint/E15-S298-chat-workspace-surfaces.md)** — isolated chat layout and sampled contrast follow-up.
- **[sprint/E15-S299-observable-running-chat.md](sprint/E15-S299-observable-running-chat.md)** — isolated running-chat discovery and refresh.
- **[sprint/E18-S306-memory-scope-on-direct-access.md](sprint/E18-S306-memory-scope-on-direct-access.md)** — provisional memory-scope proposal and scoped source-review adaptation.
- **[sprint/E18-S307-kg-traversal-cache-correctness.md](sprint/E18-S307-kg-traversal-cache-correctness.md)** — provisional cache proposal and reconciled regression tests.
- **[sprint/E18-S308-preserve-swarm-outcomes.md](sprint/E18-S308-preserve-swarm-outcomes.md)** — provisional swarm proposal and source-review adaptation.
- **[sprint/E18-S309-route-archive-embeddings-through-gateway.md](sprint/E18-S309-route-archive-embeddings-through-gateway.md)** — provisional, held archive-search routing proposal; the separate backfill routing change is also held.

## Scope

The original history window ends at `1928837a` and contains 338 commits. Git history
is the canonical record of code. These are sanitized summaries; detailed
review material is kept locally.

That original history review did not inspect the production host, read `.env`, or run the application test suite. It excludes changes already present but uncommitted in the worktree. The separate chat/actor review above states its own later source, browser, test and limited container checks; it does not deploy or certify the running system.

Later release reconciliation accounts for all 28 preserved worktree originals:
five ticket implementation/test files already represented in the newer
candidate and 23 documentation files reconciled or retained with newer
evidence. Private originals are preserved separately; public summaries are
sanitized, not equivalent copies. Publication, deployment, backfill and
post-release verification remain distinct outcomes, not implied by this index.
