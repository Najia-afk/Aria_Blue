# PKG 14-E — One reader per setting; limits in one group
Points 11 · Budget 105 tool calls · Restart `aria-api`, `aria-engine` · Review: none · Model: routine

1. **S-254 One reader per environment variable (3).** 16 names have two defaults today: each variable is read in one place with one default. Review 11, R11-05.
2. **S-257 One limits group in the engine configuration (5).** 103 constants, 10 defined twice: one group, read by the code that used the copies. Values do not change; a test compares before and after. Review 11, R11-08.
3. **S-258 Router list written once (1)** and **S-259 Skills: remove the parallel hand lists (2).** Review 11, R11-10, R11-11.

**Rules.** No value changes: this package moves where a value is written, never what it is. No name is added to `.env.example`. Other agents are editing `src/api/routers/` and `aria_engine/` now: keep each change small and local, and do not reformat.
**Read first.** `REVIEW-11-single-source-of-truth.md` (the four findings and their lists), `aria_engine/config.py`, `src/api/config.py`, `src/api/main.py`, `stacks/brain/ENV.md`.
