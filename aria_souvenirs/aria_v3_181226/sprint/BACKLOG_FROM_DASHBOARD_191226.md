# Asked by the owner on 19 December 2026 while reading the live pages: not funded yet

Each is a package of about 6 points. None is started. Order is the lead's proposal.

## Security events show every guard
Found: `security_events` holds 13 rows in ten months. Writers: chat screening
(`aria_engine/session_protection.py`), her `input_guard` tools, her weekly scan, and anything that
posts to the route (5 rows are from tests or the integration suite). No code in the consent gate,
the signed identity, the allowance gateway, the memory scopes or the write-path check writes an
event; where each records its refusals was not traced. The newest three rows are false alarms on
the operator's own job texts. The advisory watch job is disabled and has never run.
- Every guard writes one event when it refuses, with the guard's name.
- Scheduled job texts are exempt from the prompt-leak pattern.
- Test rows exported and removed; the route refuses test sources.
- The page groups by guard and shows the last refusal of each. Advisory watch enabled.

## Creative Pulse reads tickets
Inventory of where brainstorms, experiments, community items, fact-checks and memeothy rows are
stored; test rows removed with an export; experiments and fact-checks become ticket kinds, the
others link to tickets; the page reads tickets; overflow fixed.

## Pattern recognition finds outcomes, not words
Found: one of four detectors fires. Its subjects are the vocabulary of her job texts (goals 72,
memory_system 69, coding, progress, step, read_heartbeat), all at confidence 1.00. Findings are
stored as semantic memories (source `pattern_recognition`, 1,147 rows before the clean-up) and can
be recalled into her prompt. She ran detection 56 times in 30 days.
- Findings get their own store; the existing ones are exported and moved out of semantic memory.
- Detection reads tickets, runs and tool failures; her job vocabulary is excluded.
- The three detectors that return nothing are repaired or removed.
- The page is a ranked list with trend and links to the tickets or events behind each finding.

## The cache pages show what the caches really do
Found: `aria_engine/memory_cache.py` keeps its counters in the memory of one process. The page
reads the API process only (`GET /memory-cache/analytics`); scheduled sessions run in `aria-engine`,
whose counters no page reads. Every restart empties them, and the manager is created at first use
(on 19 December the page itself created it, 7 minutes after the restart). The snapshot written when
the API stops is not shown by the route although one existed (13:02 UTC: 0 hits, 12 misses).
Snapshots of the day: 3 hits / 79 misses, 1 / 119, 0 / 12. The graph tier is read by one route
(`memories.py`, the memory graph); knowledge-graph queries do not use it (25 snapshots, at most
1 hit / 360 misses), and the page's `estimated_cache` is empty.
- Both processes write their counters to the snapshot table on a timer; the page shows them by
  process and says since when.
- The snapshot fallback is repaired.
- Measure for a week, then decide per tier: keep, lengthen its lifetime, or remove it. The
  knowledge page is named for what it shows (queries) unless a real cache is put under it.

## Performance & Tasks shows her real reviews, or goes
Found: `aria_data.performance_log` holds 11 rows, written between 24 February and 10 March 2026,
with two distinct texts ("stable deploy", "reduced retry spikes" / "one transient timeout" /
"Reduced cold start latency by 40%") and random period names: rows of tests. Her own 86 writes
(`create_performance_log`, last on 18 February) are not in the table; when they went was not
traced. She still reads the table (`api_client__get_performance_logs`, 21 calls, last on
19 December; `performance__get_reviews`), so she reads test rows as her reviews. The job
`six_hour_review` runs (103 times, last on 19 December) and writes nothing here; where its result
is stored was not traced. `aria_data.pending_complex_tasks` is empty: tickets took its place.
- The 11 rows are exported and removed.
- The Tasks tab is removed (Tickets is the work page).
- Either the six-hour review writes its result where this page reads, and the page shows those
  reviews with the ticket outcomes of their period, or the page and its two read tools go.
