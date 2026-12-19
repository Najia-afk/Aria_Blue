"""C-3: the dashboard answers every page with the security headers and a content policy the page
passes as it is.

No live service, no browser: the pages are rendered by Flask's test client and their own script
and style tags are read against the policy they were answered with.
"""
import json
import re
from types import SimpleNamespace

import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
requests = pytest.importorskip("requests")

from tests.unit.test_soul_and_swarm_pages import dashboard  # noqa: E402, F401
from tests.unit.test_web_navigation import WEB, _web_module  # noqa: E402

LOADED = re.compile(r"""<(script|link)\b[^>]*?\b(?:src|href)=["'](https?://[^/"']+)""")
HEADERS = {"X-Frame-Options": "SAMEORIGIN", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin"}


def _policy(response):
    directives = (directive.split() for directive in response.headers["Content-Security-Policy"].split("; "))
    return {name: sources for name, *sources in directives}


def _page_paths(application):
    """One path for every rule of the dashboard but its proxy and its static files (the icon is one)."""
    for rule in application.url_map.iter_rules():
        if rule.endpoint not in ("static", "favicon_ico", "api_proxy"):
            yield rule.build({name: "x" for name in rule.arguments})[1]


def test_every_page_route_answers_with_the_headers_and_a_policy_it_passes(dashboard):
    paths = sorted(set(_page_paths(dashboard.client.application)))
    assert len(paths) >= 60
    for path in paths:
        response = dashboard.client.get(path)
        assert response.status_code in (200, 301), path
        assert {name: response.headers.get(name) for name in HEADERS} == HEADERS, path
        policy = _policy(response)
        assert policy["frame-ancestors"] == ["'self'"] and policy["object-src"] == ["'none'"], path
        assert policy["default-src"] == ["'self'"] and policy["base-uri"] == ["'self'"], path
        html = response.get_data(as_text=True)
        for tag, host in LOADED.findall(html):
            assert host in policy["script-src" if tag == "script" else "style-src"], (path, host)
        if "<script>" in html or "<style>" in html:
            assert "'unsafe-inline'" in policy["script-src"] and "'unsafe-inline'" in policy["style-src"], path


def test_the_policy_names_the_hosts_of_the_library_list_and_no_other(dashboard):
    remote = json.loads((WEB / "static/vendor/versions.json").read_text(encoding="utf-8"))["remote"]
    policy = _policy(dashboard.client.get("/"))
    for kind in ("script", "style", "font"):
        listed = {host for entry in remote for host in entry.get(kind, [])}
        assert listed and {source for source in policy[f"{kind}-src"] if "//" in source} == listed
    assert "'unsafe-eval'" not in policy["script-src"]


def test_the_chat_socket_is_allowed_on_the_host_the_page_was_asked_on(dashboard):
    asked = dashboard.client.get("/chat/", headers={"Host": "aria.local:5050"})
    assert _policy(asked)["connect-src"] == ["'self'", "ws://aria.local:*", "wss://aria.local:*"]
    sources = _web_module().socket_sources
    assert sources("[::1]:5000", "ws.example:8443") == [
        "ws://[::1]:*", "wss://[::1]:*", "ws://ws.example:8443", "wss://ws.example:8443"]
    assert sources("x; script-src *", "ws.example/path x") == []


def test_an_answer_of_the_api_keeps_its_own_headers_and_gets_the_missing_ones(dashboard, monkeypatch):
    plain = dashboard.client.get("/api/memories")
    assert {name: plain.headers.get(name) for name in HEADERS} == HEADERS
    assert "Content-Security-Policy" not in plain.headers
    own = {"Content-Type": "text/html", "X-Frame-Options": "DENY", "Content-Security-Policy": "default-src 'none'"}
    monkeypatch.setattr(requests, "request", lambda **_: SimpleNamespace(content=b"", status_code=200, headers=own))
    answer = dashboard.client.get("/api/docs")
    assert answer.headers["X-Frame-Options"] == "DENY" and answer.headers["X-Content-Type-Options"] == "nosniff"
    assert answer.headers["Content-Security-Policy"] == "default-src 'none'"
