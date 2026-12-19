/**
 * The Proposals view of /tickets (14-W): the proposals as the proposal routes answer them, what
 * waits for the operator first, with the two decisions of the Proposals page.
 *
 * It sends what templates/proposals.html sends, to the same two paths and nothing else: the read
 * GET /api/proposals?page=1&per_page=50 (with status=proposed for what waits) and the decision
 * PATCH /api/proposals/<id> with {status, note}. It names no key: the proxy adds the operator's to
 * a write of a proposal route, as it does for that page. The API refuses a rejection without a
 * note and its reason is shown. Every value is set as text; nothing here writes markup.
 *
 * Loaded after tickets.js (ticketPath). The ticket scripts and pages themselves only read.
 */

const PROPOSALS_PATH = '/api/proposals';
// The kind of ticket this view is of, and the status word of a proposal that waits for a decision.
const PROPOSAL_KIND = 'proposal';
const PROPOSAL_WAITING_STATUS = 'proposed';
const PROPOSAL_DECISIONS = [
    { status: 'approved', label: '✅ Approve', className: 'ticket-approve' },
    { status: 'rejected', label: '❌ Reject', className: 'ticket-reject' },
];
const PROPOSAL_NOTE_HINT = 'Note the agent will read: the reason (required to reject)';

let proposalReads = 0;

function proposalElement(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text != null) element.textContent = text;
    return element;
}

// The proposals of one status word (all of them without one); null when the API does not answer them.
async function readProposals(status) {
    const params = new URLSearchParams({page: 1, per_page: 50});
    if (status) params.set('status', status);
    try {
        const response = await fetch(`${PROPOSALS_PATH}?${params}`);
        const data = response.ok ? await response.json() : null;
        return data && Array.isArray(data.items) ? data.items : null;
    } catch (_) {
        return null;
    }
}

function proposalWhen(value) {
    return value ? new Date(value).toLocaleString() : '';
}

// Who and when in one line, the note under it; `missing` stands where a note should be and is not.
function proposalRecord(className, label, who, at, note, missing) {
    const record = proposalElement('div', className);
    const about = [who ? `by ${who}` : '', proposalWhen(at)].filter(Boolean).join(' · ');
    record.append(proposalElement('strong', '', label), document.createTextNode(about ? ` ${about}` : ''));
    if (note) record.append(proposalElement('div', 'ticket-proposal-note', note));
    else if (missing) record.append(proposalElement('div', 'ticket-proposal-note problem', missing));
    return record;
}

function proposalCode(label, code) {
    return [proposalElement('div', 'ticket-proposal-label', label), proposalElement('pre', 'ticket-proposal-code', code)];
}

async function decideProposal(id, review, message, decided) {
    message.hidden = true;
    let reason = 'Nothing was stored: the dashboard did not answer.';
    try {
        const response = await fetch(`${PROPOSALS_PATH}/${encodeURIComponent(id)}`, {
            method: 'PATCH',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(review),
        });
        if (response.ok) return decided();
        // The API says why it stored nothing (a rejection without a note, not the operator): shown as text.
        const answer = await response.json().catch(() => ({}));
        reason = typeof answer.detail === 'string' ? answer.detail : `Nothing was stored (HTTP ${response.status}).`;
    } catch (_) { /* the reason above */ }
    message.textContent = reason;
    message.hidden = false;
}

function proposalDecisionForm(proposal, decided) {
    const form = proposalElement('div', 'ticket-proposal-form');
    const note = proposalElement('textarea', 'ticket-proposal-input');
    note.rows = 2;
    note.placeholder = PROPOSAL_NOTE_HINT;
    note.setAttribute('aria-label', PROPOSAL_NOTE_HINT);
    const message = proposalElement('p', 'ticket-proposal-message problem');
    message.setAttribute('role', 'alert');
    message.hidden = true;
    const actions = proposalElement('div', 'ticket-proposal-actions');
    PROPOSAL_DECISIONS.forEach(decision => {
        const button = proposalElement('button', `btn btn-secondary ${decision.className}`, decision.label);
        button.type = 'button';
        button.addEventListener('click', () => decideProposal(proposal.id, {status: decision.status, note: note.value}, message, decided));
        actions.append(button);
    });
    form.append(note, actions, message);
    return form;
}

function proposalCard(proposal, decided) {
    const waiting = proposal.status === PROPOSAL_WAITING_STATUS;
    const card = proposalElement('article', 'ticket-proposal');
    const title = proposalElement('h4', 'ticket-proposal-title');
    const link = proposalElement('a', '', proposal.title || 'Proposal without a title');
    link.href = ticketPath(proposal.id);
    title.append(link);
    const about = [proposal.status, proposal.risk_level ? `${proposal.risk_level} risk` : '', proposal.category, proposal.file_path]
        .filter(Boolean).join(' · ');
    card.append(title, proposalElement('p', 'ticket-card-meta', about));
    if (proposal.description) card.append(proposalElement('p', 'ticket-text', proposal.description));
    if (proposal.current_code) card.append(...proposalCode('Current', proposal.current_code));
    if (proposal.proposed_code) card.append(...proposalCode('Proposed', proposal.proposed_code));
    if (proposal.rationale) card.append(proposalElement('p', 'ticket-text', `Rationale: ${proposal.rationale}`));
    if (proposal.reviewed_at || proposal.reviewed_by || proposal.decision_note) {
        card.append(proposalRecord('ticket-proposal-record', 'Decision', proposal.reviewed_by, proposal.reviewed_at,
            proposal.decision_note, proposal.status === 'rejected' ? 'No reason was recorded.' : ''));
    }
    if (proposal.outcome_at) {
        card.append(proposalRecord('ticket-proposal-record', 'Carried out', proposal.outcome_by, proposal.outcome_at, proposal.outcome_note));
    }
    card.append(proposalElement('p', 'ticket-card-meta', `Created: ${proposalWhen(proposal.created_at) || 'not available'}`));
    if (waiting) card.append(proposalDecisionForm(proposal, decided));
    return card;
}

function proposalGroup(heading, proposals, none, decided) {
    const group = proposalElement('section', 'ticket-proposal-group');
    group.append(proposalElement('h3', '', heading));
    if (!proposals.length) group.append(proposalElement('p', 'ticket-note', none));
    else group.append(...proposals.map(proposal => proposalCard(proposal, decided)));
    return group;
}

// A note that is being written is not thrown away by a refresh of the page's own.
function proposalNoteInHand(holder) {
    return [...holder.querySelectorAll('textarea')].some(note => note.value || note === document.activeElement);
}

// Fill `holder` with the proposals: what waits for the operator, then what was decided.
// `decided` runs after a decision was stored; `force` reads again even over a note in hand.
async function showTicketProposals(holder, decided, force = false) {
    if (!force && proposalNoteInHand(holder)) return;
    const turn = ++proposalReads;
    const [waiting, all] = await Promise.all([readProposals(PROPOSAL_WAITING_STATUS), readProposals(null)]);
    if (turn !== proposalReads) return;
    if (!waiting && !all) {
        holder.replaceChildren(proposalElement('p', 'ticket-note unavailable', 'The proposals are not available.'));
        return;
    }
    // Each group holds only what its status says, whatever the read answered: no proposal stands in both.
    const waits = proposal => proposal.status === PROPOSAL_WAITING_STATUS;
    const first = (waiting || all).filter(waits);
    const rest = (all || []).filter(proposal => !waits(proposal));
    holder.replaceChildren(
        proposalGroup('Waiting for the operator', first, 'No proposal waits for a decision.', decided),
        proposalGroup('Decided', rest, all ? 'No proposal was decided.' : 'The decided proposals are not available.', decided));
}
