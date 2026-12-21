# E15-S298: Use the chat viewport and soften light surfaces
**Epic:** E15 - Chat workspace | **Priority:** P1 | **Points:** 3 | **Phase:** 1
**Status:** Implemented and browser-verified in isolation; not deployed. Docker acceptance remains open.

## What this changes for Aria

Nothing in her prompts, tools, allowance or decisions changes. The operator gets
a full-window chat workspace and a less glaring light theme. The dark palette,
phone drawer, existing scrolling and all agent capabilities remain available.

## Problem

- `src/web/static/css/base.css:76-87` caps both `main` and `.container` at
  1400px and pads both. `src/web/templates/base.html:240-246` nests those wrappers.
  At 1920px the real-browser measurement places the chat's left edge at 324px;
  at 2560px it is 644px. This is lost workspace, not a screenshot scale effect.
- `src/web/templates/engine_chat.html:10-11` budgets the viewport minus the
  header but ignores the wrappers' vertical padding and the desktop footer.
- The same template caps message, composer and metadata rows at 900px
  (`:96`, `:523`, `:614`).
- `src/web/static/css/variables.css:134-138` uses pure white for secondary and
  elevated surfaces; primary surface luminance is 0.954.

## Root Cause

The chat inherits a document-reading layout, with mobile-only wrapper overrides
at `engine_chat.html:1080-1081`. Desktop never receives them. A fixed subtraction
for header height is independent of the actual header/banners. The shared light
tokens use white rather than a layered low-glare palette.

## Fix

All line references are the inspected pre-change source; re-read before applying.

### `src/web/templates/engine_chat.html:7-13`

BEFORE:
```css
/* ── Chat Layout ─────────────────────────────────────────────── */
.chat-container {
    display: flex;
    height: calc(100vh - 64px);
    height: calc(100dvh - 64px);
    overflow: hidden;
}
```

AFTER:
```css
/* ── Chat Layout ─────────────────────────────────────────────── */
body:has(.chat-container) {
    height: 100vh;
    height: 100dvh;
    min-height: 0;
    display: flex;
    flex-direction: column;
    overflow: hidden;
}
body:has(.chat-container) > header { flex-shrink: 0; }
body:has(.chat-container) > footer { display: none; }
main:has(.chat-container) {
    flex: 1;
    display: flex;
    width: 100%;
    max-width: none;
    min-height: 0;
    padding: 0;
}
main:has(.chat-container) > .container {
    flex: 1;
    display: flex;
    flex-direction: column;
    max-width: none;
    min-width: 0;
    min-height: 0;
    padding: 0;
}
.chat-container {
    flex: 1;
    min-height: 0;
    display: flex;
    overflow: hidden;
}
```

In the three rules `.message`, `.chat-input-wrapper`, `.chat-input-meta`
(`engine_chat.html:91-99`, `:522-528`, `:611-619`) replace each exact declaration:

BEFORE:
```css
    max-width: 900px;
```
AFTER:
```css
    width: 100%;
```

Remove redundant mobile declarations at `engine_chat.html:1051,1080-1081`:
```diff
-    body > footer { display: none; }
-    main:has(.chat-container) { padding: 0; }
-    .container:has(> .chat-container) { padding: 0; }
```
Keep the phone drawer, overflow containment and safe-area inset rules.

### `src/web/static/css/variables.css:133-157,178`

The declarations below change only inside `[data-theme="light"]`:
```diff
-    --bg-primary: #f8fafc;
-    --bg-secondary: #ffffff;
-    --bg-tertiary: #f1f5f9;
-    --bg-elevated: #ffffff;
-    --bg-hover: #e2e8f0;
+    --bg-primary: #e9edf3;
+    --bg-secondary: #f1f3f7;
+    --bg-tertiary: #e1e6ee;
+    --bg-elevated: #f3f5f8;
+    --bg-hover: #d7dfe9;
-    --text-dim: #5f6c80;
+    --text-dim: #566277;
-    --accent-primary: #585bec;
-    --accent-cyan: #0e7490;
+    --accent-primary: #4649cc;
+    --accent-cyan: #0b6177;
-    --header-bg: rgba(255, 255, 255, 0.8);
+    --header-bg: rgba(241, 243, 247, 0.94);
```

## Acceptance criteria

- At 1280, 1920 and 2560px, in both themes, the chat container spans the viewport.
  Message/composer rows use the available column with at most 48px combined inset.
- At 390x844 and desktop 900px height, the composer is visible, the page has at
  most one pixel vertical overflow, and both ends of a long transcript are reachable.
- Each light surface has relative luminance 0.75-0.92; every existing tested text
  token retains at least 4.5:1 contrast on primary/secondary/tertiary surfaces.
- Non-chat pages retain their document widths. The shared light palette changes
  deliberately across the site, without introducing a second theme source.

## Constraints

| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 0 | Aria stays autonomous | Yes | Presentation only; no tool withdrawn or veto added. |
| 1 | 5-layer architecture | No | No backend, database or skill changes. |
| 2 | Secrets in .env | Yes | No .env access or embedded secrets. |
| 3 | models.yaml source | No | No models referenced. |
| 4 | Docker-first testing | Yes | Test served template/static assets without extra containers beside production; Compose validation and deployment gates remain required. |
| 5 | aria_memories writable path | Yes | No agent writes; development only in isolated clone. |
| 6 | No soul modification | Yes | Identity and soul untouched. |
| 7 | Free/open dependencies | Yes | Existing CSS and browser test stack only; no runtime dependency added. |
| 8 | Modular, one source | Yes | Shared palette tokens; chat-scoped layout, not a site-wide width override. |
| 9 | Retention and cleanup | No | No runtime store, file upload or localStorage key added. |
| 10 | LiteLLM gateway | No | No model calls. |

## Dependencies

None. E15-S297 and E15-S299 also touch this template but own JavaScript, not layout;
integrate and run their browser checks together.

## Verification

From an isolated clone, with the development dependencies and Chromium installed:
```bash
python -m pytest tests/unit/test_chat_phone_layout.py tests/unit/test_accessibility_pass.py -q
# EXPECTED: 28 passed; no browser-test skips.
git diff --check
# EXPECTED: exit 0, no output.
```

The six desktop tests and luminance test must fail against the original source.
They already reproduced left insets 64/324/644px and primary luminance 0.954.
Do not treat skipped browser tests as passing. Do not start a parallel test
container on the production host; follow the deploy runbook for Docker validation.

### Shared-surface follow-up

Offline Chromium sampling of candidate `265b657` found that `/sessions` light
table headings fell from 4.72:1 with the former stylesheet to 4.27:1. The
page now uses the existing light primary text token for those headings; on the
primary, secondary and tertiary light surfaces they measure 9.53:1, 10.05:1
and 8.96:1 respectively. The same palette also worsened already-low contrast
of the session cost, ghost count and label, and agent badge. Those four
page-specific text colours now use the existing light-theme tokens and retain
their original dark colours. The former stylesheet on the candidate page had
already failed those four checks; they are not described as formerly passing.

The offline sample also found pre-existing dark-theme Home and Sessions labels
at 3.85:1, and ticket buttons breaking words at 390px. These remain unresolved,
not passing. Chart and API responses were stubbed; text over image backgrounds
was excluded. This sample is not a site-wide accessibility audit or Compose
acceptance, and does not authorize deployment.

Run the targeted rendered contrast checks with:
```bash
python -m pytest tests/unit/test_dashboard_numbers.py -q -k 'sessions_light_table_headers or sessions_light_figures'
```

## Prompt for Agent

1. Read `prompts/sprint/execution-and-deploy.md`, `docs/operations/deploy.md`,
   `src/web/templates/base.html:170-250`, `src/web/static/css/base.css:74-120`,
   `src/web/static/css/variables.css:1-180`, and
   `src/web/templates/engine_chat.html:1-120,510-625,1045-1095`.
2. Work in a remote-free isolated clone on a ticket branch. Preserve all unrelated
   work. Obey constraints 0-10 evaluated above; never edit .env or identity.
3. Add desktop viewport tests to `tests/unit/test_chat_phone_layout.py` using its
   existing route-stub harness and add a luminance regression to
   `tests/unit/test_accessibility_pass.py`. Prove the original fails.
4. Apply the exact scoped CSS changes above. Adjust only if measurements show a
   directly coupled defect, and record why. Do not widen unrelated document pages.
5. Run both verification commands; retain the existing phone tests and contrast
   checks. Inspect the browser result in both themes.
6. Commit only scoped files, including the required Copilot co-author trailer.
   Do not deploy or mark Docker/production verified without those actual gates.
