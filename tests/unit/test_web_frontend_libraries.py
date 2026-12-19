"""S-193: the dashboard's libraries are written once and pinned when they are files of the
repository; text of the API or a model is escaped or sanitised before it is rendered.

No browser, no network: the templates and the list are read. What sanitizeHtml() does to a piece
of markup needs a DOM and is not measured here.
"""
import hashlib
import json
import re
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[2] / "src" / "web"
PAGES = {page.name: page.read_text(encoding="utf-8") for page in sorted((WEB / "templates").rglob("*.html"))}
LIBRARIES = json.loads((WEB / "static" / "vendor" / "versions.json").read_text(encoding="utf-8"))
LOADED = re.compile(r"""<(script|link)\b[^>]*?\b(?:src|href)=["']([^"']+)""")
TAG = {"script": "script", "style": "link"}


def _addresses(kind):
    return [address for text in PAGES.values() for tag, address in LOADED.findall(text) if tag == TAG[kind]]


@pytest.mark.parametrize("kind", ["script", "style"])
def test_every_host_a_page_loads_from_is_listed_and_no_listed_host_is_unused(kind):
    loaded = {"/".join(address.split("/")[:3]) for address in _addresses(kind) if "//" in address}
    assert loaded == {host for entry in LIBRARIES["remote"] for host in entry.get(kind, [])}


@pytest.mark.parametrize("entry", LIBRARIES["vendored"], ids=lambda entry: entry["name"])
def test_a_vendored_library_is_the_file_and_the_version_the_list_names(entry):
    data = (WEB / "static" / entry["file"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == entry["sha256"]
    assert entry["version"].encode() in data and entry["licence"]


def test_a_library_of_the_repository_is_never_loaded_from_another_host():
    names = [Path(entry["file"]).name for entry in LIBRARIES["vendored"]]
    elsewhere = [a for a in _addresses("script") if any(n in a for n in names) and not a.startswith("/static/")]
    assert elsewhere == []


def test_markdown_passes_the_sanitiser_wherever_it_is_rendered():
    assert '<script src="/static/js/sanitize.js' in PAGES["base.html"]
    rendered = {name: text.count("marked.parse(") for name, text in PAGES.items() if "marked.parse(" in text}
    assert rendered and rendered == {name: PAGES[name].count("sanitizeHtml(marked.parse(") for name in rendered}


@pytest.mark.parametrize("page, fields", [
    ("memories.html", ["m.key", "m.category", "m.value", "m.updated_at"]),
    ("thoughts.html", ["t.category", "t.content", "t.timestamp"]),
    ("security.html", ["adv.url", "adv.advisory_id", "adv.name", "adv.version", "adv.severity", "adv.fixed_versions", "adv.where"]),
])
def test_a_field_of_the_api_is_escaped_before_it_is_rendered(page, fields):
    written = [e for e in re.findall(r"\$\{([^}]*)\}", PAGES[page]) if any(field in e for field in fields)]
    assert len(written) >= len(fields) and [e for e in written if not e.startswith("escapeHtml(")] == []
