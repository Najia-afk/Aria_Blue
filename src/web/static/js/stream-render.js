// Draws an answer while it streams: at most once per frame, and only the blocks that changed.
// A paragraph, list or code block that is finished keeps its nodes, so it can be selected and its
// "Copy" button pressed while the rest arrives.
const AriaStreamRender = (() => {
    /** `toHtml(markdown)` gives safe markup, `split(markdown)` its top-level blocks, `finish(node)` colours code. */
    function create({ toHtml, split, finish, onPaint, frame }) {
        let host = null;
        let blocks = [];      // {raw, html, node}
        let latest = '';
        let scheduled = false;

        function draw(block) {
            block.html = toHtml(block.raw);
            block.node.innerHTML = block.html;
            finish(block.node);
        }

        function paint() {
            if (!host) return;
            const raws = latest ? split(latest) : [];
            raws.forEach((raw, i) => {
                const block = blocks[i];
                if (block && block.raw === raw) return;
                if (block) {
                    block.raw = raw;
                    draw(block);
                    return;
                }
                const node = document.createElement('div');
                node.className = 'stream-block';
                blocks[i] = { raw, html: '', node };
                draw(blocks[i]);
                const last = i ? blocks[i - 1].node : null;
                if (last) last.after(node); else host.prepend(node);
            });
            blocks.splice(raws.length).forEach(block => block.node.remove());
            if (onPaint) onPaint();
        }

        return {
            start(node) {
                host = node;
                blocks = [];
                latest = '';
            },
            write(text) {
                latest = text;
                if (scheduled) return;
                scheduled = true;
                frame(() => {
                    scheduled = false;
                    paint();
                });
            },
            /** The whole text as one document. The nodes are kept when that says the same as the blocks. */
            end(text) {
                if (!host) return;
                latest = text;
                paint();
                const html = text ? toHtml(text) : '';
                const same = blocks.map(block => block.html).join('').replace(/\s+/g, '') === html.replace(/\s+/g, '');
                if (same) {
                    blocks.forEach(block => block.node.replaceWith(...block.node.childNodes));
                } else {
                    host.innerHTML = html;
                    finish(host);
                }
                host = null;
                blocks = [];
            },
        };
    }

    return { create };
})();

if (typeof module !== 'undefined') module.exports = AriaStreamRender;
