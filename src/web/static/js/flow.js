/**
 * The architecture flow (14-V): the block of templates/_flow.html, on /architecture and on the home page.
 *
 * Everything drawn is a value of the answer of GET /flow: the boxes are its nodes, the lines its
 * edges, the legend its kinds, the period choices its periods. A count the answer does not hold
 * reads "not available". Dots move along an edge that had traffic in the period: more of them,
 * and faster, the higher its count; an edge without traffic is faint and still. SVG built from
 * elements and text nodes: no library, no markup made from an answer, no other host.
 */
(function () {
    const SVG = 'http://www.w3.org/2000/svg';
    // Width of the block under which the layers stack (a phone); above it they are columns.
    const STACK_BELOW = 760;
    // Until the API has said how often to ask again (refresh_seconds of its answer).
    const FIRST_REFRESH_MS = 30000;
    // `main` runs along the layers (x in columns, y when stacked), `cross` across them.
    const WIDE = { box: { main: 124, cross: 52 }, gap: { main: 34, cross: 22 }, perLine: 6, lane: 8, beside: 30, label: 12, sub: 10.5 };
    const STACKED = { box: { main: 46, cross: 126 }, gap: { main: 30, cross: 10 }, perLine: 2, lane: 5, beside: 12, label: 12, sub: 10.5 };
    const OUTSIDE_GAP = 84;
    const CORNER = 12;
    const MAX_DOTS = 6;
    const ZOOM = { min: 0.6, max: 5, step: 1.3 };
    const ICONS = {
        operator: '👤', engine: '⚙️', agent: '🤖', skills: '🧰', api_client: '🔌', api: '🚀', orm: '🧩',
        store: '🗄️', embedding: '🧬', gateway: '⚡', provider: '☁️',
    };

    const card = document.getElementById('flow');
    if (!card) return;
    const stage = document.getElementById('flow-stage');
    const svg = document.getElementById('flow-svg');
    const tip = document.getElementById('flow-tip');
    const still = window.matchMedia('(prefers-reduced-motion: reduce)');
    const state = { minutes: null, answer: null, drawn: '', view: { k: 1, x: 0, y: 0 }, poll: null, edges: new Map() };

    function make(name, attributes, ...children) {
        const element = document.createElementNS(SVG, name);
        Object.entries(attributes || {}).forEach(([key, value]) => element.setAttribute(key, value));
        element.append(...children);
        return element;
    }

    function html(tag, className, text) {
        const element = document.createElement(tag);
        if (className) element.className = className;
        if (text != null) element.textContent = text;
        return element;
    }

    function figure(value) {
        return value == null || Number.isNaN(value) ? 'not available' : String(value);
    }

    // A class name is made of a key of the answer only when the key is a plain word.
    function word(key) {
        return /^[a-z_]+$/.test(String(key)) ? String(key) : 'unknown';
    }

    async function readFlow() {
        const query = state.minutes ? `?minutes=${encodeURIComponent(state.minutes)}` : '';
        try {
            const response = await fetch(`${window.ARIA_API_BASE_URL}/flow${query}`);
            const answer = response.ok ? await response.json() : null;
            const whole = answer && ['layers', 'nodes', 'edges', 'kinds'].every(key => Array.isArray(answer[key]));
            return whole ? answer : null;
        } catch (_) {
            return null;
        }
    }

    function periodText(minutes) {
        if (minutes === 60) return 'last hour';
        return minutes % 60 === 0 ? `${minutes / 60} h` : `${minutes} min`;
    }

    // ── Layout: where each node stands ──────────────────────────────────────

    function isStacked() {
        return stage.clientWidth < STACK_BELOW;
    }

    // The nodes by id with their place: slot along the layers, index and centre across them.
    function layout(answer, stacked) {
        const g = stacked ? STACKED : WIDE;
        const pitch = g.box.main + g.gap.main;
        const places = new Map();
        const lines = [];
        const outside = [];
        answer.layers.forEach(layer => {
            const nodes = answer.nodes.filter(node => node.layer === layer.key);
            if (layer.outside && !stacked) {
                outside.push({ layer, nodes });
                return;
            }
            for (let at = 0; at < nodes.length; at += g.perLine) {
                lines.push({ layer, first: at === 0, nodes: nodes.slice(at, at + g.perLine) });
            }
        });
        let low = 0, high = 0;
        lines.forEach((line, slot) => {
            const step = g.box.cross + g.gap.cross;
            const start = -((line.nodes.length - 1) * step) / 2;
            line.nodes.forEach((node, index) => {
                const c = start + index * step;
                places.set(node.id, { node, slot, index, m: slot * pitch + g.box.main / 2, c, outside: false, caption: line.first && index === 0 ? line.layer.label : null });
                low = Math.min(low, c - g.box.cross / 2);
                high = Math.max(high, c + g.box.cross / 2);
            });
        });
        outside.forEach(({ layer, nodes }) => nodes.forEach((node, slot) => {
            places.set(node.id, { node, slot, index: 0, m: slot * pitch + g.box.main / 2, c: high + OUTSIDE_GAP + g.box.cross / 2, outside: true, caption: slot === 0 ? layer.label : null });
        }));
        return { g, stacked, places, low, high, counts: lines.map(line => line.nodes.length), lanes: { '-1': 0, '1': 0 } };
    }

    // ── Routes: the line of one edge, in (main, cross) points ───────────────

    function route(plan, s, t) {
        const { g } = plan;
        const hm = g.box.main / 2, hc = g.box.cross / 2;
        if (s === t) {
            const m = s.m + hm;
            return [['M', m, s.c - 9], ['C', m + 34, s.c - 30, m + 34, s.c + 30, m, s.c + 9]];
        }
        if (s.outside !== t.outside) {
            const down = t.outside ? 1 : -1;
            const a = s.c + down * hc, b = t.c - down * hc, mid = (a + b) / 2;
            return [['M', s.m, a], ['C', s.m, mid, t.m, mid, t.m, b]];
        }
        if (s.slot === t.slot) {
            const a = s.c + 10, b = t.c - 10, m = s.m + hm;
            const bulge = Math.min(g.gap.main - 8, 22 + 0.1 * Math.abs(b - a));
            return [['M', m, a], ['C', m + bulge, a, m + bulge, b, m, b]];
        }
        const from = s.m + hm, to = t.m - hm;
        if (t.slot === s.slot + 1) return [['M', from, s.c], ...bend(from, s.c, to, t.c)];
        const between = plan.counts.slice(s.slot + 1, t.slot);
        if (!s.outside && t.slot > s.slot && between.every(count => count % 2 === 0)) {
            const half = g.gap.main / 2;
            return [['M', from, s.c], ...bend(from, s.c, from + half, 0), ['L', to - half, 0], ...bend(to - half, 0, to, t.c)];
        }
        return aroundTheBand(plan, s, t, from, to);
    }

    function bend(m1, c1, m2, c2) {
        const mid = (m1 + m2) / 2;
        return [['C', mid, c1, mid, c2, m2, c2]];
    }

    // Out of the source into the gap behind it, along a lane beside the band, down the gap in front of the target.
    function aroundTheBand(plan, s, t, from, to) {
        const side = t.c < -1 ? -1 : t.c > 1 ? 1 : s.c > 1 ? 1 : -1;
        const lane = plan.lanes[side]++;
        const beside = (side < 0 ? plan.low : plan.high) + side * (plan.g.beside + plan.g.lane * lane);
        const out = from + 7 + (plan.g.lane - 3) * (lane % 5), back = to - 7 - (plan.g.lane - 3) * (lane % 5);
        const along = back >= out ? 1 : -1, r = CORNER;
        return [
            ['M', from, s.c], ['Q', out, s.c, out, s.c + side * r],
            ['L', out, beside - side * r], ['Q', out, beside, out + along * r, beside],
            ['L', back - along * r, beside], ['Q', back, beside, back, beside - side * r],
            ['L', back, t.c + side * r], ['Q', back, t.c, to, t.c],
        ];
    }

    function pathData(plan, steps) {
        return steps.map(([command, ...numbers]) => {
            const points = [];
            for (let at = 0; at < numbers.length; at += 2) {
                const [m, c] = [numbers[at], numbers[at + 1]];
                points.push(plan.stacked ? `${c.toFixed(1)} ${m.toFixed(1)}` : `${m.toFixed(1)} ${c.toFixed(1)}`);
            }
            return `${command}${points.join(' ')}`;
        }).join(' ');
    }

    // ── Drawing ─────────────────────────────────────────────────────────────

    function corner(plan, place) {
        const { box } = plan.g;
        const [width, height] = plan.stacked ? [box.cross, box.main] : [box.main, box.cross];
        const [x, y] = plan.stacked ? [place.c, place.m] : [place.m, place.c];
        return { x: x - width / 2, y: y - height / 2, width, height };
    }

    // Shorten a text that is wider than its box; its whole wording stays in the tooltip.
    function fit(text, width) {
        let words = text.textContent;
        while (words.length > 2 && text.getComputedTextLength() > width) {
            words = words.slice(0, -2).trimEnd();
            text.textContent = `${words}…`;
        }
    }

    function subLine(node) {
        return [node.isolated ? 'isolated' : '', node.sub || ''].filter(Boolean).join(' · ');
    }

    function drawNode(plan, place, into) {
        const { node } = place;
        const box = corner(plan, place);
        const role = ICONS[node.role] ? node.role : 'unknown';
        const group = make('g', {
            class: `flow-node flow-role-${role}${node.isolated ? ' is-isolated' : ''}`, tabindex: '0', role: 'img',
            'aria-label': [node.label, subLine(node)].filter(Boolean).join(', '),
        });
        const label = make('text', { class: 'flow-node-label', x: box.x + 10, y: box.y + box.height / 2 - 3, 'font-size': plan.g.label }, node.label || node.id);
        const sub = make('text', { class: 'flow-node-sub', x: box.x + 10, y: box.y + box.height / 2 + 13, 'font-size': plan.g.sub }, subLine(node));
        // The icon is a badge on the corner: the name and the sub-line keep the width of the box.
        const badge = { x: box.x + box.width - 13, y: box.y + 1 };
        group.append(
            make('rect', { x: box.x, y: box.y, width: box.width, height: box.height, rx: 10 }),
            make('circle', { class: 'flow-node-badge', cx: badge.x, cy: badge.y, r: 10.5 }),
            make('text', { class: 'flow-node-icon', x: badge.x, y: badge.y + 0.5 }, ICONS[role] || '◻️'),
            label, sub);
        if (place.caption) into.append(make('text', { class: 'flow-caption', x: box.x + 2, y: box.y - 7 }, place.caption));
        into.append(group);
        [label, sub].forEach(text => fit(text, box.width - 20));
        listen(group, () => nodeTip(node));
    }

    function dotsOf(count) {
        if (!(count > 0)) return 0;
        return Math.min(MAX_DOTS, 1 + Math.floor(Math.log2(count)));
    }

    // Units a second: a busier edge moves faster.
    function speedOf(count) {
        return Math.min(120, 24 + 10 * Math.log2(1 + count));
    }

    function drawDots(drawing) {
        const { edge, line, dots, data } = drawing;
        dots.replaceChildren();
        const many = dotsOf(edge.count);
        const length = many ? line.getTotalLength() : 0;
        const seconds = length / speedOf(edge.count);
        for (let at = 0; at < many && length > 0; at++) {
            const dot = make('circle', { class: 'flow-dot', r: 3.4 });
            if (still.matches) {
                const point = line.getPointAtLength(((at + 0.5) / many) * length);
                dot.setAttribute('cx', point.x.toFixed(1));
                dot.setAttribute('cy', point.y.toFixed(1));
            } else {
                dot.append(make('animateMotion', {
                    dur: `${seconds.toFixed(2)}s`, begin: `-${((at / many) * seconds).toFixed(2)}s`,
                    repeatCount: 'indefinite', path: data,
                }));
            }
            dots.append(dot);
        }
    }

    function showEdge(drawing, edge) {
        drawing.edge = edge;
        const traffic = edge.count == null ? 'is-unknown' : edge.count > 0 ? 'is-active' : 'is-idle';
        drawing.group.setAttribute('class', `flow-edge flow-kind-${word(edge.kind)} ${traffic}`);
        drawing.hit.setAttribute('aria-label', `${nameOf(edge.source)} to ${nameOf(edge.target)}, ${kindLabel(edge.kind)}: ${figure(edge.count)}`);
        drawDots(drawing);
    }

    function drawEdge(plan, edge, into) {
        const s = plan.places.get(edge.source), t = plan.places.get(edge.target);
        if (!s || !t) return;
        const data = pathData(plan, route(plan, s, t));
        const line = make('path', { class: 'flow-line', d: data });
        const dots = make('g');
        const hit = make('path', { class: 'flow-hit', d: data, tabindex: '0', role: 'img' });
        const group = make('g', {}, line, dots, hit);
        into.append(group);
        const drawing = { edge, group, line, dots, hit, data };
        state.edges.set(edge.id, drawing);
        showEdge(drawing, edge);
        listen(hit, () => edgeTip(drawing.edge));
    }

    function nameOf(id) {
        const node = state.answer.nodes.find(candidate => candidate.id === id);
        return node ? node.label || node.id : String(id);
    }

    function kindLabel(key) {
        const kind = state.answer.kinds.find(candidate => candidate.key === key);
        return kind ? kind.label : String(key);
    }

    // What decides whether the drawing is made again or only its counts are shown anew.
    function shape(answer, stacked) {
        return JSON.stringify([stacked, answer.layers, answer.nodes, answer.edges.map(edge => edge.id)]);
    }

    function draw(answer) {
        const stacked = isStacked();
        const wanted = shape(answer, stacked);
        state.answer = answer;
        if (wanted === state.drawn) {
            answer.edges.forEach(edge => {
                const drawing = state.edges.get(edge.id);
                if (drawing && drawing.edge.count !== edge.count) showEdge(drawing, edge);
                else if (drawing) drawing.edge = edge;
            });
            return;
        }
        const plan = layout(answer, stacked);
        const edges = make('g'), nodes = make('g');
        const view = make('g', { class: 'flow-view' }, edges, nodes);
        state.edges.clear();
        svg.replaceChildren(view);
        answer.edges.forEach(edge => drawEdge(plan, edge, edges));
        plan.places.forEach(place => drawNode(plan, place, nodes));
        const box = view.getBBox();
        const edge = stacked ? 6 : 12;
        svg.setAttribute('viewBox', `${(box.x - edge).toFixed(0)} ${(box.y - 12).toFixed(0)} ${(box.width + 2 * edge).toFixed(0)} ${(box.height + 24).toFixed(0)}`);
        state.drawn = wanted;
        state.view = { k: 1, x: 0, y: 0 };
        applyView();
    }

    function redraw() {
        state.drawn = '';
        if (state.answer) draw(state.answer);
    }

    // ── The words around the drawing ────────────────────────────────────────

    function showPeriods(answer) {
        const holder = document.getElementById('flow-periods');
        const current = answer.period && answer.period.minutes;
        holder.replaceChildren(...(Array.isArray(answer.periods) ? answer.periods : []).map(minutes => {
            const button = html('button', 'flow-button', periodText(minutes));
            button.type = 'button';
            button.setAttribute('aria-pressed', String(minutes === current));
            button.addEventListener('click', () => { state.minutes = minutes; load(); });
            return button;
        }));
        document.getElementById('flow-period').textContent = current == null ? '' : `, ${periodText(current)}`;
    }

    function showLegend(answer) {
        const entries = answer.kinds.map(kind => {
            const entry = html('li', `flow-kind-${word(kind.key)}`);
            entry.append(html('span', 'flow-swatch'), kind.label);
            return entry;
        });
        entries.push(html('li', 'flow-legend-note', 'More dots, moving faster: more in the period. A faint line: none. A dotted line: not available.'));
        document.getElementById('flow-legend').replaceChildren(...entries);
    }

    function showTable(answer) {
        if (typeof showRows !== 'function') return;
        showRows('flow-rows', answer ? answer.edges : null,
            edge => [nameOf(edge.source), nameOf(edge.target), kindLabel(edge.kind), edge.count, edge.what],
            'The answer holds no edge.');
    }

    function showUnavailable(answer) {
        const line = document.getElementById('flow-unavailable');
        const names = answer && Array.isArray(answer.unavailable) ? answer.unavailable : [];
        line.hidden = names.length === 0;
        line.textContent = names.length ? `Not available now: ${names.join(', ')}.` : '';
    }

    function showState(text) {
        const line = document.getElementById('flow-state');
        line.hidden = !text;
        line.textContent = text || '';
    }

    async function load() {
        const answer = await readFlow();
        hideTip();
        if (!answer) {
            state.answer = null;
            state.drawn = '';
            state.edges.clear();
            svg.replaceChildren();
            svg.removeAttribute('viewBox');
            showState('The architecture flow is not available: the API did not answer it.');
            showTable(null);
            showUnavailable(null);
            return;
        }
        showState('');
        draw(answer);
        showPeriods(answer);
        showLegend(answer);
        showTable(answer);
        showUnavailable(answer);
        follow(answer.refresh_seconds);
    }

    // Ask again as often as the answer says, with the pages' one poller.
    function follow(seconds) {
        const every = seconds > 0 ? seconds * 1000 : FIRST_REFRESH_MS;
        if (state.poll && state.poll.every === every) return;
        if (state.poll) stopPolling(state.poll.handle);
        state.poll = { every, handle: pollWhenVisible(load, every) };
    }

    // ── Hover, tap and keyboard: the figure and what it counts ──────────────

    function edgeTip(edge) {
        const lines = [
            html('strong', '', `${nameOf(edge.source)} → ${nameOf(edge.target)}`),
            html('span', 'flow-tip-figure', `${kindLabel(edge.kind)}: ${figure(edge.count)}`),
            html('span', '', edge.what || ''),
        ];
        (Array.isArray(edge.parts) ? edge.parts : []).forEach(part => lines.push(html('span', 'flow-tip-part', `${part.label}: ${figure(part.count)}`)));
        return lines;
    }

    function nodeTip(node) {
        const lines = [html('strong', '', node.label || node.id)];
        if (subLine(node)) lines.push(html('span', '', subLine(node)));
        (Array.isArray(node.tables) ? node.tables : []).forEach(table => lines.push(html('span', 'flow-tip-part', table)));
        return lines;
    }

    function showTip(lines, x, y) {
        tip.replaceChildren(...lines);
        tip.hidden = false;
        const room = stage.getBoundingClientRect();
        const left = Math.max(4, Math.min(x - room.left + 12, room.width - tip.offsetWidth - 4));
        const below = y - room.top + 14;
        tip.style.left = `${left}px`;
        tip.style.top = `${below + tip.offsetHeight > room.height && below > tip.offsetHeight + 28 ? below - tip.offsetHeight - 28 : below}px`;
    }

    function hideTip() {
        tip.hidden = true;
    }

    function listen(element, lines) {
        const middle = () => {
            const box = element.getBoundingClientRect();
            return [box.left + box.width / 2, box.top + box.height / 2];
        };
        element.addEventListener('pointerenter', event => { if (event.pointerType !== 'touch') showTip(lines(), event.clientX, event.clientY); });
        element.addEventListener('pointermove', event => { if (event.pointerType !== 'touch' && !tip.hidden) showTip(lines(), event.clientX, event.clientY); });
        element.addEventListener('pointerleave', event => { if (event.pointerType !== 'touch') hideTip(); });
        element.addEventListener('click', event => { showTip(lines(), event.clientX || middle()[0], event.clientY || middle()[1]); event.stopPropagation(); });
        element.addEventListener('focus', () => showTip(lines(), ...middle()));
        element.addEventListener('blur', hideTip);
    }

    // ── Pan, zoom, full screen ──────────────────────────────────────────────

    function applyView() {
        const view = svg.querySelector('.flow-view');
        const { k, x, y } = state.view;
        if (view) view.setAttribute('transform', `translate(${x.toFixed(1)} ${y.toFixed(1)}) scale(${k.toFixed(3)})`);
        card.classList.toggle('is-zoomed', k !== 1 || x !== 0 || y !== 0);
    }

    // A point of the screen in the units of the drawing's frame.
    function inFrame(clientX, clientY) {
        const matrix = svg.getScreenCTM();
        if (!matrix) return { x: 0, y: 0 };
        const point = new DOMPoint(clientX, clientY).matrixTransform(matrix.inverse());
        return { x: point.x, y: point.y };
    }

    function zoomAt(factor, clientX, clientY) {
        const view = state.view;
        const k = Math.max(ZOOM.min, Math.min(ZOOM.max, view.k * factor));
        const at = inFrame(clientX, clientY);
        view.x = at.x - ((at.x - view.x) * k) / view.k;
        view.y = at.y - ((at.y - view.y) * k) / view.k;
        view.k = k;
        applyView();
    }

    function zoomMiddle(factor) {
        const room = stage.getBoundingClientRect();
        zoomAt(factor, room.left + room.width / 2, room.top + room.height / 2);
    }

    function isFull() {
        return document.fullscreenElement === card || card.classList.contains('flow-max');
    }

    function watchGestures() {
        const fingers = new Map();
        let moved = false;
        const spread = () => {
            const [a, b] = [...fingers.values()];
            return Math.hypot(a.x - b.x, a.y - b.y);
        };
        stage.addEventListener('pointerdown', event => {
            if (event.target.closest('.flow-tip')) return;
            // One finger scrolls the page until the drawing is zoomed or fills the screen.
            if (event.pointerType === 'touch' && fingers.size === 0 && !card.classList.contains('is-zoomed') && !isFull()) return;
            fingers.set(event.pointerId, { x: event.clientX, y: event.clientY });
            moved = false;
        });
        stage.addEventListener('pointermove', event => {
            const last = fingers.get(event.pointerId);
            if (!last) return;
            const before = fingers.size === 2 ? spread() : 0;
            const [dx, dy] = [event.clientX - last.x, event.clientY - last.y];
            if (!moved && Math.hypot(dx, dy) < 4) return;
            if (!moved) stage.setPointerCapture(event.pointerId);
            moved = true;
            fingers.set(event.pointerId, { x: event.clientX, y: event.clientY });
            if (fingers.size === 2 && before > 0) {
                const [a, b] = [...fingers.values()];
                zoomAt(spread() / before, (a.x + b.x) / 2, (a.y + b.y) / 2);
                return;
            }
            const matrix = svg.getScreenCTM();
            if (!matrix) return;
            state.view.x += dx / matrix.a;
            state.view.y += dy / matrix.d;
            hideTip();
            applyView();
        });
        const lift = event => { fingers.delete(event.pointerId); };
        stage.addEventListener('pointerup', lift);
        stage.addEventListener('pointercancel', lift);
        // A plain wheel scrolls the page; with Ctrl or ⌘ (a pinch on a trackpad) it zooms.
        stage.addEventListener('wheel', event => {
            if (!event.ctrlKey && !event.metaKey) return;
            event.preventDefault();
            zoomAt(event.deltaY < 0 ? 1.12 : 1 / 1.12, event.clientX, event.clientY);
        }, { passive: false });
        stage.addEventListener('click', hideTip);
    }

    function setFull(on) {
        const button = document.getElementById('flow-full');
        if (card.requestFullscreen && document.exitFullscreen) {
            const done = on ? card.requestFullscreen() : document.fullscreenElement ? document.exitFullscreen() : null;
            if (done && done.catch) done.catch(() => {});
        } else {
            card.classList.toggle('flow-max', on);
            button.setAttribute('aria-pressed', String(on));
            redraw();
        }
    }

    function watchTools() {
        document.getElementById('flow-zoom-in').addEventListener('click', () => zoomMiddle(ZOOM.step));
        document.getElementById('flow-zoom-out').addEventListener('click', () => zoomMiddle(1 / ZOOM.step));
        document.getElementById('flow-fit').addEventListener('click', () => { state.view = { k: 1, x: 0, y: 0 }; applyView(); });
        document.getElementById('flow-full').addEventListener('click', () => setFull(!isFull()));
        document.addEventListener('fullscreenchange', () => {
            document.getElementById('flow-full').setAttribute('aria-pressed', String(isFull()));
            redraw();
        });
        document.addEventListener('keydown', event => {
            if (event.key !== 'Escape') return;
            hideTip();
            if (card.classList.contains('flow-max')) setFull(false);
        });
        still.addEventListener('change', () => state.edges.forEach(drawDots));
        // The layers stack or stand in columns by the width of the block, also after a turn of the phone.
        let stacked = isStacked();
        new ResizeObserver(() => {
            if (isStacked() === stacked) return;
            stacked = isStacked();
            redraw();
        }).observe(stage);
    }

    watchGestures();
    watchTools();
    load();
    follow(0);
})();
