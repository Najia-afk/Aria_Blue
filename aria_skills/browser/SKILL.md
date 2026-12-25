# aria-browser — Headless Browser Skill

**Layer:** 2 (Infrastructure) | **Category:** Browser | **Status:** Active

## Purpose

Headless browser access via the `aria-browser` (browserless/chromium) service. Navigate, snapshot, screenshot, and scrape web pages without needing a local browser binary.

## Configuration (env vars)

| Variable | Default | Description |
|----------|---------|-------------|
| `BROWSERLESS_URL` | `http://aria-browser:3000` | Browserless service URL |
| `BROWSERLESS_INTERNAL_PORT` | `3000` | Internal container port (used for URL construction) |
| `BROWSERLESS_TOKEN` | *(empty)* | Token of the service. Set it: the first-run scripts do |
| `ARIA_BROWSER_LAN_CIDRS` | *(empty)* | Private address ranges the browser may open |

## Tools

| Tool | Description |
|------|-------------|
| `navigate(url, wait_for?, timeout?)` | Fetch full page HTML, title, and HTTP status |
| `snapshot(url, selectors?)` | What a reader sees: title, headings, `stories` (links that carry a sentence, with their address) and text. A site that refuses automated readers answers a failure |
| `screenshot(url, full_page?)` | Capture PNG as base64 |
| `scrape(url, elements[])` | Extract specific elements by CSS selector |
| `open_tab(url)` | Open a page that stays open; answers a page id and an outline with a ref for each link, button and field |
| `act(page, action, target?, value?, say_yes?)` | click, type, select, press, scroll, back or wait on it; answers the new outline |
| `look(page, part?, screenshot?)` | The outline again, and on request a picture as a file |
| `close_tab(page)` | Close it |

## Usage

```python
# Registered tool call
browser__navigate({"url": "https://example.com"})
browser__snapshot({"url": "https://example.com"})

browser__scrape({"url": "https://example.com", "elements": [{"selector": "h1"}]})
```

## A page that stays open

```python
browser__open_tab({"url": "https://example.com"})                             # page p1
browser__act({"page": "p1", "action": "type", "target": "e3", "value": "snow"})
browser__act({"page": "p1", "action": "press", "value": "Enter"})
```

- **One browser for each agent in each chat**, private and without logins. At most 4 pages in it and 3 browsers in one process.
- **Kept:** the browser with its cookies goes after 5 minutes without a call (with a slow model at home after `LLM_LOCAL_TIMEOUT_SECONDS`, at most half an hour), after an hour in any case, with its last page and with the process.
  A screenshot is a file in `aria_memories/research/screenshots/`; the clean-up removes it after the days of `browser_screenshots` in
  `aria_models/workspace.yaml`.
- **Held by code:** every request, also of a click, a redirect, a frame, a new window or a script, passes the address check of the other tools.
  WebSockets do not work. No downloads, uploads or permissions. No text goes into a password field. Pages of social networks do not open. A captcha
  is told and left alone. To an address of `ARIA_BROWSER_LAN_CIDRS` nothing is sent, so a click on the dashboard cannot change it.
- **With several API processes** (`API_WORKERS` above 1) a page is known only to the process that opened it.

## Dependencies

- `websockets` — the DevTools connection of a page that stays open

- `httpx` — HTTP client for browserless API
- `aria-browser` Docker service (browserless/chromium v2)

## Notes

- Upgraded from `browserless/chrome` v1 → `ghcr.io/browserless/chromium` v2 in S-50
- Service URL always resolved from env vars — never hardcoded
- Use `navigate` for full HTML; use `snapshot` for structured content (lower token cost)
