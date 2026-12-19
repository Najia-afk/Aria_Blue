# Review 5 — Dashboard UX (2026-12-18)

The dashboard loads fast (network idle in 0.7–1.7 s on 46 of 49 routes) and the dark theme is coherent, but it does not answer the operator's questions.
Three things are broken: the chat composer is clipped off on a phone in any conversation longer than one screen, `/soul` returns 401, `/swarm-recap` throws a script error.
Quota exhaustion is recorded by the API (`last_error` on five cron jobs) and shown nowhere; the failed badge on the cron table has no style, and the cron and health pages are not in the navigation.
Memory is spread over 15 pages that browse seven stores with three different totals, no edit action, no provenance, and no privacy or scope field anywhere.
The light theme has unreadable components (contrast 1.0–1.9:1 on chips, pager buttons and the chat thinking panel); at 1440 px the whole navigation collapses into a hamburger.
Page loads raise `aria-api` memory (362 → 431 MiB during the reviews); a few pages return 0.2–1.2 MB per call and poll every 30 s.

Method and limits. Playwright Chromium, headless, 105 page loads between 13:39 and 14:03 UTC, one at a time. Every non-GET request was aborted before leaving the browser and WebSocket frames other than `ping` were dropped: **no page issued a non-GET request on load**, and no WebSocket frame had to be dropped. Two semantic searches were run (query "NAS backup"), no chat message was sent. Loading stopped on the lead's instruction when `aria-api` reached 84% of its memory limit. Not covered because of that limit: dark theme for priority-3 pages, phone layout for priority-3 pages other than the eight listed below, `/operations/agents/<id>/prompt`, the live quota-exhausted state (the quota was not exhausted when observation ended at 14:04 UTC). Safari was not tested. Alias routes were checked by HTTP status only. `/social`, `/sentiment`, `/patterns`, `/records`, `/activities`, `/models`, `/performance`, `/services`, `/sources`, `/task-queue`, `/roundtable`, `/rpg`, `/agents`, `/agent-manager`, `/skill-stats`, `/skill-graph`, `/creative-pulse`, `/operations/agents/`, `/operations/focus/` were measured and captured but their screenshots were not inspected in detail.

## Route health

Load = time to network idle at 1440×900 light (cap 20 s). Phone = horizontal overflow at 390 px (document width in px when it overflows; n/m = not measured).

| Route | Status | Console errors | Failed requests | Load ms | State | Phone overflow |
|---|---|---|---|---|---|---|
| `/` | 200 | 0 | 0 | 872 | ok, misleading values (F8, F22) | **yes, 3249** |
| `/chat/` | 200 | 2 | WS handshake 404 on `:5050/ws/chat/…`, then connects on API port | 1469 | ok on desktop, **broken on phone** (F1) | no |
| `/memories` | 200 | 0 | 0 | 844 | ok | yes, 515 |
| `/memory-library` | 200 | 0 | 0 | 1312 | ok, heavy (1.17 MB) | no |
| `/memory-graph` | 200 | 0 | 0 | 748 | ok, low information | no |
| `/memory-search` | 200 | 0 | 0 | 686 | empty until a query is run | yes, 416 |
| `/memory-timeline` | 200 | 0 | 0 | 701 | ok | no |
| `/memory-dashboard` | 200 | 0 | 0 | 1091 | ok | no (701 px table clipped inside its card) |
| `/memory-explorer` | 200 | 0 | 0 | 706 | ok, unreadable chips in light | no |
| `/embedding-explorer` | 200 | 0 | 0 | 1714 | ok, slowest priority-1 page | yes, 398 |
| `/working-memory` | 200 | 0 | 0 | 775 | ok | **yes, 953** |
| `/memory-cache` | 200 | 0 | 0 | 746 | ok | no |
| `/knowledge-cache` | 200 | 0 | 0 | 704 | ok, almost no data (12 queries in 24 h) | no |
| `/knowledge` | 200 | 0 | 0 | 707 | empty by design (search first) | no |
| `/thoughts` | 200 | 0 | 0 | 728 | ok | yes, 536 |
| `/lessons` | 200 | 0 | 0 | 748 | ok, shows test fixtures (F11) | yes, 398 |
| `/search` | 301 → `/memories` | 0 | 0 | 722 | misleading redirect (F15) | n/m |
| `/activities` | 200 | 0 | 0 | 690 | ok | n/m |
| `/creative-pulse` | 200 | 0 | 0 | 698 | ok | n/m |
| `/sentiment` | 200 | 0 | 0 | 824 | ok, heavy (511 KB, page 25,577 px tall) | n/m |
| `/patterns` | 200 | 0 | 0 | 717 | ok (page 12,631 px tall) | n/m |
| `/records` | 200 | 0 | 0 | 703 | ok | n/m |
| `/services` | 200 | 0 | 0 | 732 | ok | n/m |
| `/models` | 200 | 0 | 0 | 1109 | ok | n/m |
| `/model-manager` | 200 | 0 | 0 | 698 | ok | n/m |
| `/agent-manager` | 200 | 0 | 0 | 667 | ok | n/m |
| `/sprint-board` | 200 | 0 | 0 | 727 | ok, chart blank at capture (F33) | no |
| `/heartbeat` | 200 | 0 | 0 | 726 | ok, duplicates the cron page | n/m |
| `/skill-graph` | 200 | 0 | 0 | 770 | ok, heavy (220 KB, polled) | n/m |
| `/social` | 200 | 0 | 0 | 675 | ok | yes, 772 |
| `/sources` | 200 | 0 | 0 | 674 | ok | n/m |
| `/performance` | 200 | 0 | 0 | 708 | ok | n/m |
| `/task-queue` | 200 | 0 | 0 | 689 | empty | n/m |
| `/security` | 200 | 0 | 0 | 695 | ok, table overflows at 1440 (1500 px) | n/m |
| `/sessions` | 200 | 1 | `422 /api/engine/sessions?limit=0&message_count_max=0` | 20160 (timeout) | slow, ghost-session card empty, wrong cost (F10) | no |
| `/proposals` | 200 | 0 | 0 | 679 | ok, cards overflow at 1440 (1647 px) | **yes, 1475** |
| `/skill-stats` | 200 | 0 | 0 | 802 | ok | n/m |
| `/skill-health` | 200 | 0 | 0 | 717 | ok | no |
| `/soul` | 200 | 2 | `401 /api/admin/files/mind`, `401 /api/admin/files/mind/SOUL.md` | 20122 (timeout) | **broken** (F2) | n/m |
| `/model-usage` | 200 | 0 | 0 | 723 | ok | yes, 494 |
| `/agents` | 200 | 0 | 0 | 686 | ok, not linked anywhere | n/m |
| `/swarm-recap` | 200 | 2 | `404 /engine/roundtable?page=1&page_size=100` | 20110 (timeout) | **broken** (F3) | n/m |
| `/operations` | 200 | 0 | 0 | 740 | ok, wrong numbers (F7), not linked | n/m |
| `/operations/cron/` | 200 | 0 | 0 | 698 | ok, failures unstyled (F5) | no (table scrolls inside wrapper) |
| `/operations/agents/` | 200 | 0 | 0 | 725 | ok | n/m |
| `/operations/health/` | 200 | 0 | 0 | 800 | ok, contradictory banner (F8) | no |
| `/operations/focus/` | 200 | 0 | 0 | 715 | ok | n/m |
| `/roundtable` | 200 | 0 | 0 | 719 | ok | n/m |
| `/rpg` | 200 | 0 | 0 | 679 | ok | n/m |
| `/dashboard`, `/litellm`, `/wallets`, `/skills`, `/cron`, `/agent-dashboard`, `/rate-limits`, `/api-key-rotations`, `/clawdbot/` | 301 | – | – | – | redirects to `/`, `/models`, `/models`, `/skill-health`, `/operations/cron/`, `/agents`, `/model-manager`, `/security`, `/chat/` | – |
| `/goals`, `/models/manager`, `/agents/manager`, `/queue-manager`, `/activity-visualization`, `/memory-explorer/` | 200 | – | – | – | aliases of pages above (status only) | – |
| `/operations/agents/<id>/prompt` | not loaded | – | – | – | not covered (load limit) | – |

Orphan templates with no route: `search.html`, `skills.html`, `engine_cron.html`, `engine_agent_dashboard.html`, `api_key_rotations.html`.

## Memory and cache pages

### What each page is for

| Page | Store | What it does | Write actions |
|---|---|---|---|
| `/memories` | key-value table (241 items) | cards with raw JSON values, 25 per page, filter box | delete |
| `/memory-explorer` | semantic store, pgvector (37,521 items, 111 categories, 16 sources) | 111 category chips, a semantic search box, list of cards | "Seed Memories Now" (POST) |
| `/memory-search` | semantic + KV + working + thoughts + lessons | one search box, five type chips, result cards | none |
| `/memory-library` | files under `aria_memories` (10,999 artifacts) | table by path, open a file in a dialog | none |
| `/working-memory` | working memory (346 items, 23 categories) | table, top-context ranking, file snapshot, checkpoints | create, delete, 2 cleanups, checkpoint |
| `/thoughts` | thoughts (5,228) | cards, 25 per page | none |
| `/lessons` | lessons (157) | network graph, effectiveness chart, two tables | none |
| `/memory-graph` | all five stores | 800 dots, 147 edges, inspector | none |
| `/embedding-explorer` | semantic | PCA / t-SNE scatter of 200 points | none |
| `/memory-timeline` | semantic, working, thoughts | creation chart, importance trend, heatmap, TTL chart | none |
| `/memory-dashboard` | file tiers + semantic | surface → medium → deep → semantic counts, source and compression charts, promotion candidates | none |
| `/memory-cache` | 3 cache tiers | 7 tabs: hit rates, latency, vectors, time series, store, access log | warm up, invalidate all |
| `/knowledge` | knowledge graph (184 entities, 118 relations) | search-first graph | none |
| `/knowledge-cache` | KG caches | 4 tabs of charts | none |
| `/search` | – | redirects to `/memories` | – |

### Overlap matrix (B browse, S search, C counts or charts, G graph)

| Page | KV | Semantic | Working | Thoughts | Lessons | Files | KG |
|---|---|---|---|---|---|---|---|
| `/memories` | B | | | | | | |
| `/memory-explorer` | | B S C | | | | | |
| `/memory-search` | S | S | S | S | S | | |
| `/memory-library` | | | | | | B | |
| `/working-memory` | | | B C | | | C | |
| `/thoughts` | | | | B | | | |
| `/lessons` | | | | | C G | | |
| `/memory-graph` | G | G | G | G | G | | |
| `/embedding-explorer` | | G | | | | | |
| `/memory-timeline` | | C | C | C | | | |
| `/memory-dashboard` | | C | C | | | C | |
| `/memory-cache` | C | C | C | C | C | | C |
| `/knowledge`, `/knowledge-cache` | | | | | | | G S C |

Duplicated functions: semantic search (2 pages plus a third search inside the graph pages), category and source distribution charts (3 pages), "most accessed" (2), creation timeline (2), working-memory TTL (2). Nothing links one page to the item on another: a search result, a graph node and a timeline bar are all dead ends.

### Defects (evidence in the screenshot folder)

- Totals disagree. Semantic total is 37,521 on `/memory-explorer` and `/memory-dashboard`; `/memory-cache` shows "Total memories 162" and the sentence "memory store contains 162 memories" (a 24 h window labelled as a total); `/memories` shows 241 (KV only) under the title "Aria's Memories". `memory-cache_desktop_light.png`, `memory-dashboard_desktop_light.png`.
- `/memories`: "Categories 9" counts only the 25 loaded rows and the filter box searches only those rows (`memories.html:181-248`). Key, category and value are inserted into `innerHTML` unescaped (`memories.html:214-223`). The same key exists with and without a `work_cycle/` prefix. Delete only, no edit.
- `/memory-explorer` light theme: 112 category chips at contrast 1.01:1, card category at 1.09:1, source at 1.79:1 (`memory-explorer_desktop_light.png`); the chips fill 16 rows above the search box. Every listed card has importance 0.60. Card text is cut at 500 characters with no ellipsis and no expand; Markdown is shown raw; some stored summaries begin with raw tool-call markup. No delete or edit.
- `/memory-search` ("NAS backup", 235 ms, 21 results): 20 slots are taken by the semantic store and none by KV, working, thoughts or lessons; a sixth type `archived_conversation` is returned with no chip and an unstyled badge; at least six pairs of identical results sit next to each other; most top results are activity-log labels whose content repeats the title; result cards have no link, no button, no source. Chips are `span` elements without role or tabindex. `memory-search_results_desktop_light.png`.
- `/working-memory`: the same key appears under three categories with different importance; 23 categories overlap (`work`, `work_cycle`, `work_cycle_summary`, `task`); the top-context ranking scores 15 of 20 items at exactly 0.60; "File Snapshot Context" shows last updated "-", "healthy (unknown)", zero goals; a "Cleanup Test Data" button sits in the production toolbar. `working-memory_desktop_light.png`.
- `/memory-timeline`: the TTL chart reports "Expired: 50/50", so every plotted item is past its TTL and the "remaining" series is empty; labels are truncated to the same prefix. `memory-timeline_desktop_light.png`.
- `/memory-dashboard`: promotion candidates are 10 to 82 days old at 95–100% importance and the page offers no action; light theme pager buttons 1.09:1, chips 1.4:1; the chart legend is clipped on the right.
- `/lessons`: every row of "Top Error Patterns" is named `dup_test_*`, 47 lessons belong to a skill called `test_suite`, 53 to `unknown`, and effectiveness is 100% for all 157. `lessons_desktop_light.png`.
- `/thoughts`: content inserted unescaped (`thoughts.html:171`); text ends mid-word with no ellipsis; raw Markdown; the category select offers reasoning, reflection, planning, observation while the visible categories are `work_cycle` and `reflection`.
- `/memory-graph`: the selector says "200 nodes" and the header says 800 (the limit applies per store); 147 edges for 800 nodes; reloads 204 KB every 30 s. `/embedding-explorer`: 200 points over 111 categories, most with two points, so colour carries no meaning.
- `/memory-cache`: overall hit rate 28.1% (embedding 34.9%, semantic 18.7%, graph 0.0%), embedding P95 744.9 ms. `/knowledge-cache`: hit rate 0.6% on 12 queries. These are the only retrieval-health numbers and they sit on two pages with 11 tabs.
- `/memory-library`: clean and consistent, but downloads the full 1.17 MB listing to show 40 rows, and the search matches the path while the table shows only the file name.
- No page shows which memories went into an answer, who a memory belongs to, or whether it may be sent to a remote model.

### Proposed information architecture: one Memory area

One nav entry, "Memory", with five views and one drawer. All views share one list component, one item panel and one filter bar (store, scope, time, source).

| View | Answers | Built from | Replaces |
|---|---|---|---|
| **Search** (default) | What does Aria remember about X? | `/memory-search`, with de-duplication, a fair share per store, and result actions: open, correct, forget, pin, mark private | `/memory-search`, search box of `/memory-explorer`, `/search` |
| **Browse** | What is in each store? | one table with a store switch: Facts (KV + knowledge-graph entities), Episodes (semantic), Working context, Thoughts, Files | `/memories`, `/memory-explorer`, `/working-memory`, `/thoughts`, `/memory-library`, `/knowledge` |
| **Learned** | What did she learn this week? | day and week digest: new facts, lessons, consolidations, promotions | `/memory-timeline`, `/lessons`, recent part of `/memory-dashboard` |
| **Review** | What is wrong or stale and how do I correct or delete it? | queue of duplicates, expired working items, never-promoted candidates, test fixtures, entries with raw tool markup; bulk merge, edit, delete | new; uses TTL and promotion data |
| **Health** | How healthy and fast is retrieval? | one page: latency, hit rate per tier, embedding fallback, store sizes, index state | `/memory-cache`, `/knowledge-cache`, tier part of `/memory-dashboard` |
| **Sources drawer** | Why did she say that? | in chat, a "Sources (n)" chip per answer opens the retrieved items with store, score, age and scope, each linking to the item; each item lists "used in" answers | extends the existing "Context path" bar in chat |

Removed from the menu: `/memory-graph` and `/embedding-explorer` (kept as two links at the bottom of Health, default 100 nodes, no polling); `/records` and `/activities` move to an Activity area.

Privacy and scope control. Every item gets two visible fields, **scope** (owner or user) and **visibility** (private: never leaves the machine; local models only; shareable). The filter bar filters on both, the item panel edits them, and Search marks results that would be sent to a remote model. A header indicator shows whether the current model is local or remote and whether private mode is on, so the Memory area lines up with a private mode and with per-user scoping. Today no template shows either field.

## Chat

- Desktop layout: session list (300 px) and conversation in an 836 px box, with the site footer below it, so the page scrolls as well as the message list (page height 1186 px at 900 px). `chat_desktop_light.png`.
- Session list: 28 sessions, one operator conversation and the rest sub-agent sessions marked SCOPED, shown although "Cron/RT" is unchecked. Archive and delete buttons are 22×22 px emoji drawn on top of the truncated title. Filtering to no match says "No sessions yet. Start a new chat!" (`engine_chat.html:2288`).
- Thinking panel and tool cards (redesign of 2026-12-13): collapsed rows for execution graph, thinking with token count, and one card per tool with a status badge. This reads well in dark. In light the thinking body is grey text on grey, 1.65:1 (`engine_chat.html:310-318`, `chat_expanded_desktop_light.png`). The thinking toggle has no `aria-expanded`; tool-card headers and session rows are click handlers on `div` elements that cannot take keyboard focus (30 on the page).
- Message times: every message shows the time the page was loaded, not the time it was sent (`engine_chat.html:2966`, `new Date()`); two loads of the same session showed two different times for the same messages.
- Streaming state: not exercised (no message sent). The status dot and a stop button exist; there is no `aria-live` region on the message list.
- Error state: a server `error` frame becomes a system message with a warning sign (`engine_chat.html:2692-2693, 3404-3411`). So a quota failure would appear only after the operator sends a message, as raw text, with no retry time and no banner beforehand. Not observed live.
- Model selector: "Auto (Agent Default)" plus four LiteLLM entries, with no indication of which are in cooldown. On phone it is 103 px wide and shows "Auto (A".
- Connection: the first WebSocket attempt goes to the dashboard port, fails with 404, and the page reconnects to the API port about 1 s later; each load logs an error and logs the socket URL including the API key.
- Phone: see F1. Input font is 16 px, the drawer is 300 px wide with no backdrop.

## Navigation and home

- Ten top-level items, 43 links; the Memory group alone has 15. Icons repeat (three brains, three lightning bolts, two magnifiers), one item has none.
- The breakpoint for the collapsed menu is 1650 px (`base.css:334`, `base.html:162`). At 1440 px the header shows only the logo and a hamburger; the menu opens as a full-width list. The theme toggle is inside that list and the API status badge is hidden below 1650 px. `nav_open_desktop_light.png`, `nav_memory_menu_desktop_light.png`.
- Not reachable from any link: `/operations`, `/agents`; reachable only from `/operations`: `/operations/cron/`, `/operations/health/`, `/operations/agents/`. The nav offers `/heartbeat`, a second interface over the same cron jobs.
- Escape closes an open group but not the menu. Skip link and focus outline work.
- Home: the first 330 px are a logo block. It shows two counters, "Last activity" as a time without date, a status card that always reads ONLINE (`index.html:175`), host RAM and disk, three charts, three recent lists, nine service tiles. Recent thoughts show a 13-digit number instead of a time (`index.html:509` reads `created_at`, the field is `timestamp`); recent activity shows raw dict text; three tiles are OFFLINE and one stays on "...".
- The three questions. Is she healthy: partly (host and services, not model quota, not job failures). What did she do: raw rows, no summary. What needs me: nothing. The data exists elsewhere: 25 proposals waiting, 72 goals on hold, 32 failed runs in 24 h, 5 recurring failure patterns.

## Operations visibility

- State of the data at 14:04 UTC: `GET /api/engine/cron` returns `last_error` containing "All configured LLM candidates are in quota cooldown" for `social_brief`, `social_post`, `social_publish`, `social_x` (17 Dec, 17:40–18:45 UTC) and `weekly_summary`.
- `/operations/cron/` does not render `last_error` (no template references the field). The status cell prints the class `failed`, the stylesheet defines `.status-badge.error` (`engine_operations.html:174-175, 498-500`), so "failed" is plain text while "success" is a green pill. The history panel for `social_post` returns only successful entries, the newest from 6 Dec, so the reason is not there either. Counters such as "5877✓ / 11918✗" are shown without emphasis. Times are local with no zone label next to UTC cron expressions.
- `/heartbeat` shows "Failed (24h) 32" under a "System Active" banner, with no reasons.
- `/operations/health/` shows "All Systems Operational" above three DOWN services and three errors; no model or quota row; uptime in raw seconds.
- `/operations` has the only quota indicator (`operations.html:498-520`), but it searches heartbeat details for "daily limit", "RateLimitError" or "Circuit breaker open"; the last 20 heartbeats contain only `all_healthy`, `beat_number`, `kernel_integrity`, `subsystems`, `timestamp`. The page also labels thought, activity and memory counts as "Skills", "Cron runs today", "Messages today", "Models" and "DB size" (`operations.html:565-579`).
- `/rate-limits` redirects to the model manager, which has no rate-limit or cooldown state. `/model-usage` shows requests, tokens and cost but no failures. `/sessions` shows "Errors 0" and "Total cost $8743.60" while `/model-usage` shows $0.00. Its activity chart shows no sessions between 15:00 and 02:00, which matches the outage and is not explained.
- `/skill-health` is the most useful page here: score, recurring failure patterns with counts and last seen, per-skill latency. `/sprint-board` holds 72 goals on hold in a row that shows five. `/proposals` holds 25 waiting proposals with Approve and Reject; cards are wider than the screen.

## Accessibility

- Contrast, dark theme: `--text-muted` (#64748b) on the dark surfaces measures 3.41–4.07:1, below 4.5:1, and it is used for metadata, table cells and labels (56 of 98 text elements fail on `/thoughts`, 189 of 241 on `/chat/`). `--text-secondary` and `--text-primary` pass.
- Contrast, light theme: components coloured for dark fail badly. Measured: memory-explorer chips 1.01, card category 1.09, consolidation pager 1.09, source chip 1.40, category chip 1.45, chat thinking text 1.65, cron success badge 1.78, memory-explorer source 1.79, working-memory amber buttons 1.88–2.15, home "online" pill 2.35, KV key (cyan) 2.43, session action icons 2.50. White on the accent (#6366f1) is 4.47, just under the limit, for every primary button and active chip.
- Charts use fixed tick and legend colours (#94a3b8, #64748b) in both themes.
- Names and labels: no control is without a name, but 84 buttons on the cron page and 58 in chat are a single emoji with only a `title`. Unlabelled fields: chat textarea, session search, both chat selects, the search inputs and selects on `/memories`, `/thoughts`, `/working-memory`, `/memory-search`.
- Keyboard: 112 category chips on `/memory-explorer`, five type chips on `/memory-search`, 30 rows and cards in chat are not focusable.
- Structure: `lang`, one `main`, one `nav` and a skip link are present. `/chat/` has no `h1`; three of the eight pages measured skip a heading level.
- Target size at 390 px: under 44 px in one dimension for 64 of 65 targets on `/memories`, 89 of 90 on the cron page, 69 of 102 in chat; under 24 px for 60 targets in chat (22×22 archive and delete, 13×13 checkboxes).

## Performance

- Time to usable is good: DOM ready in 90–370 ms, network idle 0.7–1.7 s, 12–23 requests, 68–240 KB on most pages.
- Heavy for the API (largest response per load): `/memory-library` 1,170 KB; `/sentiment` 511 KB; `/skill-graph` 220 KB; `/memory-graph` 204 KB; `/sprint-board` 83 KB; `/chat/` 82 + 81 KB (session and messages fetched separately); `/embedding-explorer` 64 KB after 838 ms of server work; `/proposals` 62 KB; `/lessons` 60 KB; `/models` and `/model-usage` 59 KB.
- Polling with the tab open: 15 s on `/agents` and `/operations/agents/`; 30 s on `/memory-graph`, `/skill-graph`, `/sentiment` (the 511 KB call), `/working-memory` (3 calls), `/memory-cache`, `/model-usage`, `/sessions`, `/models`, `/operations`, `/operations/health/`, home; 60 s on `/heartbeat` and `/sprint-board`. Only `sprint_board.html` checks page visibility.
- API memory: 362 MiB before the reviews (lead's figure), 380 MiB when this review started, 431 MiB after 105 loads, and it did not fall when loading stopped. The limit is 512 MiB.
- Static weight: `vis-network.min.js` 630 KB on five pages including chat. HTML is sent `no-store` and static files carry a per-start `?v=`.
- Third-party requests on every page: Google Fonts; on chart pages jsDelivr; on chat cdnjs and jsDelivr; Plotly on the embedding page; unpkg on two pages. The dashboard does not work fully offline and each visit is visible to those hosts.
- Three pages never reach network idle within 20 s: `/sessions`, `/soul`, `/swarm-recap`.

## Phone

- Chat: unusable in a long conversation (F1). `chat_phone_light.png`.
- Home: the document is 3249 px wide because the three "Recent" cards do not wrap (`.home-card` 3201 px). `home_phone_light.png`.
- Overflow: `/proposals` 1475, `/working-memory` 953 (table has no scroll wrapper), `/social` 772, `/thoughts` 536, `/memories` 515, `/model-usage` 494, `/memory-search` 416 (Search button), `/embedding-explorer` and `/lessons` 398.
- Cron table: scrolls inside its wrapper, but only name and part of the schedule are visible; last status is four columns to the right. `operations_cron_phone_light.png`.
- Good on phone: `/memory-library`, `/memory-cache`, `/knowledge-cache`, `/skill-health`, `/operations/health/`, the menu (42–44 px rows).
- Long pages: `/memory-explorer` 12,063 px, `/memories` 11,103 px, `/thoughts` 9,706 px with no jump to top.

## Findings

P0 broken
1. **Chat on phone: composer and rest of the conversation unreachable.** `/chat/` at 390×844. Container 780 px with `overflow:hidden`; `.chat-main` 1404 px; message list 1251 px and not scrollable; input starts 588 px below the clipped edge and stays unreachable after scrolling the page. Cause: column direction at ≤768 px without `min-height:0` on `.chat-main` (`engine_chat.html:15-20, 1005-1006`). `chat_phone_light.png`. VERIFIED (Chromium mobile emulation; Safari not tested).
2. **`/soul` cannot load anything.** Both `admin/files` calls return 401; the page prints "Failed to load SOUL.md: 401". `soul_desktop_light.png`. VERIFIED. Cause: the browser always sends its own `X-API-Key` (`base.html:552-564`), so the proxy's admin-key branch does not take effect (`app.py:104-108`). HYPOTHESIS.
3. **`/swarm-recap` fails.** `Identifier 'API_BASE' has already been declared`, then a request without the `/api` prefix returns 404 (`engine_swarm_recap.html:87, 105`). `swarm-recap_desktop_light.png`. VERIFIED.

P1 misleading or blocks a task
4. **Quota exhaustion is invisible.** `last_error` is returned by the API and rendered by no template; job history omits failed runs; the only detector matches strings that do not occur and sits on an unlinked page. `operations_cron_desktop_light.png`, `operations_desktop_light.png`. VERIFIED for stored state; live exhausted state not observed.
5. **Failed cron runs are less visible than successful ones.** Class `failed` has no CSS rule. `engine_operations.html:174-175, 498-500`. VERIFIED.
6. **Cron, health, operations hub and agents are not in the navigation.** `base.html:219-505`; no template links `/operations`. VERIFIED.
7. **Operations hub shows wrong numbers.** "Models 241", "Skills 5228", "Messages today 18226", "Cron runs today 5228", "DB size 241" are memory, thought and activity counts. `operations.html:565-579`. VERIFIED.
8. **Health statements are not derived from data.** Home status is the literal ONLINE (`index.html:175`); `/operations/health/` says all operational with three services down; `/skill-health` says all healthy with 3 degraded and 30 failures. VERIFIED.
9. **Chat message times are the page-load time.** `engine_chat.html:2966`. VERIFIED.
10. **`/sessions` shows $8743.60 total cost and 0 errors** while `/model-usage` shows $0.00. `sessions_desktop_light.png`. VERIFIED as a contradiction; which value is right is a HYPOTHESIS (free models suggest $0).
11. **Lessons page is populated by test fixtures** and a constant 100% effectiveness. `lessons_desktop_light.png`. VERIFIED.
12. **Three different "total memories" and two partial counts.** See Memory defects. VERIFIED.
13. **Memory search gives duplicates, log noise and no next step.** `memory-search_results_desktop_light.png`. VERIFIED. Other stores being crowded out by `limit=20`: HYPOTHESIS.
14. **No way to correct a memory.** KV: delete only. Semantic: no edit, no delete. Working: create and delete. Files: read only. Template reading of all 15 pages. VERIFIED.
15. **Misleading entry points.** Home card "Search across all Aria data" → `/search` → KV list whose filter covers 25 rows; `/rate-limits` → page without rate limits. VERIFIED.
16. **Light theme: unreadable components** (1.01–2.5:1, list in Accessibility). `memory-explorer_desktop_light.png`, `memory-dashboard_desktop_light.png`, `chat_expanded_desktop_light.png`. VERIFIED.
17. **Navigation, theme toggle and API status hidden at 1440 px.** `base.css:334-415`. VERIFIED.
18. **Page loads can exhaust the API container.** +69 MiB during the reviews, 1.17 MB and 511 KB responses, 30 s polling of 200–500 KB endpoints. VERIFIED for sizes and polling; the share of the rise caused by page loads is a HYPOTHESIS.
19. **Unescaped content in three renderers.** `memories.html:214-223`, `thoughts.html:171`, `marked.parse` to `innerHTML` in chat (`engine_chat.html:2764, 2965`) with no sanitiser. Code VERIFIED; exploitability HYPOTHESIS (not attempted).
20. **API key exposure in the browser.** The key is written into every page (`base.html:542`), into the WebSocket URL and into `console.log` (`engine_chat.html:2586`). VERIFIED; the value was not recorded.
21. **Phone: home 8× wider than the screen; nine more pages overflow.** VERIFIED.

P2 friction
22. Home recent thoughts show a number instead of a time. `index.html:509`. VERIFIED.
23. Working memory holds expired items (50 of 50 plotted), the same key in three categories, and promotion candidates up to 82 days old. VERIFIED.
24. Operator conversations are buried among sub-agent sessions; action icons overlap titles. VERIFIED.
25. Chat rows, tool cards and filter chips are not keyboard operable; fields lack labels. VERIFIED.
26. Dark theme muted text is 3.4–4.1:1 everywhere. `variables.css:20`. VERIFIED.
27. First WebSocket attempt always fails with 404 (about 1 s delay, console error). VERIFIED.
28. Two interfaces for cron jobs (`/heartbeat` cards, `/operations/cron/` table); times relative on one, absolute on the other, zone never stated. VERIFIED.
29. Raw Markdown, raw JSON and text cut without ellipsis on `/thoughts`, `/memories`, `/memory-explorer`, home. VERIFIED.
30. `/sessions` requests `limit=0` and gets 422; the ghost-session card stays empty. `sessions.html:409`. VERIFIED.
31. `/security` and `/proposals` overflow at 1440 px. VERIFIED.
32. Third-party CDN requests on every page. VERIFIED.

P3 polish
33. Sprint-board chart was blank 1.2 s after network idle (it has a 2 s retry, `sprint_board.html:364-368`). HYPOTHESIS that it is only late.
34. Home logo block uses the first 330 px; footer repeats on the chat page; native unstyled select on `/memories`; backticks printed in two notices; "Warm Up" button dark green in light theme; "Cleanup Test Data" in production; session filter empty text; menu does not close on Escape; knowledge legend lists 5 types and the filter 7.

## What is good and should be kept

- Token-based theming with a pre-paint theme script and legacy aliases (`variables.css`); the dark theme is consistent on every page seen.
- Skip link, visible focus ring, `lang`, landmarks, `aria-expanded` on the menu, 42–44 px menu rows.
- `/memory-library`: plain table, labelled inputs, status line with `aria-live`, native dialog. Use it as the model for the shared list component.
- `/knowledge`: search-first empty state with cheap counts instead of rendering the full graph.
- `/skill-health`: one score, recurring patterns, per-skill cards.
- Chat: collapsed thinking, execution graph and tool cards per answer; 16 px input on phone; reconnect logic.
- The proxy strips a client-supplied operator key and adds it server-side for goals and proposals.
- No page writes on load; destructive actions ask for confirmation.
- Load times under 2 s on almost every page.

## Proposed tickets

| # | Title | Problem | Proposed change | Files | Risk | Size | Depends on |
|---|---|---|---|---|---|---|---|
| 1 | Fix chat layout on phone | composer clipped | `min-height:0` on `.chat-main`, drop footer on chat, test at 390×844 with a long session | `engine_chat.html` | low | S | – |
| 2 | Show model quota state | exhaustion invisible | header badge and home card from cron `last_error` and a cooldown endpoint; banner in chat before sending | `base.html`, `index.html`, `engine_chat.html`, API | medium | M | API exposes cooldown |
| 3 | Make failures visible on cron page | failed unstyled, no reason | style `failed`, show `last_error`, record failed runs in history, sort failures first, state the time zone | `engine_operations.html`, API history | low | S | – |
| 4 | Home = healthy / did / needs me | home answers none fully | three blocks: health from data, digest of last 24 h, queue (proposals, on-hold goals, failed jobs) | `index.html` | low | M | 2 |
| 5 | Navigation rework | 43 links, hidden at 1440, orphans | six groups (Home, Chat, Memory, Work, Operations, Settings), left rail from 1024 px, theme toggle and status always visible, link cron and health | `base.html`, `base.css` | medium | M | – |
| 6 | Fix `/soul` and `/swarm-recap` | 401, script error | proxy sets admin key for `admin/` paths regardless of client header; correct API base | `app.py`, `engine_swarm_recap.html` | medium (auth) | S | – |
| 7 | Memory area, step 1: Search + item panel | dead-end results | de-duplicate, quota per store, item panel with open, edit, forget | `memory_search.html`, API | medium | M | – |
| 8 | Memory area, step 2: Browse | five list pages | one list component with store switch; redirect old routes | `memories.html`, `memory_explorer.html`, `thoughts.html`, `working_memory.html`, `memory_library.html`, `app.py` | medium | L | 7 |
| 9 | Sources drawer in chat | no provenance | persist retrieved item ids per answer; chip and drawer | `engine_chat.html`, engine, API | medium | L | 7 |
| 10 | Scope and visibility fields | no privacy control | columns, filter, item toggle, header private-mode indicator | Memory templates, API, schema | high | L | 8, Review 4 |
| 11 | Memory Review queue | stale and duplicate data | queue with bulk actions; remove test fixtures | new template, API | medium | M | 8 |
| 12 | Memory Health page | 2 pages, 11 tabs | one page; drop the rest | `memory_cache.html`, `knowledge_cache.html`, `memory_consolidation.html` | low | M | – |
| 13 | Light theme pass | 1.0–2.5:1 components | replace fixed colours with tokens; darker muted token for dark; chart colours from tokens | `variables.css`, page styles | low | M | – |
| 14 | Reduce API load from pages | large responses, polling | paginate `/files/memories` and sentiment history server-side; stop polling when hidden; graphs opt-in; one shared poller | `memory_library.html`, `sentiment.html`, graph templates, API | low | M | – |
| 15 | Escape rendered content | unescaped HTML | `escapeHtml` in two templates, sanitise Markdown output | `memories.html`, `thoughts.html`, `engine_chat.html` | low | S | – |
| 16 | Correct wrong numbers | hub stats, session cost, totals, chat times | fix mappings, use message timestamps, label windows | `operations.html`, `sessions.html`, `engine_chat.html`, `memory_cache.html`, `index.html` | low | S | – |
| 17 | Phone overflow pass | ten pages overflow | wrap tables, `min-width:0` and `overflow-wrap` on cards, card layout for cron | page styles | low | M | – |
| 18 | Keyboard and labels | click handlers on `div`, unlabelled fields | buttons for rows, chips and cards; `aria-label` on fields and emoji buttons; 44 px targets | chat and memory templates | low | M | 8 |
| 19 | Self-host fonts and libraries | third-party requests | vendor Inter, Chart.js, marked, highlight.js; load vis-network only where used | `base.html`, `static/` | low | S | – |
| 20 | Stop exposing the API key | key in page, URL, console | proxy the WebSocket through the dashboard with a session cookie; remove the log line | `app.py`, `base.html`, `engine_chat.html` | high | L | – |

## Open questions for Najia

1. Which phone and browser do you use? The chat defect was measured in Chromium emulation only.
2. Are Grafana, Prometheus and PgAdmin meant to run? If not, they should leave the home page and the health page.
3. Do you use `/memory-graph`, `/embedding-explorer`, `/patterns`, `/sentiment`, `/creative-pulse`, `/rpg`, `/roundtable` often enough to keep them in the main menu?
4. Should sub-agent sessions appear in the chat list by default, or only your own conversations?
5. For "what did she learn this week", is a daily digest enough, or do you want to approve each new fact?
6. Which memories count as private: everything from chat, anything naming a person, or only items you mark?
7. Should a remote model ever receive items from the KV and semantic stores, and should the chat show that before sending?
8. Is the $8743.60 on `/sessions` an estimate at list price or an error?
9. Is the light theme a real daily use, or only occasional? It decides the priority of ticket 13.
10. May the dashboard be unreachable from outside the Mac, so that ticket 20 can rely on a local session cookie?

## Screenshot index

Folder: `~/.copilot/session-state/8fd58086-bc2e-4375-861f-2a9cd80f4705/files/ux/` (102 files). Desktop is 1440×900, phone is 390×844 at 2×, full page unless noted. **[P]** = personal or chat content visible, do not share. **[p]** = memory or conversation text visible, not fully inspected, treat as private.

- `activities_desktop_light.png` — activity list, desktop light. [p]
- `agent-manager_desktop_light.png` — agent manager, desktop light.
- `agents_desktop_light.png` — agents, desktop light.
- `chat_desktop_dark.png` — chat, most recent session open, desktop dark. **[P]**
- `chat_desktop_light.png` — chat, most recent session open, desktop light. **[P]**
- `chat_expanded_desktop_dark.png` — chat, thinking panel and tool card expanded (viewport), desktop dark. **[P]**
- `chat_expanded_desktop_light.png` — chat, thinking panel and tool card expanded (viewport), desktop light. **[P]**
- `chat_fold_phone_light.png` — chat, first screen on phone (viewport), phone light. **[P]**
- `chat_phone_dark.png` — chat, most recent session open, phone dark. Composer missing. **[P]**
- `chat_phone_light.png` — chat, most recent session open, phone light. Composer missing. **[P]**
- `chat_session_filter_empty_desktop_light.png` — chat, session filter with no match (viewport), desktop light. **[P]**
- `chat_sidebar_phone_light.png` — chat, session drawer open on phone (viewport), phone light. **[P]**
- `creative-pulse_desktop_light.png` — activity visualisation, desktop light.
- `embedding-explorer_desktop_dark.png` — embedding scatter plot, desktop dark.
- `embedding-explorer_desktop_light.png` — embedding scatter plot, desktop light.
- `embedding-explorer_phone_light.png` — embedding scatter plot, phone light.
- `heartbeat_desktop_light.png` — heartbeat, second cron interface, desktop light.
- `home_desktop_light.png` — home page, desktop light. [p]
- `home_phone_dark.png` — home page, phone dark. Document is 3249 px wide. [p]
- `home_phone_light.png` — home page, phone light. Document is 3249 px wide. [p]
- `knowledge-cache_desktop_dark.png` — KG cache metrics, desktop dark.
- `knowledge-cache_desktop_light.png` — KG cache metrics, desktop light.
- `knowledge-cache_phone_light.png` — KG cache metrics, phone light.
- `knowledge_desktop_dark.png` — knowledge graph, empty search-first state, desktop dark.
- `knowledge_desktop_light.png` — knowledge graph, empty search-first state, desktop light.
- `knowledge_phone_light.png` — knowledge graph, empty search-first state, phone light.
- `lessons_desktop_dark.png` — lessons with test fixtures, desktop dark.
- `lessons_desktop_light.png` — lessons with test fixtures, desktop light.
- `lessons_phone_light.png` — lessons with test fixtures, phone light.
- `memories_desktop_dark.png` — KV store cards, desktop dark. [p]
- `memories_desktop_light.png` — KV store cards, desktop light. [p]
- `memories_phone_light.png` — KV store cards, phone light. [p]
- `memory-cache_desktop_dark.png` — memory cache metrics, desktop dark.
- `memory-cache_desktop_light.png` — memory cache metrics, desktop light.
- `memory-cache_phone_light.png` — memory cache metrics, phone light.
- `memory-dashboard_desktop_dark.png` — consolidation dashboard, truncated summaries, desktop dark. [p]
- `memory-dashboard_desktop_light.png` — consolidation dashboard, truncated summaries, desktop light. [p]
- `memory-dashboard_phone_light.png` — consolidation dashboard, truncated summaries, phone light. [p]
- `memory-explorer_desktop_dark.png` — semantic store cards, desktop dark. [p]
- `memory-explorer_desktop_light.png` — semantic store cards, desktop light. [p]
- `memory-explorer_phone_light.png` — semantic store cards, phone light. [p]
- `memory-graph_desktop_dark.png` — memory graph, no labels, desktop dark.
- `memory-graph_desktop_light.png` — memory graph, no labels, desktop light.
- `memory-graph_phone_light.png` — memory graph, no labels, phone light.
- `memory-library_desktop_dark.png` — file list, names only, desktop dark.
- `memory-library_desktop_light.png` — file list, names only, desktop light.
- `memory-library_phone_light.png` — file list, names only, phone light.
- `memory-search_desktop_dark.png` — empty search page, desktop dark.
- `memory-search_desktop_light.png` — empty search page, desktop light.
- `memory-search_phone_light.png` — empty search page, phone light.
- `memory-search_results_desktop_dark.png` — search results for "NAS backup", desktop dark. **[P]**
- `memory-search_results_desktop_light.png` — search results for "NAS backup", desktop light. **[P]**
- `memory-search_results_phone_light.png` — search results for "NAS backup", phone light. **[P]**
- `memory-timeline_desktop_dark.png` — timeline charts, item keys only, desktop dark.
- `memory-timeline_desktop_light.png` — timeline charts, item keys only, desktop light.
- `memory-timeline_phone_light.png` — timeline charts, item keys only, phone light.
- `model-manager_desktop_light.png` — model manager (target of `/rate-limits`), desktop light.
- `model-usage_desktop_light.png` — model usage, desktop light.
- `model-usage_phone_light.png` — model usage, phone light.
- `models_desktop_light.png` — models and pricing, desktop light.
- `nav_memory_menu_desktop_light.png` — menu with Memory group open (viewport), desktop light.
- `nav_memory_menu_phone_light.png` — menu with Memory group open (viewport), phone light.
- `nav_open_desktop_light.png` — menu open (viewport), desktop light.
- `nav_open_phone_light.png` — menu open (viewport), phone light.
- `operations_agents_desktop_light.png` — agent management, desktop light.
- `operations_cron_desktop_light.png` — cron table, desktop light.
- `operations_cron_phone_light.png` — cron table, phone light.
- `operations_desktop_light.png` — operations hub with wrong counters, desktop light.
- `operations_focus_desktop_light.png` — focus profiles, desktop light.
- `operations_health_desktop_light.png` — system health, desktop light.
- `operations_health_phone_light.png` — system health, phone light.
- `patterns_desktop_light.png` — pattern history, desktop light. [p]
- `performance_desktop_light.png` — performance, desktop light.
- `proposals_desktop_light.png` — proposals, wider than the screen, desktop light.
- `proposals_phone_light.png` — proposals, wider than the screen, phone light.
- `records_desktop_light.png` — records browser, desktop light. [p]
- `roundtable_desktop_light.png` — roundtable, desktop light.
- `rpg_desktop_light.png` — RPG, desktop light.
- `search_desktop_light.png` — `/search` after redirect, same as memories, desktop light. [p]
- `security_desktop_light.png` — security events, table overflows, desktop light.
- `sentiment_desktop_light.png` — sentiment, conversation-derived text, desktop light. [p]
- `services_desktop_light.png` — services map, desktop light.
- `sessions_desktop_light.png` — session statistics, desktop light.
- `sessions_phone_light.png` — session statistics, phone light.
- `skill-graph_desktop_light.png` — skill graph, desktop light.
- `skill-health_desktop_light.png` — skill health, desktop light.
- `skill-health_phone_light.png` — skill health, phone light.
- `skill-stats_desktop_light.png` — skill statistics, desktop light.
- `social_desktop_light.png` — social posts, desktop light. [p]
- `social_phone_light.png` — social posts, phone light. [p]
- `soul_desktop_light.png` — failing page, 401, desktop light.
- `sources_desktop_light.png` — sources, desktop light.
- `sprint-board_desktop_light.png` — goals board, desktop light.
- `sprint-board_phone_light.png` — goals board, phone light.
- `swarm-recap_desktop_light.png` — failing page, script error, desktop light.
- `task-queue_desktop_light.png` — queue manager, empty, desktop light.
- `thoughts_desktop_dark.png` — thought cards, desktop dark. [p]
- `thoughts_desktop_light.png` — thought cards, desktop light. [p]
- `thoughts_phone_light.png` — thought cards, phone light. [p]
- `working-memory_desktop_dark.png` — working memory, includes operator-context entries, desktop dark. **[P]**
- `working-memory_desktop_light.png` — working memory, includes operator-context entries, desktop light. **[P]**
- `working-memory_phone_light.png` — working memory, includes operator-context entries, phone light. **[P]**
