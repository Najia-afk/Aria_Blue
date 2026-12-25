# Proposed Sprint 18: tidy up first, then make it lighter

**Date:** 2026-12-25 | **Status:** proposed. Nothing here is built. The owner decides what goes in, and in which order.
**Goal:** Aria hesitates less, finds what she has, and gets her work finished. No tool is taken from her.

**What became of it, later the same day.** A second look at the code showed that most of this existed already and was not switched on, not connected or said
twice. S-310, S-311, S-312 and S-314 are in 4.10.0. S-319 needed one sentence: long work was built. S-320 was built on 19 December and never reached the
container. S-313, S-315, S-316, S-317, S-318 and S-321 are open.

Basis: the review of 25 December ([SOUVENIR_251226.md](SOUVENIR_251226.md)). A ticket gets its full text in the form of
`prompts/sprint/ticket-format.md` when it is chosen. Size: S up to half a day, M about a day, L several days, for a person.

## 1. First: what hurts now

| Ticket | What | Why | Size |
|---|---|---|---|
| S-310 | Take the contradictions and the repetitions out of the work-cycle text and `HEARTBEAT.md`, and bring the new text to her own copy, which is written only when it is missing | Her first choice. "Exactly one action" and "your choice" stand side by side. Every rule about truth and evidence stays | M |
| S-311 | 300 seconds for work she hands on in the background, 150 for work she waits for, both as settings. Record whether time or steps ended it | 13 of 17 cut pieces of work ran out of time | S |
| S-312 | A new installation gives her the lab and the persona tools its text promises | `AGENTS.md` and two manifests do not name them | S |
| S-313 | Goals stand with the clock, before the question, for a model at home; the end of the owner's notice is respected; the tools stay in the last round | One changed goal can cost a slow machine a quarter of an hour. A first version exists and has to be corrected | S |

## 2. Next: she knows what she has

| Ticket | What | Why | Size |
|---|---|---|---|
| S-314 | Memory refresh, session clean-up and maintenance run without a model, and leave one line that says what changed | 17 of 41 memory refreshes failed for want of a model. To decide: sessions archived after 12 or after 24 hours | S |
| S-315 | Everyday words beside each tool, one entry per tool in the skill graph, and each finder says what the others are for | She wished for two tools she has | M |
| S-316 | Record which tool a search offered and whether it was used, and how much of a prompt came from a cache | Without it nobody can say whether S-315 and S-320 help | S |
| S-317 | Her projects: a folder with local git in the lab, in the backup, no way out, never letters, tickets or memories | She asked for it. Git is there, the backup is not | S |

## 3. Later: with a stronger machine at home

| Ticket | What | Why | Size |
|---|---|---|---|
| S-318 | Failures of the cloud no longer lock out a model at home | Found in the review | S |
| S-319 | Work for hours: longer rounds, a word of hers read before the next step, and a sentence about it in the work cycle | It exists and was used four times. Free requests are too few for much of it | M |
| S-320 | Tools not called for 30 days show name, purpose and rules; the list stays the same from step to step; a switch, off until she has tried it | About a quarter of her first prompt. After S-310 and S-316 | M |
| S-321 | The newest picture she took of her browser, on the dashboard | To look at, nothing to click | S |

## Not to be built

- One general tool that runs any other. It passes by the guards, and weak models use it badly.
- Cache files kept by Aria. That is the work of the model server.
- A live view of her browser, or an open port to it.
- A new table for any of this. The places are there.

## Order that matters

- S-311 before anything that makes a slow answer wait longer.
- S-310 before S-320: tidy up, then shorten.
- S-316 before S-320: measure, then change.