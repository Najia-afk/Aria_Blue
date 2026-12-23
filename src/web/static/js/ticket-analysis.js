/**
 * The analysis of a ticket on /tickets/<id>: scope, criteria, risks, opportunities, references, SWOT.
 * Loaded after tickets.js. What is shown is `details.analysis` of GET /tickets/<id>; the names of the sections
 * and the words and colours of the levels are the catalog's (`analysis` of GET /tickets/metadata).
 * Nothing here writes markup: every value is a text node, and only an http or https address becomes a link.
 */

// A criterion written as a line of the description, as aria_engine/tickets/checklist.py reads it.
const TICKET_CRITERION_LINE = /^\s*[-*+]\s+\[([ xX])\]\s+(\S.*?)\s*$/;
const TICKET_CRITERIA_HEADING = /^\W*acceptance criteria\W*$/i;

const sameCriterion = text => String(text || '').split(/\s+/).filter(Boolean).join(' ').toLowerCase();

// The criteria of a ticket: its rows, then the lines of an older description that have no row.
function ticketCriteria(ticket) {
    if (!ticket || !Array.isArray(ticket.criteria)) return null;
    const there = new Set(ticket.criteria.map(row => sameCriterion(row.criterion)));
    const written = String(ticket.description || '').split('\n').map(line => line.match(TICKET_CRITERION_LINE))
        .filter(line => line && !there.has(sameCriterion(line[2])))
        .map(line => ({ criterion: line[2], met_by_agent: line[1] !== ' ', in_text: true }));
    return [...ticket.criteria, ...written];
}

// The description without the lines that the page shows as criteria.
function ticketTextWithoutCriteria(text) {
    return String(text).split('\n').filter(line => !TICKET_CRITERION_LINE.test(line) && !TICKET_CRITERIA_HEADING.test(line))
        .join('\n').replace(/\n{3,}/g, '\n\n').trim() || TICKET_NOT_SET;
}

function ticketAnalysis(ticket) {
    const held = ticket && ticket.details && ticket.details.analysis;
    return held && typeof held === 'object' ? held : null;
}

const analysisCatalog = catalog => (catalog && catalog.analysis) || {};
const filled = value => Array.isArray(value) ? value.filter(item => item != null && item !== '') : [];

// A level as a word behind a dot of its colour.
function levelBadge(catalog, level) {
    if (level == null) return null;
    const badge = ticketElement('span', 'ticket-state', catalogLabel(analysisCatalog(catalog), 'levels', level));
    const colour = catalogEntry(analysisCatalog(catalog), 'levels', level).colour;
    if (TICKET_COLOUR.test(colour || '')) badge.style.setProperty('--ticket-state-colour', colour);
    return badge;
}

function analysisList(items) {
    return ticketElement('ul', 'ticket-list', ...items.map(item => ticketElement('li', '', String(item))));
}

// One titled list for each key of a catalog section that the analysis fills.
function titledLists(catalog, section, held) {
    return catalogKeys(analysisCatalog(catalog), section).filter(key => filled(held && held[key]).length)
        .map(key => ticketElement('div', '', ticketElement('h3', '', catalogLabel(analysisCatalog(catalog), section, key)),
            analysisList(filled(held[key]))));
}

function outsideLink(href, text) {
    const link = ticketElement('a', '', text);
    link.href = href;
    link.target = '_blank';
    link.rel = 'noopener';
    return link;
}

function webAddress(value) {
    try {
        const address = new URL(value);
        return ['http:', 'https:'].includes(address.protocol) ? address : null;
    } catch (_) {
        return null;
    }
}

const artifactPath = path => `/memory-library?open=${encodeURIComponent(path)}`;

// Where a reference leads, as the last words of its line: the host, the path of the file or the ticket.
function referenceItem(reference) {
    const address = reference.url ? webAddress(reference.url) : null;
    const title = String(reference.title || reference.url || reference.artifact || reference.ticket || '');
    const shown = address ? outsideLink(address.href, title)
        : reference.artifact ? outsideLink(artifactPath(reference.artifact), title)
        : reference.ticket ? ticketLink(reference.ticket, title) : ticketElement('span', '', title);
    const place = address ? address.host : reference.artifact || reference.ticket || 'no address';
    return ticketElement('li', '', shown, ticketElement('span', 'ticket-place', ` ${place}`),
        ...(reference.why ? [ticketElement('div', 'ticket-why', String(reference.why))] : []));
}

function riskCells(catalog, risk) {
    const what = risk.came_true ? ticketElement('span', '', String(risk.risk), ticketElement('strong', '', ' It came true.')) : ticketField(risk, 'risk');
    return [what, levelBadge(catalog, risk.likelihood), levelBadge(catalog, risk.impact),
            risk.response || TICKET_NOT_SET];
}

// Who wrote the analysis and when, what the work is worth and costs, and what it does not say.
function analysisAbout(catalog, held, missing) {
    const rated = catalogKeys(analysisCatalog(catalog), 'rated').filter(name => held[name])
        .map(name => `${catalogLabel(analysisCatalog(catalog), 'rated', name)}: ${catalogLabel(analysisCatalog(catalog), 'levels', held[name])}.`);
    const by = `Written by ${held.written_by || 'someone not named'}${held.written_at ? `, ${formatDateTime(held.written_at)}` : ''}.`;
    return [...rated, by, ...(missing.length ? [`Not said: ${missing.join(', ')}.`] : []),
            ...(held.outdated ? ['The description changed since then.'] : [])].join(' ');
}

function showAnalysisPart(part, content) {
    document.getElementById(`analysis-${part}`).hidden = !content.length;
    const place = document.getElementById(`ticket-${part}`);
    if (part !== 'risks') place.replaceChildren(...content);
}

// `ticket` null: the answer did not come. Without an analysis the page says so once, and shows no empty part.
function showTicketAnalysis(catalog, ticket) {
    const held = ticketAnalysis(ticket);
    const written = held && !held.not_needed;
    showTicketValue('analysis-none-text', !ticket ? null
        : held && held.not_needed ? `No analysis needed: ${held.not_needed}` : 'Not analysed yet.');
    document.getElementById('analysis-none').hidden = Boolean(written);
    const scope = written ? titledLists(catalog, 'scope', held) : [];
    const risks = written ? filled(held.risks) : [];
    const opportunities = written ? filled(held.opportunities) : [];
    const references = written ? filled(held.references) : [];
    showAnalysisPart('risks', risks);
    showRows('ticket-risks', risks, risk => riskCells(catalog, risk), 'No risk is named.');
    showAnalysisPart('opportunities', opportunities.length ? [analysisList(opportunities)] : []);
    showAnalysisPart('references', references.length ? [ticketElement('ul', 'ticket-list', ...references.map(referenceItem))] : []);
    showAnalysisPart('swot', written ? titledLists(catalog, 'swot', held.swot) : []);
    showAnalysisPart('learned', written && held.learned ? [ticketElement('p', 'ticket-text', String(held.learned))] : []);
    if (!written) {
        showAnalysisPart('scope', []);
        return;
    }
    const missing = [['risks', risks], ['opportunities', opportunities], ['references', references]]
        .filter(([, items]) => !items.length).map(([name]) => name);
    const must = (ticketCriteria(ticket) || []).length;
    showAnalysisPart('scope', [
        ticketElement('p', 'status-source', analysisAbout(catalog, held, missing)),
        ticketElement('div', '', ticketElement('h3', '', 'Must'),
            ticketElement('p', 'ticket-text', must ? `The ${must === 1 ? 'criterion' : `${must} criteria`} below.` : 'No criterion yet.')),
        ...scope]);
}

// ── The steps of a larger ticket (GET /tickets/<id>/steps) ──

function stepWorker(step) {
    if (step.worked_on_by) return `${step.worked_on_by}, at work now`;
    if (step.queued_for) return `${step.queued_for}, waits in the queue`;
    return step.assigned_to || (step.last_run && step.last_run.agent_id) || TICKET_NOT_SET;
}

// What came of the last run: its outcome, and the answer or the note.
function stepResult(catalog, step) {
    const run = step.last_run;
    const outcome = run && run.outcome ? catalogLabel(catalog, 'run_outcomes', run.outcome) : '';
    const said = step.result || (run && run.note) || '';
    const text = [outcome, said.length > 160 ? `${said.slice(0, 160).trimEnd()}…` : said].filter(Boolean).join(': ');
    const files = filled(step.artifacts).map(path => outsideLink(artifactPath(path), String(path).split('/').pop()));
    if (!text && !files.length) return TICKET_NOT_SET;
    return ticketElement('span', '', text, ...files.flatMap(file => [document.createTextNode(' '), file]));
}

function stepCells(catalog, step) {
    const waits = filled(step.waits_for);
    return [String(step.number),
            ticketElement('span', '', ticketLink(step.ticket_id, step.title),
                ...(waits.length && !step.done ? [ticketElement('div', 'ticket-why', `after step ${waits.join(', ')}`)] : [])),
            stateBadge(catalog, step.state, step.block_kind),
            step.criteria ? `${step.criteria_met} of ${step.criteria}` : TICKET_NOT_SET, stepWorker(step), stepResult(catalog, step)];
}

// "2 of 5 steps done", and the next one; when all are done, what the ticket waits for. Returns whether there are steps.
function showTicketSteps(catalog, answer) {
    const steps = answer && Array.isArray(answer.steps) ? answer.steps : [];
    const about = (answer && answer.summary) || {};
    document.getElementById('ticket-steps-section').hidden = !steps.length;
    if (!steps.length) return false;
    const next = about.next ? [document.createTextNode(' Next: '), ticketLink(about.next.ticket_id, about.next.title), document.createTextNode('.')]
        : about.hint ? [document.createTextNode(' Aria checks the criteria of the whole and decides whether it is finished.')] : [];
    document.getElementById('ticket-steps-text').replaceChildren(`${about.text || ''}.`, ...next);
    showRows('ticket-steps', steps, step => stepCells(catalog, step), 'No step.');
    return true;
}
