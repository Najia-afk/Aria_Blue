# PKG 14-I2 — Memory area, step 2; sources on chat answers
Points 13 · Budget 115 tool calls · Restart `aria-api`, `aria-web` · Review: none · Model: routine

1. **S-189 Browse, review queue, health (8).** Browse memories by class, source and time; a review queue for the operator (personal rows to keep or remove, superseded marks and their contests, rows withheld); a health view fed by `GET /data-health` and the retrieval canary. Review 5, findings 8, 11, 12. Read-only, except what the operator key already allows through existing routes (`PATCH /memory-scope/{kind}/{id}`): add no new path for which the proxy sends a key.
2. **S-190 A "Sources" drawer on chat answers (5).** For an answer in chat, show what was recalled into that turn, from the recall log (`GET /recall-log`, ids and similarities) with a link to the memory item panel of `/memory-search`. Review 5, finding 9.

**Rules for pages.** No new `innerHTML` with server data. Pages are linked in `NAVIGATION` (`src/web/app.py`). Every figure is the API's or "not available". The dashboard's content policy must pass (`tests/unit/test_web_security_headers.py`).
**Read first.** `REVIEW-5-ux.md` (findings 8, 9, 11, 12), `src/api/routers/recall_log.py`, `memory_scope.py`, `memory_validity.py`, `data_health.py`, the memory search template and its item panel, `src/web/templates/engine_chat.html` (how an answer is rendered).
