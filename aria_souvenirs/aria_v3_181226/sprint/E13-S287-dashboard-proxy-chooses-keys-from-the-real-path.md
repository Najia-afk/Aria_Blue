# S-287: The dashboard proxy chooses keys from the path the API will receive
**Epic:** E13 — Sprint 12 | **Priority:** P0 | **Points:** 1 | **Phase:** 1 (deploy batch 1, `aria-web`)

## What this changes for Aria
Nothing in her tools, prompts or answers: her agents call the API directly, not through the dashboard.
Her browser tool reads the same dashboard pages as today. A request to the dashboard whose path holds
`..`, `.` or an empty segment is answered 400 instead of being forwarded.

## Problem
`src/web/app.py`, function `api_proxy` (lines 88-140 at the tag `pre-s12-programme`):
- line 92 builds the upstream URL from the path as typed: `url = f"{_api_internal_url}/{path}"`;
- line 103 adds the operator key when the typed path starts with `goals` or `proposals` and the method
  is not GET; lines 106-107 add the admin key when the typed path starts with `admin/`;
- line 111 hands the URL to the HTTP client, which removes dot segments before sending:
  `requests.Request("GET", "http://host/admin/../maintenance").prepare().url` is
  `http://host/maintenance` (checked by the lead on 2026-12-18). The client also turns `%2e` into `.`
  before that step, so an encoded form that survives Flask's decoding is rewritten the same way.

So a request to the dashboard for `/api/admin/../<route>` reaches `<route>` with the admin key, and a
non-GET request for `/api/goals/../<route>` reaches `<route>` with the operator key. The dashboard has no
login today (S-148), so any caller that reaches it can do this. Routes behind the admin key outside
`/admin/`: `POST /maintenance` (runs ANALYZE; no data is changed) and `GET /table-stats`
(`src/api/routers/admin.py:273, 290`); after this wave also the three Telegram operator routes (S-150)
and the delete of usage rows (S-166). Found by the implementer of S-150 with the Flask test client.

## Root Cause
The key is chosen from one string and the request is sent with another: the decision reads the typed
path, the HTTP client normalises it afterwards. Prefix tests on text (`startswith`) stand in for "the
first segment is".

## Fix
`src/web/app.py`, function `api_proxy`, and one new test file. No other file.
1. Refuse the request with 400 and a short JSON error when the decoded path holds a backslash, or a
   segment that is empty, `.` or `..` (one trailing slash stays allowed, as today).
2. Choose the keys by the first segment of that path: the operator key when it is exactly `goals` or
   `proposals` and the method is not GET; the admin key when it is exactly `admin`. Every route of the
   API whose first segment begins with one of these words has exactly that segment (10, 5 and 1 routes;
   checked), so no legitimate request changes key.
3. Build the upstream URL from the segments, each percent-encoded, so that the client has nothing left
   to re-interpret: a literal `%2e` stays a literal segment for the API.
4. Headers: a browser may send only the `X-Aria-*` headers on a short list (the five trace headers of
   the skill-stats page and the test marker of S-144). Every other `X-Aria-*` header is dropped, so the
   identity headers of S-220a cannot be sent through the dashboard. This part was moved here from S-152.
As built: commit `940ced5` on the integration branch (`src/web/app.py`, function `api_proxy` and the
list `_browser_aria_headers` above it; `tests/unit/test_web_proxy_keys.py`, 24 cases). Run under the web
container's own package versions (Flask 3.1.3, Werkzeug 3.1.8, requests 2.34.2): 25 passed with the
file's neighbours; 10 of the cases fail on the proxy of the tag.

Tests (`tests/unit/test_web_proxy_keys.py`, the HTTP client replaced by a recorder): for
`admin/../maintenance`, `admin/%2e%2e/maintenance`, `admin/%252e%252e/maintenance`, `admin/./x`,
`admin//x`, `admin\\..\\x` and a POST to `goals/../maintenance`: either 400, or the recorded request
carries neither the admin key nor the operator key and its path is not `/maintenance`. For
`admin/services/x/restart`, a POST to `goals/abc`, a POST to `proposals/abc/review`, a GET of `goals`
and a GET of `memories`: the recorded URL and the keys are what they are at the tag.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer | ✅ | Web tier only; no API route changes |
| 2 | .env for secrets | ✅ | No key value is read, printed or logged; tests use dummy values |
| 3 | models.yaml single source | ❌ | No model reference |
| 4 | Docker-first testing | ✅ | Tests run on the host under the three environments; `aria-web` restarts with the batch |
| 5 | aria_memories only writable path | ❌ | Not touched |
| 6 | No soul modification | ❌ | Not touched |

## Dependencies
Before S-220a, S-152 and S-167 in the integration order: the routes of those tickets refuse on the
identity headers, which this ticket keeps a browser from sending. It does not replace S-148: the
dashboard still adds keys for any caller that reaches it.

## Verification
```bash
# 1. The new tests pass, and the web tests that exist still pass:
~/.aria_clones/run_suite.sh host <clone> s287
# EXPECTED: 0 failing ids

# 2. After the restart of aria-web, a climbing path is refused (no key is involved in a 400):
curl -s -o /dev/null -w '%{http_code}\n' --path-as-is 'http://localhost:5050/api/admin/../health'
# EXPECTED: 400
# and a normal page still loads:
curl -s -o /dev/null -w '%{http_code}\n' 'http://localhost:5050/api/health'
# EXPECTED: 200
```

## Rollback
Revert the commit and restart `aria-web`. No data is involved.

## Prompt for Agent
Read `src/web/app.py` lines 84-145 and the tests named above. Apply Fix 1 to 3 inside `api_proxy` only;
keep the header handling of S-152 and the error handling as they are. Write the test file. Run the three
suites. Constraints 1, 2 and 4 apply. Do not start the web application and do not call the live
dashboard; Verification 2 is the lead's, after the restart.
