# E13-S302: Discover a goal's direct sub-tickets
**Epic:** E13 — work tracking and UX | **Priority:** P1 | **Points:** 3 | **Phase:** 2
**Status:** Integrated in isolation; not deployed.

## What this changes for Aria

The existing ticket-list tool can accept a human-readable parent ticket ID as
well as a UUID. The operator can see direct children on a parent ticket's
detail page. Creation, existing pagination, privacy and every existing tool
remain available. This does not automatically create children, close a parent,
or roll progress up.

## Problem

`Ticket.parent_id` stores a UUID (`src/api/db/models.py:1214`); ticket creation
resolves both human IDs and UUIDs (`src/api/routers/tickets.py:154-162`). The
list route instead calls `_uuid(parent_id, ...)` (`:325-326`): that pre-change
UUID-only contract rejects a human-readable parent ID with HTTP 422, whereas
a UUID filter can return an empty page. Private historical examples are
omitted. The detail page shows its own parent but has no child
list (`src/web/templates/ticket_detail.html:48-50,71-88`).

## Root Cause

Parent writes use `_by_id` but the child-list read parses only UUIDs. The page
does not ask the list route for children. An unrestricted lookup of a human
ID could disclose that a private parent exists; reuse `_ticket`'s access
filter rather than the draft reviewer suggestion of an unfiltered ID query.

## Fix

Recheck source in the implementation clone. In
`src/api/routers/tickets.py:325-326`, replace:

```python
    if parent_id is not None:
        filters.append(Ticket.parent_id == _uuid(parent_id, "parent_id"))
```

with:

```python
    if parent_id is not None:
        try:
            parent_uuid = uuid.UUID(parent_id)
        except ValueError:
            try:
                parent_uuid = (await _ticket(db, parent_id, request)).id
            except HTTPException as exc:
                if exc.status_code != 404:
                    raise
                raise HTTPException(422, f"parent_id is not a UUID. {NOTHING_STORED}") from exc
        filters.append(Ticket.parent_id == parent_uuid)
```

This keeps UUID filtering, including a nonexistent UUID returning an empty
page, and the existing 422 for an unknown or inaccessible non-UUID. Private
children must still pass the list route's existing filter. Check that the
current privacy policy also handles a private parent with public children;
do not extend visibility while adding the alias.

The UI changes are specified by the exact replacement blocks below. Update
`API.md` for the additive ID form.

### Refinement: compatibility and privacy

For callers who can read the parent, both forms return the same filtered page.
For an isolated caller, an inaccessible private parent's human ID returns the
same 422 as an unknown non-UUID. UUID filtering deliberately remains unchanged:
it can return public children of a private parent when its UUID is already
known, just as it does today. Thus equivalence cannot extend to inaccessible
parents without either revealing a private human ID or changing UUID behavior.
Private children remain filtered in both cases.

### Refinement: exact proposed UI changes

In `src/web/templates/ticket_detail.html`, replace this block:

```html
    <p class="ticket-text" id="ticket-description">-</p>
</section>

<section class="status-card tickets-card" aria-labelledby="criteria-heading">
```

with:

```html
    <p class="ticket-text" id="ticket-description">-</p>
</section>

<section class="status-card tickets-card" aria-labelledby="children-heading">
    <h2 id="children-heading">Sub-tickets</h2>
    <p class="status-source" id="children-status" role="status">Loading sub-tickets...</p>
    <div class="status-table-wrap" tabindex="0" role="region" aria-label="Sub-tickets table">
        <table class="status-table">
            <thead><tr><th scope="col">Ticket</th><th scope="col">Title</th><th scope="col">State</th><th scope="col">Owner</th></tr></thead>
            <tbody id="ticket-children"></tbody>
        </table>
    </div>
    <nav class="tickets-pager" aria-label="Sub-ticket pages">
        <button class="btn btn-secondary" type="button" id="children-previous" aria-disabled="true">Previous</button>
        <button class="btn btn-secondary" type="button" id="children-next" aria-disabled="true">Next</button>
    </nav>
</section>

<section class="status-card tickets-card" aria-labelledby="criteria-heading">
```

Replace:

```javascript
    let catalog = null;
    let loads = 0;
```

with:

```javascript
    let catalog = null;
    let loads = 0;
    let childrenTurn = 0;
    let childrenParent = null;
    let childrenOffset = 0;
    let childrenSize = 0;
    let childrenTotal = 0;
    let childrenBusy = true;
```

Replace:

```javascript
    // A ticket the API does not know (404) is said to be not stored; with no ticket at all, why.
    async function showNotStored(missing) {
        const stored = missing ? await readApi('/tickets?limit=1') : null;
        document.getElementById('ticket-none').hidden = !missing;
        document.getElementById('ticket-none-switch').hidden = !(stored && stored.total === 0);
    }

    async function loadTicket() {
        const turn = ++loads;
        if (!catalog) catalog = await readTicketCatalog();
        const [answer, history] = await Promise.all([readTicketAnswer(ticketPath(TICKET)), readApi(eventsPath())]);
        if (turn !== loads) return;
        const ticket = answer.data && answer.data.id ? answer.data : null;
        showMarkLabels();
        Object.entries(FIELDS).forEach(([id, value]) => showTicketValue(id, value(ticket || {})));
        showRows('ticket-criteria', ticket && listOf(ticket.criteria), criterionCells, 'This ticket has no criterion.');
        showRows('ticket-links', ticket && listOf(ticket.links), link => linkCells(ticket, link),
            'This ticket has no link to another ticket.');
        showRuns(ticket && ticket.runs);
        showEvents(history);
        await showNotStored(answer.status === 404);
        document.getElementById('ticket-read-at').textContent = new Date().toLocaleString();
    }

    document.getElementById('ticket-refresh').addEventListener('click', loadTicket);
```

with:

```javascript
    function childrenButtons(previous, next) {
        document.getElementById('children-previous').setAttribute('aria-disabled', String(!previous));
        document.getElementById('children-next').setAttribute('aria-disabled', String(!next));
    }

    function childrenLoading() {
        childrenBusy = true;
        document.getElementById('children-status').textContent = 'Loading sub-tickets...';
        childrenButtons(false, false);
    }

    function childCells(child) {
        const id = child.id || child.ticket_id;
        return [id ? ticketLink(id, child.ticket_id || id) : null, ticketField(child, 'title'),
                stateBadge(catalog, child.state, child.block_kind), ticketField(child, 'assigned_to')];
    }

    async function loadChildren(parent, offset) {
        const turn = ++childrenTurn;
        childrenLoading();
        const params = new URLSearchParams({parent_id: parent, offset: String(offset)});
        const answer = await readApi(`/tickets?${params}`);
        if (turn !== childrenTurn) return;
        childrenBusy = false;
        if (!answer || !Array.isArray(answer.tickets) ||
            !Number.isSafeInteger(answer.total) || answer.total < 0 ||
            !Number.isSafeInteger(answer.limit) || answer.limit < 1 ||
            !Number.isSafeInteger(answer.offset) || answer.offset !== offset) {
            document.getElementById('children-status').textContent = 'Sub-tickets could not be read.';
            showRows('ticket-children', null, childCells, '');
            return;
        }
        childrenParent = parent;
        childrenOffset = answer.offset;
        childrenSize = answer.limit;
        childrenTotal = answer.total;
        showRows('ticket-children', answer.tickets, childCells,
            answer.total ? 'No sub-tickets on this page.' : 'No sub-tickets.');
        document.getElementById('children-status').textContent = !answer.total ? 'No sub-tickets.'
            : !answer.tickets.length ? `No sub-tickets on this page; ${answer.total} in total.`
            : `Showing ${answer.offset + 1} to ${answer.offset + answer.tickets.length} of ${answer.total} sub-tickets.`;
        childrenButtons(answer.offset > 0, answer.offset + answer.limit < answer.total);
    }

    // A ticket the API does not know (404) is said to be not stored; with no ticket at all, why.
    async function showNotStored(missing, turn) {
        const stored = missing ? await readApi('/tickets?limit=1') : null;
        if (turn !== loads) return;
        document.getElementById('ticket-none').hidden = !missing;
        document.getElementById('ticket-none-switch').hidden = !(stored && stored.total === 0);
    }

    async function loadTicket() {
        const turn = ++loads;
        ++childrenTurn;
        childrenLoading();
        if (!catalog) catalog = await readTicketCatalog();
        const [answer, history] = await Promise.all([readTicketAnswer(ticketPath(TICKET)), readApi(eventsPath())]);
        if (turn !== loads) return;
        const ticket = answer.data && answer.data.id ? answer.data : null;
        showMarkLabels();
        Object.entries(FIELDS).forEach(([id, value]) => showTicketValue(id, value(ticket || {})));
        showRows('ticket-criteria', ticket && listOf(ticket.criteria), criterionCells, 'This ticket has no criterion.');
        showRows('ticket-links', ticket && listOf(ticket.links), link => linkCells(ticket, link),
            'This ticket has no link to another ticket.');
        showRuns(ticket && ticket.runs);
        showEvents(history);
        if (ticket) {
            loadChildren(ticket.id, ticket.id === childrenParent ? childrenOffset : 0);
        } else {
            childrenParent = null;
            document.getElementById('children-status').textContent = 'Sub-tickets could not be read.';
            showRows('ticket-children', null, childCells, '');
        }
        await showNotStored(answer.status === 404, turn);
        if (turn !== loads) return;
        document.getElementById('ticket-read-at').textContent = new Date().toLocaleString();
    }

    document.getElementById('children-previous').addEventListener('click', () => {
        if (!childrenBusy && childrenParent && childrenOffset > 0 &&
            document.getElementById('children-previous').getAttribute('aria-disabled') === 'false')
            loadChildren(childrenParent, Math.max(0, childrenOffset - childrenSize));
    });
    document.getElementById('children-next').addEventListener('click', () => {
        if (!childrenBusy && childrenParent && childrenOffset + childrenSize < childrenTotal &&
            document.getElementById('children-next').getAttribute('aria-disabled') === 'false')
            loadChildren(childrenParent, childrenOffset + childrenSize);
    });
    document.getElementById('ticket-refresh').addEventListener('click', loadTicket);
```

The existing catalog supplies state labels, `showRows` builds text cells and
`ticketLink` URL-encodes targets. A refresh invalidates outstanding child reads
before waiting for the ticket, and each child read has its own generation.
The API supplies page size and total; when rows disappear between pages the
empty page remains navigable backwards. Child-read failures are independent of
the other detail sections.

Independent pre-implementation review found and prompted removal of the earlier
duplicate UI insertion, correction of empty-page range text, and focus-preserving
`aria-disabled` controls with guarded activation rather than disabling the
focused button.

## Acceptance criteria

- Both ID forms find the same direct children when the parent is accessible;
  unknown and inaccessible human IDs have the same 422. Existing UUID and
  ordering behavior remains unchanged, including public children of a private
  parent selected by its UUID.
- Pagination is bounded; previous/next work; loading, no children and read
  failure are distinct. Failed reads do not erase the rest of the ticket.
- Titles are text, links use existing safe helpers, the table is keyboard
  usable, and a narrow viewport does not overflow the page.
- A delayed response cannot replace a newer page or refresh; no write is made.
- Browser tests run in an isolated harness with all API requests stubbed; no
  browser skips are counted as passes.

## Constraints

| # | Constraint | Applies | Notes |
|---|---|---|---|
| 0 | Autonomy | Yes | Additive read; no veto or automatic progress. |
| 1 | Five layers | Yes | Browser uses existing API; no SQL in skills. |
| 2 | Secrets | Yes | No `.env` access. |
| 3 | Model catalog | No | No model changes. |
| 4 | Docker first | Yes | Release validation in isolated infrastructure. |
| 5 | Writable path | Yes | No new Aria writes. |
| 6 | Soul | Yes | No identity change. |
| 7 | Free/commercial dependencies | Yes | Reuse existing browser tooling. |
| 8 | One source | Yes | Existing API catalog, ordering and UI helpers. |
| 9 | Retention | No | No store added. |
| 10 | LiteLLM | No | No model calls. |

## Dependencies

None for refinement. Independent API and UI behavior may be developed in one
ticket after exact UI code is reviewed. E13-S304 owns source-of-truth decisions.

## Verification

In a remote-free isolated clone after refinement:

```bash
env -u ARIA_TEST_DATABASE_URL -u ARIA_TEST_API_URL -u ARIA_TEST_WEB_URL \
    python -m pytest tests/unit/test_tickets_core.py tests/unit/test_web_tickets_pages.py -q -rs
# EXPECTED: exit 0; new parent-ID, privacy and browser behavior cases pass.
# Browser skips are not passes: report missing tooling and validate separately.
git diff --check
# EXPECTED: exit 0, no whitespace errors.
```

## Prompt for Agent

Read
`prompts/sprint/ticket-format.md`, `prompts/sprint/execution-and-deploy.md`,
`src/api/routers/tickets.py:83-105,154-162,307-336`,
`src/web/templates/ticket_detail.html`, `src/web/static/js/tickets.js`,
`tests/unit/test_tickets_core.py` and `tests/unit/test_web_tickets_pages.py`.
Use the reviewed exact BEFORE and AFTER UI blocks above, covering permission
and async races. Implement in a remote-free clone, obeying constraints 0–10 and
running the commands above. No live access, `.env`, model calls, soul changes,
restart or deploy.
