(function () {
    'use strict';
    let ensureSession = null;
    let entries = [];
    let active = null;
    let sending = null;
    let retry = null;
    let limits = null;
    const api = path => window.ARIA_API_BASE_URL + path;
    const endpoint = sid => `/engine/chat/sessions/${encodeURIComponent(sid)}/attachments`;
    const snapshot = () => window.AriaChatComposer.snapshot();

    function discard(entry) {
        if (entry.url) URL.revokeObjectURL(entry.url);
        fetch(api(`${endpoint(entry.sessionId)}/${encodeURIComponent(entry.id)}`), { method: 'DELETE' })
            .then(response => {
                if (!response.ok) throw new Error(`HTTP ${response.status}`);
            })
            .catch(error => {
                console.warn('Draft attachment deletion failed; orphan cleanup will retry:', error);
            });
    }

    function status(text) {
        const node = document.getElementById('chatAttachmentStatus');
        if (node) node.textContent = text;
    }

    function render() {
        const tray = document.getElementById('chatAttachmentTray');
        if (!tray) return;
        tray.replaceChildren();
        for (const entry of entries) {
            const box = document.createElement('div');
            box.className = 'chat-attachment-item';
            const title = document.createElement('strong');
            title.textContent = `${entry.name} (${entry.mime}, ${entry.size} bytes)`;
            const outcome = document.createElement('span');
            outcome.textContent = ` · ${entry.outcome}${entry.pages == null ? '' : ` · ${entry.pages} page(s)`}`;
            const remove = document.createElement('button');
            remove.type = 'button';
            remove.textContent = 'Remove';
            remove.disabled = !!sending || !snapshot().editable;
            remove.addEventListener('click', () => {
                entries = entries.filter(item => item !== entry);
                discard(entry);
                render();
            });
            box.append(title, outcome, remove);
            if (entry.url) {
                const image = document.createElement('img');
                image.src = entry.url;
                image.alt = `Preview: ${entry.name}`;
                image.style.cssText = 'display:block;max-width:180px;max-height:120px;object-fit:contain;';
                box.appendChild(image);
            }
            if (entry.details?.length) {
                const details = document.createElement('div');
                details.textContent = entry.details.join(' ');
                box.appendChild(details);
            }
            if (entry.preview) {
                const details = document.createElement('details');
                const summary = document.createElement('summary');
                summary.textContent = 'Preview extracted text';
                const text = document.createElement('pre');
                text.style.cssText = 'max-height:12em;overflow:auto;white-space:pre-wrap;';
                text.textContent = entry.preview;
                details.append(summary, text);
                box.appendChild(details);
            }
            tray.appendChild(box);
        }
        const input = document.getElementById('chatFiles');
        if (input) input.disabled = !!active || !!sending || !snapshot().editable || !limits;
        const button = document.getElementById('chatAttachButton');
        if (button && input) button.disabled = input.disabled;
        const send = document.getElementById('sendBtn');
        if (send) send.disabled = !!active || !!sending || !snapshot().editable;
    }

    function reset() {
        if (active) active.abort();
        active = null;
        if (sending?.controller) sending.controller.abort();
        sending = null;
        retry = null;
        for (const entry of entries) discard(entry);
        entries = [];
        render();
    }

    async function readJson(response) {
        const body = await response.json();
        if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : `HTTP ${response.status}`);
        return body;
    }

    async function selectFiles(fileList) {
        if (active || sending || !limits || !snapshot().editable) return;
        const picked = Array.from(fileList);
        if (!picked.length) return;
        if (entries.length + picked.length > limits.max_files) {
            status(`At most ${limits.max_files} files per send.`);
            return;
        }
        if (picked.some(file => !file.size || file.size > limits.max_file_bytes)
            || entries.reduce((sum, item) => sum + item.size, 0) + picked.reduce((sum, file) => sum + file.size, 0)
                > limits.max_send_bytes) {
            status('A file is empty or the upload size limit would be exceeded.');
            return;
        }
        const start = snapshot();
        const controller = new AbortController();
        active = controller;
        render();
        try {
            const sid = start.sessionId || await ensureSession();
            let current = snapshot();
            if (!sid || current.sessionId !== sid || current.epoch !== start.epoch || !current.editable) return;
            for (const file of picked) {
                status(`Reading ${file.name} locally; no model is called.`);
                const mime = file.type || (
                    /\.md$/i.test(file.name) ? 'text/markdown'
                    : /\.csv$/i.test(file.name) ? 'text/csv'
                    : /\.json$/i.test(file.name) ? 'application/json' : 'text/plain'
                );
                const response = await fetch(api(endpoint(sid)), {
                    method: 'POST', signal: controller.signal,
                    headers: { 'Content-Type': mime, 'X-Attachment-Name': encodeURIComponent(file.name) },
                    body: file,
                });
                const data = await readJson(response);
                if (!data || typeof data.id !== 'string' || typeof data.name !== 'string'
                    || typeof data.mime !== 'string' || !Number.isSafeInteger(data.size) || data.size !== file.size
                    || !['complete', 'partial', 'unavailable'].includes(data.outcome)
                    || !Array.isArray(data.details) || data.details.some(detail => typeof detail !== 'string')
                    || typeof data.preview !== 'string') {
                    throw new Error('Invalid attachment preview response.');
                }
                current = snapshot();
                if (active !== controller || current.sessionId !== sid || current.epoch !== start.epoch || !current.editable) {
                    discard({ ...data, sessionId: sid });
                    return;
                }
                const entry = { ...data, sessionId: sid,
                    url: data.mime?.startsWith('image/') ? URL.createObjectURL(file) : '' };
                entries.push(entry);
                render();
            }
            status('Review or remove files. Sending shares their content with the selected model provider.');
        } catch (error) {
            if (error.name !== 'AbortError') status(`Attachment not added: ${error.message}`);
        } finally {
            if (active === controller) active = null;
            render();
        }
    }

    function begin(text) {
        if (active || sending) throw new Error('Wait for attachment processing to finish.');
        if (!entries.length) return null;
        const current = snapshot();
        if (!current.editable || entries.some(entry => entry.sessionId !== current.sessionId)) {
            throw new Error('Attachments belong to a different or read-only chat.');
        }
        const key = JSON.stringify([entries.map(entry => entry.id), text, current.model]);
        if (!retry || retry.key !== key) {
            const bytes = crypto.getRandomValues(new Uint8Array(16));
            bytes[6] = (bytes[6] & 15) | 64;
            bytes[8] = (bytes[8] & 63) | 128;
            const hex = Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
            retry = { key, clientId: `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}` };
        }
        sending = { items: entries.slice(), controller: new AbortController(), clientId: retry.clientId, text };
        render();
        return sending;
    }

    async function validate(turn, epoch) {
        const current = snapshot();
        const response = await fetch(api(`${endpoint(current.sessionId)}/validate`), {
            method: 'POST', signal: turn.controller.signal, headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ attachment_ids: turn.items.map(item => item.id), model: current.model || null,
                client_message_id: turn.clientId, content: turn.text }),
        });
        await readJson(response);
        const after = snapshot();
        if (turn.controller.signal.aborted || sending !== turn || after.sessionId !== current.sessionId
            || after.epoch !== epoch || !after.editable) {
            throw new Error('Chat changed; review the draft before sending.');
        }
    }

    function finish(turn, committed) {
        if (sending !== turn) return;
        if (committed) {
            retry = null;
            entries = entries.filter(entry => !turn.items.includes(entry));
            for (const entry of turn.items) if (entry.url) URL.revokeObjectURL(entry.url);
            status('Attachments sent.');
        } else {
            status('Attachments remain in the draft; review and retry.');
        }
        sending = null;
        render();
    }

    function renderHistory(body, items, sessionId) {
        if (!body || !Array.isArray(items)) return;
        const list = document.createElement('div');
        for (const item of items) {
            if (!item || typeof item.id !== 'string') continue;
            const link = document.createElement('a');
            link.href = api(`${endpoint(sessionId)}/${encodeURIComponent(item.id)}`);
            link.textContent = `${item.name || 'Attachment'} (${item.mime || 'file'}; ${item.outcome || 'unknown'})`;
            link.rel = 'noopener';
            list.appendChild(link);
            if (item.mime?.startsWith('image/')) {
                const image = document.createElement('img');
                image.src = link.href + '?inline=true';
                image.alt = `Attachment: ${item.name || 'image'}`;
                image.style.cssText = 'display:block;max-width:180px;max-height:120px;object-fit:contain;';
                list.appendChild(image);
            }
            if (item.details?.length) {
                const detail = document.createElement('div');
                detail.textContent = item.details.join(' ');
                list.appendChild(detail);
            }
            list.appendChild(document.createElement('br'));
        }
        body.appendChild(list);
    }

    window.AriaChatAttachments = Object.freeze({
        bind: callback => { ensureSession = callback; },
        hasFiles: () => entries.length > 0,
        busy: () => !!active || !!sending,
        begin, validate, finish, renderHistory,
    });

    document.addEventListener('DOMContentLoaded', async () => {
        const input = document.getElementById('chatFiles');
        if (!input) return;
        document.getElementById('chatAttachButton').addEventListener('click', () => input.click());
        input.addEventListener('change', () => {
            selectFiles(input.files);
            input.value = '';
        });
        window.addEventListener('aria:composer-change', ({ detail }) => {
            if (detail.reason === 'switch' || detail.reason === 'reset') reset();
            else if (detail.reason === 'permissions') {
                if (active) {
                    active.abort();
                    active = null;
                    status('Chat permissions changed; unfinished upload was cancelled.');
                }
                if (sending?.controller) sending.controller.abort();
            }
            render();
        });
        try {
            const data = await readJson(await fetch(api('/engine/chat/attachments/capabilities')));
            if (!['max_files', 'max_file_bytes', 'max_send_bytes'].every(
                key => Number.isSafeInteger(data?.limits?.[key]) && data.limits[key] > 0
            ) || typeof data.ocr_available !== 'boolean') {
                throw new Error('Invalid attachment capabilities response.');
            }
            limits = data.limits;
            status('Review attachments before Send. Provider-bound content leaves this host.'
                + (data.ocr_available ? '' : ' Local OCR is unavailable.'));
        } catch (error) {
            status(`Attachments unavailable: ${error.message}`);
        }
        render();
    });
})();
