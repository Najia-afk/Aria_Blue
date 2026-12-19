# PKG 13-A2 — Versioned schema steps; indexes the ORM does not know
Points 5 · Budget 60 tool calls · Restart `aria-api` · Review: none · Model: top

**Goal.** Every schema step has a number and runs once, so the ticket tables of 13-B arrive by the
same path on this host and on an empty database.

1. **S-207 Versioned schema steps (3).** The steps of `ensure_schema()` get an order and a record of
   what ran (a table created by the first step). A step that ran is not run again; a step added later
   runs once at the next start. The start still reports how many ran and that none failed (S-282:
   time limits and visible failure stay as they are). B-84: a long or destructive step is never a
   start-up step: `ensure_schema()` is one transaction and cannot build an index concurrently; such a
   step is an operator command with a dry run. On this host the record starts as "all present steps
   ran": the first start after the deploy must run no statement that changes an existing table.
2. **DA-10 (2).** Five indexes exist only in the init SQL (`stacks/brain/init-scripts/`), one of them
   the unique index behind message de-duplication (`aria_engine/streaming.py`, grep `ON CONFLICT`).
   Declare them in the ORM so an empty database gets them from `ensure_schema()` alone; nothing is
   created or changed on this host, where they exist. Evidence: `COUNCIL-3-data-architecture.md`, "D-10".

**Read first.** `src/api/db/session.py` (whole), `src/api/db/models.py` (index declarations),
`stacks/brain/init-scripts/01-aria-data.sql`, `02-aria-engine.sql`, `tests/unit/test_schema_bootstrap.py`,
`REVIEW-7-stack-currency.md` (grep S7-12).
**Not here.** Any new table of a feature. Dropping or renaming anything.
**Lead checks after deploy.** Start log: steps ran, 0 failed; a second restart runs 0 steps; invalid
indexes 0; `\d` of the five indexes unchanged.
