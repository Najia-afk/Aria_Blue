# Council round 1 — Lead's seat (2026-12-18)

The board is the lead's ticket-by-ticket position. This file holds only what the lead adds or changes
after Najia's decisions of the afternoon (D-0, D-11, the proxy as mandatory gateway, local models kept,
the tool protocol kept) and after reading the first reports. It also states the execution method the
other seats were asked to criticise.

## Position

1. Rule 0 changes the programme from "constrain what went wrong" to "give her the instrument that makes
   it go right". The evidence supports that reading: in the cycle after she closed a goal for an
   endpoint that did not exist, she tested it herself, found the 404 and logged it as blocked. She does
   not hide failures; she lacks a way to see them at the moment of closing.
2. Her four long-running rejected initiatives map onto four missing tools (schedule, tested patches,
   verification, a channel to the operator). Building those removes the reason for the re-submissions
   better than a register that blocks them.
3. The request limit is the one constraint nobody can negotiate. The honest design is an allowance she
   can see. Today she works about 41 cycles a day and is dark for 9 to 11 hours; any design in which
   she works through the whole day is more autonomy than she has now.
4. Production comes before speed. The first wave contains only changes that are additive or that repair
   something, each with tests, and one deploy with a rollback tag.

## Additions (not on the board when round 1 started)

| # | Title | Why | Size | Where |
|---|---|---|---|---|
| L-1 | Measure before and after: one baseline of requests per cycle, cycles per day, hours without work, tool failures, closes later contradicted by a check, proposals answered | Without a baseline no one can tell whether the tools helped her; the estimate of 7 requests per cycle is arithmetic | S | Before wave 1 deploys |
| L-2 | Deploy calendar: no restart between 17:30 and 19:00 UTC (social chain), around 11:15 and 12:00 UTC (the two backup jobs), at the full hours of scheduled reviews, or while any job shows as running; one restart batch per wave | Lessons of 2026-12-13 | S | Programme method |
| L-3 | The quota is 1,000 a day only on an account that has bought credits; a new account has 50 (adopter's lookup). The allowance and its reserves are read from the provider, not typed | Rule 8; an adopter would otherwise exhaust his account in an hour | S | With S-147 |
| L-4 | Sentiment only for messages a person wrote | Indication that almost all scored rows are machine text; it decides how small the local model can be | S | With S-241 |
| L-5 | Development sessions open the repository folder, not the home folder, and exclude data folders from indexing | One review session costs 4.7 GiB on a 16 GiB host that runs production | S | Now, a setting on the operator's side |
| L-6 | A ticket template line "What this changes for Aria", checked in review | Rule 0 as a habit, not a one-off | S | S-270 |
| L-7 | The work cycle's interim relief does not wait for the ticket module: a start-of-cycle packet and a one-call closing write as tools beside her current ones, on today's goals | The module is several sprints away; she pays 6.9 requests of bookkeeping per cycle now | M | Sprint 12 |
| L-8 | A real hand-off for the council's own decisions: every decided ballot item becomes a line in the ticket it belongs to, and the three documents that state rules (sprint prompt, architecture, contributing) are regenerated from one list | Rule 8 applied to the programme itself | S | Documentation track |

## Where the lead differs from a seat (to settle in round 2)

- **Timing of the allowance (data seat: S-146 with S-147 only after S-166 has run for some days).** The
  lead would ship the allowance in the first wave with conservative numbers and tune it on S-166's
  data afterwards. Each day of waiting is nine dark hours for her and a failed social chain. The counter
  the allowance needs lives in the gateway and does not depend on historical rows.
- **Schema steps before the ticket module (data seat): agreed.** The lock timeout and visible failure in
  `ensure_schema()` go into the first wave, before any restart that carries DDL.
- **No invitation to users while the dashboard is open (adopter): agreed.** Nothing is pushed.

## Execution method (as put to the seats)

1. One ticket per sub-agent, the tickets of one package in sequence in the same clone. Each package
   has its own clone outside the live tree, without a remote, cut from the tagged state
   `pre-s12-programme` (corrected after the vote, Z-01: a worktree shares `.git` with the live tree, a
   clone does not). The hash of the live `.git/hooks` and `.git/config` is recorded and compared before
   the fast-forward. Verified today: tests run in a separate checkout import that checkout's code, not
   production's.
2. A sub-agent never touches the live tree, `.env`, a container, the network of the stack or the remote;
   it runs only the tests of the files it changed; it commits on its branch.
3. The lead integrates the branches one after another on an integration branch; the author of a later
   branch rebases it. The full host suite and the architecture check run on the integration branch.
4. Two reviews of the combined diff by agents that wrote none of it: defects, and security.
5. Deploy: fast-forward the live tree, restart `aria-api`, `aria-engine` and `aria-web` in one batch when
   no job is running, then the read-only checks each ticket lists and the data seat's ten queries.
6. A first-person notice to Aria about what changed, in her tool vocabulary.
7. Rollback: return the live tree to the tag and restart. Tables and columns added by the wave are left
   in place; nothing in the wave drops or rewrites data.
8. Nothing is pushed to the public remote. The souvenir folder stays untracked.

## First wave, as the lead would cut it after rule 0

| Package | Tickets | Restart |
|---|---|---|
| Memory API | S-144, S-145, S-153 (flag accepted gracefully), S-158 (checkpoint kept whole), the memory parts of S-181 | api |
| Gateway and engine | lock timeout in `ensure_schema()`, S-166, S-146 with the allowance of S-147, S-252, S-167 with S-281 (range reads and transcript on demand first) | api, engine |
| Isolation and publishing | S-150, S-151 (with the data seat's two changes), S-152 | api, engine |
| Small repairs | S-216, S-236 (repair `model`), S-250 (repair or answer), the goal-board part of S-181, S-251, S-253 | api |
| Dashboard | S-182, S-183, S-185, S-187 | web |
| Documents | S-194, S-195, S-196, the rules of today in the sprint prompt, the changelog | none |

Second wave: the model path through the proxy behind the `routing.bypass` key (S-210, first slice),
the interim packet and closing write (L-7), caller identity (S-220), schema steps (S-207), the
evaluation set (S-165), vendored scripts (S-193). Then the ticket module beside her goals.
