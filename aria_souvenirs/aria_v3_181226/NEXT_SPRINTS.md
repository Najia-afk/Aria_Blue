# After Sprint 12 — sprints 13 to 16, prepared for one large-context agent at a time

Written by the lead on 2026-12-19 (UTC) on Najia's instruction: prepare the remaining work for the
setting she named (the top model with a 1M-token context window) and for cost first. Sources: the
board ([SPRINT_12_BOARD.md](SPRINT_12_BOARD.md)), the resolution ([council/RESOLUTION.md](council/RESOLUTION.md),
which wins where they differ) and the programme log ([PROGRAMME_LOG.md](PROGRAMME_LOG.md)).
**Nothing here is started. Each package starts on Najia's "go".**

## 1. What made 18 December expensive, and the rules that follow

One tool call (a step) pays for the agent's whole context again, and the context grows with every
step. So the cost of one agent grows with the square of its length, and a long agent with a large
context is the most expensive way to work. On 18 December about 60 agent runs made about 9,000 steps;
about 60% of them were reviews, council rounds and ticket writing, and the same code was tested under
three interpreters by each agent and again by the lead. That was about 120 steps per point delivered.

| # | Rule | Why |
|---|---|---|
| 1 | **Short agents.** A package is 5 to 12 points, with a budget of 12 steps per point. At 1.5 times the budget the agent commits what works, reports and stops | The square |
| 2 | **A small base.** The agent reads one brief (65 lines), one card (20 to 30 lines), the evidence the card cites and the files it edits. Not the board, not the resolution, not other tickets | Every step pays for the base |
| 3 | **Few, large steps.** Read once, in parallel; batch the edits; one short test run per ticket | Fewer steps |
| 4 | **One pass.** No ticket-writing phase: the card is the ticket and the commit message is the record. No second interpreter in the agent. A review only where the table says so, one agent, confirmed findings only | No work paid twice |
| 5 | **The 1M window is headroom, not a target.** Its use: load a whole subsystem once instead of reading it in pieces, and never be compacted in the middle of a ticket. An agent should end far below it | Cost follows what is loaded, not what is allowed |
| 6 | **One agent at a time.** Its clone is cut from the integration head, so integration is a fast-forward: no conflict, no picking | Conflicts were resolved in the most expensive context, the lead's |
| 7 | **A new lead session per sprint**, started from this file. Scripted steps, about 12 per package | The lead's context is the largest |
| 8 | **Model and effort are Najia's settings.** Packages marked "routine" do not need the top model or maximum effort. The lead leaves the agents' model to her settings unless she names one | The price per step |

Why not do everything in one session, since the window is large: that is rule 1 in reverse. One
session that implements 400 points would pay for hundreds of thousands of tokens at every step.

## 2. How a package runs (lead)

| Step | Command | Result |
|---|---|---|
| 1 | `~/.aria_clones/new_package.sh 13a` | Clone `~/.aria_clones/13a`, branch `pkg/13a`, no remote; brief, cards and evidence copied to `~/.aria_clones/_tickets/` |
| 2 | One agent, with this task and nothing more: "Read `~/.aria_clones/_tickets/PACKAGE_BRIEF.md`, then `~/.aria_clones/_tickets/PKG-13A.md`. Clone `~/.aria_clones/13a`, branch `pkg/13a`. Budget 110 tool calls. CHANGES heading: `<deploy date>`." | Commits, a reply of 20 lines |
| 3 | `~/.aria_clones/take_package.sh 13a` | Fast-forward of the integration branch; prints any sensitive path touched |
| 4 | `~/.aria_clones/suite_all.sh ~/.aria_clones/integration 13a` | Four lines: engine, api, web, architecture (75 s; on 2026-12-19 at `88402aa`: 1959, 1961 and 59 passed, 0 failing) |
| 5 | Only where marked: one review agent on the package's diff, at most 60 steps | Confirmed findings; the package agent fixes them |
| 6 | `git -C ~/.aria_clones/integration tag s13-a-1`, then `~/.aria_clones/deploy/epic.sh s13-a-1 aria-api aria-engine` | Dump, precheck, fast-forward, restarts, postcheck; stops at the first failure |
| 7 | The checks named in the card, in one call | Recorded |
| 8 | If `aria_mind/CHANGES.md` changed: the short operator notice names the new date; `python -m aria_engine.operator_notice` in `aria-api` | The notice passes |
| 9 | After three completed cycles of hers: read them against the baseline; six lines in the programme log | Next package |

Unchanged from Sprint 12 and built into the scripts: the live tree changes only by
`git merge --ff-only --no-overwrite-ignore <tag>`; a rollback is `git reset --keep <previous tag>`;
never `clean`, `stash`, `checkout -f` or `reset --hard` there; never the test suite in the live tree;
no compose or make command from a clone; a fresh dump before every deploy and no `pg_dump` running at
a restart; `aria-api` before `aria-engine`; no deploy from 17:30 to 19:00 UTC; nothing is pushed.
With Aria running, at most two deploys a day; a second package that is ready waits on the
integration branch and ships with the next one.

**The record.** For each ticket: the card, the commit message (why, what, "For Aria", clean-up rule,
the six constraints in one line, what the lead checks) and her lines in `aria_mind/CHANGES.md`. The
300-line ticket with before-and-after code is not written: it cost as much as the fix. If Najia wants
that form for a package, say so before it starts.

## 3. Sprint 13 — tickets and memory truth

Code only, Aria running. Cards: [sprint/PKG-13A.md](sprint/PKG-13A.md) to [sprint/PKG-13H.md](sprint/PKG-13H.md);
brief: [sprint/PACKAGE_BRIEF.md](sprint/PACKAGE_BRIEF.md). Order as listed.

| Pkg | Content | Pts | Budget | Review | Model |
|---|---|---|---|---|---|
| 13-A | Signed caller identity (S-220), `runs` table (DA-4), operator action log (C-9), a delegate's transcript readable from her next cycle | 9 | 110 | Security | Top |
| 13-B | Ticket core beside her goals (S-221), sprint table and parent link (B-39); the migration is delivered with a dry run, not run | 10 | 120 | Defects | Top |
| 13-C | Evidence and checks as a service (S-222), proposals are tickets (S-224) | 8 | 96 | — | Top |
| 13-D | Ticket skill beside her tools (S-225), cost per ticket (S-227), three reads that answer wrongly, a reader for the consent queue and the reason a job failed (A-5, A-6) | 10 | 120 | — | Routine |
| 13-F | Retrieval evaluation set (S-165), one embedding path and the cold start found on 12-18 (S-164), data-health row (DA-9) | 8 | 96 | — | Routine |
| 13-G | Search backends and contract tests (S-160), souvenir ingest with an include list (S-159), seeding outcomes (S-163) | 11 | 130 | — | Routine |
| 13-H | Validity on memories (S-155), recall policy and recall log (S-156) | 10 | 120 | — | Top |
| 13-E1 | Executor for what she queues, and the cycle packet (S-226, L-7). After tickets are in use and after her answer to one batched question | 8 | 100 | Defects | Top |
| 13-E2 | Her own schedule (S-272); her share of the allowance is hers to move (S-276) | 7 | 84 | — | Top |
| | **Total** | **81** | **976** | 3 | |

Operator steps of this sprint, each on Najia's yes: (1) the first restore drill: one dump restored
into a scratch database and counted, at a quiet hour; it unlocks every later bulk step (resolution
Z-10). (2) The ticket switch: her goal routes read and write ticket rows; after the drill, with the
dry-run counts shown first. (3) Her review of the 26 waiting proposals and 73 parked goals (B-36),
on the list 13-C delivers.

## 4. Sprint 14 — her tools, one source of truth, dashboard, documents

Code only. A queue in value order: stop anywhere. Cards are written by the lead when Sprint 13 ends,
from what was built (about 30 lines each).

| Pkg | Content | Pts | Budget | Review | Model |
|---|---|---|---|---|---|
| 14-A | Deferred loading of tools and documents (S-271, with S-172, S-238): she carries what she uses and pulls the rest; about 200 tool schemas go with every request today | 9 | 108 | — | Top |
| 14-B | Workspace catalog, search over her files with range reads, write receipts (S-232, S-233, S-234) | 9 | 108 | — | Routine |
| 14-C | Digests for her review jobs (S-235), history of her own files (S-228, Z-30), lessons from ticket events (S-275) | 9 | 108 | — | Routine |
| 14-D | Remember and retract on purpose (S-161), consolidation real or stopped (S-162) | 8 | 96 | — | Routine |
| 14-E | One reader per environment variable, one limits group, router and skill lists written once (S-254, S-257, S-258, S-259) | 11 | 132 | — | Routine |
| 14-F | Agents, jobs and templates read their source (S-255, S-256, S-260) | 11 | 132 | — | Routine |
| 14-G | Model path, code part: proxy config generator (S-251), every catalog key has a reader (S-252), usage rows for the calls that bypass the gateway, the model table as a projection prepared (S-253) | 8 | 96 | — | Routine |
| 14-H | Dashboard, operations: quota and failed jobs (S-183), home (S-184), navigation (S-186), lighter pages (S-192), the control-socket error of the web server found on 12-18 | 12 | 144 | — | Routine |
| 14-I | Dashboard, memory area: search with an item panel and the sources drawer (S-188, S-190), then browse and review queue (S-189); two agents | 18 | 216 | — | Routine |
| 14-J | Dashboard, safety and accessibility: scripts vendored and content escaped (S-193), headers and content policy (C-3), same-origin check (Z-28), accessibility (S-191) | 12 | 144 | Security | Routine |
| 14-K | Documents: map and link guard, operations and architecture split, one skill guide, the S-195 leftovers (S-197, S-199, S-200), then generated reference pages and the data dictionary (S-198, DA-3); two agents | 17 | 204 | — | Routine |
| 14-L | Mind files: which is loaded where, contradictions, with a reverse patch per file (S-201) | 5 | 60 | — | Top |
| 14-M | Versioned schema steps, indexes declared in the ORM, the rest of S-181 (S-207, DA-10), then component inventory and advisory watch (S-213, S-214); two agents | 15 | 180 | Defects (schema) | Top, then routine |
| 14-N | Sentiment without the 4B model (S-241), memory guard and bounded caches (S-245), logging hygiene (S-246) | 10 | 120 | — | Routine |
| 14-O | Adopter items that are files only: quick start, doctor, test safety, cost statement, then templates, version notes, CI, uninstall (U-1, U-2, U-10, U-14, U-7, U-8, U-9, U-12); two agents. **Only if adoption by others is a goal (Z-47)** | 14 | 168 | — | Routine |
| 14-P | Tool-call contract: idempotent repeats (DA-5), undeclared arguments answered with the accepted ones (C-13, A-10), rate limits that hold (C-10) | 9 | 108 | Security | Top |
| | **Total** | **177** | **2,124** | 3 | |

## 5. Sprint 15 — the window: access, secrets, stack

Prepared in clones and rehearsed; applied in one or two maintenance windows with Najia at the
keyboard. Hard gate before the first step that recreates a container, edits `.env` or rotates a key:
her encrypted copy of the secret set (resolution, section 9).

| Pkg | Content | Pts | Budget | Review | Needs from Najia |
|---|---|---|---|---|---|
| 15-A | Owner login and ingress (S-148, C-7, C-8, C-2, C-14, Z-33, S-243, the socket proxy B-21); two agents | 15 | 180 | Security | How she reaches the dashboard, the passphrase, why the October login was reverted (X1, Z-41, Z-42) |
| 15-B | Backups that restore and are encrypted (C-11 with DA-1, DA-2, SM-1, U-17); secret scanning, least privilege, the three S-290 leftovers (C-4, C-15, C-6); database roles, container hardening, secrets management (DA-7, C-12, SM-3 to SM-6, U-15, U-16); three agents. The first rotation (C-5) is done with her | 23 | 276 | Security | Who holds the backup key (Z-45); FileVault (B-17) |
| 15-C | Reproducible images: hashed lock, unused dependencies, base images by digest, security patches, FastAPI current (S-202, S-205, S-204, S-203, S-206); two agents | 17 | 204 | — | The window |
| 15-D | One model path through the proxy (S-210, on 14-G) | 8 | 96 | Defects | The window; her look at the model-table difference |
| 15-E | PostgreSQL and pgvector rehearsed on the restored copy (S-209), Python 3.14 (S-208), VM memory and Postgres settings (S-247); Colima if she says yes (S-215) | 11 | 132 | — | The date (B-90), B-103, B-88 |
| 15-F | Open-source browser service beside the old one (S-212) | 5 | 60 | — | The window |
| 15-G | After the login: work area phase 1 (S-223), a channel to the operator (S-274, A-4); later phases 2 and 3 (S-230, 8 points) | 11 | 132 | — | — |
| 15-H | The brain container's duties, and its Telegram polling found on 12-18 (S-211) | 3 | 36 | — | — |
| 15-I | Host resources: collector, alert rules, stop the 4B model server, unused monitoring code (S-240, S-244, S-242, S-248) | 12 | 144 | — | E-mail as alert channel (B-104); a launchd agent on the host |
| 15-J | Patches she can test in the sandbox (S-273), after S-202 | 8 | 96 | Security | — |
| | **Total** | **113** | **1,356** | 4 | |

## 6. Sprint 16 — privacy, retention, clean-ups

Her decisions come first (resolution, section 6, "Privacy"). Every delete is an operator command with
an export first and her yes, after the restore drill.

| Pkg | Content | Pts | Budget | Review | Needs from Najia |
|---|---|---|---|---|---|
| 16-A | Provenance, sensitivity and owner on memories and sessions; one scope filter (S-175) | 8 | 96 | Security | Classes and what is personal (P1, B-59, B-65, Z-53) |
| 16-B | Private session, forget a session, delete policy per store (S-176, S-177, DA-6) | 12 | 144 | Defects | P2, P3 |
| 16-C | Retention windows, provider data policy, export of what is held about a person (S-178, S-179, DA-8) | 12 | 144 | — | P3, P4; the first purge is hers (B-60) |
| 16-D | Clean-ups: 26.7k duplicate rows (S-154), old paths she no longer uses (S-229), artifact index and archive (S-237), stale rate-limit rows, unmapped columns (B-57) | 11 | 132 | — | Yes per step |
| | **Total** | **43** | **516** | 2 | |

Options, when she wants them (about 40 points): guests (S-180), Gitea review UI (S-231), read-only
MCP server (S-239), the written list of what Aria may do (S-279, Najia writes the first list),
notes-to-self (S-280), platform terms (S-217), the reasoning trial (S-171); user data out of the
public repository (S-149: an operator step in the live tree only, B-13, after her decision on what
is public); and, if adoption by others is a goal (Z-47), the adopter items that change defaults or
mounts (U-3, U-4, U-5, U-6, U-11).

Small items by date (lead, no agent): on 2026-12-26 the allowance numbers are set again from seven
days of rows (B-01, B-02), and Aria is shown the oversized tool results by tool and names the ones to
cap (S-286). After each sprint, one batched question to her and one at 72 hours (A-9).

## 7. Estimate

| | Points | Agent steps | Reviews | Lead steps | Total steps |
|---|---|---|---|---|---|
| Sprint 13 | 81 | 976 | 180 | 110 | about 1,270 |
| Sprint 14 | 177 | 2,124 | 180 | 230 | about 2,530 |
| Sprint 15 | 113 | 1,356 | 240 | 160 | about 1,760 |
| Sprint 16 | 43 | 516 | 120 | 50 | about 690 |
| **All** | **414** | **4,972** | **720** | **550** | **about 6,250** |

- This is about 15 steps per point, against about 120 on 18 December.
- In money: the lead cannot see billing. If a step costs what it cost on 18 December (about US$0.15
  to 0.20, from Najia's figure of US$1,900 and about 9,000 agent steps plus the lead's), the whole is
  about US$950 to 1,250, and Sprint 13 about US$190 to 250. A smaller model on the routine packages
  (about 60% of the steps) lowers it further.
- These are targets, not promises. **13-A is the measurement:** if it ends above 1.5 times its budget,
  or its cost per step is far from the figure above, the lead stops and re-plans before 13-B.

## 8. What Najia decides or does

| When | What |
|---|---|
| Before Sprint 13 | "Go", per package or for the sprint. The model for the agents: her setting, or a name for the routine packages. A quiet hour for the restore drill |
| During Sprint 13 | Yes to the ticket switch after the dry run. The review of 26 proposals and 73 parked goals |
| Before Sprint 14 | Is adoption by others a goal (Z-47): it decides 14-O. A look at the model-table difference in the programme log (S-253) |
| Before Sprint 15 | The encrypted copy of the secret set. The login facts (X1, Z-41, Z-42). One date (B-90). FileVault (B-17), Colima (B-88), VM memory (B-103), e-mail alerts (B-104), the backup key (Z-45), Z-40 (refuse keyed requests from the sandbox) |
| Before Sprint 16 | The privacy decisions (P1 to P5). Yes to each clean-up. What may be public and the first push (B-12, B-14) |

## 9. Start prompt for a new lead session

> You are the lead for Aria (repository `~/aria`, in production on this Mac). Read
> `aria_souvenirs/aria_v3_181226/NEXT_SPRINTS.md` and the last 60 lines of
> `aria_souvenirs/aria_v3_181226/PROGRAMME_LOG.md`, and nothing else before I say which package.
> Cost comes first: follow section 2 of the plan step by step, one package agent at a time, reviews
> only where the table says so, no council, no ticket files. Start package `<id>` when I say go.
