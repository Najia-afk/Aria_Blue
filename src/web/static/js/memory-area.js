// S-189: the Memory area of the dashboard: browse by class, source and time, the review queue of the
// operator, and health. Read only: every call is a GET, and every figure shown is the API's or
// "not available". Elements are built here and filled as text; no answer is parsed as markup.
const MemoryArea = (() => {
    const NOT_AVAILABLE = 'not available';
    const PAGE_ROWS = 25;
    const HEALTH_DAYS = 90;
    const HEALTH_TABLE_DAYS = 14;
    const CHART_BARS = 10;
    const MEMORY_STORE = 'aria_data.semantic_memories';
    // The smaller stores, drawn together: their figures are of one size.
    const SMALL_STORES = {
        'aria_data.knowledge_relations': 'Graph links', 'aria_data.knowledge_entities': 'Graph items',
        'aria_data.memories': 'Saved notes', 'aria_data.working_memory': 'Working notes', 'aria_data.lessons_learned': 'Lessons',
    };

    // ── What a view shows, worked out from an answer ─────────────────────────────────────────────

    const figure = value => (typeof value === 'number' && isFinite(value) ? String(value) : NOT_AVAILABLE);

    // Rows by class, as an answer counts what a reader is not given: {personal: 3} → "3 personal".
    function counted(counts) {
        const parts = Object.entries(counts || {}).filter(([, rows]) => rows).map(([name, rows]) => `${rows} ${name}`);
        return parts.length ? parts.join(', ') : 'none';
    }

    // A day of the operator's own calendar, as the moment it starts or ends.
    function edgeOfDay(day, end) {
        const moment = new Date(`${day}T${end ? '23:59:59.999' : '00:00:00'}`);
        return isNaN(moment) ? '' : moment.toISOString();
    }

    function browseQuery(filters) {
        const asked = new URLSearchParams();
        ['kind', 'sensitivity', 'source'].forEach(name => { if (filters[name]) asked.set(name, filters[name]); });
        if (filters.since && edgeOfDay(filters.since)) asked.set('since', edgeOfDay(filters.since));
        if (filters.until && edgeOfDay(filters.until, true)) asked.set('until', edgeOfDay(filters.until, true));
        asked.set('page', String(filters.page || 1));
        asked.set('limit', String(PAGE_ROWS));
        return asked.toString();
    }

    // The request that changes the class of a row, as the API names it. This page does not send it.
    function changeCommand(change, row) {
        if (!change || !change.path) return NOT_AVAILABLE;
        return `${change.method} ${change.path.replace('{kind}', row.kind).replace('{id}', row.id)}`;
    }

    // The newest daily row of GET /data-health against the one before it; null when there is no row.
    function healthView(answer) {
        const rows = answer && Array.isArray(answer.rows) ? answer.rows : [];
        if (!rows.length) return null;
        const [newest, before] = rows;
        const canary = newest.canary || {};
        const counts = newest.counts || {};
        const earlier = (before && before.counts) || {};
        return {
            day: newest.day, writtenAt: newest.written_at, beforeDay: before ? before.day : null,
            measured: canary.measured === true,
            reason: canary.reason || '',
            missed: Array.isArray(canary.missed) ? canary.missed : [],
            days: rows.slice(0, HEALTH_TABLE_DAYS).map(row => {
                const of = row.canary || {};
                return [row.day, figure(of.recall_at_k), figure(of.k), figure(of.queries), figure(of.answered), figure(of.not_run)];
            }),
            stores: Object.keys(counts).sort().map(name => [name, figure(counts[name]), figure(earlier[name])]),
        };
    }

    // What the charts draw, oldest day first. A day without a figure is a gap, never a zero.
    function healthCharts(answer) {
        const rows = (answer && Array.isArray(answer.rows) ? answer.rows : []).slice().reverse();
        const number = value => (typeof value === 'number' && isFinite(value) ? value : null);
        const history = store => rows.map(row => number((row.counts || {})[store]));
        const newest = (rows[rows.length - 1] || {}).counts || {};
        const earlier = (rows[rows.length - 2] || {}).counts || {};
        const short = store => store.replace(/^aria_(data|engine)\./, '').replace(/_/g, ' ');
        const known = Object.keys(newest).filter(store => number(newest[store]) !== null);
        return {
            days: rows.map(row => row.day),
            found: rows.map(row => {
                const share = number((row.canary || {}).recall_at_k);
                return share === null ? null : Math.round(share * 100);
            }),
            memories: history(MEMORY_STORE),
            small: Object.entries(SMALL_STORES).map(([store, name]) => ({ name, rows: history(store) })),
            largest: known.map(store => [short(store), newest[store]]).sort((a, b) => b[1] - a[1]).slice(0, CHART_BARS),
            changes: known.filter(store => number(earlier[store]) !== null && newest[store] !== earlier[store])
                .map(store => [short(store), newest[store] - earlier[store]])
                .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1])).slice(0, CHART_BARS),
        };
    }

    // ── Elements ─────────────────────────────────────────────────────────────────────────────────

    function node(tag, className, text) {
        const el = document.createElement(tag);
        if (className) el.className = className;
        if (text != null) el.textContent = String(text);
        return el;
    }

    function when(iso) {
        const date = iso ? new Date(iso) : null;
        return date && !isNaN(date) ? date.toLocaleString() : '';
    }

    // `rows` holds one list of cells per row: a cell is a text or an element.
    function table(headers, rows, caption) {
        const wrap = node('div', 'area-table-wrap');
        const el = node('table', 'area-table');
        if (caption) el.append(node('caption', '', caption));
        const head = node('tr');
        headers.forEach(header => {
            const cell = node('th', '', header);
            cell.scope = 'col';
            head.append(cell);
        });
        const top = node('thead');
        top.append(head);
        const body = node('tbody');
        rows.forEach(cells => {
            const row = node('tr');
            cells.forEach(cell => {
                const td = node('td');
                td.append(cell instanceof Node ? cell : String(cell == null || cell === '' ? '—' : cell));
                row.append(td);
            });
            body.append(row);
        });
        el.append(top, body);
        wrap.append(el);
        return wrap;
    }

    function section(title, ...parts) {
        const el = node('section', 'area-section');
        el.append(node('h2', '', title), ...parts.filter(Boolean));
        return el;
    }

    function itemLink(type, id, text) {
        const link = node('a', '', text || id);
        link.href = `/memory-search?type=${encodeURIComponent(type)}&id=${encodeURIComponent(id)}`;
        link.title = 'Open this item in Memory Search';
        return link;
    }

    const rowLink = row => itemLink(row.item_type, row.id, (row.text || row.id) + (row.cut ? '…' : ''));

    // The choices of a filter: `first` asks for everything, then one option per [value, label].
    function options(select, first, choices) {
        const chosen = select.value;
        const all = node('option', '', first);
        all.value = '';
        select.replaceChildren(all, ...choices.map(([value, label]) => {
            const option = node('option', '', label);
            option.value = value;
            return option;
        }));
        select.value = [...select.options].some(option => option.value === chosen) ? chosen : '';
    }

    async function read(path) {
        const res = await fetch(`/api${path}`);
        if (!res.ok) throw new Error(String(res.status));
        return res.json();
    }

    // ── Browse ───────────────────────────────────────────────────────────────────────────────────

    function pager(answer, turn) {
        const bar = node('div', 'area-pager');
        [['← Newer', answer.page - 1, answer.page <= 1], ['Older →', answer.page + 1, answer.page >= answer.pages]]
            .forEach(([label, page, off]) => {
                const button = node('button', 'area-button', label);
                button.type = 'button';
                button.disabled = off;
                button.addEventListener('click', () => turn(page));
                bar.append(button);
            });
        return bar;
    }

    function showBrowse(body, status) {
        const form = document.getElementById('browseFilters');
        const filters = { page: 1 };

        async function load() {
            status.textContent = 'Reading the rows…';
            try {
                const answer = await read(`/memory-browse?${browseQuery(filters)}`);
                const kinds = form.elements.kind;
                if (!kinds.options.length) {
                    kinds.replaceChildren(...answer.kinds.map(kind => node('option', '', kind)));
                    kinds.value = answer.kind;
                }
                options(form.elements.sensitivity, 'every class', answer.classes.map(name => [name, name]));
                options(form.elements.source, 'every source',
                    answer.sources.map(source => [source.source, `${source.source} (${figure(source.rows)})`]));
                form.elements.source.disabled = !answer.sources.length;
                status.textContent = `${figure(answer.total)} rows`
                    + (answer.pages > 1 ? ` · page ${figure(answer.page)} of ${figure(answer.pages)}` : '')
                    + ` · read as ${answer.reader} · not given to this reader: ${counted(answer.withheld)}`;
                body.replaceChildren(table(
                    ['When', 'Class', 'Provenance', 'Source', 'Category', 'Text'],
                    answer.items.map(row => [when(row.at), row.sensitivity, row.provenance, row.source, row.category, rowLink(row)]),
                ), pager(answer, page => { filters.page = page; load(); }));
            } catch (error) {
                status.textContent = `The rows could not be read (${error.message}): every figure is ${NOT_AVAILABLE}.`;
                body.replaceChildren();
            }
        }

        // Only one store holds a source: a source chosen for it is not asked of the other.
        form.elements.kind.addEventListener('change', () => { form.elements.source.value = ''; });
        form.addEventListener('submit', event => {
            event.preventDefault();
            ['kind', 'sensitivity', 'source', 'since', 'until'].forEach(name => { filters[name] = form.elements[name].value; });
            filters.page = 1;
            load();
        });
        load();
    }

    // ── Review queue ─────────────────────────────────────────────────────────────────────────────

    function ownSection(answer) {
        const own = answer.owners_own;
        const totals = Object.entries(own.total).map(([kind, rows]) => `${kind}: ${figure(rows)}`).join(' · ');
        const hidden = Object.values(own.withheld).map(counted).filter(text => text !== 'none');
        return section(
            `Rows of class ${own.class}: keep, or class otherwise`,
            node('p', 'area-note', `${totals}. The newest of each store are listed.`
                + (hidden.length ? ` Not given to this reader: ${hidden.join(', ')}.` : '')),
            node('p', 'area-note', 'A row is kept by leaving it. This page changes nothing: the class of a row is changed with '
                + `the request below, a body ${JSON.stringify(answer.change_class.body)} and the ${answer.change_class.key} key.`),
            table(['When', 'Store', 'Provenance', 'Source', 'Text', 'To change its class'], own.rows.map(row => [
                when(row.at), row.kind, row.provenance, row.source, rowLink(row), node('code', '', changeCommand(answer.change_class, row)),
            ])),
        );
    }

    function contests(mark) {
        if (!mark.contests.length) return 'not contested';
        const list = node('ul', 'area-list');
        mark.contests.forEach(contest => list.append(node('li', '',
            `${contest.evidence} (${contest.contested_by || 'unnamed'}, ${when(contest.contested_at) || NOT_AVAILABLE})`)));
        return list;
    }

    function marksSection(answer) {
        const marks = answer.marks;
        return section(
            'Marks: memories superseded, and their contests',
            node('p', 'area-note', `${figure(marks.total)} marked, ${figure(marks.contested)} of them contested. `
                + `The contested are listed first. Not given to this reader: ${counted(marks.withheld)}.`),
            table(['Memory', 'Replaced by', 'Marked', 'Contests'], marks.rows.map(row => [
                rowLink(row),
                itemLink(row.item_type, row.superseded_by),
                [row.mark.marked_by, when(row.mark.marked_at), row.mark.reason].filter(Boolean).join(' · '),
                contests(row),
            ])),
        );
    }

    function readersSection(answer) {
        const kinds = [...new Set(Object.values(answer.readers).flatMap(reader => Object.keys(reader.withheld)))];
        return section(
            'Rows a reader is not given',
            node('p', 'area-note', `This page reads as ${answer.reader}. A reader is given the classes it receives and is told how many rows it is not.`),
            table(['Reader', 'Receives', ...kinds], Object.entries(answer.readers).map(([name, reader]) => [
                name, reader.receives.join(', '), ...kinds.map(kind => counted(reader.withheld[kind])),
            ])),
        );
    }

    async function showReview(body, status) {
        status.textContent = 'Reading the queue…';
        try {
            const answer = await read('/memory-review');
            status.textContent = `Read as ${answer.reader}. Nothing on this page changes a row.`;
            body.replaceChildren(ownSection(answer), marksSection(answer), readersSection(answer));
        } catch (error) {
            status.textContent = `The queue could not be read (${error.message}): every figure is ${NOT_AVAILABLE}.`;
        }
    }

    // ── Health ───────────────────────────────────────────────────────────────────────────────────

    function chartBox(id, title, note, wide) {
        const box = section(title, node('p', 'area-note', note));
        if (wide) box.classList.add('area-chart-wide');
        const frame = node('div', 'area-chart');
        const canvas = node('canvas');
        canvas.id = id;
        canvas.setAttribute('role', 'img');
        canvas.setAttribute('aria-label', `${title}. The figures are in the tables below.`);
        frame.append(canvas);
        box.append(frame);
        return box;
    }

    function chartGrid(view) {
        const grid = node('div', 'area-charts');
        grid.append(
            chartBox('chartFound', 'Search test: answers found', 'Share of the test questions whose memory is among the first results. A gap is a day without a measurement.', true),
            chartBox('chartMemories', 'Memories stored', 'Rows of the memory table, day by day.'),
            chartBox('chartSmall', 'Graph, notes and lessons', 'Rows of the smaller stores, day by day.'),
            chartBox('chartChanges', 'What changed most', view.beforeDay ? `Rows on ${view.day} against ${view.beforeDay}.` : 'No earlier day to compare with.'),
            chartBox('chartLargest', 'Largest stores', `Rows on ${view.day}.`),
        );
        return grid;
    }

    function drawHealth(data) {
        if (typeof Chart === 'undefined' || typeof ARIAChartHelpers === 'undefined') return;
        const colours = ARIAChartHelpers.palette();
        const charts = {};
        const line = (label, rows, colour) => ({
            label, data: rows, borderColor: colour, backgroundColor: colour, borderWidth: 2, pointRadius: 3, tension: 0.2, spanGaps: false,
        });
        const draw = (id, type, labels, datasets, extra) =>
            ARIAChartHelpers.renderChart(charts, id, type, { labels, datasets }, { maxTicksLimit: 10, ...extra });
        const found = draw('chartFound', 'line', data.days, [line('Found (%)', data.found, colours[1])]);
        Object.assign(found.options.scales.y, { min: 0, max: 100 });
        found.update('none');
        draw('chartMemories', 'line', data.days, [line('Memories', data.memories, colours[0])]);
        draw('chartSmall', 'line', data.days,
            data.small.map((store, i) => line(store.name, store.rows, colours[i % colours.length])), { legendDisplay: true });
        const bars = (id, pairs, colour) => draw(id, 'bar', pairs.map(pair => pair[0]),
            [{ label: 'Rows', data: pairs.map(pair => pair[1]), backgroundColor: colour, borderRadius: 4 }], { indexAxis: 'y' });
        bars('chartChanges', data.changes, data.changes.map(pair => (pair[1] > 0 ? colours[1] : colours[2])));
        bars('chartLargest', data.largest, colours[0]);
    }

    async function showHealth(body, status) {
        status.textContent = 'Reading the daily rows…';
        try {
            const answer = await read(`/data-health?days=${HEALTH_DAYS}`);
            const view = healthView(answer);
            if (!view) {
                status.textContent = `No daily row is written yet: every figure is ${NOT_AVAILABLE}.`;
                return;
            }
            status.textContent = `Row of ${view.day}, written ${when(view.writtenAt) || NOT_AVAILABLE}. A row is kept ${figure(answer.kept_days)} days.`;
            const canary = view.measured
                ? `Measured on ${view.day} with the evaluation set ${answer.evaluation_set || NOT_AVAILABLE}.`
                : `Not measured on ${view.day}: recall is ${NOT_AVAILABLE}.`;
            body.replaceChildren(
                chartGrid(view),
                section('Retrieval canary',
                    node('p', 'area-note', canary + (view.reason ? ` ${view.reason}.` : '')),
                    view.missed.length ? node('p', 'area-note', `Questions that did not get all their rows: ${view.missed.join(', ')}.`) : null,
                    table(['Day', 'Recall at k', 'k', 'Questions', 'Answered', 'Not run'], view.days)),
                section('Rows per store',
                    table(['Store', `Rows on ${view.day}`, `Rows on ${view.beforeDay || 'the day before (no row)'}`], view.stores)),
            );
            drawHealth(healthCharts(answer));
        } catch (error) {
            status.textContent = `The daily rows could not be read (${error.message}): every figure is ${NOT_AVAILABLE}.`;
        }
    }

    const VIEWS = { browse: showBrowse, review: showReview, health: showHealth };

    function open(area) {
        VIEWS[area.dataset.view](area.querySelector('.area-body'), area.querySelector('.area-status'));
    }

    return { open, counted, browseQuery, changeCommand, healthView, healthCharts };
})();

if (typeof module !== 'undefined') module.exports = MemoryArea;
