// =============================================================================
// One sanitiser for markup made from text a model, the API or a user wrote (S-193):
// what Markdown renders passes through sanitizeHtml() before it is assigned to innerHTML.
//
// An allow-list. A tag that is not listed is unwrapped (its text stays); a tag of DROPPED
// goes with what it holds; an attribute that is not listed goes; a link or an image keeps
// its address only with a scheme listed here. The markup is parsed in a <template>, where
// nothing runs and nothing loads, and every node is read through the prototype: a <form>
// whose fields are named like DOM properties cannot hide from the walk.
// =============================================================================
(function () {
    'use strict';

    const words = text => new Set(text.split(' '));
    const HTML = 'http://www.w3.org/1999/xhtml';
    const ALLOWED = words(
        'a abbr b blockquote br caption cite code dd del details div dl dt em figcaption figure '
        + 'h1 h2 h3 h4 h5 h6 hr i img input ins kbd li mark ol p pre q s samp small span strong '
        + 'sub summary sup table tbody td tfoot th thead tr u ul var');
    const DROPPED = words('script style template noscript iframe object embed applet svg math');
    const ANY = words('title align');
    const ATTRIBUTES = new Map(Object.entries({
        a: words('href target'),
        img: words('src alt width height'),
        td: words('colspan rowspan'),
        th: words('colspan rowspan scope'),
        ol: words('start'),
        input: words('type checked'),
        details: words('open'),
        code: words('class'),
        pre: words('class'),
        span: words('class'),
    }));
    const LINK_SCHEMES = words('http: https: mailto: tel:');
    const IMAGE_SCHEMES = words('http: https:');
    const INLINE_IMAGE = /^data:image\/(png|jpeg|gif|webp);base64,[a-z0-9+\/=\s]*$/i;
    // The classes a highlighted code block carries; no other class of the page can be borrowed.
    const CODE_CLASS = /^(language-|lang-|hljs)[\w-]*$/;

    const getter = (prototype, name) => Object.getOwnPropertyDescriptor(prototype, name).get;
    const read = {
        children: getter(Node.prototype, 'childNodes'),
        type: getter(Node.prototype, 'nodeType'),
        tag: getter(Element.prototype, 'localName'),
        namespace: getter(Element.prototype, 'namespaceURI'),
        attributes: getter(Element.prototype, 'attributes'),
    };
    const { removeChild, insertBefore } = Node.prototype;
    const { getAttribute, setAttribute, removeAttribute } = Element.prototype;
    const createElement = Document.prototype.createElement;

    // The scheme as the browser will read it: it drops tabs and line breaks inside "java\tscript:".
    function scheme(address) {
        try {
            return new URL(address, location.href).protocol;
        } catch (error) {
            return '';
        }
    }

    function keeps(tag, name, value) {
        if (!ANY.has(name) && !(ATTRIBUTES.get(tag) || ANY).has(name)) return false;
        if (name === 'href') return LINK_SCHEMES.has(scheme(value));
        if (name === 'src') return IMAGE_SCHEMES.has(scheme(value)) || INLINE_IMAGE.test(value);
        if (name === 'target') return value === '_blank';
        return true;
    }

    function cleanAttributes(node, tag) {
        for (const { name, value } of Array.from(read.attributes.call(node))) {
            if (!keeps(tag, name, value)) {
                removeAttribute.call(node, name);
            } else if (name === 'class') {
                setAttribute.call(node, 'class', value.split(/\s+/).filter(word => CODE_CLASS.test(word)).join(' '));
            }
        }
        if (tag === 'a' && getAttribute.call(node, 'target')) setAttribute.call(node, 'rel', 'noopener noreferrer');
        // The only field kept is the box of a task list: it shows a state and takes no input.
        if (tag === 'input') setAttribute.call(node, 'disabled', '');
    }

    function clean(parent) {
        for (const node of Array.from(read.children.call(parent))) {
            const type = read.type.call(node);
            if (type === Node.TEXT_NODE) continue;
            const tag = type === Node.ELEMENT_NODE ? read.tag.call(node) : '';
            const field = tag === 'input' && getAttribute.call(node, 'type') !== 'checkbox';
            if (!tag || read.namespace.call(node) !== HTML || DROPPED.has(tag) || field) {
                removeChild.call(parent, node);
                continue;
            }
            clean(node);
            if (ALLOWED.has(tag)) {
                cleanAttributes(node, tag);
                continue;
            }
            for (const child of Array.from(read.children.call(node))) insertBefore.call(parent, child, node);
            removeChild.call(parent, node);
        }
    }

    window.sanitizeHtml = function (html) {
        const template = createElement.call(document, 'template');
        template.innerHTML = html == null ? '' : String(html);
        clean(template.content);
        return template.innerHTML;
    };
})();
