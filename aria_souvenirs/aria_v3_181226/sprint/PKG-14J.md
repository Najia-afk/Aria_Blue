# PKG 14-J — Dashboard: scripts, headers, same origin
Points 7 · Budget 84 tool calls · Restart `aria-web` · Review: none · Model: routine

1. **S-193 Front-end scripts vendored, pinned and sanitised; rendered content escaped (3).** No script
   or style is loaded from another host: each library is a file in the repository with its version
   and licence recorded (open source, commercial use allowed: rule 7). Content that comes from the
   API, a model or a user is escaped or sanitised before it is rendered. Review 5, findings 15, 19;
   review 7, S7-03.
2. **C-3 Security headers and a content policy (3).** The web tier sets none today and pages can be
   framed. Set them in the web application (not in a Traefik template): no framing by another origin,
   no content-type sniffing, a referrer policy, and a content policy that every existing page passes
   as it is; a test loads each page route and checks the headers. Evidence:
   `COUNCIL-2-cybersecurity.md`, row C-3.
3. **Z-28 Same origin for writes (1).** Every non-GET through the web proxy passes a same-origin
   check (the `Origin` or `Referer` of the request is the dashboard's own); a request without either
   is refused. The socket's check waits for the login (S-148).

**Rules.** The proxy rules of S-287 stay (which key goes with which path). No compose file, no
Traefik template. Nothing is removed from a page.
**Read first.** `REVIEW-5-ux.md` (findings 15, 19), `REVIEW-7-stack-currency.md` (grep S7-03),
`src/web/app.py`, the base template (its script and style tags), `tests/unit/test_web_proxy_keys.py`.
**Lead checks after deploy.** Every page answers 200 with the headers; a write from the dashboard
still works (create and delete one test draft through the page's own call); no request leaves for
another host when a page loads.
