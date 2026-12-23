/**
 * Sub-sessions: the sessions another session started (metadata.started_by_session), working or
 * archived. Read from GET /engine/sessions/children and shown folded under their parent, in
 * Agent Sessions and in the chat's session list. Built from nodes: no answer of the API is
 * written as markup.
 */
const AriaSessionChildren = (function () {
    const PARENTS_PER_READ = 50;   // a page of a list; keeps the address short
    const opened = new Set();      // parents whose block was opened: it stays open when the list is drawn again

    async function readChunk(ids) {
        const query = ids.map(id => `parent=${encodeURIComponent(id)}`).join('&');
        const resp = await fetch(`${API_BASE_URL}/engine/sessions/children?${query}`);
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        return resp.json();
    }

    /** {byParent: {parent id: [sub-session, …]}, truncated} for the sessions named; throws when a read fails. */
    async function read(parentIds) {
        const chunks = [];
        for (let at = 0; at < parentIds.length; at += PARENTS_PER_READ) {
            chunks.push(parentIds.slice(at, at + PARENTS_PER_READ));
        }
        const byParent = {};
        let truncated = false;
        for (const answer of await Promise.all(chunks.map(readChunk))) {
            truncated = truncated || answer.truncated === true;
            (answer.children || []).forEach(child => {
                (byParent[child.parent_session_id] = byParent[child.parent_session_id] || []).push(child);
            });
        }
        return { byParent, truncated };
    }

    /** A folded block: a button with the count; the sub-sessions are drawn by `draw` when it is first opened. */
    function fold(children, draw) {
        const parent = children[0].parent_session_id;
        const running = children.filter(child => child.turn_running === true).length;
        const block = document.createElement('div');
        block.className = 'session-children';
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'session-children-toggle';
        const list = document.createElement('div');
        list.className = 'session-children-list';
        list.hidden = true;
        const label = () => `${list.hidden ? '▸' : '▾'} ${children.length} sub-session${children.length === 1 ? '' : 's'}`
            + (running ? ` · ${running} running` : '');
        const show = open => {
            if (open && !list.childElementCount) list.append(...children.map(draw));
            list.hidden = !open;
            button.setAttribute('aria-expanded', String(open));
            button.textContent = label();
        };
        if (parent) button.dataset.parent = parent;
        show(opened.has(parent));
        button.addEventListener('click', event => {
            event.stopPropagation();
            const open = list.hidden;
            if (parent && open) opened.add(parent); else opened.delete(parent);
            show(open);
        });
        block.append(button, list);
        return block;
    }

    /** The name of the job a scheduled session ran for, '' when it names none. */
    function jobName(session) {
        return session.job_name || (session.metadata && session.metadata.job_name) || '';
    }

    /** The id of the session that started this one, '' when none did. */
    function parentId(session) {
        return session.parent_session_id || (session.metadata && session.metadata.started_by_session) || '';
    }

    return { read, fold, jobName, parentId };
})();
