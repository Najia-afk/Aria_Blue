// Charts and graphs in white mode.
//
// Their colours are written for the dark theme: in the pages, in the server, and in the graphs stored with
// old messages. They are adapted here, at the moment they are drawn, so that no page has to know the theme.
// The colour a page asked for is kept: switching back to dark brings it back.
(function () {
    'use strict';

    const LIGHT_SURFACE = [241, 243, 247];
    const TEXT = 4.5, SHAPE = 3;
    const isLight = () => document.documentElement.getAttribute('data-theme') === 'light';

    const brush = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
    const parsed = new Map();
    function parse(colour) {
        if (typeof colour !== 'string') return null;
        if (parsed.has(colour)) return parsed.get(colour);
        let value = null;
        if (window.CSS && CSS.supports('color', colour) && !colour.includes('var(')) {
            brush.clearRect(0, 0, 1, 1);
            brush.fillStyle = colour;
            brush.fillRect(0, 0, 1, 1);
            const [r, g, b, a] = brush.getImageData(0, 0, 1, 1).data;
            value = { rgb: [r, g, b], a: a / 255 };
        }
        parsed.set(colour, value);
        return value;
    }

    const luminance = rgb => {
        const [r, g, b] = rgb.map(v => (v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
        return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    };
    const contrast = (one, two) => {
        const [low, high] = [luminance(one), luminance(two)].sort((x, y) => x - y);
        return (high + 0.05) / (low + 0.05);
    };
    function toHsl([r, g, b]) {
        r /= 255; g /= 255; b /= 255;
        const max = Math.max(r, g, b), min = Math.min(r, g, b), l = (max + min) / 2, d = max - min;
        if (!d) return [220, 0.15, l];
        const s = d / (1 - Math.abs(2 * l - 1));
        const h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
        return [(h * 60 + 360) % 360, s, l];
    }
    function fromHsl([h, s, l]) {
        const f = n => {
            const k = (n + h / 30) % 12;
            return Math.round(255 * (l - s * Math.min(l, 1 - l) * Math.max(-1, Math.min(k - 3, 9 - k, 1))));
        };
        return [f(0), f(8), f(4)];
    }
    const write = (rgb, a) => a >= 0.995 ? `rgb(${rgb.join(', ')})` : `rgba(${rgb.join(', ')}, ${a.toFixed(3)})`;

    // The same hue, dark enough (on a dark ground: light enough) to be seen on it.
    function readable(colour, least = TEXT, ground = LIGHT_SURFACE) {
        const given = isLight() ? parse(colour) : null;
        if (!given || !given.a || contrast(given.rgb, ground) >= least) return colour;
        const [h, s, l] = toHsl(given.rgb), step = luminance(ground) > 0.18 ? -0.02 : 0.02;
        let rgb = given.rgb;
        for (let to = l + step; to >= 0 && to <= 1 && contrast(rgb, ground) < least; to += step) rgb = fromHsl([h, s, to]);
        return write(rgb, given.a);
    }

    // A box that is dark on the dark theme becomes a tint of its colour; any other stays.
    function ground(colour) {
        const given = isLight() ? parse(colour) : null;
        if (!given || given.a < 0.5 || luminance(given.rgb) > 0.09) return colour;
        const [h, s] = toHsl(given.rgb);
        return write(fromHsl([h, Math.min(s, 0.5), 0.9]), given.a);
    }

    // ── Chart.js ─────────────────────────────────────────────────────────────

    // What the page asked for, by chart (or dataset) and place: Chart.js copies its options at every update.
    const asked = new WeakMap();
    function adapt(owner, object, key, change, place = key) {
        if (!object || object[key] == null) return;
        const held = asked.get(owner) || {};
        const before = held[place], now = object[key];
        const from = before && String(before.to) === String(now) ? before.from : now;
        const to = Array.isArray(from) ? from.map(change) : typeof from === 'string' ? change(from) : from;
        held[place] = { from, to };
        asked.set(owner, held);
        if (object[key] !== to) object[key] = to;
    }

    function chartTexts(chart) {
        const raw = chart.config._config.options || {};
        const text = colour => readable(colour, TEXT);
        const line = colour => {
            const given = isLight() && parse(colour);   // a white grid line on white
            return given && luminance(given.rgb) > 0.5 ? `rgba(15, 23, 42, ${Math.max(given.a, 0.08).toFixed(2)})` : colour;
        };
        for (const [axis, scale] of Object.entries(raw.scales || {})) {
            for (const part of ['ticks', 'title', 'pointLabels']) adapt(chart, scale?.[part], 'color', text, `${axis}.${part}`);
            for (const part of ['grid', 'angleLines']) adapt(chart, scale?.[part], 'color', line, `${axis}.${part}`);
        }
        adapt(chart, raw.plugins?.legend?.labels, 'color', text, 'legend');
        adapt(chart, raw.plugins?.title, 'color', text, 'title');
    }

    function chartData(chart) {
        const shape = colour => {
            const given = isLight() && parse(colour);
            if (given && given.a < 0.4) {   // the tint under a line, or an outline in transparent white
                return luminance(given.rgb) > 0.8 ? `rgba(15, 23, 42, ${Math.max(given.a, 0.15).toFixed(2)})` : colour;
            }
            return readable(given ? write(given.rgb, Math.max(given.a, 0.85)) : colour, SHAPE);
        };
        for (const set of chart.config._config.data?.datasets || []) {
            for (const key of ['borderColor', 'backgroundColor', 'pointBackgroundColor', 'pointBorderColor']) adapt(set, set, key, shape);
        }
    }

    function chartDefaults() {
        const style = getComputedStyle(document.documentElement);
        window.Chart.defaults.color = style.getPropertyValue('--text-secondary').trim();
        window.Chart.defaults.borderColor = isLight() ? 'rgba(15, 23, 42, 0.1)' : 'rgba(255, 255, 255, 0.06)';
    }

    function patchCharts() {
        window.Chart.ariaColours = true;
        chartDefaults();
        window.Chart.register({
            id: 'ariaColours',
            beforeInit: chart => { chartTexts(chart); chartData(chart); },
            beforeUpdate: chartData,
        });
    }

    // ── vis-network ──────────────────────────────────────────────────────────

    const TEXT_INSIDE = new Set(['box', 'ellipse', 'circle', 'database', 'text']);
    const networks = new Set();
    const given = new WeakMap();   // a node or an edge -> what the page asked for and what stands now

    function dress(item, colour, font, change) {
        const now = given.get(item) || {};
        if (item.options.color !== now.colour) now.from = item.options.color;
        if (colour) now.colour = item.options.color = change(now.from);
        const fonts = item.labelModule?.fontOptions;
        if (fonts) {
            if (fonts.color !== now.font) now.fontFrom = fonts.color;
            if (fonts.strokeColor !== now.stroke) now.strokeFrom = fonts.strokeColor;
            now.font = font(now.fontFrom);
            now.stroke = isLight() ? write(LIGHT_SURFACE, 1) : now.strokeFrom;
            if (fonts.color !== now.font || fonts.strokeColor !== now.stroke) {
                Object.assign(fonts, { color: now.font, strokeColor: now.stroke });
                item.labelModule.labelDirty = true;   // the text is laid out once, with its colour
            }
        }
        given.set(item, now);
    }

    function dressNetwork(network) {
        for (const node of Object.values(network.body.nodes)) {
            const inside = TEXT_INSIDE.has(node.options.shape);
            const pair = colours => colours && { ...colours, background: ground(colours.background), border: readable(colours.border, SHAPE) };
            let under = LIGHT_SURFACE;
            dress(node, true, colour => readable(colour, under === LIGHT_SURFACE || luminance(under) > 0.5 ? TEXT : SHAPE, under), from => {
                if (!from || typeof from === 'string') return from;
                const to = isLight() ? { ...pair(from), highlight: pair(from.highlight), hover: pair(from.hover) } : from;
                if (inside && node.options.shape !== 'text') under = parse(to.background)?.rgb || LIGHT_SURFACE;
                return to;
            });
        }
        const line = colour => {
            const now = parse(colour);
            if (!now) return colour;
            return readable(write(now.rgb, isLight() ? Math.max(now.a, 0.45) : now.a), SHAPE);
        };
        for (const edge of Object.values(network.body.edges)) {
            dress(edge, true, colour => readable(colour, TEXT), from => !isLight() || !from || typeof from === 'string' ? from
                : { ...from, color: line(from.color), highlight: line(from.highlight), hover: line(from.hover) });
        }
    }

    function patchNetworks() {
        const Network = window.vis.Network;
        window.vis.Network = class extends Network {
            constructor(...args) {
                super(...args);
                networks.add(this);
                this.on('beforeDrawing', () => dressNetwork(this));
                this.redraw();
            }

            destroy() {
                networks.delete(this);
                super.destroy();
            }
        };
        window.vis.ariaColours = true;
    }

    // A library is patched right after its script ran, before the page uses it.
    document.addEventListener('load', event => {
        if (event.target.tagName !== 'SCRIPT') return;
        if (window.Chart?.register && !window.Chart.ariaColours) patchCharts();
        if (window.vis?.Network && !window.vis.ariaColours) patchNetworks();
    }, true);

    window.addEventListener('aria-theme-changed', () => {
        if (window.Chart?.ariaColours) {
            chartDefaults();
            for (const chart of Object.values(window.Chart.instances)) {
                chartTexts(chart);
                chart.update('none');
            }
        }
        networks.forEach(network => network.redraw());
    });

    window.AriaColours = { readable, isLight };
})();
