// The messages under the conversation that Aria has not taken yet: what each waits for, Edit, Remove, Retry.
const AriaChatQueueView = (() => {
    function label(message, { running, online, readOnly, behindFailure }) {
        if (message.state === 'failed') return `Not sent: ${message.reason || 'the server gave no reason'}`;
        if (message.state === 'checking') return 'Checking whether Aria received it…';
        if (readOnly) return 'Not sent: this session is read-only.';
        if (behindFailure) return 'Queued · waits for the message above';
        if (running) return 'Queued';
        return online ? 'Sending…' : 'Queued · waiting for the connection';
    }

    function create({ host, status, onEdit, onEditing, onRemove, onRetry, focusComposer }) {
        const rows = new Map();   // message id → its row
        let edited = '';          // the message whose text is open for editing
        let said = 0;

        function button(text, name, action) {
            const node = document.createElement('button');
            node.type = 'button';
            node.className = 'chat-queue-btn';
            node.textContent = text;
            node.setAttribute('aria-label', name);
            node.addEventListener('click', action);
            return node;
        }

        function row(message, text) {
            const item = document.createElement('li');
            item.className = `chat-queue-item ${message.state}`;
            const head = document.createElement('div');
            head.className = 'chat-queue-head';
            const state = document.createElement('span');
            state.className = 'chat-queue-state';
            state.textContent = text;
            head.append(state);
            const body = document.createElement('div');
            body.className = 'chat-queue-text';
            body.textContent = message.text;
            const short = message.text.length > 40 ? message.text.slice(0, 40) + '…' : message.text;
            if (message.state === 'failed') head.append(button('Retry', `Retry: ${short}`, () => onRetry(message)));
            if (message.state === 'queued' || message.state === 'failed') {
                head.append(
                    button('Edit', `Edit: ${short}`, () => edit(message, item, body)),
                    button('Remove', `Remove: ${short}`, () => {
                        onRemove(message);
                        focusComposer();
                    }));
            }
            item.append(head, body);
            return item;
        }

        function edit(message, item, body) {
            if (edited) return;
            edited = message.id;
            onEditing(message, true);
            const field = document.createElement('textarea');
            field.className = 'chat-queue-edit';
            field.value = message.text;
            field.rows = Math.min(6, message.text.split('\n').length + 1);
            field.setAttribute('aria-label', 'Edit the queued message');
            const close = text => {
                edited = '';
                rows.delete(message.id);   // drawn again
                onEditing(message, false);
                if (text !== null && text.trim()) onEdit(message, text.trim());
                else onEdit(message, message.text);
                focusComposer();
            };
            const actions = document.createElement('div');
            actions.className = 'chat-queue-head';
            actions.append(button('Save', 'Save the message', () => close(field.value)),
                button('Cancel', 'Cancel the edit', () => close(null)));
            field.addEventListener('keydown', event => {
                if (event.key === 'Escape') close(null);
                else if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
                    event.preventDefault();
                    close(field.value);
                }
            });
            body.replaceWith(field, actions);
            item.querySelector('.chat-queue-head').querySelectorAll('button').forEach(node => { node.hidden = true; });
            field.focus();
        }

        /** `messages`: those not already shown in the conversation. `facts(message)`: what label() asks. */
        function render(messages, facts) {
            const shown = messages.map(message => {
                const text = label(message, facts(message));
                const signature = `${text}\n${message.text}`;
                let drawn = rows.get(message.id);
                if (!drawn || (drawn.signature !== signature && edited !== message.id)) {
                    drawn = { node: row(message, text), signature };
                    rows.set(message.id, drawn);
                }
                return drawn.node;
            });
            const ids = new Set(messages.map(m => m.id));
            for (const id of rows.keys()) if (!ids.has(id)) rows.delete(id);
            if (edited && !ids.has(edited)) edited = '';
            const list = host.querySelector('ol');
            // The nodes stay in place when nothing changed: the focus and an open edit survive.
            if (shown.length !== list.children.length || shown.some((node, i) => node !== list.children[i])) {
                list.replaceChildren(...shown);
            }
            host.hidden = !shown.length;
            const failed = messages.filter(m => m.state === 'failed').length;
            const waiting = messages.length - failed;
            if (said !== `${waiting}/${failed}`) {
                said = `${waiting}/${failed}`;
                status.textContent = [
                    waiting ? `${waiting} message${waiting === 1 ? '' : 's'} waiting to be sent` : '',
                    failed ? `${failed} message${failed === 1 ? '' : 's'} not sent` : '',
                ].filter(Boolean).join(', ');
            }
        }

        return { render };
    }

    return { create, label };
})();

if (typeof module !== 'undefined') module.exports = AriaChatQueueView;
