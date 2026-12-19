# PKG 15-M — The menu has families; every old page keeps its address
Points 5 · Budget 60 tool calls · Restart `aria-web` · Review: none · Model: routine

The owner, 2026-12-19: "optimise menu redundancy, knowing the old are often good". The menu has
48 links (Memory alone 18). The web server keeps no access log, so use cannot be counted.
The lead's decision: no page is rewritten and none loses its address. The header shows
**families**; a page of a family shows its siblings as a strip of tabs under the header.

1. **Families (3).** `NAVIGATION` in `src/web/app.py` gets one more level: group → family →
   pages. The header lists the families of a group (one entry each, leading to the family's first
   page); `base.html` draws, on every page of a family with more than one page, a strip of tabs
   with the family's pages, the current one marked (`aria-current="page"`), reachable by keyboard,
   scrolling sideways on a phone. The families, in this order:
   - (no group) Home `/` · Chat `/chat/`
   - **Memory**: Search (`/memory-search`) · Browse (Memories `/memories`, Semantic
     `/memory-explorer`, Working `/working-memory`, By class `/memory-browse`, Library
     `/memory-library`, Records `/records`) · Journal (Activities `/activities`, Thoughts
     `/thoughts`, Timeline `/memory-timeline`) · Graphs (Knowledge graph `/knowledge`, Memory graph
     `/memory-graph`, Embedding clusters `/embedding-explorer`) · Health (Memory health
     `/memory-health`, Review queue `/memory-review`, Consolidation `/memory-dashboard`, Memory
     cache `/memory-cache`, Knowledge graph queries `/knowledge-cache`)
   - **Work**: Tickets (Tickets `/tickets`, Sprint board `/sprint-board`, Proposals `/proposals`)
     · Insights (Lessons `/lessons`, Patterns `/patterns`, Sentiment `/sentiment`) · Creative
     Pulse (`/creative-pulse`) · Social (Social `/social`, Sources `/sources`, Roundtable
     `/roundtable`, RPG `/rpg`)
   - **Agents**: Agents (`/agents`) · Sessions (`/sessions`) · Focus profiles
     (`/operations/focus/`) · Skills (Health `/skill-health`, Graph `/skill-graph`, Stats
     `/skill-stats`)
   - **Operations**: Architecture (`/architecture`) · Schedule (Cron jobs `/operations/cron/`,
     Queue manager `/task-queue`, Allowance and failed jobs `/operations/allowance/`) · Health
     (System health `/operations/health/`, Heartbeat `/heartbeat`, Performance `/performance`) ·
     API docs (`/api/docs`)
   - **Settings**: Models (`/models`) · Security (`/security`) · Soul & Identity (`/soul`)
   A page that already has tabs of its own (`/agents`, `/models`, `/tickets`) keeps them; the
   family strip sits above and looks different enough not to be taken for them.
2. **Nothing is lost (1).** `nav_links()` still yields every page (tests and the registry use it).
   `tests/unit/test_web_navigation.py`: every address of `BEFORE`, `ORPHANS` and the redirect
   tables is still reachable in at most two clicks; the header has at most 22 entries; the marked
   link and group are right for a page deep in a family. A browser test at 1440 and 390 px.
3. **Pairs that show the same thing (1), in the report only.** Read the requests each page of a
   family sends and list the pairs that read the same routes (for instance Memories, Semantic and
   By class; Skill health and Skill stats; System health and Heartbeat) with one sentence on what
   each has that the other lacks. Remove nothing: the owner decides.
**Read first.** `src/web/app.py` (`NAVIGATION`, `_group`, `_section`, `_link`, `nav_links`, the
context the templates get), `templates/base.html` (header, phone menu), `static` styles of the
header, `tests/unit/test_web_navigation.py`, `test_web_accessibility*.py`, `test_web_lighter_pages.py`.
