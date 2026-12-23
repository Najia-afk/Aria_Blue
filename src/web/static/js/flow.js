/**
 * The architecture flow (14-V, 14-Z): the block of templates/_flow.html, on /architecture and on the home page.
 *
 * Everything drawn is a value of the answer of GET /flow or, for a node that was opened, of
 * GET /flow/node/{id}: the boxes are their nodes and children, the lines their edges, the legend
 * the kinds, the period choices the periods, the panel the figures and lists of the node. A count
 * the answers do not hold reads "not available". An agent with a parent is drawn under its parent
 * when the parent is open; closed, the parent carries the lines of its agents as one line with
 * their sum. Dots move along a line that had traffic in the period. SVG and text nodes only: no
 * library, no markup made from an answer, no other host. The label, the icon and the colour token
 * of a box or a kind of line are the answer's: none is typed here.
 *
 * A press on an item (a job, an agent, a skill, a tool, a router, a table) opens it and lights its trace
 * at once (16-U); a press on empty space, or Clear, puts the layer view back.
 * A trace (16-T) is the answer of GET /flow/trace?from=<id>: its steps are drawn over the boxes they
 * join, a measured step solid with its count, a declared step dashed with none, and listed in the
 * panel. What had no traffic in the period is out of sight behind one line ("N idle") until the switch
 * "Hide idle" is put off; then it is drawn muted after what moved. Her choice is kept in the browser.
 *
 * A block can draw another answer of the same shape: it names its path in `data-source` (How memory works, GET
 * /memory-flow and /memory-flow/node/{id}; Soul and identity, GET /identity-flow). What a block can do is stated by its answer, each thing by itself:
 *   idle            the roles of boxes that are folded into "N idle" when nothing moved, and those only muted;
 *   trace.by        "route": a trace is read from <path>/trace; "lines": it is followed along the lines at hand;
 *   panel_follows   stacked, a press leads to the panel and closing it leads back;
 *   spacing         the room between columns and for the lanes.
 * A page can hold several blocks: each has the ids of its own card (`<id>-stage`), its state and its choices. The
 * idle switch is one choice of hers for all. `data-watched`: the block asks again only while it is near the
 * screen; `data-lazy`: it asks for the first time then; `data-folds`: on a phone it opens with a press;
 * `data-compact`: no box opens by itself, and the sentences of the legend are left to the first block.
 */
function drawFlow(card) {
    // `main` runs along the layers (x in columns, y when stacked), `cross` across them.
    const WIDE = {
        box: { main: 128, cross: 52 }, child: { main: 128, cross: 30 }, gap: { main: 42, cross: 14, child: 8 },
        indent: 10, perLine: Infinity, lane: 7, beside: 26, label: 12, sub: 10.5,
    };
    const STACKED = {
        box: { main: 46, cross: 126 }, child: { main: 38, cross: 126 }, gap: { main: 34, cross: 10, child: 10 },
        indent: 0, perLine: 2, lane: 5, beside: 12, label: 12, sub: 10.5,
    };
    const OUTSIDE_GAP = 26;
    const CORNER = 9;
    // Between two lines that run side by side in a gap, and between two lines of the same two nodes.
    const CHANNEL = 4;
    const PAIR = 6;

    // ── What is drawn: pure functions of the answers and of what is open ─────

    function total(a, b) {
        return a == null ? (b == null ? null : b) : b == null ? a : a + b;
    }

    function joined(a, b) {
        const counts = new Map();
        [...(a || []), ...(b || [])].forEach(part => counts.set(part.label, total(counts.get(part.label), part.count)));
        return [...counts].map(([label, count]) => ({ label, count })).sort((x, y) => (y.count || 0) - (x.count || 0));
    }

    // The nodes and edges to draw. `details` maps a node id to the answer of its inside, `open` holds
    // the ids that are open. Each node carries its depth under its parent; a hidden agent's lines go
    // to the nearest agent that is drawn, and lines of one kind between the same two nodes are one.
    function graph(answer, details, open, hideIdle, path) {
        const onPath = path || new Map();
        const byId = new Map(answer.nodes.map(node => [node.id, node]));
        const parentOf = node => (node.parent != null && node.parent !== node.id && byId.has(node.parent) ? node.parent : null);
        // One rule for what had no traffic in the period (16-T): an agent that no line with a count touches,
        // itself or under it, and a child whose count is 0. It is drawn after what moved, or hidden behind
        // one line. A count that is not available makes nothing idle.
        const ends = edges => new Set(edges.flatMap(edge => [edge.source, edge.target]));
        const busy = ends(answer.edges.filter(edge => edge.count > 0));
        const counted = ends(answer.edges.filter(edge => edge.basis !== 'declared'));
        const unknown = ends(answer.edges.filter(edge => edge.count == null && edge.basis !== 'declared'));
        const stated = ends(answer.edges.filter(edge => edge.basis === 'declared'));
        // A box may say itself what moved in it (`moved`; null: not available). One that has only declared lines and
        // says nothing is not idle: nothing counts it.
        const known = node => 'moved' in node || counted.has(node.id) || !stated.has(node.id);
        const moved = (node, met = new Set()) => busy.has(node.id) || unknown.has(node.id) || ('moved' in node && node.moved !== 0) || !known(node)
            || (!met.has(node.id) && Boolean(met.add(node.id)) && answer.nodes.some(other => parentOf(other) === node.id && moved(other, met)));
        // Which boxes this holds for is the answer's rule, by their role: some are hidden behind one line of their
        // layer, some are only drawn muted, after those that moved. A box of another role is never idle.
        const rule = answer.idle || {};
        const hides = node => (rule.hidden || []).includes(node.role);
        const isIdle = node => (hides(node) || (rule.muted || []).includes(node.role)) && !moved(node);
        const ordered = [...answer.nodes].sort((a, b) => Number(isIdle(a)) - Number(isIdle(b)));
        const under = id => ordered.filter(other => parentOf(other) === id);
        const nodes = [];
        const hiddenIn = new Map();
        const drawn = new Set();
        const stands = new Map();
        const seen = new Set();
        const add = (node, depth, parent) => {
            nodes.push({ ...node, depth, under: parent });
            drawn.add(node.id);
        };
        const hide = (node, stand) => {
            if (seen.has(node.id)) return;
            seen.add(node.id);
            stands.set(node.id, stand);
            under(node.id).forEach(other => hide(other, stand));
        };
        const show = (node, depth, parent) => {
            if (seen.has(node.id)) return;
            const idle = isIdle(node);
            // What a lit trace passes through is not hidden as idle.
            if (idle && hideIdle && hides(node) && !onPath.has(node.id)) {
                const before = seen.size;
                hide(node, null);
                hiddenIn.set(node.layer, (hiddenIn.get(node.layer) || 0) + seen.size - before);
                return;
            }
            seen.add(node.id);
            add(idle ? { ...node, idle: true } : node, depth, parent);
            stands.set(node.id, node.id);
            const isOpen = open.has(node.id);
            under(node.id).forEach(other => (isOpen ? show(other, depth + 1, node.id) : hide(other, node.id)));
            // An open box whose inside could not be read still draws what a lit trace passes through under it.
            const detail = isOpen ? details.get(node.id) || (onPath.has(node.id) ? {} : null) : null;
            if (!detail) return;
            const fresh = child => !drawn.has(child.id) && !byId.has(child.id);
            const listed = (detail.children || []).filter(fresh);
            const lit = (onPath.get(node.id) || []).filter(fresh);
            const wanted = new Set(lit.map(child => child.id));
            const known = new Set(listed.map(child => child.id));
            const quiet = child => child.count === 0 || child.counted === false;
            // With the idle hidden a child at 0, or one that is not counted, is not drawn; of the children
            // that have no count at all (the routers) a lit trace leaves those it passes through. What is on
            // the path of a lit trace is drawn first, also when the read does not hold it among its children.
            const kept = child => !hideIdle || !(quiet(child) || (wanted.size > 0 && child.no_count === true));
            const shown = [...listed.filter(child => wanted.has(child.id)), ...lit.filter(child => !known.has(child.id)),
                ...listed.filter(child => !wanted.has(child.id) && kept(child))].slice(0, detail.limit > 0 ? detail.limit : Infinity);
            // A child that is drawn only because the lit trace passes through it shows no figure: not a 0 beside the path.
            shown.forEach(child => add({ role: 'child', sub: '', ...child, layer: node.layer, child: true,
                                         ...(!quiet(child) ? {} : wanted.has(child.id) ? { sub: '' } : { idle: true }) }, depth + 1, node.id));
            const all = listed.length + (detail.more_children || 0);
            const quietAll = detail.idle > 0 ? detail.idle : 0;
            const quietShown = shown.filter(quiet).length;
            // Beyond the children that are drawn; with the idle hidden, those of them that are not idle.
            const beyond = hideIdle ? all - quietAll - (shown.length - quietShown) : all - shown.length;
            if (beyond > 0) {
                add({ id: `${node.id}:more`, layer: node.layer, role: 'more', label: `${beyond} more`,
                      sub: 'in the panel', child: true, more: node.id }, depth + 1, node.id);
            }
            // In place of the idle children that are hidden: one muted line that says how many the read counts.
            if (hideIdle && quietAll - quietShown > 0) {
                add({ id: `${node.id}:idle`, layer: node.layer, role: 'more', label: `${quietAll - quietShown} idle`,
                      sub: '', child: true, more: node.id, idle: true }, depth + 1, node.id);
            }
        };
        ordered.forEach(node => { if (parentOf(node) == null) show(node, 0, null); });
        // Parents that name each other have no root: such agents are drawn as roots.
        ordered.forEach(node => show(node, 0, null));
        hiddenIn.forEach((count, layer) => add({ id: `${layer}:idle`, layer, role: 'more', label: `${count} idle`, sub: '',
                                                 child: true, more: `${layer}:idle`, idle: true }, 0, null));

        // The lines to the children of an open node are taken off the line to the node itself.
        const whole = answer.edges.map(edge => ({ ...edge }));
        const inner = [];
        open.forEach(id => {
            const detail = details.get(id);
            if (!detail || !drawn.has(id)) return;
            (detail.edges || []).forEach(edge => {
                // A line of an open box ends on a child of it. Its other end is a box of the answer, or a child of another
                // box that opens (a provider and its models): `source_box` stands for that child while its box is closed.
                const inward = drawn.has(edge.target) && !byId.has(edge.target);
                const outward = !inward && drawn.has(edge.source) && !byId.has(edge.source);
                if (!inward && !outward) return;
                // A line out to a box that is open too is left to that box: its own lines reach its children.
                if (!(outward && open.has(edge.target) && details.has(edge.target))) inner.push({ ...edge });
                const outer = whole.find(other => other.kind === edge.kind && other.source === (edge.source_box || edge.source)
                    && other.target === (inward ? id : edge.target));
                if (!outer || typeof outer.count !== 'number' || typeof edge.count !== 'number') return;
                outer.count = Math.max(0, outer.count - edge.count);
                outer.rest = true;
                outer.parts = [];
            });
        });
        const merged = new Map();
        [...whole.filter(edge => !(edge.rest && edge.count === 0)), ...inner].forEach(edge => {
            const source = stands.get(edge.source) || (drawn.has(edge.source) ? edge.source : null)
                || (edge.source_box && drawn.has(edge.source_box) ? edge.source_box : null);
            const target = stands.get(edge.target) || (drawn.has(edge.target) ? edge.target : null);
            if (!source || !target || source === target) return;
            const id = `${edge.kind}:${source}>${target}`;
            const held = merged.get(id);
            if (!held) {
                merged.set(id, { ...edge, id, source, target, of: 1 });
                return;
            }
            held.of += 1;
            held.count = total(held.count, edge.count);
            held.parts = joined(held.parts, edge.parts);
            // One line for several carries what each of them carries; one that names nothing carries anything.
            if (held.carries && edge.carries) held.carries = [...new Set([...held.carries, ...edge.carries])];
            else delete held.carries;
        });
        return { nodes, edges: [...merged.values()] };
    }

    // The children a lit trace passes through, by the box they stand under: each node of its answer names
    // where it stands (`at`: the child, then its box).
    function pathChildren(trace) {
        const held = new Map();
        ((trace && trace.nodes) || []).forEach(node => {
            const [child, box] = node.at || [];
            if (!child) return;
            // A node that stands for itself (an agent, an endpoint) is on the path too.
            if (!box) {
                if (!held.has(child)) held.set(child, []);
                return;
            }
            const list = held.get(box) || [];
            if (!list.some(one => one.id === child)) {
                list.push({ id: child, label: child === node.id ? node.short || node.label : node.sub || child });
            }
            held.set(box, list);
        });
        return held;
    }

    // The way of one box through the lines of an answer, both ways, in the shape of the answer of a trace route: what
    // leads to it and what it leads to. A line without traffic is not followed. `carries` of a line names the sources
    // whose records are on it: the way keeps to those it came with, so that what passes a common box is not mixed.
    // Behind a line that `stops`, itself or by its kind, the way does not go on.
    function way(answer, details, open, id) {
        const drawing = graph(answer, details, open, false);
        const byId = new Map(drawing.nodes.map(node => [node.id, node]));
        const start = byId.get(id);
        if (!start) return null;
        const kinds = new Map(answer.kinds.map(kind => [kind.key, kind]));
        const lines = drawing.edges.filter(edge => edge.count !== 0);
        const steps = new Map();
        const rows = new Map();
        const follow = forward => {
            const met = new Set();
            const waiting = [{ at: id, with: null }];
            while (waiting.length) {
                const { at, with: sources } = waiting.pop();
                const key = `${at}|${sources ? [...sources].sort().join() : ''}`;
                if (met.has(key)) continue;
                met.add(key);
                // What leaves a child leaves its box; what reaches or leaves a box does so through its children too.
                const node = byId.get(at);
                const ends = new Set([at, ...(forward && node && node.child ? [node.under] : []),
                    ...drawing.nodes.filter(other => other.child && other.under === at).map(other => other.id)]);
                lines.filter(edge => ends.has(forward ? edge.source : edge.target)).forEach(edge => {
                    const carried = Array.isArray(edge.carries) ? edge.carries.filter(source => !sources || sources.has(source)) : null;
                    if (carried && !carried.length) return;
                    const next = forward ? edge.target : edge.source;
                    const basis = edge.basis === 'declared' ? 'declared' : 'measured';
                    if (!steps.has(edge.id)) {
                        steps.set(edge.id, { ...edge, basis, count: basis === 'measured' ? edge.count : undefined });
                        const row = rows.get(next) || { id: next, bases: new Set(), count: null };
                        row.bases.add(basis);
                        row.count = total(row.count, edge.count);
                        rows.set(next, row);
                    }
                    if (!edge.stops && !(kinds.get(edge.kind) || {}).stops) waiting.push({ at: next, with: carried ? new Set(carried) : sources });
                });
            }
        };
        follow(false);
        follow(true);
        const label = one => (byId.get(one) ? byId.get(one).label : one);
        const place = one => (byId.get(one) && byId.get(one).child ? [one, byId.get(one).under] : [one]);
        const touched = new Set([id, ...[...steps.values()].flatMap(step => [step.source, step.target])]);
        const stated = answer.trace || {};
        return {
            from: { id, label: label(id) }, steps: [...steps.values()], kinds: answer.kinds, bases: stated.bases || [], note: stated.note,
            nodes: [...touched].map(one => ({ id: one, label: label(one), at: place(one) })),
            groups: answer.layers.map(layer => {
                const held = [...rows.values()].filter(row => row.id !== id && byId.get(row.id) && byId.get(row.id).layer === layer.key);
                return {
                    key: layer.key, label: layer.label, more: 0,
                    bases: ['measured', 'declared'].filter(basis => held.some(row => row.bases.has(basis))),
                    rows: held.map(row => ({ id: row.id, label: label(row.id), basis: row.bases.has('measured') ? 'measured' : 'declared', count: row.count })),
                };
            }),
        };
    }

    // A line through points that turns only at right angles, its corners rounded.
    function rounded(points) {
        const reach = (a, b) => Math.hypot(b[0] - a[0], b[1] - a[1]);
        const steps = [['M', ...points[0]]];
        for (let at = 1; at < points.length - 1; at++) {
            const [before, here, after] = [points[at - 1], points[at], points[at + 1]];
            const r = Math.min(CORNER, reach(before, here) / 2, reach(here, after) / 2);
            const toward = (a, b) => {
                const d = reach(a, b) || 1;
                return [a[0] + ((b[0] - a[0]) * r) / d, a[1] + ((b[1] - a[1]) * r) / d];
            };
            steps.push(['L', ...toward(here, before)], ['Q', ...here, ...toward(here, after)]);
        }
        steps.push(['L', ...points[points.length - 1]]);
        return steps;
    }

    // Between two nodes of one line (an agent and the agent it delegated to): a bow beside them.
    function bow(g, s, t, off) {
        const down = t.c >= s.c ? 1 : -1;
        const a = s.c + down * Math.min(8, s.hc - 4) + off, b = t.c - down * Math.min(8, t.hc - 4) + off;
        const m1 = s.m + s.hm, m2 = t.m + t.hm;
        const out = Math.max(m1, m2) + Math.min(g.gap.main - 20, 12 + 0.05 * Math.abs(b - a));
        return [['M', m1, a], ['C', out, a, out, b, m2, b]];
    }

    // Where each node stands and the way of each line, in (main, cross) points.
    //   - one line of nodes per layer (two nodes a line when stacked), a child under its parent and indented;
    //     in columns the first node of every layer stands in one row and the rest hangs beneath it, so
    //     that a node that opens moves no other layer;
    //   - a line to the next layer is one curve; a line that passes layers leaves into the gap behind its
    //     node, runs along a lane beside all layers and comes down the gap in front of its target: no loop;
    //   - lines of one kind from one node, or to one node, share their lane (they read as one line that
    //     forks), lines of the same two nodes run side by side.
    // An answer with few layers may state its spacing: `gap`, between two columns, and `lanes`, the most the lanes
    // of a stacked drawing take on one side. A layer beside the others may state its `columns`: its nodes fill rows.
    function layout(drawing, layers, stacked, spacing) {
        const base = stacked ? STACKED : WIDE;
        const asked = spacing || {};
        const g = !stacked && asked.gap > 0 ? { ...base, gap: { ...base.gap, main: asked.gap } } : base;
        const pitch = g.box.main + g.gap.main;
        const places = new Map();
        const band = [], beside = [];
        layers.forEach(layer => {
            const nodes = drawing.nodes.filter(node => node.layer === layer.key);
            if (layer.outside && !stacked) {
                if (nodes.length) beside.push({ layer, nodes });
                return;
            }
            for (let at = 0; at < nodes.length; at += g.perLine) {
                band.push({ layer, first: at === 0, nodes: nodes.slice(at, at + g.perLine) });
            }
        });
        const sizeOf = node => (node.depth > 0 ? g.child : g.box);
        const gapOf = node => (node.depth > 0 ? g.gap.child : g.gap.cross);
        const span = nodes => nodes.reduce((sum, node, index) => sum + sizeOf(node).cross + (index ? gapOf(node) : 0), 0);
        const stand = (nodes, slot, start, outside, caption) => {
            let at = start;
            nodes.forEach((node, index) => {
                const size = sizeOf(node);
                if (index) at += gapOf(node);
                places.set(node.id, {
                    node, slot, outside, hm: size.main / 2, hc: size.cross / 2,
                    m: slot * pitch + g.box.main / 2 + Math.min(node.depth, 3) * g.indent, c: at + size.cross / 2,
                    caption: index === 0 ? caption : null,
                });
                at += size.cross;
            });
        };
        let low = 0, high = 0;
        band.forEach((line, slot) => {
            const whole = span(line.nodes);
            const start = stacked ? -whole / 2 : -sizeOf(line.nodes[0]).cross / 2;
            stand(line.nodes, slot, start, false, line.first ? line.layer.label : null);
            low = Math.min(low, start);
            high = Math.max(high, start + whole);
        });
        // Beside the layers (the models): a row beneath them, each node a column with its children,
        // the first column behind the layer that feeds the row.
        const columns = [];
        beside.forEach(({ layer, nodes }) => nodes.forEach((node, at) => {
            if (layer.columns > 0 && at >= layer.columns) columns[columns.length - layer.columns + (at % layer.columns)].nodes.push(node);
            else if (node.depth === 0 || !columns.length) columns.push({ nodes: [node], caption: at === 0 ? layer.label : null });
            else columns[columns.length - 1].nodes.push(node);
        }));
        const besideIds = new Set(columns.flatMap(column => column.nodes.map(node => node.id)));
        const feeders = drawing.edges.filter(edge => places.has(edge.source) && besideIds.has(edge.target))
            .map(edge => places.get(edge.source).slot);
        const first = feeders.length ? Math.min(...feeders) + 1 : 0;
        columns.forEach((column, index) => stand(column.nodes, first + index, 0, true, column.caption));

        const ends = drawing.edges.map(edge => ({ edge, s: places.get(edge.source), t: places.get(edge.target), off: 0 }))
            .filter(({ s, t }) => s && t && s !== t);
        const pairs = new Map();
        ends.forEach(end => {
            const key = [end.edge.source, end.edge.target].sort().join('|');
            pairs.set(key, [...(pairs.get(key) || []), end]);
        });
        pairs.forEach(list => list.forEach((end, index) => { end.off = (index - (list.length - 1) / 2) * PAIR; }));
        const row = place => (place.outside ? 'o' : 'b');
        const indexOf = (map, key) => {
            if (!map.has(key)) map.set(key, map.size);
            return map.get(key);
        };
        const lanes = { '-1': new Map(), 1: new Map() };
        const channels = new Map();
        const channel = (gap, key) => {
            if (!channels.has(gap)) channels.set(gap, new Map());
            return indexOf(channels.get(gap), key);
        };
        const passing = ends.filter(({ s, t }) => s.outside !== t.outside || (t.slot !== s.slot && t.slot !== s.slot + 1));
        passing.sort((a, b) => Math.abs(a.t.slot - a.s.slot) - Math.abs(b.t.slot - b.s.slot));
        // Lines of one kind that leave one node, or that reach one node, are one bundle: whichever is more.
        const bundles = new Map();
        const count = key => bundles.set(key, (bundles.get(key) || 0) + 1);
        passing.forEach(({ edge }) => { count(`${edge.source}>|${edge.kind}`); count(`>${edge.target}|${edge.kind}`); });
        passing.forEach(end => {
            const { edge, s, t } = end;
            const [leaving, reaching] = [`${edge.source}>|${edge.kind}`, `>${edge.target}|${edge.kind}`];
            const key = bundles.get(reaching) > bundles.get(leaving) ? reaching : leaving;
            // In columns the lanes run above the row of first nodes, and those of the row beside the layers
            // between the layers and that row; stacked, on the side that is nearer to the two nodes.
            end.side = s.outside || t.outside ? 1 : stacked && s.c + t.c > low + high ? 1 : -1;
            end.lane = indexOf(lanes[end.side], key);
            end.out = channel(`${row(s)}${s.slot}>`, key);
            end.into = channel(`>${row(t)}${t.slot}`, key);
        });
        // The row beside the layers stands under the layers it is drawn beneath, not under the tallest one.
        const above = [...places.values()].filter(place => !place.outside && place.slot >= first && place.slot < first + columns.length);
        const under = stacked || !above.length ? high : Math.max(...above.map(place => place.c + place.hc));
        const step = side => (stacked && asked.lanes > 0 ? Math.min(g.lane, asked.lanes / Math.max(1, lanes[side].size)) : g.lane);
        const top = under + g.beside + step(1) * lanes[1].size + OUTSIDE_GAP;
        const sides = new Map();
        places.forEach(place => {
            if (place.outside) place.c += top;
            const key = `${row(place)}${place.slot}`;
            const held = sides.get(key) || { left: Infinity, right: -Infinity };
            sides.set(key, { left: Math.min(held.left, place.m - place.hm), right: Math.max(held.right, place.m + place.hm) });
        });
        const paths = new Map();
        ends.forEach(end => {
            const { edge, s, t, off } = end;
            const from = s.m + s.hm, to = t.m - t.hm, sc = s.c + off, tc = t.c + off;
            if (end.side == null) {
                const mid = (from + to) / 2;
                paths.set(edge.id, t.slot === s.slot ? bow(g, s, t, off) : [['M', from, sc], ['C', mid, sc, mid, tc, to, tc]]);
                return;
            }
            const lane = (end.side < 0 ? low : under) + end.side * (g.beside + step(end.side) * end.lane);
            const out = sides.get(`${row(s)}${s.slot}`).right + 7 + CHANNEL * end.out;
            const into = sides.get(`${row(t)}${t.slot}`).left - 7 - CHANNEL * end.into;
            paths.set(edge.id, rounded([[from, sc], [out, sc], [out, lane], [into, lane], [into, tc], [to, tc]]));
        });
        return { g, stacked, places, paths, low, high };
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

    // Without a page (a test of the functions above) there is nothing to draw.
    if (typeof document === 'undefined') {
        if (typeof module === 'object' && module) module.exports = { graph, layout, pathData, pathChildren, way };
        return;
    }

    const SVG = 'http://www.w3.org/2000/svg';
    // Width of the drawing under which the layers stack (a phone); above it they are columns.
    const STACK_BELOW = 760;
    // Until the API has said how often to ask again (refresh_seconds of its answer).
    const FIRST_REFRESH_MS = 30000;
    const MAX_DOTS = 6;
    const ZOOM = { min: 0.6, max: 5, step: 1.3 };

    if (!card) return;
    const SOURCE = card.dataset.source || '/flow';
    // The parts of this block: their ids begin with the id of its card.
    const part = name => document.getElementById(`${card.id}-${name}`);
    const stage = part('stage');
    const svg = part('svg');
    const tip = part('tip');
    const panel = part('panel');
    const still = window.matchMedia('(prefers-reduced-motion: reduce)');
    // Her choice of "Hide idle" is kept in this browser; until she makes one, what is idle is hidden.
    const IDLE_CHOICE = 'aria.flow.idle';
    // The boxes she left open are kept too. Until she opens or closes one, the agents that have agents under
    // them are open, so that who delegated to whom is in sight without a press.
    const OPEN_CHOICE = `aria.flow.open${card.dataset.source ? `:${SOURCE}` : ''}`;
    function chosen(key) {
        try {
            return window.localStorage.getItem(key);
        } catch (_) {
            return null;
        }
    }
    function keep(key, choice) {
        try {
            window.localStorage.setItem(key, choice);
        } catch (_) {
            // A browser without a store keeps the default.
        }
    }
    function keptOpen() {
        try {
            const held = JSON.parse(chosen(OPEN_CHOICE));
            return Array.isArray(held) ? held.filter(id => typeof id === 'string') : null;
        } catch (_) {
            return null;
        }
    }
    const state = {
        minutes: null, answer: null, drawing: null, drawn: '', view: { k: 1, x: 0, y: 0 }, poll: null,
        edges: new Map(), nodes: new Map(), details: new Map(), open: new Set(keptOpen() || []), fresh: keptOpen() === null, selected: null, focus: null,
        quiet: new Set(), trace: null, plan: null, items: null, reading: null, matches: 12, hideIdle: chosen(IDLE_CHOICE) !== 'shown',
    };
    // Between the line of a read and the line of a write of the same two boxes.
    const TRACE_PAIR = 6;
    const SESSION_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

    function make(name, attributes, ...children) {
        const element = document.createElementNS(SVG, name);
        Object.entries(attributes || {}).forEach(([key, value]) => element.setAttribute(key, value));
        element.append(...children);
        return element;
    }

    // The head of a line at its end, or at its start pointing back (a request and its answer have both).
    function headOf(path, atStart, name, size) {
        const length = path.getTotalLength();
        const tip = path.getPointAtLength(atStart ? 0 : length);
        const before = path.getPointAtLength(atStart ? Math.min(length, 6) : Math.max(0, length - 6));
        const angle = (Math.atan2(tip.y - before.y, tip.x - before.x) * 180) / Math.PI;
        return make('path', { class: name, d: `M0 0L-${size} -${size / 2}L-${size} ${size / 2}Z`,
            transform: `translate(${tip.x.toFixed(1)} ${tip.y.toFixed(1)}) rotate(${angle.toFixed(1)})` });
    }

    function html(tag, className, text) {
        const element = document.createElement(tag);
        if (className) element.className = className;
        if (text != null) element.textContent = text;
        return element;
    }

    function figure(value) {
        if (value == null || Number.isNaN(value)) return 'not available';
        return typeof value === 'number' ? formatFigure(value) : String(value);
    }

    // A count in the panel and the table: the muted colour at zero, the live one above it.
    function countTone(value) {
        return typeof value !== 'number' ? null : value > 0 ? 'live' : 'zero';
    }

    // A class name is made of a key of the answer only when the key is a plain word.
    function word(key) {
        return /^[a-z_]+$/.test(String(key)) ? String(key) : 'unknown';
    }

    function when(value) {
        const moment = value ? new Date(value) : null;
        return moment && !Number.isNaN(moment.getTime()) ? moment.toLocaleString() : '';
    }

    async function read(path, more) {
        const asked = new URLSearchParams(more || {});
        if (state.minutes) asked.set('minutes', state.minutes);
        const query = asked.toString() ? `?${asked}` : '';
        try {
            const response = await fetch(`${window.ARIA_API_BASE_URL}${path}${query}`);
            return response.ok ? await response.json() : null;
        } catch (_) {
            return null;
        }
    }

    async function readFlow() {
        const answer = await read(SOURCE);
        const whole = answer && ['layers', 'nodes', 'edges', 'kinds'].every(key => Array.isArray(answer[key]));
        return whole ? answer : null;
    }

    // The inside of one node; null when the API does not answer it.
    async function readNode(id) {
        const answer = await read(`${SOURCE}/node/${encodeURIComponent(id)}`);
        return answer && Array.isArray(answer.figures) && Array.isArray(answer.groups) ? answer : null;
    }

    // How this block finds a trace, as its answer says it: from a route of the API, or along the lines it drew.
    function traceBy() {
        return (state.answer && state.answer.trace && state.answer.trace.by) || null;
    }

    // A node of the answer has an inside to read; a child drawn under an open node only when it says so.
    function canRead(id) {
        const node = nodeOf(id);
        return Boolean(node) && (!node.child || Boolean(node.read));
    }

    // The insides of the open nodes and of the node in the panel, read again with every answer.
    async function readInsides() {
        const ids = [...new Set([...state.open, ...(state.selected ? [state.selected] : [])])]
            .filter(id => state.details.has(id) || canRead(id));
        const answers = await Promise.all(ids.map(readNode));
        state.details = new Map(ids.map((id, at) => [id, answers[at]]).filter(([, answer]) => answer));
    }

    function periodText(minutes) {
        if (minutes % 1440 === 0 && minutes > 1440) return `${minutes / 1440} days`;
        if (minutes === 60) return '1 hour';
        return minutes % 60 === 0 ? `${minutes / 60} hours` : `${minutes} min`;
    }

    function isStacked() {
        return stage.clientWidth < STACK_BELOW;
    }

    function nodeOf(id) {
        const drawn = state.drawing && state.drawing.nodes.find(candidate => candidate.id === id);
        return drawn || (state.answer && state.answer.nodes.find(candidate => candidate.id === id)) || null;
    }

    function nameOf(id) {
        const node = nodeOf(id);
        return node ? node.label || node.id : String(id);
    }

    function kindLabel(key) {
        const kind = state.answer.kinds.find(candidate => candidate.key === key);
        return kind ? kind.label : String(key);
    }

    // The classes of a kind of line: its key, and the colour token the answer gives it (the colours
    // themselves are the page's, by token).
    function kindClass(key) {
        const kind = state.answer && state.answer.kinds.find(candidate => candidate.key === key);
        return `flow-kind-${word(key)} flow-colour-${word(kind && kind.colour)}`;
    }

    // ── Drawing ─────────────────────────────────────────────────────────────

    function corner(plan, place) {
        const [width, height] = plan.stacked ? [2 * place.hc, 2 * place.hm] : [2 * place.hm, 2 * place.hc];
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

    // A name a little wider than its box is written a little smaller before it is cut.
    function squeeze(text, width, size) {
        for (let at = size - 0.5; at >= size - 2.5 && text.getComputedTextLength() > width; at -= 0.5) text.setAttribute('font-size', at);
    }

    function subLine(node) {
        return [node.isolated ? 'isolated' : '', node.sub || ''].filter(Boolean).join(' · ');
    }

    function spoken(node) {
        const opened = node.opens ? (state.open.has(node.id) ? 'open' : 'closed, press to open') : '';
        return [node.label || node.id, node.title || subLine(node), opened, node.idle ? 'no traffic in the period' : ''].filter(Boolean).join(', ');
    }

    // A node is a button: a press opens or closes it and shows it in the panel.
    function drawNode(plan, place, into) {
        const { node } = place;
        const box = corner(plan, place);
        const role = node.icon ? word(node.role) : 'unknown';
        const open = state.open.has(node.id);
        const classes = ['flow-node', `flow-role-${role}`, node.isolated ? 'is-isolated' : '', node.depth > 0 ? 'is-child' : '',
            node.more ? 'is-more' : '', open ? 'is-open' : '', node.idle ? 'is-quiet' : '', node.failures > 0 ? 'has-failures' : ''].filter(Boolean).join(' ');
        const group = make('g', { class: classes, tabindex: '0', role: 'button', 'aria-label': spoken(node), 'data-node': node.id });
        if (node.opens) group.setAttribute('aria-expanded', String(open));
        const mark = node.opens ? (open ? '▾' : '▸') : '';
        const frame = make('rect', { x: box.x, y: box.y, width: box.width, height: box.height, rx: node.depth > 0 ? 7 : 10 });
        if (place.caption) into.append(make('text', { class: 'flow-caption', x: box.x + 2, y: box.y - 7 }, place.caption));
        into.append(group);
        if (node.title) group.append(make('title', {}, node.title));
        if (node.depth > 0) {
            // A child is one line: its name, and its figure at the right.
            const middle = box.y + box.height / 2;
            const label = make('text', { class: 'flow-node-label', x: box.x + 9, y: middle, 'dominant-baseline': 'central', 'font-size': plan.g.label - 1 }, node.label || node.id);
            const sub = make('text', { class: 'flow-node-sub', x: box.x + box.width - 9, y: middle, 'dominant-baseline': 'central', 'text-anchor': 'end', 'font-size': plan.g.sub - 1 }, [subLine(node), mark].filter(Boolean).join(' '));
            group.append(frame, label, sub);
            // A child that says its failures too keeps more of its line for its figures.
            fit(sub, box.width * (node.failures > 0 ? 0.62 : 0.45));
            fit(label, box.width - 24 - sub.getComputedTextLength());
        } else {
            const label = make('text', { class: 'flow-node-label', x: box.x + 10, y: box.y + box.height / 2 - 3, 'font-size': plan.g.label }, node.label || node.id);
            const sub = make('text', { class: 'flow-node-sub', x: box.x + 10, y: box.y + box.height / 2 + 13, 'font-size': plan.g.sub }, subLine(node));
            // The icon is a badge on the corner: the name and the sub-line keep the width of the box.
            const badge = { x: box.x + box.width - 13, y: box.y + 1 };
            group.append(frame,
                make('circle', { class: 'flow-node-badge', cx: badge.x, cy: badge.y, r: 10.5 }),
                make('text', { class: 'flow-node-icon', x: badge.x, y: badge.y + 0.5 }, node.icon || '◻️'),
                label, sub);
            if (mark) group.append(make('text', { class: 'flow-node-mark', x: box.x + box.width - 14, y: box.y + box.height - 9 }, mark));
            squeeze(label, box.width - 20, plan.g.label);
            fit(label, box.width - 20);
            fit(sub, box.width - (mark ? 34 : 20));
        }
        state.nodes.set(node.id, group);
        listen(group, () => nodeTip(node), () => press(node), () => around(node.id));
    }

    function isStated(edge) {
        return edge.basis === 'declared';
    }

    function countWords(edge) {
        return isStated(edge) ? 'declared, not counted' : figure(edge.count);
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

    // The count of a line that had traffic is written on its middle.
    function showCount(drawing) {
        const { edge, line, label } = drawing;
        const shown = edge.count > 0;
        label.textContent = shown ? figure(edge.count) : '';
        if (!shown) return;
        const point = line.getPointAtLength(line.getTotalLength() * (drawing.share || COUNT_AT[0]));
        label.setAttribute('x', point.x.toFixed(1));
        label.setAttribute('y', (point.y + (drawing.lift || 0)).toFixed(1));
    }

    // Where the figure of a line stands: on its middle, else the nearest place along it, then a little above or
    // beneath it, where it covers no other figure and no box. Its colour is its line's.
    const COUNT_AT = [0.5, 0.38, 0.62, 0.26, 0.74, 0.16, 0.84, 0.08, 0.92];
    const COUNT_LIFT = [0, -10, 10, -20, 20, -30, 30, -42, 42, -54, 54, -66, 66];
    function placeCounts(plan) {
        const taken = [...plan.places.values()].map(place => corner(plan, place));
        const covers = (a, b) => a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
        state.edges.forEach(drawing => {
            if (!(drawing.edge.count > 0)) return;
            const free = COUNT_LIFT.flatMap(lift => COUNT_AT.map(share => [share, lift])).find(([share, lift]) => {
                [drawing.share, drawing.lift] = [share, lift];
                showCount(drawing);
                const box = drawing.label.getBBox();
                return !taken.some(other => covers(box, other));
            });
            [drawing.share, drawing.lift] = free || [COUNT_AT[0], 0];
            showCount(drawing);
            taken.push(drawing.label.getBBox());
        });
    }

    function showEdge(drawing, edge) {
        drawing.edge = edge;
        // A declared line is not one whose count is missing: the code goes that way and nothing counts it.
        const traffic = isStated(edge) ? 'is-declared' : edge.count == null ? 'is-unknown' : edge.count > 0 ? 'is-active' : 'is-idle';
        drawing.group.setAttribute('class', `flow-edge ${kindClass(edge.kind)} ${traffic}`);
        drawing.hit.setAttribute('aria-label', `${nameOf(edge.source)} to ${nameOf(edge.target)}, ${kindLabel(edge.kind)}: ${countWords(edge)}`);
        drawDots(drawing);
        showCount(drawing);
    }

    function drawEdge(plan, edge, into) {
        const steps = plan.paths.get(edge.id);
        if (!steps) return;
        const data = pathData(plan, steps);
        const line = make('path', { class: 'flow-line', d: data });
        const dots = make('g');
        const label = make('text', { class: 'flow-count' });
        const hit = make('path', { class: 'flow-hit', d: data, tabindex: '0', role: 'img' });
        const group = make('g', {}, line, dots, label, hit);
        into.append(group);
        const kind = state.answer.kinds.find(candidate => candidate.key === edge.kind);
        if (kind && kind.both) group.insertBefore(make('g', {}, headOf(line, false, 'flow-head', 7), headOf(line, true, 'flow-head', 7)), hit);
        const drawing = { edge, group, line, dots, label, hit, data };
        state.edges.set(edge.id, drawing);
        showEdge(drawing, edge);
        listen(hit, () => edgeTip(drawing.edge), null, () => ({ nodes: [edge.source, edge.target], edges: [edge.id] }));
    }

    // What decides whether the drawing is made again or only its counts are shown anew.
    function shape(answer, drawing, stacked) {
        return JSON.stringify([stacked, answer.layers, drawing.nodes, drawing.edges.map(edge => edge.id), [...state.open]]);
    }

    function draw() {
        const answer = state.answer;
        const stacked = isStacked();
        if (state.trace && traceBy() === 'lines') state.trace.answer = way(answer, state.details, state.open, state.trace.id);
        const drawing = graph(answer, state.details, state.open, state.hideIdle, pathChildren(state.trace && state.trace.answer));
        const wanted = shape(answer, drawing, stacked);
        state.drawing = drawing;
        showLegend(answer);
        if (wanted === state.drawn) {
            drawing.edges.forEach(edge => {
                const held = state.edges.get(edge.id);
                if (held && held.edge.count !== edge.count) showEdge(held, edge);
                else if (held) held.edge = edge;
            });
            markSelected();
            drawTrace();
            return;
        }
        const plan = layout(drawing, answer.layers, stacked, answer.spacing);
        state.plan = plan;
        const edges = make('g'), nodes = make('g');
        const view = make('g', { class: 'flow-view' }, edges, nodes);
        state.edges.clear();
        state.nodes.clear();
        svg.replaceChildren(view);
        svg.classList.remove('is-dimming');
        drawing.edges.forEach(edge => drawEdge(plan, edge, edges));
        plan.places.forEach(place => drawNode(plan, place, nodes));
        placeCounts(plan);
        const box = view.getBBox();
        const edge = stacked ? 6 : 12;
        svg.setAttribute('viewBox', `${(box.x - edge).toFixed(0)} ${(box.y - 12).toFixed(0)} ${(box.width + 2 * edge).toFixed(0)} ${(box.height + 24).toFixed(0)}`);
        state.drawn = wanted;
        state.view = { k: 1, x: 0, y: 0 };
        applyView();
        markSelected();
        drawTrace();
        // The node that was pressed is a new element after the drawing is made again: it keeps the focus.
        const pressed = state.focus && state.nodes.get(state.focus);
        state.focus = null;
        if (pressed) {
            state.silent = true;
            pressed.focus({ preventScroll: true });
            state.silent = false;
        }
    }

    function redraw() {
        state.drawn = '';
        if (state.answer) draw();
    }

    function markSelected() {
        state.nodes.forEach((group, id) => group.classList.toggle('is-selected', id === state.selected));
    }

    // Pointing at a node or a line leaves it and what it touches bright, and dims the rest.
    function around(id) {
        const edges = state.drawing.edges.filter(edge => edge.source === id || edge.target === id);
        return { nodes: [id, ...edges.flatMap(edge => [edge.source, edge.target])], edges: edges.map(edge => edge.id) };
    }

    function light(lit) {
        dim();
        lit.nodes.forEach(id => { if (state.nodes.has(id)) state.nodes.get(id).classList.add('is-lit'); });
        lit.edges.forEach(id => { if (state.edges.has(id)) state.edges.get(id).group.classList.add('is-lit'); });
        svg.classList.add('is-dimming');
    }

    function dim() {
        svg.classList.remove('is-dimming');
        svg.querySelectorAll('.is-lit').forEach(element => element.classList.remove('is-lit'));
    }

    // A press on a node: it opens or closes when it has an inside to draw, and it is shown in the panel.
    async function press(node) {
        const id = node.more || node.id;
        hideTip();
        // An item lights its relations with the press that opens it (16-U): there is no second button. A press
        // that lights never closes: an open item closes with the press after.
        const lights = !node.more && isItem(id) && !(state.trace && state.trace.id === id);
        if (node.opens) {
            if (state.open.has(id) && !lights) state.open.delete(id);
            else state.open.add(id);
            keep(OPEN_CHOICE, JSON.stringify([...state.open]));
        }
        state.focus = node.id;
        const shown = select(id);
        // A trace along the lines needs no request: it waits for the inside of the box, whose children are part of the way.
        if (lights && traceBy() === 'lines') await shown;
        await Promise.all([shown, lights ? trace(id) : null]);
        bring(panel, 'start');
    }

    // Stacked, the panel stands beneath a long drawing: a press leads to it, and closing it leads back to the box.
    function bring(element, block) {
        if (!(state.answer && state.answer.panel_follows) || !isStacked() || !element || element.hidden) return;
        element.scrollIntoView({ block, behavior: still.matches ? 'instant' : 'smooth' });
    }

    async function select(id, named) {
        state.selected = id;
        if (!state.details.has(id) && (named || canRead(id))) {
            const inside = await readNode(id);
            if (inside) state.details.set(id, inside);
        }
        if (state.answer) draw();
        showPanel();
    }

    // A row of the panel that names a node leads to it: its parents open so that it is drawn.
    function reveal(id) {
        const byId = new Map(state.answer.nodes.map(node => [node.id, node]));
        const seen = new Set();
        for (let node = byId.get(id); node && node.parent && !seen.has(node.parent); node = byId.get(node.parent)) {
            seen.add(node.parent);
            state.open.add(node.parent);
        }
        select(id, true);
    }

    // ── The trace (16-T): one item followed through the layers, both ways ───

    // What a trace can start from: any box at hand where the lines are followed; else an id the route knows, by its kind.
    function traceable(id) {
        if (traceBy() === 'lines') {
            const node = nodeOf(id);
            return Boolean(node) && !node.more;
        }
        return traceBy() === 'route' && /^(job|agent|skill|tool|router|route|table|store|endpoint|session):./.test(String(id)) && !/:(more|idle|other|none)$/.test(String(id));
    }

    // What a press lights: an item of the drawing, not a box of a layer and not a whole store group.
    function isItem(id) {
        return traceable(id) && (traceBy() === 'lines' || /^(job|agent|skill|tool|router|table|endpoint):/.test(String(id)));
    }

    async function readTrace(id) {
        if (traceBy() === 'lines') return way(state.answer, state.details, state.open, id);
        const answer = await read(`${SOURCE}/trace`, { from: id });
        const whole = answer && answer.from && ['steps', 'nodes', 'groups'].every(key => Array.isArray(answer[key]));
        return whole ? answer : null;
    }

    function showTraceState() {
        const tracing = state.trace;
        part('trace-clear').hidden = !tracing;
        part('trace-state').textContent = !tracing ? ''
            : tracing.answer ? `Tracing ${tracing.answer.from.label}` : 'This trace is not available.';
    }

    async function trace(id) {
        hideTip();
        // Of two presses in a row the last one is the trace.
        state.asked = id;
        const answer = await readTrace(id);
        if (state.asked !== id) return;
        state.trace = { id, answer };
        if (state.answer) draw();
        showTraceState();
        showPanel();
        panel.scrollTop = 0;
    }

    function clearTrace() {
        state.trace = null;
        state.asked = null;
        part('filter').value = '';
        if (state.answer) draw();
        else drawTrace();
        showTraceState();
        showPanel();
    }

    // The box of the drawing a node of a trace stands in: the nearest of those it names that is drawn,
    // and for an agent under a closed agent the nearest agent above it.
    function standIn(node) {
        const drawn = id => state.plan.places.has(id);
        const named = node ? (node.at || []).find(drawn) : null;
        if (named || !node) return named || null;
        const byId = new Map(state.answer.nodes.map(other => [other.id, other]));
        const met = new Set();
        for (let at = byId.get((node.at || [])[0]); at && !met.has(at.id); at = byId.get(at.parent)) {
            met.add(at.id);
            if (drawn(at.id)) return at.id;
        }
        return null;
    }

    function tracePath(plan, s, t, off) {
        const a = plan.places.get(s), b = plan.places.get(t);
        if (a.slot === b.slot && a.outside === b.outside) return bow(plan.g, a, b, off);
        const forward = b.m >= a.m;
        const from = a.m + (forward ? a.hm : -a.hm), to = b.m + (forward ? -b.hm : b.hm), mid = (from + to) / 2;
        // Two boxes of the row beside the layers with a box between them (a model the catalog routes from her gateway
        // straight to its provider): the line dips beneath that box, not through it.
        const dip = a.outside && b.outside && Math.abs(b.slot - a.slot) > 1 ? 2 * Math.max(a.hc, b.hc) + 20 : 0;
        return [['M', from, a.c + off], ['C', mid, a.c + off + dip, mid, b.c + off + dip, to, b.c + off]];
    }

    // One line of a trace: solid with its figure when measured, dashed without one when declared; its
    // head points the way it goes; ◆ marks a guard on it.
    function drawTraceLine(plan, line, kinds, guards, layer) {
        const kind = kinds.get(line.kind) || {};
        const measured = line.basis === 'measured';
        const off = kind.back ? TRACE_PAIR : measured ? 0 : -TRACE_PAIR / 2;
        const path = make('path', { class: 'flow-trace-line', d: pathData(plan, tracePath(plan, line.s, line.t, off)) });
        const words = `${nameOf(line.s)} to ${nameOf(line.t)}, ${kind.label || line.kind}, ${line.basis}${measured ? `: ${figure(line.count)}` : ', not counted'}`;
        const group = make('g', {
            class: `flow-trace-step flow-kind-${word(line.kind)} flow-colour-${word(kind.colour)} is-${word(line.basis)} is-kind-${word(line.kind)}`,
            role: 'img', 'aria-label': words,
        }, make('title', {}, `${words}. ${line.what || ''}`), path);
        layer.append(group);
        const length = path.getTotalLength();
        const at = share => {
            const point = path.getPointAtLength(length * share);
            return { x: point.x.toFixed(1), y: point.y.toFixed(1) };
        };
        group.append(headOf(path, false, 'flow-trace-head', 9));
        if (kind.both) group.append(headOf(path, true, 'flow-trace-head', 9));
        if (measured) group.append(make('text', { class: 'flow-count flow-trace-count', ...at(0.5) }, figure(line.count)));
        if (line.guards.size) {
            const mark = make('text', { class: 'flow-trace-guard', ...at(0.25) }, '◆');
            mark.append(make('title', {}, `Guard: ${[...line.guards].map(name => guards[name] || name).join('; ')}`));
            group.append(mark);
        }
    }

    // The steps of the trace over the drawing: each between the boxes its two ends stand in, steps of
    // one kind and basis between the same two boxes as one line. The rest of the drawing is dimmed.
    function drawTrace() {
        svg.querySelectorAll('.flow-trace').forEach(layer => layer.remove());
        state.nodes.forEach(group => group.classList.remove('is-traced'));
        const answer = state.trace && state.trace.answer;
        const view = svg.querySelector('.flow-view');
        const drawn = Boolean(answer && view && state.plan && state.answer);
        svg.classList.toggle('is-tracing', drawn);
        if (!drawn) return;
        const plan = state.plan;
        const nodes = new Map(answer.nodes.map(node => [node.id, node]));
        const kinds = new Map((answer.kinds || []).map(kind => [kind.key, kind]));
        const lines = new Map();
        const lit = new Set([standIn(nodes.get(answer.from.id)), plan.places.has(answer.from.id) ? answer.from.id : null].filter(Boolean));
        // The box of a child on the path stays bright with it.
        const boxes = node => (node ? (node.at || []).filter(id => plan.places.has(id)) : []);
        answer.steps.forEach(step => {
            const a = standIn(nodes.get(step.source)), b = standIn(nodes.get(step.target));
            if (!a || !b) return;
            [...boxes(nodes.get(step.source)), ...boxes(nodes.get(step.target))].forEach(id => lit.add(id));
            // The way of a step: its two ends and, between them, the boxes its kind passes through that are drawn.
            const way = [a, ...[].concat((kinds.get(step.kind) || {}).through || [])
                .filter(id => plan.places.has(id) && id !== a && id !== b), b];
            way.forEach(id => lit.add(id));
            way.slice(1).map((to, at) => [way[at], to]).forEach(([from, to]) => {
                if (from === to) return;
                const [s, t] = (kinds.get(step.kind) || {}).back ? [to, from] : [from, to];
                const key = [step.kind, step.basis, s, t].join('|');
                const held = lines.get(key) || { kind: step.kind, basis: step.basis, s, t, count: null, guards: new Set(), what: step.what };
                if (step.basis === 'measured') held.count = total(held.count, step.count);
                (step.guards || []).forEach(guard => held.guards.add(guard));
                lines.set(key, held);
            });
        });
        const layer = make('g', { class: 'flow-trace' });
        view.insertBefore(layer, view.lastChild);
        lines.forEach(line => drawTraceLine(plan, line, kinds, answer.guards || {}, layer));
        lit.forEach(id => { if (state.nodes.has(id)) state.nodes.get(id).classList.add('is-traced'); });
    }

    function traceTerm(row) {
        const term = html('dt');
        // A row a trace can start from is pressed to trace from there; a model is the end of a path: its name, its tokens.
        if (traceable(row.id)) {
            const button = html('button', 'flow-row-button', row.label);
            button.type = 'button';
            button.dataset.trace = row.id;
            button.addEventListener('click', () => trace(row.id));
            term.append(button);
        } else {
            term.append(row.label);
        }
        const tokens = row.tokens_in != null ? `${figure(row.tokens_in)} tokens in · ${figure(row.tokens_out)} out` : '';
        const words = [row.sub, tokens, (row.guards || []).length ? `◆ ${row.guards.join(', ')}` : ''].filter(Boolean);
        if (words.length) term.append(html('small', 'flow-row-words', words.join(' · ')));
        return term;
    }

    // The path of the trace as steps in the order of the layers: each row is pressed to trace from
    // there; a group says once whether it was measured or is declared.
    function traceBlock(alone) {
        const { id, answer } = state.trace;
        const block = html('section', 'flow-panel-trace');
        const head = html('div', 'flow-panel-head');
        const title = html(alone ? 'h3' : 'h4', '', `Trace: ${answer ? answer.from.label : id}`);
        if (alone) title.id = `${card.id}-panel-title`;
        const clear = html('button', 'flow-button', 'Clear');
        clear.type = 'button';
        clear.addEventListener('click', clearTrace);
        head.append(title, clear);
        block.append(head);
        if (!answer) {
            block.append(html('p', 'status-source', 'This trace is not available: the API did not answer it.'));
            return block;
        }
        const bases = new Map((answer.bases || []).map(basis => [basis.key, basis.label]));
        const groups = answer.groups.filter(group => Array.isArray(group.rows) && group.rows.length);
        if (!groups.length) block.append(html('p', 'status-source', 'Nothing was found on this path.'));
        groups.forEach(group => {
            const part = html('section', 'flow-panel-group');
            part.dataset.group = word(group.key);
            part.append(html('h4', '', group.label),
                html('p', 'status-source flow-trace-basis', (group.bases || []).map(key => bases.get(key) || key).join(', then ')),
                figureList(group.rows.map(row => {
                    const measured = row.basis === 'measured';
                    return [traceTerm(row), measured ? figure(row.count) : '', false, measured ? countTone(row.count) : null];
                })));
            if (group.more > 0) part.append(html('p', 'status-source', `and ${group.more} more`));
            block.append(part);
        });
        Object.entries(answer.guards || {}).forEach(([name, words]) => block.append(html('p', 'status-source flow-trace-guards', `◆ ${name}: ${words}`)));
        const label = node => (answer.nodes.find(other => other.id === node) || {}).label || node;
        const failed = answer.steps.filter(step => step.failures > 0);
        // One line for each way failures are known: by agent and time, in the request log, of the model rows.
        [...new Set(failed.map(step => step.failures_by))].forEach(by => block.append(html('p', 'status-source flow-row-words has-failures',
            `Failed calls, ${by}: ${failed.filter(step => step.failures_by === by).map(step => `${label(step.target)} ${step.failures}`).join(', ')}.`)));
        // What has no run cannot be tied to an item: said once, nothing is drawn for it.
        if (answer.model_rows && answer.model_rows.words) block.append(html('p', 'status-source flow-trace-untied', answer.model_rows.words));
        if ((answer.cut || []).length) block.append(html('p', 'status-source', `Read in part: ${answer.cut.join('; ')}.`));
        if ((answer.unavailable || []).length) block.append(html('p', 'status-source', `Not available now: ${answer.unavailable.join(', ')}.`));
        if (answer.note) block.append(html('p', 'status-source', answer.note));
        return block;
    }

    // Everything a trace can start from, read once, when the filter is first used.
    function readItems() {
        if (traceBy() === 'lines') {
            // The boxes at hand, and what is under those that are open.
            const layers = new Map(state.answer.layers.map(layer => [layer.key, layer.label]));
            state.items = graph(state.answer, state.details, state.open, false).nodes.filter(node => !node.more)
                .map(node => ({ id: node.id, kind: layers.get(node.layer) || '', label: node.label, sub: node.child ? '' : node.sub }));
            state.matches = state.answer.trace.matches || state.matches;
            return null;
        }
        if (state.items || state.reading) return state.reading;
        state.reading = (async () => {
            const index = await read(`${SOURCE}/trace`);
            state.reading = null;
            if (!index || !Array.isArray(index.items)) return;
            state.items = index.items;
            if (index.matches > 0) state.matches = index.matches;
        })();
        return state.reading;
    }

    // The filter: type to find a job, an agent, a skill, a tool, a route or a table by the names of the
    // answer; choosing one traces it. The id of a conversation is pasted whole: they are not listed.
    function watchFilter() {
        const input = part('filter');
        const list = part('filter-list');
        let active = -1;
        const options = () => [...list.querySelectorAll('[role="option"]')];
        const close = () => {
            list.hidden = true;
            list.replaceChildren();
            input.setAttribute('aria-expanded', 'false');
            input.removeAttribute('aria-activedescendant');
            active = -1;
        };
        const choose = item => {
            input.value = item.label;
            close();
            trace(item.id);
        };
        const mark = at => {
            const all = options();
            if (!all.length) return;
            active = (at + all.length) % all.length;
            all.forEach((option, index) => option.setAttribute('aria-selected', String(index === active)));
            input.setAttribute('aria-activedescendant', all[active].id);
            all[active].scrollIntoView({ block: 'nearest' });
        };
        const show = () => {
            const words = input.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
            if (!words.length) {
                close();
                return;
            }
            const found = (state.items || []).filter(item => {
                const text = `${item.kind} ${item.label} ${item.sub || ''} ${item.id}`.toLowerCase();
                return words.every(one => text.includes(one));
            });
            const kept = found.slice(0, state.matches);
            const lines = kept.map((item, at) => {
                const line = html('li', 'flow-filter-item');
                line.id = `${card.id}-filter-option-${at}`;
                line.setAttribute('role', 'option');
                line.setAttribute('aria-selected', 'false');
                line.append(html('span', 'flow-filter-kind', item.kind), html('span', '', item.label));
                if (item.sub) line.append(html('small', 'flow-row-words', item.sub));
                line.addEventListener('pointerdown', event => {
                    event.preventDefault();
                    choose(item);
                });
                line.item = item;
                return line;
            });
            const note = !state.items ? 'The list of what can be traced is not available.'
                : !found.length ? 'Nothing by that name.' : found.length > kept.length ? `${found.length - kept.length} more: type more of the name.` : '';
            if (note) {
                const last = html('li', 'flow-filter-note', note);
                last.setAttribute('role', 'presentation');
                lines.push(last);
            }
            list.replaceChildren(...lines);
            list.hidden = false;
            input.setAttribute('aria-expanded', 'true');
            active = -1;
        };
        input.addEventListener('focus', readItems);
        input.addEventListener('input', async () => {
            await readItems();
            show();
        });
        input.addEventListener('keydown', event => {
            if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
                event.preventDefault();
                if (list.hidden) show();
                mark(active + (event.key === 'ArrowDown' ? 1 : -1));
            } else if (event.key === 'Enter') {
                event.preventDefault();
                const all = options(), typed = input.value.trim();
                if (all.length) choose((all[active] || all[0]).item);
                else if (SESSION_ID.test(typed)) trace(`session:${typed}`);
                else if (traceable(typed)) trace(typed);
            } else if (event.key === 'Escape') {
                close();
            }
        });
        input.addEventListener('blur', close);
        part('trace-clear').addEventListener('click', clearTrace);
        const idle = part('hide-idle');
        idle.checked = state.hideIdle;
        idle.addEventListener('change', () => {
            keep(IDLE_CHOICE, idle.checked ? 'hidden' : 'shown');
            document.dispatchEvent(new CustomEvent('aria:hide-idle', { detail: idle.checked }));
        });
        // One choice for every block of the page.
        document.addEventListener('aria:hide-idle', event => {
            idle.checked = event.detail;
            state.hideIdle = idle.checked;
            // A store group in which nothing was written is drawn closed again; a press opens it.
            if (idle.checked && state.drawing) {
                state.drawing.nodes.filter(node => node.idle && !node.child).forEach(node => state.open.delete(node.id));
                keep(OPEN_CHOICE, JSON.stringify([...state.open]));
            }
            redraw();
        });
    }

    // ── The panel: the figures of the node that was pressed ─────────────────

    function figureList(pairs) {
        const list = html('dl', 'status-figures');
        pairs.forEach(([term, value, missing, tone, title]) => {
            const name = term instanceof Node ? term : html('dt', '', term);
            const held = html('dd', '', value);
            if (title) held.title = title;
            held.classList.toggle('unavailable', Boolean(missing));
            toneFigure(held, missing ? null : tone);
            list.append(name, held);
        });
        return list;
    }

    function rowTerm(row) {
        const term = html('dt');
        if (row.node || row.trace) {
            const button = html('button', 'flow-row-button', row.label);
            button.type = 'button';
            button.addEventListener('click', () => (row.node ? reveal(row.node) : trace(row.trace)));
            term.append(button);
        } else {
            term.append(row.label);
        }
        const words = [row.sub, when(row.time), row.failures > 0 ? `${row.failures} failed` : ''].filter(Boolean);
        if (words.length) term.append(html('small', row.failures > 0 ? 'flow-row-words has-failures' : 'flow-row-words', words.join(' · ')));
        return term;
    }

    function groupBlock(group) {
        const block = html('section', 'flow-panel-group');
        block.append(html('h4', '', group.label));
        if (group.what) block.append(html('p', 'status-source', group.what));
        if (group.rows == null) block.append(html('p', 'status-source', 'not available'));
        else if (!group.rows.length) block.append(html('p', 'status-source', 'none'));
        // A row that is not counted holds a dash, and why as its title: not "not available", which it is not.
        else block.append(figureList(group.rows.map(row => (row.uncounted ? [rowTerm(row), '—', false, null, row.uncounted]
            : [rowTerm(row), 'count' in row ? figure(row.count) : '', 'count' in row && row.count == null, countTone(row.count)]))));
        if (group.more > 0) block.append(html('p', 'status-source', `and ${group.more} more`));
        return block;
    }

    // The tools of a pressed skill that were called in the period, most-called first, as the read
    // bounds them: each with its calls and, in the warning colour, its failures.
    function calledTools(inside) {
        const block = html('section', 'flow-panel-group flow-panel-called');
        const tools = Array.isArray(inside.children) ? inside.children : [];
        block.append(html('h4', '', 'Tools called in the period'));
        if (!tools.length) block.append(html('p', 'status-source', 'none'));
        else block.append(figureList(tools.map(tool => [
            rowTerm({ label: tool.label, failures: tool.failures, trace: isItem(tool.id) ? tool.id : null }), figure(tool.count), tool.count == null, countTone(tool.count)])));
        if (inside.more_children > 0) block.append(html('p', 'status-source', `and ${inside.more_children} more`));
        return block;
    }

    // The lines of the drawing that touch the node, each with its count.
    function linesOf(id) {
        const rows = state.drawing.edges.filter(edge => edge.source === id || edge.target === id).map(edge => ({
            label: edge.source === id ? `→ ${nameOf(edge.target)}` : `← ${nameOf(edge.source)}`,
            sub: kindLabel(edge.kind), ...(isStated(edge) ? { uncounted: 'declared in the code, not counted' } : { count: edge.count }),
        }));
        return rows.length ? { label: 'Lines', what: 'What moved along the lines of this node in the period.', rows, more: 0 } : null;
    }

    function linkLine(link) {
        const line = html('p', 'status-source flow-panel-link');
        // A link of the answer is followed only when it is a path of this dashboard.
        if (!link || !/^\/[A-Za-z0-9/_-]*$/.test(String(link.href))) return line;
        const anchor = html('a', '', `${link.label || 'Its page'} →`);
        anchor.href = link.href;
        line.append(anchor);
        return line;
    }

    function showPanel() {
        const id = state.selected;
        const node = id ? nodeOf(id) : null;
        const inside = id ? state.details.get(id) : null;
        const picked = Boolean(id && state.answer && (node || inside));
        const tracing = Boolean(state.trace && state.answer);
        const shown = picked || tracing;
        const was = panel.hidden;
        panel.hidden = !shown;
        card.classList.toggle('has-panel', shown);
        if (!shown) return;
        if (!picked) {
            panel.replaceChildren(traceBlock(true));
            if (was) panel.scrollTop = 0;
            return;
        }
        const close = html('button', 'flow-button', '×');
        close.type = 'button';
        close.setAttribute('aria-label', 'Close the panel');
        close.addEventListener('click', () => { state.selected = null; showPanel(); markSelected(); bring(state.nodes.get(id), 'center'); });
        const head = html('div', 'flow-panel-head');
        const title = html('h3', '', (inside && inside.label) || (node && node.label) || id);
        title.id = `${card.id}-panel-title`;
        head.append(title, close);
        const isSkill = Boolean(inside && inside.kind === 'skill');
        const words = isSkill ? ['Skill', inside.sub].filter(Boolean).join(' · ') : inside ? inside.sub || '' : subLine(node);
        const parts = [head, html('p', 'status-source', words)];
        if (inside && inside.what) parts.push(html('p', 'status-source flow-panel-what', inside.what));
        if (inside && inside.kept) parts.push(html('p', 'status-source flow-panel-kept', `How long it is kept: ${inside.kept}`));
        if (inside) parts.push(figureList(inside.figures.map(one => [one.label, one.time ? when(one.value) || figure(null) : figure(one.value), one.value == null, one.time ? null : countTone(one.value)])));
        else if (canRead(id)) parts.push(html('p', 'status-source', 'The inside of this node is not available: the API did not answer it.'));
        if (isSkill) parts.push(calledTools(inside));
        const lines = linesOf(id);
        // A child without an inside of its own may bring its lists with it (a provider its models, a model its provider).
        const lists = inside ? inside.groups : node && Array.isArray(node.groups) ? node.groups : [];
        [...(lines ? [lines] : []), ...lists].forEach(group => parts.push(groupBlock(group)));
        if (inside && !isSkill && inside.more_children > 0) parts.push(html('p', 'status-source', `${inside.more_children} more are in the lists above and not drawn.`));
        const missing = inside && Array.isArray(inside.unavailable) ? inside.unavailable : [];
        if (missing.length) parts.push(html('p', 'status-source', `Not available now: ${missing.join(', ')}.`));
        if (inside) parts.push(linkLine(inside.link));
        // What was pressed first, then the relations that are lit.
        panel.replaceChildren(...parts, ...(tracing ? [traceBlock(false)] : []));
        if (was) panel.scrollTop = 0;
    }

    // ── The words around the drawing ────────────────────────────────────────

    function showPeriods(answer) {
        const holder = part('periods');
        const current = answer.period && answer.period.minutes;
        holder.replaceChildren(...(Array.isArray(answer.periods) ? answer.periods : []).map(minutes => {
            const button = html('button', 'flow-button', periodText(minutes));
            button.type = 'button';
            button.setAttribute('aria-pressed', String(minutes === current));
            button.addEventListener('click', () => { state.minutes = minutes; load(); });
            return button;
        }));
        part('period').textContent = current == null ? '' : `, ${periodText(current)}`;
    }

    // When the answer on the page was read: the end of its period, else the moment it arrived.
    function showRead(answer) {
        const moment = answer && answer.period && answer.period.until ? new Date(answer.period.until) : new Date();
        const known = answer && !Number.isNaN(moment.getTime());
        part('read').textContent = known ? `read at ${moment.toLocaleTimeString()}` : 'not read';
    }

    function showLegend(answer) {
        // The kinds of the lines that are drawn, and no other.
        const lines = new Set((state.drawing ? state.drawing.edges : answer.edges).map(edge => edge.kind));
        const entries = answer.kinds.filter(kind => lines.has(kind.key)).map(kind => {
            const entry = html('li', kindClass(kind.key));
            entry.append(html('span', 'flow-swatch'), kind.label);
            return entry;
        });
        entries.push(html('li', 'flow-legend-note', 'A figure on a line: what moved along it in the period; more dots, moving faster: more. A faint line: none. A dashed line without a figure: declared in the code, not counted. A dotted line: not available. ▸: a box that opens.'));
        const guarded = answer.trace && answer.trace.by === 'route' ? ' Its head points towards the database for a write and back from it for a read. ◆: a guard stands on the step.' : '';
        entries[entries.length - 1].append(html('span', 'flow-legend-trace', `A muted box: no traffic in the period; with "Hide idle" on, what did not move is one line "N idle". —: not counted, a count would read the whole table. In a trace, a solid line with a figure was measured in the period; a dashed line without a figure is declared in the code and was not counted.${guarded}`));
        // Once, from when requests are measured: the answer's sentence, with the time as this browser writes it.
        const recording = answer.recording && answer.recording.words;
        if (recording) entries[entries.length - 1].append(html('span', 'flow-legend-trace flow-legend-recording', String(recording).replace('{since}', when(answer.recording.since))));
        (Array.isArray(answer.legend) ? answer.legend : []).forEach(words => entries[entries.length - 1].append(html('span', 'flow-legend-trace', words)));
        part('legend').replaceChildren(...entries);
    }

    // The figures as a table (the page of the architecture only): the lines of one kind under one
    // heading that says once what they count; those without traffic wait behind one control.
    function kindRows(kind, edges) {
        const body = html('tbody', kindClass(kind.key));
        const heading = html('th', '');
        heading.colSpan = 3;
        heading.scope = 'rowgroup';
        heading.append(html('span', 'flow-swatch'), html('span', 'flow-group-name', kind.heading || kind.label),
            html('span', 'flow-group-what', kind.what || edges[0].what || ''));
        const head = html('tr', 'flow-group');
        head.append(heading);
        body.append(head);
        const shown = state.quiet.has(kind.key);
        const idle = [];
        edges.forEach(edge => {
            const row = html('tr');
            const count = html('td', 'flow-figure', isStated(edge) ? '—' : figure(edge.count));
            if (isStated(edge)) count.title = 'declared in the code, not counted';
            count.classList.toggle('unavailable', edge.count == null && !isStated(edge));
            toneFigure(count, countTone(edge.count));
            row.append(html('td', '', nameOf(edge.source)), html('td', '', nameOf(edge.target)), count);
            if (edge.count === 0) {
                row.hidden = !shown;
                idle.push(row);
            }
            body.append(row);
        });
        if (!idle.length) return body;
        const words = open => `${open ? 'Hide' : 'Show'} the ${idle.length} with no traffic`;
        const button = html('button', 'flow-button flow-still', words(shown));
        button.type = 'button';
        button.setAttribute('aria-expanded', String(shown));
        button.addEventListener('click', () => {
            const open = !state.quiet.has(kind.key);
            if (open) state.quiet.add(kind.key);
            else state.quiet.delete(kind.key);
            idle.forEach(row => { row.hidden = !open; });
            button.textContent = words(open);
            button.setAttribute('aria-expanded', String(open));
        });
        const cell = html('td');
        cell.colSpan = 3;
        cell.append(button);
        const last = html('tr', 'flow-still-row');
        last.append(cell);
        body.append(last);
        return body;
    }

    function showTable(answer) {
        const table = part('table');
        if (!table) return;
        table.querySelectorAll('tbody').forEach(body => body.remove());
        const bodies = answer ? answer.kinds.map(kind => [kind, answer.edges.filter(edge => edge.kind === kind.key)])
            .filter(([, edges]) => edges.length).map(([kind, edges]) => kindRows(kind, edges)) : [];
        if (bodies.length) {
            table.append(...bodies);
            return;
        }
        const cell = html('td', answer ? '' : 'unavailable', answer ? 'The answer holds no line.' : 'not available');
        cell.colSpan = 3;
        const row = html('tr');
        row.append(cell);
        const body = html('tbody');
        body.append(row);
        table.append(body);
    }

    // The sentence of each layer, where the page has a place for them.
    function showLayers(answer) {
        const list = part('layers');
        if (!list) return;
        list.replaceChildren(...answer.layers.filter(layer => layer.what).map(layer => {
            const entry = html('div');
            entry.append(html('dt', '', layer.label), html('dd', '', layer.what));
            return entry;
        }));
    }

    function showUnavailable(answer) {
        const line = part('unavailable');
        const names = answer && Array.isArray(answer.unavailable) ? answer.unavailable : [];
        line.hidden = names.length === 0;
        line.textContent = names.length ? `Not available now: ${names.join(', ')}.` : '';
    }

    function showState(text) {
        const line = part('state');
        line.hidden = !text;
        line.textContent = text || '';
    }

    // One read of the page: the flow, then the insides of what is open, drawn together.
    async function load() {
        const refresh = part('refresh');
        refresh.setAttribute('aria-busy', 'true');
        const answer = await readFlow();
        if (answer) {
            state.answer = answer;
            if (state.fresh) {
                answer.nodes.filter(node => !card.hasAttribute('data-compact') && ((node.role === 'agent' && node.opens) || node.open)).forEach(node => state.open.add(node.id));
                state.fresh = false;
            }
            await readInsides();
            // A link can name what this answer does not trace: it is left out.
            if (state.trace && !traceable(state.trace.id)) state.trace = null;
            if (state.trace) state.trace.answer = await readTrace(state.trace.id);
        }
        showTraceState();
        refresh.removeAttribute('aria-busy');
        hideTip();
        showRead(answer);
        if (!answer) {
            state.answer = null;
            state.drawing = null;
            state.drawn = '';
            state.edges.clear();
            state.nodes.clear();
            svg.replaceChildren();
            svg.removeAttribute('viewBox');
            showState(`${card.dataset.name || 'The architecture flow'} is not available: the API did not answer it.`);
            showTable(null);
            showUnavailable(null);
            showPanel();
            return;
        }
        showState('');
        draw();
        showPeriods(answer);
        showLegend(answer);
        showLayers(answer);
        showTable(answer);
        showUnavailable(answer);
        showPanel();
        follow(answer.refresh_seconds);
    }

    // Ask again as often as the answer says, with the pages' one poller.
    function follow(seconds) {
        const every = seconds > 0 ? seconds * 1000 : FIRST_REFRESH_MS;
        if (state.poll && state.poll.every === every) return;
        if (state.poll) stopPolling(state.poll.handle);
        state.poll = { every, handle: pollWhenVisible(again, every) };
    }

    // A watched block asks again only while it is near the screen and open, and once when it comes back after a turn it missed.
    function again() {
        if (state.near && !isFolded()) load();
        else state.missed = true;
    }

    function wake() {
        if (!state.near || isFolded()) return;
        if (!state.begun) begin();
        else if (state.missed) {
            state.missed = false;
            load();
        }
    }

    function begin() {
        if (state.begun) return;
        state.begun = true;
        load();
        follow(0);
    }

    // On a phone a block that folds is a heading and a button until she opens it; her choice is kept.
    const NARROW = window.matchMedia('(max-width: 600px)');
    function isFolded() {
        return card.hasAttribute('data-folds') && NARROW.matches && !card.classList.contains('is-unfolded');
    }

    function watchPlace() {
        const lazy = card.hasAttribute('data-lazy');
        state.near = !card.hasAttribute('data-watched') || !('IntersectionObserver' in window);
        const fold = part('fold');
        if (fold) {
            const choice = `aria.flow.unfolded:${SOURCE}`;
            const show = on => {
                card.classList.toggle('is-unfolded', on);
                fold.setAttribute('aria-expanded', String(on));
                fold.textContent = on ? 'Hide the diagram' : 'Show the diagram';
                if (lazy) wake();
            };
            fold.addEventListener('click', () => {
                show(!card.classList.contains('is-unfolded'));
                keep(choice, card.classList.contains('is-unfolded') ? 'open' : 'folded');
            });
            NARROW.addEventListener('change', wake);
            show(chosen(choice) === 'open');
        }
        if (!state.near) {
            new IntersectionObserver(entries => {
                state.near = entries[entries.length - 1].isIntersecting;
                wake();
            }, { rootMargin: '300px 0px' }).observe(card);
        }
        if (lazy) wake();
        else begin();
    }

    // ── Hover, tap and keyboard: the figure and what it counts ──────────────

    function edgeTip(edge) {
        const lines = [
            html('strong', '', `${nameOf(edge.source)} → ${nameOf(edge.target)}`),
            html('span', 'flow-tip-figure', `${kindLabel(edge.kind)}: ${countWords(edge)}`),
            html('span', '', edge.what || ''),
        ];
        // A line may hold a second figure of another source (the requests behind a trigger's runs): it is named.
        if (edge.measured) lines.push(html('span', 'flow-tip-part', `${edge.measured.label}: ${figure(edge.measured.count)}`));
        if (edge.of > 1) lines.push(html('span', '', `One line for ${edge.of}: the agents under a closed agent count with it.`));
        if (edge.rest) lines.push(html('span', '', 'Without what is drawn on the lines to its children.'));
        (Array.isArray(edge.parts) ? edge.parts : []).forEach(part => lines.push(html('span', 'flow-tip-part', `${part.label}: ${figure(part.count)}`)));
        return lines;
    }

    function nodeTip(node) {
        const lines = [html('strong', '', node.label || node.id)];
        if (subLine(node)) lines.push(html('span', '', subLine(node)));
        if (node.title) lines.push(html('span', 'flow-tip-part', node.title));
        if (node.opens) lines.push(html('span', 'flow-tip-part', state.open.has(node.id) ? 'Press to close it.' : 'Press to open it.'));
        // The tables of a group are listed while it is closed: open, they are drawn under it.
        (Array.isArray(node.tables) && !state.open.has(node.id) ? node.tables : []).forEach(table => lines.push(html('span', 'flow-tip-part', table)));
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

    // `lines`: the words of the tooltip. `pressed`: what a click, Enter or the space bar does (a line
    // has none: a click shows its figure). `lit`: what stays bright while the element is pointed at.
    function listen(element, lines, pressed, lit) {
        const middle = () => {
            const box = element.getBoundingClientRect();
            return [box.left + box.width / 2, box.top + box.height / 2];
        };
        element.addEventListener('pointerenter', event => {
            if (event.pointerType === 'touch') return;
            showTip(lines(), event.clientX, event.clientY);
            light(lit());
        });
        element.addEventListener('pointermove', event => { if (event.pointerType !== 'touch' && !tip.hidden) showTip(lines(), event.clientX, event.clientY); });
        element.addEventListener('pointerleave', event => {
            if (event.pointerType === 'touch') return;
            hideTip();
            dim();
        });
        element.addEventListener('click', event => {
            event.stopPropagation();
            if (pressed) pressed();
            else showTip(lines(), event.clientX || middle()[0], event.clientY || middle()[1]);
        });
        element.addEventListener('keydown', event => {
            if (!pressed || (event.key !== 'Enter' && event.key !== ' ')) return;
            event.preventDefault();
            pressed();
        });
        element.addEventListener('focus', () => {
            if (state.silent) return;
            showTip(lines(), ...middle());
            light(lit());
        });
        element.addEventListener('blur', () => {
            hideTip();
            dim();
        });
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
            if (fingers.size === 0) moved = false;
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
        // A press on empty space puts the layer view back; the end of a drag is not a press.
        stage.addEventListener('click', () => {
            hideTip();
            if (!moved && state.trace) clearTrace();
        });
    }

    function setFull(on) {
        const button = part('full');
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
        part('refresh').addEventListener('click', load);
        part('zoom-in').addEventListener('click', () => zoomMiddle(ZOOM.step));
        part('zoom-out').addEventListener('click', () => zoomMiddle(1 / ZOOM.step));
        part('fit').addEventListener('click', () => { state.view = { k: 1, x: 0, y: 0 }; applyView(); });
        part('full').addEventListener('click', () => setFull(!isFull()));
        document.addEventListener('fullscreenchange', () => {
            part('full').setAttribute('aria-pressed', String(isFull()));
            redraw();
        });
        document.addEventListener('keydown', event => {
            if (event.key !== 'Escape') return;
            hideTip();
            if (card.classList.contains('flow-max')) setFull(false);
        });
        still.addEventListener('change', () => state.edges.forEach(drawDots));
        // The layers stack or stand in columns by the width of the drawing: after a turn of the phone,
        // and when the panel takes its place beside it.
        let stacked = isStacked();
        new ResizeObserver(() => {
            if (isStacked() === stacked) return;
            stacked = isStacked();
            redraw();
        }).observe(stage);
    }

    watchGestures();
    watchTools();
    watchFilter();
    // A link can lead to a trace: /architecture?trace=<id>, the id of anything a trace can start from.
    const linked = new URLSearchParams(window.location.search).get('trace');
    if (linked) state.trace = { id: linked, answer: null };
    watchPlace();
}

if (typeof document === 'undefined') {
    drawFlow();
} else {
    // The blocks above this script now, so that the first one asks at once; those further down when the page is read.
    const drawBlocks = () => document.querySelectorAll('.flow-card:not([data-drawn])').forEach(card => {
        card.dataset.drawn = '';
        drawFlow(card);
    });
    drawBlocks();
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', drawBlocks);
}
