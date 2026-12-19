# S-187: `/soul` and `/swarm-recap` load again — each request carries the key its route is mounted behind
**Epic:** E13 — Sprint 12 | **Priority:** P1 | **Points:** 1 | **Phase:** 4
**Status:** Ready, not implemented (written 2026-12-18)

## What this changes for Aria
- None of her tools, arguments, answers or prompts change. Her `api_client` tools call the API directly (`aria_skills/api_client/__init__.py:64`) and never pass through the web proxy.
- When she opens her dashboard with the browser tool (port 5050, `aria_mind/TOOLS.md:94-95`), `/soul` shows the files of the four roots and `/swarm-recap` lists the swarm sessions, where both showed an error. The same holds for Najia.
- Nothing is withdrawn: service control on `/services` and the operator key on goal and proposal changes keep the keys they have today.

Baseline for every line number and BEFORE block: tag `pre-s12-programme` (commit `a5456c1`). Source: `reviews/REVIEW-5-ux.md`, findings 2 and 3 (R5-6); every statement below was checked again on 2026-12-18 with Flask's test client and a headless browser, without starting the application.

## Problem
1. **`/soul` loads nothing.** Its two requests, `GET /api/admin/files/<root>` (`src/web/templates/soul.html:126`) and `GET /api/admin/files/<root>/<path>` (`:216`), are answered 401; the page prints "Failed to load SOUL.md: 401".
2. **`/swarm-recap` shows an error instead of the list.** The browser reports `Identifier 'API_BASE' has already been declared`; the list request goes to `/engine/roundtable?page=1&page_size=100`, without the `/api` prefix, and the dashboard answers 404 (`src/web/templates/engine_swarm_recap.html:87`, `:105`). The live database holds 4 swarm sessions the page should list (read-only count, 2026-12-18).

## Root Cause
**`/soul`: the proxy sends the admin key to routes that are mounted behind the standard key.**
- The API mounts the file browser behind the standard key (`src/api/main.py:657`, routes at `src/api/routers/admin.py:221-268`); `require_api_key` answers 401 to any other value (`src/api/auth.py:68-69`). Only service control is behind the admin key (`main.py:656`, `admin.py:66`).
- The web proxy sends the admin key to every path that starts with `admin/` (`src/web/app.py:104-106`).
- The test at `:104`, `'X-API-Key' not in upstream_headers`, was meant to respect the key the page adds to every call (`src/web/templates/base.html:551-566`). It is always true: Werkzeug hands that header over as `X-Api-Key`, and `upstream_headers` is a plain dict (`:94-97`). The proxy then adds `X-API-Key` with the admin key, and `requests` sends one value per header name, the last one. Seen with the test client: the dict holds `X-Api-Key: <browser>` and `X-API-Key: <admin>`; the request on the wire carries the admin key.
- The review has it the other way round (its cause is marked HYPOTHESIS): the admin-key branch always takes effect, and that is what breaks the page. Its proposed change, "proxy sets admin key for `admin/` paths regardless of client header", is what the proxy does today.
- History: the file routes moved from the admin key to the standard key on 2026-02-27 (commit `b29a9b2`); the proxy rule of the day before (`1de5cae`) stayed. Through Traefik the page works, because that path does not pass this proxy and Traefik adds the standard key (`stacks/brain/traefik-dynamic.template.yaml:210-213`). `/memory-library` works on port 5050 because it reads the alias `/files/memories` (`admin.py:228`), which does not start with `admin/`.

**`/swarm-recap`: the script is sent twice and reads a name nobody sets.**
- `{% block extra_js %}` opens inside `{% block content %}` (`engine_swarm_recap.html:48`, `:85`; both close at `:208-209`). Jinja renders a nested block in place and also fills the parent's block of that name (`base.html:686`). The rendered page holds the script twice: inside `<main>`, before the base configuration (`base.html:537-566`) has run, and again at the end, where `const API_BASE` is declared a second time and the browser rejects the script.
- Line 87 reads `window.API_BASE_URL`. No script sets it: `base.html:539` declares a `const`, which is not a property of `window`, and `:540` sets `window.ARIA_API_BASE_URL`, the name the other templates read. `API_BASE` is the empty string.

## Fix
### 1. `src/web/app.py`: the admin key goes only to the routes the API mounts behind it
**BEFORE** (lines 104-108)
```python
            if 'X-API-Key' not in upstream_headers:
                if path.startswith('admin/') and _admin_key:
                    upstream_headers['X-API-Key'] = _admin_key
                elif _api_key:
                    upstream_headers['X-API-Key'] = _api_key
```
**AFTER**
```python
            # The proxy chooses the API key; a key header sent by the browser is never forwarded.
            # The admin key goes only to service control, the one route family the API mounts
            # behind it (admin_router in src/api/main.py). The file browser under admin/files/ is
            # mounted behind the standard key (files_router): sent the admin key, it answered 401
            # and /soul could not load (S-187).
            upstream_headers = {k: v for k, v in upstream_headers.items() if k.lower() != 'x-api-key'}
            if path.startswith('admin/services/') and _admin_key:
                upstream_headers['X-API-Key'] = _admin_key
            elif _api_key:
                upstream_headers['X-API-Key'] = _api_key
```
The browser's copy was never what reached the API (the proxy's value replaced it inside `requests`); dropping it says so in the code, as line 101 already does for `X-Operator-Key`, and no longer depends on the spelling of a header name. With both keys configured, as on this host, the request on the wire is the same as today for every path except `admin/files/…`.

### 2. `src/web/templates/engine_swarm_recap.html`: one script, after the base configuration
**BEFORE** (lines 83-87)
```html
</div>

{% block extra_js %}
<script>
const API_BASE = window.API_BASE_URL || '';
```
**AFTER**
```html
</div>
{% endblock %}

{% block extra_js %}
<script>
const API_BASE = window.ARIA_API_BASE_URL;
```
**BEFORE** (lines 207-209)
```html
</script>
{% endblock %}
{% endblock %}
```
**AFTER**
```html
</script>
{% endblock %}
```
`window.ARIA_API_BASE_URL` is the configured value (`API_BASE_URL` of the container, `app.py:35`, `base.html:539-540`); no path is typed in the template. `soul.html` needs no change.

### Which key each request carries
| Request | Before | After | The API asks for |
|---|---|---|---|
| `/soul`: `GET /api/admin/files/<root>` and `…/<root>/<path>` (`soul.html:126`, `:216`) | `X-API-Key` = admin key, answered 401 | `X-API-Key` = standard key, set by the proxy | standard key (`main.py:657`) |
| `/swarm-recap`: `GET /api/engine/roundtable?page=1&page_size=100` and `GET /api/engine/roundtable/swarm/<id>` (`engine_swarm_recap.html:105`, `:139`) | never reached the proxy (no `/api` prefix) | `X-API-Key` = standard key, set by the proxy | standard key (`main.py:688`) |
| Unchanged: `POST /api/admin/services/<id>/<action>` (`services.html:549`) | admin key | admin key | admin key (`main.py:656`) and `X-Admin-Token` |
| Unchanged: any change (not GET) under `goals…` or `proposals…` (`app.py:102-103`) | standard key, plus `X-Operator-Key` = admin key | the same | operator check (`src/api/auth.py:88-98`) |

None of the four repaired requests carries `X-Operator-Key`. After this ticket the admin key leaves the proxy in the two unchanged cases only. Before, it also went to the eight file routes: the set of paths gets smaller, and no path is added. The admin key is in no page (asserted by the test); the standard key stays where it is today (`base.html:542`, S-148).

### 3. Tests
**NEW FILE `tests/test_soul_and_swarm_pages.py`**
```python
"""S-187: /soul and /swarm-recap. No live service, no network.

The web proxy is called through Flask's test client with the upstream call recorded, so the tests see
which key would leave the proxy. The pages are rendered by the same client and opened in a headless
browser with the API answered by the test.
"""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from requests.structures import CaseInsensitiveDict

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "web" / "static"
ORIGIN = "http://aria.test"
STANDARD, ADMIN = "standard-key-of-the-test", "admin-key-of-the-test"
BROWSER = {"X-API-Key": "sent-by-the-browser", "X-Operator-Key": "sent-by-the-browser"}
MARKED_STUB = "window.marked = { parse: text => '<p>' + String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;') + '</p>' };"


@pytest.fixture
def dashboard(monkeypatch):
    """The dashboard application's test client, and every call the proxy would send upstream."""
    for name, value in {"SECRET_KEY": "session-of-the-test", "SERVICE_HOST": "localhost", "API_BASE_URL": "/api",
                        "ARIA_API_KEY": STANDARD, "ARIA_ADMIN_KEY": ADMIN}.items():
        monkeypatch.setenv(name, value)
    specification = importlib.util.spec_from_file_location("aria_web_s187", ROOT / "src/web/app.py")
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    application = module.create_app()
    application.template_folder = str(ROOT / "src/web/templates")
    application.config.update(TESTING=True)
    sent = []

    def upstream(method, url, headers, **_):
        sent.append({"method": method, "url": url, "headers": dict(headers)})
        return SimpleNamespace(content=b"{}", status_code=200, headers={"content-type": "application/json"})

    monkeypatch.setattr(module.http_requests, "request", upstream)
    return SimpleNamespace(client=application.test_client(), sent=sent)


@pytest.mark.parametrize("method, path, api_key, operator_key", [
    # The file browser of /soul and the two calls of /swarm-recap carry the standard key.
    ("GET", "admin/files/mind", STANDARD, None), ("GET", "admin/files/mind/SOUL.md", STANDARD, None),
    ("GET", "admin/files/memories", STANDARD, None), ("GET", "admin/files/agents/aria/notes.md", STANDARD, None),
    ("GET", "admin/files/souvenirs", STANDARD, None),
    ("GET", "engine/roundtable", STANDARD, None), ("GET", "engine/roundtable/swarm/abc", STANDARD, None),
    # A path that only looks privileged gets nothing more.
    ("GET", "admin", STANDARD, None), ("POST", "admin/other", STANDARD, None), ("POST", "maintenance", STANDARD, None),
    ("GET", "table-stats", STANDARD, None), ("POST", "soul/HEARTBEAT.md", STANDARD, None), ("DELETE", "model-usage/1", STANDARD, None),
    # Unchanged: the two cases in which the admin key leaves the proxy.
    ("POST", "admin/services/aria-web/restart", ADMIN, None),
    ("POST", "goals", STANDARD, ADMIN), ("PATCH", "proposals/1", STANDARD, ADMIN), ("GET", "goals", STANDARD, None),
])
def test_which_key_leaves_the_proxy(dashboard, method, path, api_key, operator_key):
    assert dashboard.client.open(f"/api/{path}", method=method, headers=BROWSER).status_code == 200
    [call] = dashboard.sent
    assert call["url"].endswith(f"/{path}")
    on_the_wire = CaseInsensitiveDict(call["headers"])  # as `requests` sends it: one value per name, the last one
    assert on_the_wire.get("X-API-Key") == api_key
    assert on_the_wire.get("X-Operator-Key") == operator_key


def test_key_headers_sent_by_the_browser_are_dropped_not_forwarded(dashboard):
    dashboard.client.get("/api/admin/files/mind", headers=BROWSER)
    dashboard.client.post("/api/goals", headers=BROWSER)
    assert len(dashboard.sent) == 2 and all("sent-by-the-browser" not in call["headers"].values() for call in dashboard.sent)


def test_pages_hold_no_admin_key_and_the_swarm_script_runs_once_after_the_base_configuration(dashboard):
    soul, swarm = (dashboard.client.get(path).get_data(as_text=True) for path in ("/soul", "/swarm-recap/abc"))
    assert ADMIN not in soul and ADMIN not in swarm
    assert swarm.count("const API_BASE = window.ARIA_API_BASE_URL;") == 1 and swarm.count("function loadSwarmList") == 1
    assert swarm.index("</main>") < swarm.index("const API_BASE_URL = ") < swarm.index("const API_BASE = ")
    assert 'const SESSION_ID = "abc";' in swarm


def open_page(request, dashboard, path, api, theme):
    """Open a rendered dashboard page in a headless browser; `api` maps an /api path to its JSON answer."""
    pytest.importorskip("playwright.sync_api")
    pytest.importorskip("pytest_playwright")
    page = request.getfixturevalue("page")
    html = dashboard.client.get(path).get_data(as_text=True)
    seen = SimpleNamespace(page=page, errors=[], requests=[])
    page.on("pageerror", lambda error: seen.errors.append(str(error)))

    def serve(route):
        url = urlsplit(route.request.url)
        if f"{url.scheme}://{url.netloc}" != ORIGIN:
            route.fulfill(status=200, content_type="application/javascript", body=MARKED_STUB if url.path.endswith("marked.min.js") else "")
        elif url.path == path:
            route.fulfill(status=200, content_type="text/html", body=html)
        elif url.path.startswith("/static/") and (STATIC / url.path[len("/static/"):]).is_file():
            route.fulfill(path=str(STATIC / url.path[len("/static/"):]))
        else:
            seen.requests.append(url.path + (f"?{url.query}" if url.query else ""))
            route.fulfill(status=200 if url.path in api else 404, content_type="application/json", body=json.dumps(api.get(url.path, {})))

    page.route("**/*", serve)
    page.add_init_script(f"localStorage.setItem('aria-theme', '{theme}')")
    page.goto(f"{ORIGIN}{path}")
    return seen


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_swarm_recap_lists_swarm_sessions_through_the_api_prefix(request, dashboard, theme):
    listing = {"items": [
        {"session_id": "s-1", "session_type": "swarm", "title": "Swarm: first", "message_count": 7, "created_at": "2026-01-01T00:00:00+00:00"},
        {"session_id": "r-1", "session_type": "roundtable", "title": "Roundtable: other", "message_count": 3},
        {"session_id": "s-2", "session_type": "swarm", "title": "Swarm: second", "message_count": 2},
    ], "total": 3, "page": 1, "page_size": 100, "has_more": False}
    seen = open_page(request, dashboard, "/swarm-recap", {"/api/engine/roundtable": listing}, theme)
    seen.page.wait_for_selector(".swarm-row", timeout=5000)
    assert seen.page.locator(".swarm-topic").all_text_contents() == ["Swarm: first", "Swarm: second"]
    assert seen.page.locator("#list-sync").text_content() == "2 swarm sessions"
    assert "/api/engine/roundtable?page=1&page_size=100" in seen.requests
    assert not [r for r in seen.requests if not r.startswith("/api/")]
    assert seen.page.evaluate("document.documentElement.getAttribute('data-theme')") == theme
    assert seen.errors == []


def test_swarm_recap_detail_and_soul_render_what_the_api_returns(request, dashboard):
    recap = {"session_id": "s-1", "topic": "first", "participants": ["aria", "analyst"], "iterations": 1, "vote_count": 1,
             "consensus": "agreed text", "consensus_score": 0.8, "converged": True, "total_duration_ms": 1500,
             "votes": [{"agent_id": "analyst", "iteration": 0, "content": "<b>vote text</b>", "vote": "agree", "confidence": 0.9, "duration_ms": 12}]}
    seen = open_page(request, dashboard, "/swarm-recap/s-1", {"/api/engine/roundtable/swarm/s-1": recap}, "dark")
    seen.page.wait_for_selector(".vote-card", timeout=5000)
    assert seen.page.locator("#recap-topic").text_content() == "first"
    assert seen.page.locator(".vote-content").text_content() == "<b>vote text</b>"
    assert seen.errors == []

    files = {"/api/admin/files/mind": [{"path": "SOUL.md", "type": "file", "size": 2048, "mtime": 0}],
             "/api/admin/files/mind/SOUL.md": {"path": "SOUL.md", "content": "# Soul\n\nfirst line of the file"}}
    seen = open_page(request, dashboard, "/soul", files, "light")
    seen.page.wait_for_function("document.getElementById('soul-content').textContent.includes('first line of the file')", timeout=5000)
    assert seen.page.locator("#tree-mind .file-tree-item").all_text_contents() == ["📄SOUL.md2.0k"]
    assert {"/api/admin/files/mind", "/api/admin/files/mind/SOUL.md"} <= set(seen.requests)
    assert seen.errors == []
```
On a copy of the tag 11 of the 22 cases fail: the five `admin/files/…` rows and `admin/other` (admin key on the wire), the dropped-header test, the page test and the three browser tests. With the fix all 22 pass. The fixture is named `dashboard` on purpose: `tests/conftest.py:90-99` defines a fixture `web` that calls the live dashboard. Without Playwright the three browser tests skip and the 19 others still run.

### The council's conditions (COUNCIL-2 row S-187; BALLOT-2 condition 7; RESOLUTION section 7, condition 3)
- **"No new path for which the web proxy sends the admin key"; "do not fix `/soul` by sending the admin key for more paths": met.** The fix sends it to fewer paths; the parametrised test is the guard.
- **"No new `innerHTML` with server data, new fields escaped": met.** No `innerHTML` and no field is added. `soul.html:221` (`marked.parse` into `innerHTML`, no sanitiser) exists today and belongs to S-193. On `/swarm-recap` text passes through `esc()`; the values inserted without it are counts, a UUID and one of four vote words set by the server (`src/api/routers/engine_roundtable.py:82-90`, `aria_engine/swarm.py:461`).
- **"Remove the unused write route (`src/api/routers/admin.py:123-150`)": not done here, for two reasons.** (1) It is an API change and batch 4 restarts `aria-web` only. (2) The route is not unused: the Save button of the HEARTBEAT.md tab on `/heartbeat` posts to it (`src/web/templates/heartbeat.html:145`, `:981-1009`, with the standard key). On this host it cannot write: the compose file mounts `aria_mind` read-only into `aria-api` (`stacks/brain/docker-compose.yml:563`), so the write at `admin.py:137` fails and the route answers 500. The closest thing that can be done: this ticket adds no write path and sends that route no stronger key (test row `POST soul/HEARTBEAT.md`); the removal goes into the next ticket that restarts `aria-api`, as one change: delete `SoulFileUpdate` and `write_soul_file` (`admin.py:31-32`, `:123-149`) together with the Save button and `saveHeartbeatArtifact()` on the page. No tool of hers calls the route (no match for `/soul/` under `aria_skills/`).

### Not changed, on purpose
- The list of `/swarm-recap` shows "—" for status and convergence: `RoundtableSummary` has neither field (`engine_roundtable.py:82-90`). A swarm read back from the database shows the fixed values the route returns (consensus 0 %, "Diverged", 0.0 s, every vote "extend" at 50 %, `:1077-1100`). Both need the API; they are listed in S-185.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | The dashboard stays a client of the API: page → `/api` proxy → FastAPI route. No data access is added to Flask; no skill and no API file changes. |
| 2 | .env for secrets | ✅ | Both keys are read from the container's environment (`app.py:42-43`) and are written nowhere; the test asserts that the admin key is in neither page. No env file is read or changed. |
| 3 | models.yaml single source of truth | ❌ | No model involved. |
| 4 | Docker-first | ✅ | `app.py` and the templates are bind-mounted into `aria-web` (`docker-compose.yml:462-464`). No compose file changes. Tests in the host venv with explicit paths. |
| 5 | aria_memories only writable path | ❌ | Nothing is written. |
| 6 | No soul modification | ✅ | `/soul` shows files of `aria_mind/` through routes that only read (`admin.py:202-268`); no file under `aria_mind/` is touched and no write path is added. |

## Dependencies
- None blocks this ticket: every route it uses exists at the tag.
- S-152 (batch 1) replaces line 101 of `src/web/app.py` by one line. The BEFORE block of Fix 1 starts at line 104 and keeps its place.
- S-148 (owner login) later replaces authority by path in this block altogether (COUNCIL-2, S-148, items 7 and 8).

## Verification
```bash
cd ~/aria
# 1. Keys, pages and the two pages in a headless browser (host venv, explicit path).
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x .venv/bin/python -m pytest tests/test_soul_and_swarm_pages.py
# EXPECTED last line: 22 passed
# 2. The existing test of app.py and the base template.
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x .venv/bin/python -m pytest tests/test_memory_library.py
# EXPECTED last line: 2 passed
# 3. The path rule and the API base.
grep -c "startswith('admin/')" src/web/app.py; grep -c "startswith('admin/services/')" src/web/app.py
# EXPECTED: 0 then 1
grep -n "const API_BASE = " src/web/templates/engine_swarm_recap.html
# EXPECTED: 88:const API_BASE = window.ARIA_API_BASE_URL;
# 4. AFTER THE OWNER'S RESTART of aria-web: two reads from inside the container, through the proxy.
docker exec aria-web python -c "
import os, urllib.request
port = os.environ.get('WEB_INTERNAL_PORT', '5000')
for path in ('/api/admin/files/mind', '/api/engine/roundtable?page=1&page_size=1'):
    print(urllib.request.urlopen(f'http://localhost:{port}{path}').status, path)"
# EXPECTED: 200 /api/admin/files/mind
#           200 /api/engine/roundtable?page=1&page_size=1
# (before the restart the first line is an HTTPError 401: the old process is still running)
```
Step 4 is the owner's; the implementing agent runs 1 to 3 and makes no request. List the new file after `tests/unit` and `tests/skills` in the host suite: once a browser test has run, `asyncio.run` fails in the same pytest process (true at the tag for `tests/test_chat_activity_dom.py`).

## Rollback
Revert this ticket's commit, then `docker restart aria-web` under the deploy rule (the template is read from disk at once; `app.py` is loaded when a worker starts). Nothing is stored.

## Prompt for Agent
You implement S-187 in your clone of the Aria repository. Change two files and add one test file; restart nothing.

**Read first**
- `src/web/app.py` lines 35-63 (keys and configuration), 88-141 (the `/api` proxy).
- `src/web/templates/engine_swarm_recap.html` lines 48-99 and 205-209; `src/web/templates/base.html` lines 509-513, 537-566, 686.
- `src/web/templates/soul.html` lines 122-134 and 210-239 (read only; it does not change).
- `src/api/main.py` lines 640-657 and 688; `src/api/routers/admin.py` lines 21-25, 66, 221-268 (read only).
- `tests/test_memory_library.py` lines 11-22 (how a test loads the web application).

**Steps**
1. Apply Fix 1 to `src/web/app.py` lines 104-108, by exact text. Do not touch lines 94-103.
2. Apply the two blocks of Fix 2 to `src/web/templates/engine_swarm_recap.html`, by exact text.
3. Create `tests/test_soul_and_swarm_pages.py` exactly as given.
4. Run Verification 1 to 3 and compare with the expected output. Report the diff.

**Constraints that apply:** (1) web tier only: no file under `src/api/`, no skill. (2) Never print, log or write a key; never read `stacks/brain/.env`; no key, host name or URL typed into a template. No new path may receive the admin key. (4) Tests in the host venv with the explicit paths above; never `pytest tests/`; do not start the web application, do not open the live dashboard, no request to `localhost:5050` or `localhost:8000`; no docker command. (6) No file under `aria_mind/`.

**Deploy (owner's action):** the template is live at the fast-forward; `src/web/app.py` needs the `docker restart aria-web` of batch 4 (never a bare `docker compose up -d`). Then Verification 4.
