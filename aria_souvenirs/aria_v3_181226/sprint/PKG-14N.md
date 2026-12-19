# PKG 14-N — Sentiment without the large model; memory guard; logging
Points 10 · Budget 95 tool calls · Restart `aria-api`, `aria-engine` · Review: none · Model: routine

1. **S-241 Sentiment without the 4B model (5).** An authenticated lookup, a threshold calibrated on rows the model already scored, with a share held out (B-100), and a quality check. The fallback is a catalog entry. Only messages written by people are scored (B-101 needs the session origin on the row: a scheduler prompt is stored as `user` today). Review 10, R10-02. The model server is not stopped here.
2. **S-245 Memory guard for the API container; bounded caches (3).** Review 10, R10-06; review 3, findings 12 and 13.
3. **S-246 Logging hygiene (2).** Review 10, R10-08: quieter access lines; the API key never appears in a logged URL (resolution C-14: the socket reads it from the query string).

**Read first.** `REVIEW-10-resources-observability.md` (R10-02, R10-06, R10-08), `REVIEW-3-context-cache-quota.md` (findings 12, 13), `aria_skills/sentiment_analysis/`, the sentiment routes in `src/api/routers/analysis.py`, `aria_engine/memory_cache.py`, the logging set-up (grep `basicConfig`).
