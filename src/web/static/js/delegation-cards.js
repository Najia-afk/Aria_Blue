// Presentation prototype only: no feed is connected. Receipt shape is not proof of lineage;
// a future server projection must verify the durable receipt before supplying a final result.
const AriaDelegationCards = (() => {
    const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
    const LABELS = {
        queued: 'Queued',
        claimed: 'In progress',
        withdrawn: 'Withdrawn',
        abandoned: 'Abandoned — work may still be running.',
        unknown: 'Status unknown — work may still be running.',
        done: 'Completed',
        cut: 'Cut short',
        failed: 'Failed',
        blocked: 'Blocked',
    };
    const FINAL = new Set(['done', 'cut', 'failed', 'blocked']);

    function hasReceipt(parent, card) {
        const receipt = card.receipt;
        if (!receipt || typeof receipt !== 'object') return false;
        const fields = ['parent_session_id', 'entry_id', 'claim_generation', 'turn_id',
            'child_session_id', 'answer_message_id'];
        return fields.every(key => typeof receipt[key] === 'string' && UUID.test(receipt[key]))
            && receipt.parent_session_id === parent && receipt.entry_id === card.entry_id
            && receipt.child_session_id !== parent;
    }

    function render(parent, card) {
        if (typeof parent !== 'string' || !UUID.test(parent) || !card
            || typeof card.entry_id !== 'string' || !UUID.test(card.entry_id)
            || !Object.hasOwn(LABELS, card.state)) return null;
        const article = document.createElement('article');
        article.className = 'delegation-card';
        const heading = document.createElement('h3');
        heading.textContent = 'Delegated work';
        const status = document.createElement('p');
        const final = FINAL.has(card.state);
        const showResult = final && hasReceipt(parent, card) && typeof card.content === 'string';
        status.textContent = final && !showResult ? 'Result unavailable — lineage not established.' : LABELS[card.state];
        article.append(heading, status);
        if (showResult) {
            const content = document.createElement('p');
            content.className = 'delegation-card-content';
            content.style.whiteSpace = 'pre-wrap';
            content.textContent = card.content;
            article.append(content);
            if (card.content_truncated === true) {
                const note = document.createElement('p');
                note.textContent = 'Result truncated.';
                article.append(note);
            }
        }
        return article;
    }

    function requestGuard() {
        let sequence = 0;
        let session = '';
        return {
            begin(parent) {
                if (typeof parent !== 'string' || !UUID.test(parent)) {
                    session = '';
                    sequence++;
                    return null;
                }
                session = parent;
                return { session, sequence: ++sequence };
            },
            current(request) {
                return !!request && request.session === session && request.sequence === sequence;
            },
            invalidate() {
                session = '';
                sequence++;
            },
        };
    }

    return { render, requestGuard };
})();

if (typeof module !== 'undefined') module.exports = AriaDelegationCards;
