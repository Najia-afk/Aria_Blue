# PKG 14-H — Dashboard, operations
Points 12 · Budget 144 tool calls · Restart `aria-web` (and `aria-api` if a read route is added) · Review: none · Model: routine

**Goal.** The operator sees on the dashboard whether Aria is well, what she did and what needs a decision.

1. **S-183 Allowance and failed jobs, with the reason (3).** One place shows today's allowance from
   `GET /engine/allowance` (limit, used, hers now, the two reserves, `blocked_until`) and the scheduled
   jobs that failed or were skipped, each with its reason (the job row's last status and error, the
   heartbeat rows with status `error` or `skipped`). Each figure is the API's, with a label that says
   what it is, or the words "not available" (the rule of S-185).
2. **S-184 Home answers three questions (3).** Is she healthy; what did she do; what needs me
   (proposals waiting, consent queue entries, failed jobs). Review 5, finding 4.
3. **S-186 Navigation (3).** 43 links, some hidden at 1440 px: grouped, reachable at every width, and
   written once (one registry the templates read).
4. **S-192 Lighter pages (3).** Large responses and polling: pages ask for a page of rows, and poll
   less often when the tab is hidden. Review 5, finding 14.
5. **The web server's log line "Control server error … /nonexistent"**, on each start of `aria-web`:
   find the cause. If it is a setting in code, fix it; if it is in a compose file or the image, say so
   in the reply and change nothing.

**Rules for pages.** No new `innerHTML` with server data (text nodes or escaping). No new path for
which the proxy sends the operator or the admin key; the proxy rules of S-287 stay. No typed host
name or address. Page titles and routes stay; nothing is removed.
**Read first.** `REVIEW-5-ux.md` (findings 2, 3, 4, 5, 14), `src/web/app.py`, the base template and
the home template under `src/web/templates/`, `src/api/routers/engine_allowance.py`, the routes that
list jobs and heartbeats, `tests/unit/test_dashboard_numbers.py`, `tests/unit/test_web_proxy_keys.py`.
**Lead checks after deploy.** Each changed page answers 200 through the dashboard; the allowance
figures equal the API's.
