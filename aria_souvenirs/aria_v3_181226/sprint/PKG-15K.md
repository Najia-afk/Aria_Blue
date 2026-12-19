# PKG 15-K — The cache pages and the performance page show what is true
Points 6 · Budget 70 tool calls · Restart `aria-api`, `aria-engine`, `aria-web` · Review: none · Model: routine

The owner, 2026-12-19: "memory cache sounds never triggered? same for kg cache?" and, of
Performance & Tasks, "it is not working, I think we need a rework of this". Findings are in
`BACKLOG_FROM_DASHBOARD_191226.md` (two sections: the caches; Performance & Tasks).

1. **Memory cache (3).** `aria_engine/memory_cache.py` counts in the memory of one process. Each
   process that holds a cache (the API, the engine) writes its counters to
   `aria_data.cache_metric_snapshots` on a timer (only when they changed; the process is named in
   the row); a look at the page writes nothing. `GET /memory-cache/analytics` answers the
   counters by process with the time each started, and their sum; after a restart it answers the
   newest snapshot of each process and says it is a snapshot (today this fallback returns zeros
   although a snapshot exists: find why). The page shows both processes and "since".
2. **Knowledge graph (1).** Knowledge-graph queries do not go through a cache. The page says what
   it shows (queries: volume, sources, recent), drops the empty cache figures, and its title
   becomes "Knowledge graph queries" (title only; the menu is another package's).
3. **Performance & Tasks (2).** The Tasks tab goes (Tickets is the work page;
   `pending_complex_tasks` is empty). Reviews shows what really ran: each run of her review jobs
   (read the jobs from what is stored; `six_hour_review` is one), with its time, state, the closing
   text of its session where the session exists, and the tickets closed or blocked in its period.
   Her written reviews (`performance_log`, empty since the lead removed 11 test rows) are listed
   too when she writes one. Her tools keep their names and answers. No job text is edited.
**Do not** touch `NAVIGATION`. **Read first:** `aria_engine/memory_cache.py`, the two analytics
routes (`src/api/routers/memories.py`, `knowledge.py`), the two cache templates, the performance
page and router, the runs module, their tests.
