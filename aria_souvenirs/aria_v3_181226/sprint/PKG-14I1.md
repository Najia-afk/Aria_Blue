# PKG 14-I1 — Memory area, step 1; accessibility; sessions and roundtables shown as they are
Points 13 · Budget 150 tool calls · Restart `aria-web` · Review: none · Model: routine

1. **S-188 Memory search with an item panel (5).** One page where the operator searches her memories
   and opens an item: its text, source, category, importance, dates and metadata. Read-only. The page
   never asks the API to count an access (S-181a: a page that reads a route writes nothing). Review 5,
   finding 7.
2. **S-191 Accessibility (5).** Light-theme contrast, overflow on a phone, keyboard reach and labels
   on controls. Review 5, findings 13, 17, 18.

3. **A session whose turn is running is not shown as empty (1).** The chat page greys out as a
   "ghost" every session with `message_count` 0 (`src/web/templates/engine_chat.html`, grep `isGhost`).
   The messages of a turn are stored when the turn ends, so a work cycle that runs for ten minutes is
   shown as a ghost while its delegate, which finished first, is shown as a session (seen by the
   owner on 2026-12-19 at 01:30 UTC). The session list says whether a turn is running (the API knows
   which sessions it is driving) and the page shows such a session as running. Delegated and
   scheduled sessions are hidden by default behind a toggle that states how many it hides (B-111),
   if that is not already so.

4. **A finished roundtable is drawn empty (2).** Seen by the owner on 2026-12-19, page Roundtable &
   Swarm, tab Visualize: the roundtable "Roundtable Architecture Review" of 2026-12-14 shows its
   title and the synthesis only, and the header says 22 roundtables, 4 swarms, 12 agents, 0 total
   turns, while the synthesis text says "6 turns, 2 rounds" and names a session id.
   Read in production by the lead (read-only): there is no roundtable table, a roundtable is a chat
   session; none is live, all are in the archive tables (22 scoped sessions with 307 messages, 17
   cron sessions, 1 of type roundtable, 4 of type swarm); the session id that the synthesis names is
   in neither table.
   - The detail and turns routes (`src/api/routers/engine_roundtable.py`) read archived sessions and
     messages as well as live ones.
   - The page drops every turn without a numeric `round` (`engine_roundtable.html`, grep
     `Number.isFinite`): it draws what is stored, and where nothing is stored it says that the turns
     of this roundtable were not kept, instead of an empty graph. The header's total is the API's
     figure, or "not available".
   - Find what removes the working session of a roundtable that a scheduled job runs (the id in the
     synthesis is gone). If it is one call that deletes where the rest of the engine archives, make
     it archive, with a test, and state the clean-up rule; otherwise report the place in your reply
     and change nothing there.

**Rules for pages.** No new `innerHTML` with server data (text nodes or escaping). No new path for
which the proxy sends the operator or the admin key. No typed host name or address. Page titles and
routes stay; nothing is removed.
**Read first.** `REVIEW-5-ux.md` (findings 7, 13, 17, 18), the memory templates under
`src/web/templates/` (grep `memor`), the base template and its style sheet, the search routes of
`src/api/routers/memories.py`, `tests/unit/test_dashboard_numbers.py`, `tests/unit/test_chat_phone_layout.py`.
**Not here.** Browse, review queue and health (14-I2). The sources drawer on chat answers (14-I3).
**Lead checks after deploy.** The page answers 200; a search returns rows; access counts of the
rows shown are equal before and after.
