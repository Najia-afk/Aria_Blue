# PKG 15-R — A proper README on the main page, and the docs reviewed
Points 5 · Budget 55 tool calls · Restart: none · Review: lead reads it · Model: careful writer

The owner, 2026-12-19: "after all is clean, do a proper README at the main page and review all
docs, with a screenshot of the architecture and the smooth graph". The repository is public.

1. **README.md (3).** The page a visitor reads first. In this order: one paragraph on what Aria is
   (an autonomous agent that runs on the owner's machine, with her own memory, tickets, schedule
   and guards) and what this repository holds; the screenshot of the live architecture diagram
   (`docs/images/architecture.png`, the lead adds the file: write the image line and a one-line
   caption) and the Tickets activity chart (`docs/images/tickets-activity.png`, same); how it is
   built (the five layers, as one short diagram in text or Mermaid, each layer with the folder
   that holds it); what she can do (memory with scopes and a private session, tickets with her own
   schedule and executor, skills, the model gateway and her allowance, the guards and the security
   events, the dashboard with its families of pages); quick start with Docker Compose, exactly as
   the compose file and `.env.example` allow today; where things are (a short map to `docs/`,
   `aria_mind/`, `aria_engine/`, `aria_skills/`, `src/`); how to change her safely (the six hard
   constraints, tests, the schema steps, deploys); licence and status. Every statement is checked
   against the code or the generated reference pages (`docs/reference/`): numbers (skills, routes,
   tables, pages) are read from them, not remembered. No claim about what is planned as if built.
   Under 250 lines. What the old README said that is still true and useful moves to the right
   page of `docs/`, with a link; nothing true is thrown away.
2. **The docs (2).** Read `docs/index.md` and every page it lists: fix dead links and wrong
   paths; a page that describes something that no longer exists (the Operations Hub, the three
   agent pages, the three model pages, goals as the only work items, pattern findings in memory,
   Moltbook as coming) gets its text brought up to date if that is a few lines, or one line at the
   top "Superseded on 19 December 2026 by <page>" if it is not; pages missing from the index are
   added. `STRUCTURE.md` gains today's new files and folders; `CHANGELOG.md` gains one entry for
   19 December 2026 listing what shipped (read `aria_mind/CHANGES.md` and the git log of the day).
   The top-level review reports of March stay as they are (history).
**Rules.** No key, token, address of a machine, home path or person's contact in any file. Do not
touch `aria_mind/soul/`, `aria_mind/SOUL.md`, `IDENTITY.md`, `GOALS.md`, `SECURITY.md`,
`aria_mind/CHANGES.md`, `.env`, `aria_models/models.yaml`, any code or test (if a docs test
exists, run it: `tests/unit/test_reference_docs.py` and what `docs` tests you find by listing
once). Plain words; no superlatives; no emoji in headings.
