# Souvenir index

One row per dated folder of `aria_souvenirs/`, newest first. **The latest souvenir is the first row.**

- A dated folder is named `aria_v<generation>_DDMMYY`; the Date column is that date, year first.
- Folders are never renamed or moved: stored memories and other documents cite their paths.
- A new folder gets its row at the top, in the change that creates the folder.
- Sprint is the number in the folder's `SPRINT_<n>_BOARD.md`; a dash when the folder has no board.
- `tests/unit/test_souvenir_index.py` fails when a folder has no row, a date or a sprint number
  differs from the folder, the order is not newest first, or a link does not resolve.
- Files directly in `aria_souvenirs/` are Aria's standalone pieces; `archive/` and `docs/` hold
  older material. They have no row here.

| Date | Folder | Sprint | What it holds | Start here |
|---|---|---|---|---|
| 2026-12-25 | `aria_v4_251226` | 18 | Some work stays at home, who steps in is a setting, a review with three reviewers and Aria, the proposed Sprint 18 | [INDEX.md](aria_v4_251226/INDEX.md) |
| 2026-12-24 | `aria_v4_241226` | — | From 4.4.0 to 4.8.1: an installer with choices, models at home, an expired key, hands in the browser and eyes for pictures | [INDEX.md](aria_v4_241226/INDEX.md) |
| 2026-12-21 | `aria_v3_211226` | 17 | Sanitized history review, goal-to-ticket sprint and chat/actor/graph work | [INDEX.md](aria_v3_211226/INDEX.md) |
| 2026-12-18 | `aria_v3_181226` | 12 | Review day after Sprint 11: the reviews, the proposed Sprint 12 board, the review council's resolution, the first tickets | [INDEX.md](aria_v3_181226/INDEX.md) |
| 2026-12-13 | `aria_v3_131226` | 11 | Recovery and hardening after two months unattended: backups, failed scheduled runs, search, guardrails, the work-cycle contract, the social loop | [INDEX.md](aria_v3_131226/INDEX.md) |
| 2026-09-25 | `aria_v3_250926` | 8, 9 | Production recovery, model routing repair, chat on a phone, architecture audit by a swarm of reviewers | [INDEX.md](aria_v3_250926/INDEX.md) |
| 2026-03-12 | `aria_v3_120326` | 7 | Audit of the cognition code and three cognitive improvements | [INDEX.md](aria_v3_120326/INDEX.md) |
| 2026-03-10 | `aria_v3_100326` | 6 | One day of Aria's own work with copies of her files; tickets on the memory pipeline and model routing | [INDEX.md](aria_v3_100326/INDEX.md) |
| 2026-03-08 | `aria_v3_080326` | — | State snapshot taken for a vault backup | [state_snapshot_2026-03-08_vault_backup.md](aria_v3_080326/state_snapshot_2026-03-08_vault_backup.md) |
| 2026-03-07 | `aria_v3_070326` | — | A crash in a chat session and its five tickets: context clean-up, token budget, session pruning, memory compression | [INDEX.md](aria_v3_070326/INDEX.md) |
| 2026-03-06 | `aria_v3_060326` | — | Audit of four days of behaviour and an improvement plan | [DAILY_AUDIT_060326.md](aria_v3_060326/DAILY_AUDIT_060326.md) |
| 2026-02-28 | `aria_v3_280226` | — | Tickets for the focus system (epics E7 and E8) and a copy of the identity files | [SPRINT_OVERVIEW.md](aria_v3_280226/sprint/SPRINT_OVERVIEW.md) |
| 2026-02-27 | `aria_v3_270226` | — | Classification of `aria_memories/`, preserved logs, research and specs, a production review, tickets S-30 to S-52 | [MEMORY_CLASSIFICATION_2026-02-27.md](aria_v3_270226/MEMORY_CLASSIFICATION_2026-02-27.md) |
| 2026-02-25 | `aria_v3_250226` | — | Production audit and the tickets planned from it | [PRODUCTION_AUDIT.md](aria_v3_250226/PRODUCTION_AUDIT.md) |
| 2026-02-24 | `aria_v3_240226` | — | Full system audit (API, code, containers, documents, skills) and the hardening tickets S-100 to S-167 | [SOUVENIR_2026-02-24.md](aria_v3_240226/SOUVENIR_2026-02-24.md) |
| 2026-02-22 | `aria_v3_220226` | — | Health sprint after the v3 launch: roundtable sessions, a role-play campaign, sprint plans | [SOUVENIR_2026-02-22.md](aria_v3_220226/SOUVENIR_2026-02-22.md) |
| 2026-02-21 | `aria_v3_210226` | — | Classification report of a production export | [CLASSIFICATION_REPORT.md](aria_v3_210226/CLASSIFICATION_REPORT.md) |
| 2026-02-21 | `aria_v2_210226` | — | Planning session for a hybrid MCP layer (epic E11) | [SESSION.md](aria_v2_210226/SESSION.md) |
| 2026-02-18 | `aria_v2_180226` | — | Master plan for the standalone engine that replaced the legacy gateway, with its sprint tickets | [MASTER_PLAN.md](aria_v2_180226/plans/MASTER_PLAN.md) |
| 2026-02-16 | `aria_v2_160226` | — | Memory systems sprint: audit of prototypes, API and schema references, tickets | [SPRINT_OVERVIEW.md](aria_v2_160226/SPRINT_OVERVIEW.md) |
| 2026-02-15 | `aria_v2_150226` | — | Knowledge and research notes: memory architecture, pattern recognition, research protocol | [aria_v2_150226/](aria_v2_150226/) |
| 2026-02-13 | `aria_v2_130226` | — | Aria's drafts, research and knowledge notes; a backup inventory | [aria_v2_130226/](aria_v2_130226/) |
| 2026-02-12 | `aria_v2_120226` | — | Final review sprint of v2: plans for four sprints | [SPRINT_MASTER_OVERVIEW.md](aria_v2_120226/plans/SPRINT_MASTER_OVERVIEW.md) |
| 2026-02-11 | `aria_v2_110226` | — | Record of a night session; sprint plans and prompts; research; schema exports | [NIGHT_SESSION_COMPLETE.md](aria_v2_110226/NIGHT_SESSION_COMPLETE.md) |
