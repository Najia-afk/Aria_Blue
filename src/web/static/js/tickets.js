/**
 * What the ticket pages share: /tickets (list and board) and /tickets/<id> (one ticket).
 * Included by templates/_tickets.html, after operator-status.js (readApi, showRows).
 *
 * The pages only read: every call is a GET of a /tickets route. The states, kinds, origins,
 * marks, relations and outcomes are the ones of the catalog the API serves at
 * GET /tickets/metadata: none is written here or in a template, and a key the catalog does not
 * name is shown as the API stored it. Nothing here writes markup: every value is a text node.
 */

const TICKET_CATALOG_PATH = '/tickets/metadata';
// How often a ticket page reads again while its tab is shown.
const TICKET_REFRESH_MS = 60000;
// A field the answer holds without a value. A field the answer does not hold reads "not available".
const TICKET_NOT_SET = 'not set';
// A colour of the catalog is used only when it is one.
const TICKET_COLOUR = /^#[0-9a-f]{3,8}$/i;

// The catalog, or null when the API does not answer one.
async function readTicketCatalog() {
    const catalog = await readApi(TICKET_CATALOG_PATH);
    return catalog && catalog.states ? catalog : null;
}

// The answer of a read route with its HTTP status (0: no connection), to tell "not stored" from "not answered".
async function readTicketAnswer(path) {
    try {
        const response = await fetch(`${window.ARIA_API_BASE_URL}${path}`);
        return { status: response.status, data: response.ok ? await response.json() : null };
    } catch (_) {
        return { status: 0, data: null };
    }
}

function catalogEntry(catalog, section, key) {
    const entries = catalog && catalog[section];
    const entry = entries && typeof entries === 'object' && Object.hasOwn(entries, key) ? entries[key] : null;
    return entry && typeof entry === 'object' ? entry : {};
}

// The label the catalog gives a key of one of its sections; the key itself where it gives none.
function catalogLabel(catalog, section, key) {
    return catalogEntry(catalog, section, key).label || String(key);
}

// The keys of a section in the catalog's order (by `order` where the entries carry one).
function catalogKeys(catalog, section) {
    const entries = catalog && catalog[section];
    if (!entries || typeof entries !== 'object') return [];
    return Object.keys(entries).sort((a, b) => ((entries[a] || {}).order || 0) - ((entries[b] || {}).order || 0));
}

// A field of a row as text: null (shown as "not available") when the answer does not hold it.
function ticketField(row, name, format = String) {
    if (!row || !(name in row)) return null;
    return row[name] == null || row[name] === '' ? TICKET_NOT_SET : format(row[name]);
}

// An element whose children are nodes or texts; a text that is missing reads "not available".
function ticketElement(tag, className, ...children) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    element.append(...children.map(child => child instanceof Node ? child : apiValueText(child)));
    return element;
}

// Put a text, or an element built from text nodes, into the element `id`.
function showTicketValue(id, value) {
    const element = document.getElementById(id);
    if (!element) return;
    element.replaceChildren(value instanceof Node ? value : apiValueText(value));
    element.classList.toggle('unavailable', value == null);
}

function ticketPath(id) {
    return `/tickets/${encodeURIComponent(id)}`;
}

function ticketLink(id, text) {
    const link = ticketElement('a', '', text);
    link.href = ticketPath(id);
    return link;
}

// The title of a ticket as a link to its page; null when the answer holds no title or no id.
function ticketTitle(ticket) {
    const id = ticket.id || ticket.ticket_id;
    return ticket.title == null || !id ? null : ticketLink(id, ticket.title);
}

// A state as the catalog names it, behind a dot of its colour, with the kind of a block.
// null when there is no state to show.
function stateBadge(catalog, state, blockKind) {
    if (state == null) return null;
    const label = catalogLabel(catalog, 'states', state);
    const badge = ticketElement('span', 'ticket-state',
        blockKind ? `${label}: ${catalogLabel(catalog, 'block_kinds', blockKind)}` : label);
    const colour = catalogEntry(catalog, 'states', state).colour;
    if (TICKET_COLOUR.test(colour || '')) badge.style.setProperty('--ticket-state-colour', colour);
    return badge;
}
