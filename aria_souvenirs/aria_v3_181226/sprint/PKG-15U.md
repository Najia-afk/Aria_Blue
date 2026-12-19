# PKG 15-U — Creative Pulse looks right with little data
Points 3 · Budget 38 tool calls · Restart `aria-web` · Review: none · Model: routine

The owner, 2026-12-19, of the lower half of Creative Pulse (screenshot): "the pulse UI is beurk".
What she sees: a line chart with one point on an axis from 2.85 to 3.00; a bar chart of two bars
on an axis from 0 to 1.0; "Creative Skill Breakdown" as a wide chart where one bar (brainstorm,
3) fills the card and four skills show nothing; a feed table whose narrow columns break words
("brainst / orm", "brainstorm.star / t_session") and whose "Details" button is one letter wide
and five lines tall. Aria has written little here: three brainstorm rows today, two experiments
and one fact-check claim in all.

1. **No chart for a handful of values (1).** A chart is drawn only when it has at least the
   number of points that makes a shape (choose it, say it, keep it in one constant); under that,
   the card shows the values as figures: a count with its label and the time of the last one.
   Axes start at zero and step by whole numbers when the values are counts.
2. **The breakdown is a row, not a chart (1).** One tile for each creative skill with its count
   of the period and its last use; a skill with nothing is muted and says "none yet". The tile
   links to that skill's items below.
3. **The feed reads like the site's other lists (1).** No word broken in a short cell or a
   header; action and skill as one badge (`brainstorm · add_idea`); the description takes the
   width and is clamped to two lines with the full text on demand; "Details" is a normal button
   on one line; a work item shows its ticket state as the badge the Tickets page uses and opens
   the ticket; the table scrolls inside its card on a phone. Use the site's existing classes and
   colours; no new palette.
**Rules.** No new `innerHTML` with server data. Every figure is the API's or "not available". Do
not touch `NAVIGATION`, the home page, the flow files, the ticket, agent or model pages.
**Read first.** The Creative Pulse template and its script, `GET /creative/work` and
`/activities/visualization` (what they answer), `tests/unit/test_web_creative_pulse.py`, a page
of the site whose tables and tiles look right (`/tickets`, `/security`).
