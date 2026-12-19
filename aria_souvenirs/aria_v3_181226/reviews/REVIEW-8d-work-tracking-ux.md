# Review 8d — Work tracking UX (2026-12-18)

Today's four pages (sprint board, proposals, task queue, activities) cannot answer "what did she do, what needs me, what is stuck": a card cannot be opened, no record carries an actor, no ticket carries evidence, a rejection has no reason.
Replace them with one **Work** area. First version: Inbox ("Needs me"), Board, Table, Ticket detail, Activity. Later: Timeline, Reports, Epics/Sprints, Rejected/parked register.
The ticket detail is the centre: acceptance criteria as a checklist with evidence and verifier per item, and one chronological history with the actor, model and requests on every entry.
Drag and drop is a request, the server decides. Done is reached only through verification, leaving On hold is an explicit operator action, and a refused move shows the server's sentence on the card.
Components, all vendored as single files: SortableJS 1.15.7 (15.0 KB gzip, MIT), marked 18.4.2 (19.3 KB, MIT) with DOMPurify 3.5.1 (12.4 KB, MPL-2.0 OR Apache-2.0), Chart.js 4.6.3 (75.0 KB, MIT, already used). Tables, partial updates and the agent-run timeline are written by hand; frappe-gantt 1.4.1 (MIT) is the candidate for the dependency timeline in phase 3.
The design depends on data the API does not record today: who made a write, criteria and evidence, history events, and which session worked on which ticket. Section 8 lists them so the backend ticket can be written.

Method and limits. Read: `base.html`, `sprint_board.html`, `proposals.html`, `task_queue_manager.html`, `engine_chat.html` (panel and tool-card styles), `static/css/*`, `static/js/*`, `src/api/db/models.py`, `routers/goals.py`, `routers/proposals.py`, Review 5, the 13 December souvenir, `SPRINT_11_BOARD.md` and ticket `E12-S122`. Viewed today's screenshots of the sprint board (desktop, phone), proposals (desktop; phone by dimensions only), task queue and cron page. The live dashboard and API were not loaded. Nothing was changed, nothing was installed, no prototype was built, so no interaction in this document has been tested. Library facts were looked up on 2026-12-18 between 14:24 and 14:29 UTC (see Sources). Examples of tickets are invented; no real goal title appears here.

## 1. Jobs to be done

Ranked by how often the operator needs them after days away. "Reader" is someone looking over her shoulder with no context.

| # | Job | Path today | Where it fails |
|---|---|---|---|
| 1 | **What needs me?** Review proposals, answer on-hold tickets, approve high-impact actions, look at failed verifications | Home shows nothing to do. Menu → Intelligence → Proposals; then Menu → Intelligence → Sprint Board → On Hold row | Proposals is one column of up to 50 cards, 19,248 px tall at 1440 px and 1,475 px wide on a 390 px phone. Approve and Reject send only a status and a fixed reviewer name (`proposals.html:127-131`, `ReviewProposal` has no reason field). Counters count only the loaded page (`:111-116`). On Hold showed five cards of 72 in a horizontally scrolling row; titles are cut and a card has no click handler (`goals-common.js:9-29`), so the reason for the hold cannot be read. High-impact approvals have no page at all. |
| 2 | **What did she do while I was away?** | Sprint board archive table; `/activities`; chat session list | The archive has four columns (title, status, priority, date), 15 rows a page, 56 pages. No actor, no summary, no link from a goal to the session, artifact or run that produced it. The 14-day chart was blank in both captures. |
| 3 | **What is stuck?** | On Hold row; cron page | No "blocked by", no "no progress for N cycles", failed cron runs are unstyled text (Review 5, F5). |
| 4 | **Is "done" really done?** | None | The card shows a progress bar at 100%. `Goal` has no criteria or evidence columns (`models.py:101-121`). Dropping a card on Done writes `completed` with no check (`goals.py:538-565`). The operator has to find files by hand in the memory library. |
| 5 | **Who did it, with which model, for how many requests?** | `assigned_to` as small text on a card; `/sessions`; `/model-usage` | The API cannot tell callers apart (ticket E12-S122, option B). Sessions hold `agent_id`, `model`, `total_tokens`, but nothing links a session to a goal. |
| 6 | **Steer**: create, edit, reprioritise, reassign, split, merge, park | Quick Add dialog; drag between rows | After creation nothing can be edited or deleted in the UI. No assignee field, no dependency, no merge. The Queue Manager offers "Purge All" for a different object and was empty. |
| 7 | **Stop the same idea coming back** | None | A rejected proposal keeps no reason and no rule. Duplicates and re-submissions appear as separate cards. |
| 8 | **Plan**: order, dependencies, epics | Sprint selector with two values | No dependency, no epic, no timeline. |
| 9 | **Reader: understand the state in 30 seconds** | Sprint board | Column headers are emoji; priority badges measure 1.09 to 2.56:1 in the light theme and the word "completed" 2.36:1 (computed from the template colours); agents are not named. |
| 10 | **Triage from the phone** | Same pages | Proposals overflow horizontally; the board shows one and a half cards per row; the archive table wraps titles one word per line and loses its date column. |

Dead code found on the way: `renderGoalsPageCard` in `goals-common.js` calls `openEditGoalModal` and `completeGoal`, which are defined nowhere. `/goals` and `/sprint-board` render the same template.

## 2. Information architecture: one Work area

**Navigation.** One top-level entry, **Work**, with a count badge for items that need the operator. It is the "Work" group of the six-group navigation proposed in Review 5 (Home, Chat, Memory, Work, Operations, Settings), so it adds no width. The views are a tab row inside the area, not top-nav items: `Inbox · Board · Table · Activity · More ▾` (Timeline, Reports, Epics, Register). Routes: `/work` (Inbox), `/work/board`, `/work/table`, `/work/activity`, `/work/timeline`, `/work/reports`, `/work/epics`, `/work/register`, `/work/t/<id>`. A ticket also opens as a panel over any view with `?t=<id>`, so the back button closes it and a link can be shared. The header of the area carries the quota figure from Review 5 ticket 2 ("requests today 640 / 1,000") because cost drives decisions here.

**One object.** Proposals, goals and human sprint tickets become one object, the ticket, with a type (`proposal`, `task`, `bug`, `decision`, `epic`) and one state machine:

```
Proposed ──approve (operator)──▶ Ready ──▶ In progress ──▶ In review ──verify──▶ Done
    └──reject (operator, reason)──▶ Rejected          ▲            └──send back (reason)──┘
any open state ──▶ On hold (needs operator; only the operator resumes)
any state ──park (operator, rule)──▶ Parked          Done ──reopen (reason)──▶ In progress
```

`Blocked` is not a state. It is a flag derived from an open "blocked by" link, shown on the card, so a ticket cannot be blocked without naming what blocks it.

| View | Question it answers | Content | Version |
|---|---|---|---|
| **Inbox** (default) | What needs me? What happened since I left? | A digest strip, then four groups: Approvals, Decisions (on hold, with the agent's question), Verification (claimed without evidence, or a check failed), Stuck (blocked longer than a threshold, no progress in three cycles, failed jobs linking to Operations). Two actions per row. Similar proposals are grouped; a re-submission shows the earlier rejection and its reason | 1 |
| **Board** | What is in which state, and who holds it? | Kanban by state, optional swimlanes by agent or epic, WIP figure on In progress | 1 |
| **Table** | Find, sort, edit many | Dense rows over all tickets, server-side filter, sort, pagination; bulk edit | 1 |
| **Ticket detail** | Is it done, who did what, what next? | Section 3 | 1 |
| **Activity** | Who did what? | Feed of history entries across tickets with an actor filter and a day grouping | 1 (plain feed), digest in 2 |
| **Timeline** | When did it run, what depends on what, where did the requests go? | Agent lanes (runs over time with requests) above tickets by epic with dependency arrows | 3 |
| **Reports** | Is the system getting better? | Throughput, cycle time, requests and tokens per ticket, agent and day, false-completion rate, stuck count | 3 (cost per ticket on cards in 2) |
| **Epics / Sprints** | What belongs together? | List with progress; in version 1 an epic is only a field and a filter | 3 |
| **Register** | What was refused and why? | Rejected and parked tickets with reason and rule; in version 1 a saved filter in Table | 2 |

Links out: a ticket created by a scheduled job links to that job in Operations; a failed job in the Stuck group links to the cron page. Cron and health stay in Operations.

Inbox wireframe (desktop; the phone shows the same rows stacked):

```
Work  [Inbox 9] [Board] [Table] [Activity] [More ▾]            requests today 640 / 1,000
Since your last visit (Tue 15 Dec, 3 days): 21 closed, 17 verified, 4 closed without
verification · 2,610 requests · AR 41%  DV 24%  CR 16%  ME 11%  AN 8%   [Open activity]
APPROVALS 5                                                   [Select] [Reject selected…]
  T-1431 proposal  Cache the model list for 10 minutes   AR aria · low risk · 2 similar ▸
                   Rejected before: 2 Dec "No caching before quota display"  [Approve] [Reject…]
DECISIONS 2
  T-1307 on hold 9 d  Needs: restart of the web container  DV devops  [Answer and resume…] [Park…]
VERIFICATION 1
  T-1412 in review    2 of 4 verified · 1 claimed · 1 missing          [Review]
STUCK 1
  T-1425 in progress  no progress in 4 cycles · 14 requests            [Open] [Send back…]
```

## 3. Ticket detail

**Header.** Id (monospace, copy on click), title, type, state chip, priority, assignee agent, reviewer, epic, labels, cost so far (requests, tokens, runs, agents), version and save time. The primary actions shown depend on the state and come from the server (`allowed_transitions`).

**Acceptance criteria.** A checklist where each item has three possible states, each with its own glyph and word: `✔ verified`, `◌ claimed`, `✖ missing or failed`. Each item shows its evidence (artifact link, test result, command output excerpt with a link to the full output) and **who verified it**: an automated check, the operator, or nobody yet (an agent's claim is never a verification). Progress is the count of verified items; the percentage field of today's goals is dropped.

**Next step and hand-off note.** One short text by the last worker: what the next actor has to do. It is what the Inbox shows for a ticket on hold.

**Dependencies.** Blocks, blocked by, discovered from, duplicate of, each with the linked ticket's state.

**History.** One list, newest first, mixing state changes, comments, delegations, tool-run summaries, linked chat sessions, artifacts, verifications and operator decisions. Every entry starts with time and **actor** (monogram, name, role), then model and requests where a model was used. Tool runs and reasoning are collapsed rows reusing the chat styles (`.tool-call-card` with its status badge, `.thinking-panel` with its token count), so a run in a ticket looks like the same run in chat and links to it. Default: the last 20 entries, filter chips (All, Decisions, Comments, Runs, Evidence), "Show older" loads the next page.

**Operator actions.**

| Action | Needs | Effect |
|---|---|---|
| Approve | optional note | Proposed → Ready; note goes to the agent |
| Reject | reason (required) | → Rejected; the dialog states "The agent will read this" and shows the text as it will be sent |
| Send back | reason | In review → In progress, criteria reset to claimed or missing as chosen |
| Verify / reject evidence | per criterion; reason on reject | sets verifier = operator |
| Answer and resume | answer text | On hold → Ready; the only way out of On hold |
| Reassign | agent (never `publisher`) | history entry |
| Split | titles of the parts, which criteria go where | children linked "discovered from" |
| Merge duplicates | choose the ticket that stays | others closed as "duplicate of", histories kept and linked |
| Park with rule | rule text and scope (this ticket, similar titles, a topic) | → Parked; the rule appears in the Register and is given to the orchestrator as "do not re-propose" |
| Reopen | reason | Done → In progress; counted in the false-completion rate |
| Close as is | reason | Done with unverified criteria, recorded as operator override |

**AA+ tickets in the same layout.** Human-written tickets keep their sections; agent tickets use the same ones and empty sections are hidden.

| AA+ field | Place in the ticket |
|---|---|
| Title line, epic, priority, points, phase | header (points and phase as plain fields) |
| Problem, Root Cause, Fix | Description, three collapsible sections, rendered Markdown |
| Constraints | Description, section "Constraints", shown as a list above the criteria because they bound the work |
| Dependencies | dependency list (links, not prose) |
| Verification | acceptance criteria: one criterion per command or check, the command kept as expected evidence |
| Prompt for Agent | hand-off note, collapsed, with a copy button |
| Status line ("implemented, not live") | state plus one criterion "live on the running system" that stays unverified until checked |

Desktop (panel 960 px wide over the board, or full page at `/work/t/T-1412`):

```
┌ Work › Board › T-1412 ──────────────────────────────────────────────────────────── [×] ┐
│ T-1412  Rotate the API key used by the web container                  v7 · saved 14:02 │
│ [task] [◐ In review] [P2]  DV devops → reviewer NJ operator  epic: Key handling  #auth │
│ Cost: 23 requests · 41k tokens · 3 runs · 2 agents        [Approve] [Send back…] [⋯]   │
├───────────────────────────────────────────────────────────┬────────────────────────────┤
│ ACCEPTANCE CRITERIA                       2 of 4 verified │ NEXT STEP                  │
│ ✔ 1 New key is read from the secret file                  │ "Run the smoke test after  │
│     test · tests/unit/test_key.py · 12 passed             │  the restart you approve." │
│     verified by CHECK automated · 13:58                   │  DV devops · 13:59         │
│ ✔ 2 Old key is rejected by the API                        │                            │
│     command · curl … → 401 · [output]                     │ DEPENDENCIES               │
│     verified by NJ operator · 14:01                       │ blocked by  T-1398 ✔ done  │
│ ◌ 3 Rotation is documented                                │ blocks      T-1420 ○ ready │
│     artifact · docs/key-rotation.md · [open]              │ discovered from  T-1377    │
│     claimed by DV devops · [Verify] [Reject evidence…]    │                            │
│ ✖ 4 Container restarted with the new key                  │ DETAILS                    │
│     no evidence · needs operator (restart is yours)       │ created 16 Dec by AR aria  │
├───────────────────────────────────────────────────────────┤ updated 14:02 PST          │
│ DESCRIPTION   Problem · Root cause · Fix · Constraints ▸  │ sessions 3 · artifacts 2   │
├───────────────────────────────────────────────────────────┤ job: work_cycle            │
│ HISTORY  [All] [Decisions] [Comments] [Runs] [Evidence]   │ scope: owner · private     │
│ 14:01  NJ operator  verified criterion 2                  │                            │
│ 13:59  DV devops    In progress → In review               │                            │
│        model m-large · 9 requests · hand-off note ▸       │                            │
│ 13:52  DV devops    ▸ tool run_tests · complete · 41 s    │                            │
│ 13:40  AR aria      delegated criteria 1–3 to devops ▸    │                            │
│ 17 Dec NJ operator  approved · "Do it, without restart"   │                            │
│ 16 Dec AR aria      proposed (discovered from T-1377)     │                            │
│ [Show 14 older]                    [Add a comment…      ] │                            │
└───────────────────────────────────────────────────────────┴────────────────────────────┘
```

Phone (full screen, one column, three tabs, actions fixed at the bottom):

```
┌──────────────────────────────────────┐
│ ‹ Inbox            T-1412          ⋯ │
│ Rotate the API key used by the web   │
│ container                            │
│ ◐ In review · P2 · DV devops         │
│ 23 requests · 2 of 4 verified        │
├──────────────────────────────────────┤
│ [Criteria 4] [History 20] [Details]  │
├──────────────────────────────────────┤
│ ✔ 1 New key is read from the secret  │
│     file                             │
│     test · 12 passed · CHECK 13:58   │
│ ◌ 3 Rotation is documented           │
│     artifact · key-rotation.md       │
│     claimed by DV devops             │
│     [ Verify ]   [ Reject evidence ] │
│ ✖ 4 Container restarted              │
│     no evidence · needs you          │
├──────────────────────────────────────┤
│ Next step: "Run the smoke test after │
│ the restart you approve."            │
├──────────────────────────────────────┤
│ [ Approve ] [ Send back ] [ More ]   │  fixed bar, buttons 48 px high
└──────────────────────────────────────┘
```

## 4. Board and Timeline

```
Work  [Inbox 9] [Board] [Table] [Activity] [More ▾]      requests today 640 / 1,000   ● updated 14:02
[Open + closed 7 d ▾] [Agent: all ▾] [Epic ▾] [Label ▾] [/ search]   Lanes: none|agent|epic   [+ New]
┌ Proposed 25 ──┐┌ Ready 12 ─────┐┌ In progress 2/3┐┌ On hold 63 ───┐┌ In review 4 ──┐┌ Done 7 d · 58┐
│ T-1431   P3   ││ T-1420   P2   ││ T-1425   P1    ││ T-1307  P1 ⏸  ││ T-1412   P2   ││ T-1398 ✔ 4/4 │
│ Cache model   ││ Smoke test    ││ Fix log        ││ Needs: restart││ Rotate API key││ Secret file  │
│ list          ││ after rotation││ rotation       ││ of web        ││ DV devops     ││ DV · 31 req  │
│ AR aria       ││ unassigned    ││ DV devops 2/5  ││ AR aria · 9 d ││ ✔2 ◌1 ✖1      ││              │
│ ⚠ 2 similar   ││ ⛓ T-1412      ││ 14 req · 2 h   ││ [Resume…]  [⋯]││ 23 req        ││ All closed → │
│ [Approve][⋯]  ││           [⋯] ││            [⋯] ││               ││ [Review]  [⋯] ││ Table (828)  │
│ 22 more ▾     ││ 9 more ▾      ││                ││ 30 more ▾     ││               ││ 28 more ▾    │
└───────────────┘└───────────────┘└────────────────┘└───────────────┘└───────────────┘└──────────────┘
```

**What drag and drop may do.**

| Gesture | Result |
|---|---|
| Reorder inside Ready | allowed; sets the order the orchestrator picks from |
| Ready ↔ In progress | allowed for the operator; counts against the WIP figure, which warns (whether it should refuse is question 7) |
| Between agent lanes | reassign, with an Undo toast; `publisher` has no lane |
| Any card → On hold | allowed after a reason is typed in a small dialog |
| In review → In progress | opens "Send back" (reason) |
| Any card → **Done** | never a direct move. The drop opens "Verify and close" with the criteria; the server accepts only if all are verified or the operator chooses "Close as is" with a reason |
| **On hold → anywhere** | not draggable. The card has "Resume…", which asks for the answer |
| Proposed → Ready or Rejected | not by drag; Approve and Reject buttons |
| Done → anywhere | not draggable; "Reopen" in the ticket, with a reason |

**Optimistic update, server decision.** On drop the card moves at once with a dashed border and "saving". The request carries the version the browser holds. On success the card takes the server's version. On refusal (403, 409, 422) the card returns to its origin, shows the server's sentence under the title until dismissed ("Refused: criteria 3 and 4 have no verified evidence"), and a toast offers "Open ticket"; the same sentence is written to an `aria-live="polite"` region. No success message appears before the server answers. The browser never decides whether a transition is allowed; it only hides gestures the server has listed as unavailable.

**Keyboard.** Columns are lists, cards are list items with one tab stop per column and arrow keys inside. `Enter` opens the ticket, `M` opens "Move to…" (the allowed transitions), `A` assign, `X` select, `Shift+X` select a range, `/` filter, `g i`, `g b`, `g t`, `g a` change view, `?` shows the keys, `Esc` closes the panel. Every card also has a visible `⋯` button with the same "Move to…" menu, which is the single-pointer alternative to dragging required by WCAG 2.5.7.

**Bulk actions** (Table, and Board with selection): move, assign, label, set epic, reject with one reason, park with one rule, merge as duplicates. The answer is per ticket: "18 moved, 2 refused", with the refused ones listed with their reasons.

**Saved filters.** Built in: Needs me; Open + closed in the last 7 days (default); To verify; Per agent; Stuck over three cycles; Rejected and parked. Her own filters are stored on the server so laptop and phone share them. The filter is always in the URL.

**States.** Empty: "Nothing needs you. Checked 14:02, next work cycle 14:15." Loading: column counts first (cheap call), then skeleton cards. Error: keep the last data, banner "Showing data from 14:02. Refresh failed: <reason>. Retry". Quota used up: banner "No model requests left today; agents resume at 00:00 UTC", so an empty In progress column is explained.

**Live updates.** Today the board refetches every column every 30 s and rebuilds all cards (`sprint_board.html:471-474`; 83 KB per call in Review 5). Work cycles run every 15 minutes, so most polls find nothing. Version 1: a change-feed call every 30 s while the tab is visible, 120 s after ten idle minutes, none while hidden; it sends the last cursor and gets `304` or a short list of changed ticket ids, versions and new counts, and only those cards are re-rendered. A changed card flashes its border once; a card the operator is dragging or editing is not touched and gets a "changed by DV devops, reload" note instead. Phase 3: the same events over server-sent events with one stream per tab, falling back to the polling. One stream only, because without HTTP/2 a browser keeps at most six connections open per domain (MDN) and the API container is near its memory limit. Whether the Flask proxy can pass a stream through unbuffered is a backend question.

**Performance with 1,400+ tickets.** The default filter returns open tickets plus those closed in the last 7 days. Each column renders its first 30 cards and a "more" button; the header count is the true total. Done shows 7 days and links to the Table for the rest. The Table is paginated on the server (50 rows) with server-side sort and filter, so no virtual scrolling is needed. List payloads never contain descriptions.

Timeline (phase 3), desktop:

```
Timeline  [Day|Week|Month]  ‹ Thu 17 Dec ›                         limit 1,000 requests per day
AGENT RUNS (bar = one run, figure = requests)
              00     03     06     09     12     15     18     21
AR aria       ▮2 ▮3 ▮2 ▮4 ▮3 ▮2 ▮5 ▮3 ▮4 ▮2 ▮3 ░░░░░░░░░░░░░░░░   512
DV devops        ▮▮9        ▮6          ▮▮14    ░░░░░░░░░░░░░░░░   188
AN analyst                  ▮▮11                ░░░░░░░░░░░░░░░░    64
CR creator                      ▮8        ▮7    ░░░░░░░░░░░░░░░░   141
ME memory     ▮3        ▮3        ▮3        ▮3  ░░░░░░░░░░░░░░░░    95
PB publisher                                    ·  no run           0   isolated: runs only
requests      ▁▂▂▃▃▄▅▆▇█ limit reached 15:40    ░░ no model calls until 00:00 UTC
TICKETS BY EPIC                    Mon 14    Tue 15    Wed 16    Thu 17    Fri 18
▾ Key handling  3 of 5             ════════════════════════════════════
    T-1377 Audit key use      ✔    ████████
    T-1398 Secret file        ✔              ████████──┐
    T-1412 Rotate API key     ◐                        └▶████████▒▒▒
    T-1420 Smoke test         ○                                    └▶┄┄┄┄  blocked by T-1412
```

A run bar is a button: focus or click shows agent, job, ticket, model, requests, duration, result, and links to the session. Bars are read-only; dates are facts here, not plans, so nothing on the timeline is draggable in the first timeline version.

## 5. CRUD completeness

C create, R read, U update, D delete. "—" means no access. The isolated `publisher` holds no ticket tool and has no access to any object.

| Object | Operator | Orchestrator `aria` | Specialists (`devops`, `analyst`, `creator`, `memory`) | Automated check | Reason required / history |
|---|---|---|---|---|---|
| Ticket | C R U D (delete = archive, restorable) | C as Proposed only; R; U next step, hand-off, assignee among specialists, state along allowed transitions | R; U state In progress → In review and hand-off on tickets assigned to them; C a child as Proposed ("discovered from") | R | Reason for reject, send back, park, reopen, close as is, delete. Every change writes a history entry |
| Criterion | C R U D | C and U until the ticket is approved; afterwards a change is a request the operator accepts | R; attach evidence; mark "claimed" | set verified or failed from a check | Text changes after approval and every verification write history. Only operator and automated check can set "verified" |
| Comment | C R; U and D own (leaves "edited" or "removed" marker) | C R | C R | C (check output) | Agents cannot edit or delete comments |
| Link / dependency | C R U D | C R; D own links with a reason | C "discovered from" only; R | — | Add and remove write history |
| Epic / sprint | C R U D | R; propose one as a Proposed ticket of type epic | R | — | Closing an epic writes history |
| Label | C R U D | R; apply existing labels | R; apply existing labels | — | Agents do not create labels (the memory store has 111 categories for want of this rule) |
| Saved view | C R U D | — | — | — | none |
| Operator decision (approve, reject, park rule, answer) | C R | R (so the reason is read) | R on assigned tickets | — | Never edited; a change of mind is a new decision |
| History entry | R | R | R on assigned tickets | — | Append-only for everyone, including the operator |

## 6. Front-end components without a build step

All figures from lookups on 2026-12-18 (npm registry for version, date, licence, dependencies; the dist file fetched from jsDelivr and measured as raw bytes and `gzip -9`; GitHub Atom feeds for the last commit and release, because the GitHub REST API answered "rate limit exceeded"). "ARIA in file" means the dist file contains `aria-*` attributes; it is a text search, not a test. Touch and accessibility were not tested in a browser.

**Drag and drop for the board**

| Library | Version, date | Licence | Dist file: raw / gzip | Touch | Accessibility | Activity | No bundler |
|---|---|---|---|---|---|---|---|
| SortableJS | 1.15.7, 2026-02-11 | MIT | `Sortable.min.js` 45.5 / 15.0 KB, no dependencies | yes (README; touch and pointer handlers in file) | no keyboard dragging, no ARIA in file | last commit 2026-03-24; previous release 2024-11-28 | yes, UMD |
| dragula | 3.7.3, 2020-09-29 | MIT | 14.0 / 5.0 KB | handlers in file | none | last release 2020, last commit 2024-03-16 | yes |
| @shopify/draggable | 1.2.1, 2025-10-22 | MIT | `build/umd/index.min.js` 86.9 / 16.5 KB | handlers in file | `aria-live` announcements in file | last commit 2025-10-22 | yes, UMD |
| @atlaskit/pragmatic-drag-and-drop | 4.0.1, 2026-12-11 | Apache-2.0 | no UMD or minified file in the package; three runtime dependencies | n/a | n/a | commit today | **no** |
| interactjs | 1.10.29, 2026-11-22 | MIT | 99.3 / 29.3 KB | not checked | not checked | previous release 2026-08-01 | yes |
| Native HTML drag and drop (today, about 45 lines) | – | – | 0 | caniuse: iOS Safari from 15, Chrome for Android yes, Firefox for Android and Samsung Internet no | none | – | – |

Recommendation: **SortableJS 1.15.7**, for reordering inside a column, moving between lists, scrolling while dragging and a veto hook before a drop. No library covers the keyboard or the single-pointer alternative, so the "Move to…" menu and key handling are ours (about 120 lines) and are the complete way to operate the board; dragging is the shortcut. On the phone dragging is switched off. If in-column ordering is dropped from the design, the native API plus the menu is enough and no library is needed.

**Timeline**

| Library | Version, date | Licence | Dist file: raw / gzip | Touch | Accessibility | Notes |
|---|---|---|---|---|---|---|
| frappe-gantt, classic | 1.4.1, 2026-12-17 | MIT | JS 49.4 / 14.4 KB, CSS 6.8 / 1.8 KB, no dependencies | handlers in file | no ARIA in file | SVG, one bar per row, dependency arrows, `readonly` option, UMD |
| frappe-gantt, `timeline` entry | same package | MIT | JS 66.8 / 21.6 KB, CSS 24.1 / 4.7 KB | README: "Drags work with a mouse or pen; a finger scrolls" | ARIA attributes and key handlers in file; README: Enter or Space selects a row | HTML rows with groups, arrows, only rows near the screen are drawn, colours through CSS variables. **Added in 1.3.0 on 2026-12-12**, three releases in six days |
| vis-timeline | 8.6.0, 2026-12-06 | Apache-2.0 OR MIT | standalone JS 554.8 / 158.0 KB, CSS 19.8 / 3.6 KB | handlers in file | key handlers, no ARIA in file | Groups with many items per row (fits agent lanes). Same vendor as vis-network but the standalone builds share no code; the smaller `esnext` build (257.0 / 62.9 KB) needs nine peer packages loaded separately. Commit today |
| Mermaid gantt | 13.0.0, 2026-12-16 | MIT | `mermaid.min.js` 2,661.9 / 936.7 KB | – | – | read-only picture; size rules it out |
| dhtmlx-gantt (Community Edition) | 10.1.2, 2026-12-18 | MIT (LICENSE.md; auto-scheduling, critical path and resources are PRO per README) | JS 1,128.2 / 278.4 KB, CSS 208.8 / 64.5 KB | not checked | not checked | plain script tag works; the CSS fetches fonts from `fonts.gstatic.com`, against self-hosting |
| Bryntum Gantt | `@bryntum/gantt` 8.0.1 is a deprecated placeholder; `@bryntum/gantt-community` 8.0.3 | MIT on the registry for the community package; the placeholder also names `-core` and `-enterprise` editions, not looked up | 9.3 MB unpacked, depends on four other `@bryntum` packages | – | – | not a single file; not evaluated further |
| jsgantt-improved | 3.0.0, 2026-04-13 | ISC | JS 239.9 / 47.7 KB (not minified), CSS 18.9 / 4.4 KB | not checked | not checked | previous release 2023-10; last commit 2026-04-14 |
| Hand-written CSS grid | – | – | 0 | native scrolling | ours to build: bars are buttons | about 150 lines for the agent lanes |

Recommendation: **write the agent lanes ourselves.** They are bars positioned on a grid from two timestamps, many per row, read-only; Gantt libraries draw one bar per row and vis-timeline costs 158 KB gzip for it. For tickets with dependency arrows use **frappe-gantt 1.4.1** read-only, pinned. Its `timeline` entry fits best (groups per epic, rows drawn on demand, keyboard) but is one week old: decide at phase 3 between it and the classic build, and keep the fallback of an indented list with "blocked by" text, which the phone uses anyway.

**Tables**

| Option | Version, date | Licence | raw / gzip | Notes |
|---|---|---|---|---|
| Plain HTML table, server-side sort, filter, pages | – | – | 0 | `pagination.js` exists; header buttons with `aria-sort` and bulk checkboxes are 60 to 80 lines |
| tablesort | 5.8.0, 2026-12-12 | MIT | 3.2 / 1.4 KB | sets `aria-sort`; sorts only the rows on the page |
| Tabulator | 6.7.1, 2026-10-22 | MIT | JS 455.5 / 103.6 KB, CSS 28.4 / 3.9 KB | ARIA roles, key and touch handlers in file; its row virtualisation is not needed with server pages |
| Grid.js | 6.2.0, 2024-03-03 | MIT | JS 53.2 / 16.6 KB, CSS 7.8 / 2.5 KB | depends on preact; no release since March 2024 |
| simple-datatables | 10.4.0, 2026-11-22 | LGPL-3.0 | 105.4 / 27.6 KB | licence and size |
| list.js | 2.3.1, 2021-01-17 | MIT | – | no release since 2021 |

Recommendation: **no library.** With 1,400 rows and filters that must cover all of them, sorting and filtering belong on the server; a client-side grid would sort one page.

**Markdown and sanitising** (ticket text written by a model is untrusted input)

| Library | Version, date | Licence | raw / gzip | Notes |
|---|---|---|---|---|
| marked | 18.4.2, 2026-12-15 | MIT | `lib/marked.umd.js` 62.9 / 19.3 KB, no dependencies | README: "Marked does not sanitize the output HTML" and recommends DOMPurify. Already used in chat, loaded unpinned from jsDelivr |
| DOMPurify | 3.5.1, 2026-12-02 | MPL-2.0 OR Apache-2.0 | `dist/purify.min.js` 31.3 / 12.4 KB | three releases in the last five weeks, so the vendored copy needs an update routine |
| markdown-it | 15.1.0, 2026-12-15 | MIT | 103.1 / 41.2 KB | twice the size; no reason to change parser |
| Browser `setHTML()` (Sanitizer API) | – | – | 0 | MDN: "Limited availability… not Baseline"; cannot replace DOMPurify yet |

Recommendation: **marked + DOMPurify**, behind one helper `renderMarkdown(text)` in `aria-common.js` that every page uses (it also closes Review 5 finding 19 in chat). Configuration for tickets: HTML profile only, no `img`, `form`, `iframe`, `style`; links get `rel="noopener noreferrer"` and open in a new tab; artifact paths are rendered as links to the artifact viewer, not as remote URLs. Removing images matters because a remote image in ticket text would make the operator's browser call a host chosen by the model.

**Partial page updates**

| Option | Version, date | Licence | raw / gzip | Notes |
|---|---|---|---|---|
| Plain `fetch` and template strings (today) | – | – | 0 | `ariaFetch` (CSRF), `safeHTML`, `escapeHtml`, `fetchAriaData`, `showErrorState` exist |
| htmx | 2.0.11, 2026-09-22 (`latest`); 4.0.2, 2026-11-18 (`next`) | 0BSD | 52.2 / 16.9 KB; 37.5 / 13.4 KB | htmx.org: 4.0 is released but not tagged latest, so 2.x users are not upgraded by accident. htmx expects HTML fragments from the server; the Aria API returns JSON, so fragment routes would have to be added. SSE extension `htmx-ext-sse` 2.2.4 (2025-10-18), 2.9 / 1.1 KB, for the 2.x line |
| Alpine.js | 3.17.6, 2026-12-01 | MIT | 56.0 / 19.9 KB | the standard build contains a `Function` constructor, which a strict Content-Security-Policy would block; a separate `@alpinejs/csp` build exists (3.17.6) |
| idiomorph | 0.8.0, 2026-09-05 | 0BSD | 10.6 / 3.8 KB | DOM morphing; only useful if whole columns were re-rendered |

Recommendation: **plain `fetch`.** One small module (`work-store.js`, about 150 lines) keeps tickets by id, applies the change feed, re-renders one card by `data-id`, and owns `transition()` with the optimistic step and the refusal path. htmx would change how every endpoint answers and is between two major versions; revisit when 4.x is the `latest` tag.

**Charts.** Chart.js 4.6.3 (2026-12-06, MIT, `chart.umd.min.js` 222.3 / 75.0 KB). 17 templates load it from jsDelivr under three different specifiers (`chart.js`, `chart.js@4`, `chart.js@4.4.1`); vendor one pinned file. uPlot 1.6.32 (MIT, 51.1 / 22.0 KB) is smaller but has had no release since 2025-03-14 and would be a second chart API. The small cost bars on cards are inline SVG, about 20 lines, no library.

**When "write 150 lines ourselves" is the better answer:** the table, the partial updates, the keyboard and menu layer of the board, the agent lanes, the cost bars. A library is justified where the problem is hard and security-relevant (sanitising), has many browser quirks (pointer and touch dragging), or is already in use (Markdown, charts).

**Weight.** New for version 1: SortableJS 15.0 + marked 19.3 + DOMPurify 12.4 = 46.7 KB gzip on Work pages. For comparison, the vendored `vis-network.min.js` (10.0.2 of 2025-09-15; latest is 10.1.7) is 644.5 KB raw, 150.1 KB gzip, and Review 5 found it loaded on five pages.

**Vendoring.** `static/vendor/<name>-<version>.min.js`, one manifest file with source URL, version, licence, date and SHA-384 per file, licence texts kept beside them, a test that compares the files with the manifest. Hashes of today's files, to be recomputed from the downloaded bytes when vendoring (the hash printed in the htmx 4.0.2 README did not match the file jsDelivr served today, which is why a copied hash is not enough):

```
sortablejs@1.15.7/Sortable.min.js      sha384-DgmC6Xe2bSN2WjTDXzWYbUbxyhNP+NNkGDR/g78pCXV7E7rcVTGxVg0uIVCUUcBc
marked@18.4.2/lib/marked.umd.js        sha384-QvXNYvhpa+lukFijvdYPjJP+Qm5GmSdn1bMcP3nmWpGuIacZRn49EQA41RxKqYFT
dompurify@3.5.1/dist/purify.min.js     sha384-0wW2WsM7JTc/TTsxe+kNSzU+dvZH64ADzDeTAofsegjyZ0zHFqR13c2PNlRYidAV
chart.js@4.6.3/dist/chart.umd.min.js   sha384-15+MaZPOQzB6LgzespevqKOM2SRE6r5627BhWsFOtm0OQQS0adbw35Gsmt3mxPVE
```

**Visual language.** Use the existing tokens and classes: `--bg-secondary` for columns, `--bg-elevated` for cards, `--radius-md`, `--space-*`, `--font-mono` for ids, `.btn`, `.badge`, `.empty-state`, `.table-container`, and the native `<dialog>` used by the memory library. The Work templates contain no colour literals: `sprint_board.html` has 8 hex colours and `proposals.html` 11, which is where the light-theme failures come from. The new tokens are in section 7.

## 7. Accessibility and phone

- **Dragging is never the only way.** Menu and keys as in section 4 (WCAG 2.2 SC 2.5.7). With `prefers-reduced-motion`, cards move without animation.
- **Detail panel focus.** Desktop: a non-modal side panel so the board stays usable; focus goes to the ticket title (`h2`, `tabindex="-1"`); `Esc` closes and returns focus to the card that opened it. Phone: `<dialog>` with `showModal()`, full screen, background inert, same return of focus. Reason dialogs focus the text field; `Enter` adds a line, `Ctrl/Cmd+Enter` submits; the submit button is disabled until a reason is typed and says what will happen ("Reject and tell aria").
- **Announcements.** One `aria-live="polite"` region per view for results of actions and for live changes, at most one sentence per update cycle.
- **Text contrast.** Minimum 4.5:1 for all text including chips (SC 1.4.3), 3:1 for borders and glyphs that carry meaning (SC 1.4.11). Use `--text-secondary`, not `--text-muted`, for metadata: `--text-muted` measures 3.41 to 3.85:1 on the dark surfaces. Primary buttons: white on `#6366f1` is 4.47:1; use `#4f46e5` (6.29:1). Destructive buttons: white on `#ef4444` is 3.76:1; use `#b91c1c` (6.47:1).
- **State chips: glyph + word + colour**, never colour alone (SC 1.4.1). Ratios computed for text on chip background; dark backgrounds are the tint at 16% over `--bg-elevated`.

| State | Glyph | Light: text on background | Ratio | Dark: text on background | Ratio |
|---|---|---|---|---|---|
| Proposed | ◇ | `#5b21b6` on `#ede9fe` | 7.57 | `#c4b5fd` on `#30294e` | 7.33 |
| Ready | ○ | `#334155` on `#e2e8f0` | 8.40 | `#cbd5e1` on `#2a2d3d` | 9.18 |
| In progress | ▶ | `#1e40af` on `#dbeafe` | 7.15 | `#93c5fd` on `#232f4e` | 7.33 |
| In review | ◐ | `#92400e` on `#fef3c7` | 6.37 | `#fcd34d` on `#413328` | 8.42 |
| On hold (needs operator) | ⏸ | `#9a3412` on `#ffedd5` | 6.38 | `#fdba74` on `#422c2a` | 7.66 |
| Blocked flag / failed | ✖ | `#991b1b` on `#fee2e2` | 6.80 | `#fca5a5` on `#402532` | 7.24 |
| Done, verified | ✔ | `#166534` on `#dcfce7` | 6.49 | `#86efac` on `#1f3a36` | 8.71 |
| Rejected / Parked | ⊘ | `#475569` on `#f1f5f9` | 6.92 | `#94a3b8` on `#2a2d3d` | 5.31 |

  For comparison, today's light theme: P3 badge 1.09, P2 1.59, "completed" 2.36, proposal "approved" badge 1.47, "medium risk" 1.39.
- **Agents: monogram + name, colour third.** Each actor is a two-letter chip followed by the name in normal text; the colour is a 3 px edge and the chip fill. Ratios are colour against the page surface (light `#ffffff`, dark `#14141c`); white text on the light fills and `#0d0d12` text on the dark fills are all above 5:1.

| Actor | Chip | Light | Ratio | Dark | Ratio |
|---|---|---|---|---|---|
| aria (orchestrator) | AR | `#0072B2` | 5.19 | `#56B4E9` | 7.94 |
| devops | DV | `#B34A00` | 5.39 | `#F0915A` | 7.76 |
| analyst | AN | `#007A5A` | 5.34 | `#3CC9A0` | 8.77 |
| creator | CR | `#A6427A` | 5.70 | `#E79BC4` | 8.62 |
| memory | ME | `#6B4FBB` | 6.07 | `#B8A6F5` | 8.56 |
| publisher | PB | `#8A6A00` | 5.07 | `#E6C229` | 10.56 |
| operator | NJ | `#0f172a` | 17.85 | `#f8fafc` | 17.51 |
| automated check | CHECK | `#475569` | 7.58 | `#94a3b8` | 7.14 |

  The hues follow the Okabe-Ito set loosely and were not run through a colour-vision simulation; that is why the monogram and the name carry the identity and the colour only helps scanning.
- **Tap targets.** 44 × 44 px for every action on the phone, including the `⋯` button and checkboxes (the WCAG 2.2 AA minimum is 24 × 24, SC 2.5.8; 44 is the size Review 5 measured against). The action bar is fixed at the bottom with at most three buttons; the rest is under "More".
- **Times.** `<time datetime>` with local time and a zone label; relative time in lists, absolute on focus.
- **What the phone drops.** Dragging (menu only). Swimlanes. The board becomes one column at a time behind a state selector with counts, cards full width. The Table becomes a two-line list. The Timeline becomes a list by week ("This week", "Last week") with one line per agent and day ("DV devops: 6 runs, 42 requests") and tickets listed with "blocked by" text. Reports show three figures and one chart. Bulk actions stay in the Inbox only. Nothing scrolls horizontally.

## 8. What the API must expose

Capabilities, not a specification. Sizes are targets for the response body before compression unless stated.

1. **Actor on every write**: agent id, session id and model for agents, "operator" for the dashboard, "check" for automated verification, taken from credentials and not from the request body. Without it no view can show who did what.
2. **Ticket list** with filters (state, type, agent, epic, label, priority, text, updated since, closed since, needs operator, has unverified criteria), sort, cursor pages of 50, and a card-sized row: id, title, type, state, priority, agent, flags, criteria counts, requests, updated time, version. At most 400 bytes per ticket; never the description. Hard limit 200 rows per call.
3. **Counts per state** for the same filter, without the page limit, plus the "needs operator" total for the navigation badge. Under 1 KB, cheap enough for every page load.
4. **Board payload**: default filter, at most 30 cards per column plus true counts, `ETag`. Under 100 KB raw, 25 KB gzip (today's call is 83 KB for about 85 cards).
5. **Ticket detail**: header, sections as Markdown source, criteria with evidence and verifier, links, `allowed_transitions` and, for each transition not allowed, the reason in one sentence, cost roll-up, version. Under 30 KB without history.
6. **History pages**: 20 entries per call by cursor, filter by kind; tool runs as summaries (name, status, duration, 200-character excerpt, link to the session message). Under 20 KB per page.
7. **Transitions endpoint**: target state, reason where required, expected version. Answers with the new card, or a refusal with a stable code, the sentence shown to the operator and to the agent, and what is missing (criterion ids). Version conflict returns the current card.
8. **Operator decisions**: approve, reject, send back, answer and resume, park with rule, reopen, close as is. Stored as history, readable by the agent through its ticket tool, and the active rules are part of the orchestrator's work-cycle context.
9. **Criteria and evidence**: create, edit, reorder; attach evidence (artifact path checked on disk as E12-S122 does, test result, command output up to 4 KB with a link to the full text); verify or reject with verifier type.
10. **Links**: blocks, blocked by, discovered from, duplicate of; ticket to sessions, artifacts and cron job.
11. **Similar tickets** for a proposal, including rejected and parked ones with their reason, computed on the server.
12. **Bulk operations**: up to 200 ids, one operation and reason, a result per id.
13. **Activity feed**: entries across tickets by cursor with actor, kind and time filters, 50 per page under 25 KB; a digest since the operator's last visit (counts per agent and outcome, requests) under 3 KB; the last-visit time stored on the server.
14. **Change feed**: "what changed since cursor X" returning ids, versions and counts, `304` through `ETag`/`If-None-Match` when nothing changed, typically under 2 KB. Later the same events as `text/event-stream` with event ids for `Last-Event-ID` and a heartbeat.
15. **Cost roll-ups**: requests, tokens and duration per ticket, agent and day, attributed by tagging each session or run with a ticket id; today's quota (used, limit, reset time). Under 10 KB per report call.
16. **Report figures**: throughput, cycle time, stuck count, and the false-completion rate, defined as tickets reopened after Done plus tickets closed "as is", divided by tickets closed in the period.
17. **Saved views**: create, list, update, delete; under 1 KB each.
18. **Epics and sprints**: list with counts per state.
19. **Rules**: no GET writes anything; text is returned as source and length-limited on the server; every list call accepts a limit.

## 9. Migration of the UI

| Today | Becomes | Old URL |
|---|---|---|
| `/sprint-board`, `/goals` board rows | `/work/board` | 301 to `/work/board` |
| Archived goals table | `/work/table?state=closed` | – |
| Goal activity chart | `/work/reports` (dropped from the board in version 1) | – |
| Quick Add dialog | "New ticket" with type, assignee and criteria | – |
| `/proposals` waiting | Inbox, group Approvals | 301 to `/work?group=approvals` |
| `/proposals` approved, rejected, implemented | Table filter, later the Register | same redirect with the filter |
| `/task-queue`, `/queue-manager` | delegated runs appear as history entries of their ticket; purge tools move to Operations if the queue is still written to (it was empty today) | 301 once that is decided |
| `/activities` | `/work/activity` | 301 |
| `/heartbeat`, `/operations/cron/` | stay in Operations, linked from tickets and from the Stuck group | – |
| Menu items Sprint Board, Proposals, Task Queue | one item, Work | – |

Delete after the redirects: `sprint_board.html`, `proposals.html`, `goals-common.js` (half of it is dead), the inline styles of both templates, and `task_queue_manager.html` once its fate is decided.

**Phase 1, one sprint, on today's data.** The Work shell and navigation entry with the count. Inbox built from waiting proposals, on-hold goals and failed jobs, with a required reason on Reject. Ticket detail, read-mostly: title, description as sanitised Markdown, state, assignee, tags, dates; checklist lines in the description shown as criteria without evidence, labelled "not verified". Board on the existing board call with the new columns (backlog and todo → Ready, doing → In progress, on hold, done; Proposed from the proposals call), cards that open, the "Move to…" menu, SortableJS, the refusal path (the API already puts a sentence in `detail` when it refuses, for example for an agent resuming an on-hold goal), and "Close" replaced by a dialog that lists unticked items. Table over the existing archive call. Conditional polling. Vendored SortableJS, marked, DOMPurify, Chart.js. Phone layout for Inbox and ticket. Backend needed for this slice: actor recorded on goal and proposal writes, a review note on proposals, an append-only history table written from now on, an "updated since" filter with `ETag`.

**Phase 2.** Criteria, evidence and verification in the schema; In review column; Done enforced on the server; proposals merged into tickets; similar-ticket hints, merge, park rules and the Register; Activity digest; bulk actions; saved views; requests per ticket on cards.

**Phase 3.** Timeline (agent lanes by hand, dependencies with frappe-gantt), Reports, Epics and Sprints, server-sent events, import of human AA+ tickets if wanted.

## 10. Risks and open questions

Risks
- The first slice shows actors and history only from the day they are recorded. The 1,401 existing goals have none; the UI must say "not recorded before <date>" instead of showing a blank.
- The 828 completed goals have no evidence. Showing them as "Done, verified" would repeat the false-completion problem; they need a separate label ("closed, legacy").
- Hiding a button is not a control. The API key is present in every page (Review 5, F20), so every operator-only rule must be enforced by the server.
- Merging proposals into tickets changes what the agent's proposal tool writes; the old page must keep working until then.
- Cost attribution: a work cycle may touch several tickets in one session. A rule is needed (one ticket per run, or split by tool call), otherwise per-ticket cost is a guess.
- Live updates add calls to an API container near its memory limit; the change feed must be cheaper than today's 83 KB poll before it replaces it.
- The frappe-gantt `timeline` entry is one week old; SortableJS had one release in two years; DOMPurify ships often and a stale vendored copy is a security gap.
- Model-written text can be long and repetitive; history without collapsing would bury operator decisions.
- Nothing here was prototyped; the wireframes fit 1440 px and 390 px on paper only.

Questions for Najia
1. Should agents look like people (avatar, first name) or like roles (two-letter chip and role name)? This report assumes chips.
2. Should your own sprint tickets (the AA+ files) live in the same board as the agents' tickets, as a type with its own saved view, or stay as files?
3. How much history do you want by default: the last 20 entries with runs collapsed, or decisions and state changes only?
4. When something needs you: the badge in the dashboard only, a daily digest message, or an immediate message for high-impact approvals? Through which channel?
5. May a ticket be closed with unverified criteria if you give a reason ("close as is"), or never?
6. What should a "do not re-propose" rule cover: this ticket, similar titles, or a whole topic? Who decides that a new proposal matches a rule: the server by similarity, or you in the Inbox?
7. Do you want a WIP limit for In progress (for example 3), and should the server refuse above it or only warn?
8. The 25 waiting proposals and the 48 proposal files never imported: review them one by one in the new Inbox, or archive everything older than a date?
9. Should the 828 completed goals be relabelled "closed, legacy" as proposed above?
10. Is requests the right cost unit, or tokens as well? Do you want a budget per ticket ("pause and ask after 40 requests without a verified criterion")?
11. Is the task queue still used by anything? It was empty today.
12. Should tickets carry the scope and visibility chips proposed for Memory in Review 5, with a mode that hides private titles when someone reads over your shoulder?
13. Which phone and browser do you use (Review 5, question 1)? It decides whether any touch dragging is worth building.

## Sources

All accessed 2026-12-18 (14:24 to 14:29 UTC).

- npm registry, version, publish date, licence, dependencies, dist-tags: `https://registry.npmjs.org/<pkg>` for sortablejs, dragula, @shopify/draggable, @atlaskit/pragmatic-drag-and-drop, interactjs, frappe-gantt, vis-timeline, vis-network, mermaid, dhtmlx-gantt, jsgantt-improved, @bryntum/gantt, tabulator-tables, gridjs, simple-datatables, tablesort, list.js, marked, dompurify, markdown-it, htmx.org, htmx-ext-sse, alpinejs, idiomorph, chart.js, uplot; `https://registry.npmjs.org/@bryntum/gantt-community/latest`; `https://registry.npmjs.org/@alpinejs%2fcsp/latest`.
- File lists per package: `https://data.jsdelivr.com/v1/packages/npm/<pkg>@<version>?structure=flat` (also for frappe-gantt 1.2.2 and 1.3.0, to see that the `timeline` files first appear in 1.3.0).
- Dist files measured (raw bytes, `gzip -9`, SHA-384), all under `https://cdn.jsdelivr.net/npm/`: `sortablejs@1.15.7/Sortable.min.js`; `dragula@3.7.3/dist/dragula.min.js`; `@shopify/draggable@1.2.1/build/umd/index.min.js`; `interactjs@1.10.29/dist/interact.min.js`; `frappe-gantt@1.4.1/dist/frappe-gantt.umd.js`, `frappe-gantt.css`, `frappe-gantt-timeline.umd.js`, `frappe-gantt-timeline.css`; `vis-timeline@8.6.0/standalone/umd/vis-timeline-graph2d.min.js`, `esnext/umd/vis-timeline-graph2d.min.js`, `styles/vis-timeline-graph2d.min.css`; `vis-network@10.1.7/standalone/umd/vis-network.min.js`; `mermaid@13.0.0/dist/mermaid.min.js`; `dhtmlx-gantt@10.1.2/codebase/dhtmlxgantt.js`, `dhtmlxgantt.css`; `jsgantt-improved@3.0.0/dist/jsgantt.js`, `jsgantt.css`; `tabulator-tables@6.7.1/dist/js/tabulator.min.js`, `dist/css/tabulator.min.css`; `gridjs@6.2.0/dist/gridjs.umd.js`, `dist/theme/mermaid.min.css`; `simple-datatables@10.4.0/dist/umd/simple-datatables.js`; `tablesort@5.8.0/dist/tablesort.min.js`; `marked@18.4.2/lib/marked.umd.js`; `dompurify@3.5.1/dist/purify.min.js`; `markdown-it@15.1.0/dist/browser/markdown-it.umd.min.js`; `htmx.org@2.0.11/dist/htmx.min.js`; `htmx.org@4.0.2/dist/htmx.min.js`; `htmx-ext-sse@2.2.4/dist/sse.min.js`; `alpinejs@3.17.6/dist/cdn.min.js`; `idiomorph@0.8.0/dist/idiomorph.min.js`; `chart.js@4.6.3/dist/chart.umd.min.js`; `uplot@1.6.32/dist/uPlot.iife.min.js`.
- READMEs and licence files read from the same CDN: `sortablejs@1.15.7/README.md`; `frappe-gantt@1.4.1/README.md`; `vis-timeline@8.6.0/README.md`; `dhtmlx-gantt@10.1.2/README.md` and `LICENSE.md`; `marked@18.4.2/README.md`; `dompurify@3.5.1/README.md`; `htmx.org@4.0.2/README.md`; `tabulator-tables@6.7.1/README.md`.
- Repository activity (last commit, last release) from `https://github.com/<owner>/<repo>/commits.atom` and `/releases.atom` for SortableJS/Sortable, bevacqua/dragula, Shopify/draggable, atlassian/pragmatic-drag-and-drop, frappe/gantt, visjs/vis-timeline, mermaid-js/mermaid, DHTMLX/gantt, jsGanttImproved/jsgantt-improved, tabulator-tables/tabulator, grid-js/gridjs, tristen/tablesort, markedjs/marked, cure53/DOMPurify, bigskysoftware/htmx, alpinejs/alpine, chartjs/Chart.js, bigskysoftware/idiomorph. `https://api.github.com/repos/...` returned 403 "rate limit exceeded" and was not used.
- Size cross-check: `https://bundlephobia.com/api/size?package=<pkg>@<version>` for sortablejs 1.15.7 (gzip 18,314), marked 18.4.2 (18,357), dompurify 3.5.1 (12,207), frappe-gantt 1.4.1 (14,114). Bundlephobia bundles the package entry itself, so its figures differ from the dist files measured above; the table uses the dist files because those are what would be vendored.
- htmx 4 status: `https://htmx.org/`.
- Browser support: `https://raw.githubusercontent.com/Fyrd/caniuse/main/features-json/dragndrop.json`, `.../eventsource.json`, `.../dialog.json`.
- Sanitizer API: `https://developer.mozilla.org/en-US/docs/Web/API/Element/setHTML`. Server-sent events connection limit: `https://developer.mozilla.org/en-US/docs/Web/API/EventSource`.
- WCAG 2.2: `https://www.w3.org/WAI/WCAG22/Understanding/dragging-movements.html`, `.../target-size-minimum.html`, `.../contrast-minimum.html`, `.../non-text-contrast.html`, `.../use-of-color.html`.
- Contrast ratios were computed with the WCAG relative-luminance formula from the hex values in `variables.css`, `sprint_board.html`, `proposals.html` and the tokens proposed here.
- Local sources: `src/web/templates/*`, `src/web/static/*`, `src/api/db/models.py`, `src/api/routers/goals.py`, `src/api/routers/proposals.py`, `src/api/schemas/requests.py`, `aria_souvenirs/aria_v3_181226/reviews/REVIEW-5-ux.md`, `aria_souvenirs/aria_v3_131226/SOUVENIR_131226.md`, `SPRINT_11_BOARD.md`, `sprint/E12-S122-deliverable-gate.md`, screenshots in the session folder `files/ux/`.
