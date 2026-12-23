"""S-287: the dashboard proxy chooses its keys from the path the API will receive."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote, urlsplit

import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
requests = pytest.importorskip("requests")

API_KEY, ADMIN_KEY = "controlled-api-key", "controlled-admin-key"
OWN = "http://localhost"   # where Flask's test client asks: the Host of every request is localhost


@pytest.fixture
def proxy(monkeypatch):
    """(test client, the requests the proxy sent upstream, as the HTTP client would send them)."""
    for name, value in {
        "SECRET_KEY": "controlled-proxy-session", "SERVICE_HOST": "localhost", "API_BASE_URL": "/api",
        "ARIA_API_KEY": API_KEY, "ARIA_ADMIN_KEY": ADMIN_KEY,
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("API_INTERNAL_URL", raising=False)
    root = Path(__file__).resolve().parents[2]
    specification = importlib.util.spec_from_file_location("aria_proxy_runtime", root / "src/web/app.py")
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    sent = []

    def record(method, url, params=None, headers=None, data=None, timeout=None):
        # What leaves the machine is the prepared request: the client rewrites the URL here.
        prepared = requests.Request(method, url, params=params, headers=headers).prepare()
        sent.append(SimpleNamespace(
            method=method, url=prepared.url, path=unquote(urlsplit(prepared.url).path),
            headers={k.lower(): v for k, v in (headers or {}).items()},
            data=data, timeout=timeout,
        ))
        return SimpleNamespace(content=b"{}", status_code=200, headers={"Content-Type": "application/json"})

    monkeypatch.setattr(module.http_requests, "request", record)
    application = module.create_app()
    application.config.update(TESTING=True)
    client = application.test_client()
    client.environ_base["HTTP_ORIGIN"] = OWN   # Z-28: a write is sent by a page of the dashboard
    return client, sent


CLIMBING = [
    ("GET", "/api/admin/../maintenance"),
    ("POST", "/api/admin/../maintenance"),
    ("GET", "/api/admin/%2e%2e/table-stats"),
    ("GET", "/api/admin/%252e%252e/table-stats"),
    ("GET", "/api/admin/./table-stats"),
    ("GET", "/api/admin//table-stats"),
    ("GET", "/api/admin/..%5Ctable-stats"),
    ("GET", "/api/admin/x/../../table-stats"),
    ("POST", "/api/goals/../maintenance"),
    ("DELETE", "/api/proposals/../model-usage/1"),
    ("POST", "/api/goalsx/../maintenance"),
]


@pytest.mark.parametrize("method,path", CLIMBING)
def test_a_climbing_path_never_reaches_another_route_with_an_elevated_key(proxy, method, path):
    client, sent = proxy
    response = client.open(path, method=method)
    if response.status_code == 400:
        assert sent == []
        return
    (request,) = sent
    # Forwarded: then it stayed under its first segment, or it carries no elevated key.
    first = path.split("/")[2]
    stayed = request.path.startswith(f"/{first}/")
    assert stayed or (request.headers.get("x-api-key") != ADMIN_KEY and "x-operator-key" not in request.headers)
    assert request.path not in ("/maintenance", "/table-stats", "/model-usage/1")


@pytest.mark.parametrize("method,path,api_key,operator_key", [
    ("POST", "/api/admin/services/aria-web/restart", ADMIN_KEY, None),
    ("GET", "/api/admin", API_KEY, None),
    ("POST", "/api/goals/goal-1", API_KEY, ADMIN_KEY),
    ("PATCH", "/api/goals/goal-1", API_KEY, ADMIN_KEY),
    ("POST", "/api/proposals/p-1/review", API_KEY, ADMIN_KEY),
    ("DELETE", "/api/directions/d-1", API_KEY, ADMIN_KEY),
    ("GET", "/api/goals", API_KEY, None),
    ("GET", "/api/goals/board", API_KEY, None),
    ("GET", "/api/memories", API_KEY, None),
    ("POST", "/api/memories", API_KEY, None),
    ("POST", "/api/goalsx", API_KEY, None),
])
def test_a_plain_path_is_forwarded_with_the_keys_it_had(proxy, method, path, api_key, operator_key):
    client, sent = proxy
    assert client.open(path, method=method).status_code == 200
    (request,) = sent
    assert request.url == "http://aria-api:8000" + path[len("/api"):]
    assert request.headers.get("x-api-key") == api_key
    assert request.headers.get("x-operator-key") == operator_key


@pytest.mark.parametrize("extra_byte", [0, 1])
def test_attachment_proxy_bounds_body_and_preserves_binary_upload(proxy, extra_byte):
    from aria_models.workspace import value

    client, sent = proxy
    policy = value("chat_attachments")
    body = b"x" * (policy["max_file_bytes"] + extra_byte)
    response = client.post("/api/engine/chat/sessions/session-1/attachments", data=body, headers={
        "Content-Type": "application/pdf", "X-Attachment-Name": "safe%20name.pdf",
    })
    if extra_byte:
        assert response.status_code == 413
        assert sent == []
    else:
        assert response.status_code == 200
        assert sent[0].data == body
        assert sent[0].headers["x-attachment-name"] == "safe%20name.pdf"
        assert sent[0].headers["content-type"] == "application/pdf"
        assert sent[0].timeout == policy["parse_timeout_seconds"] + 10


def test_the_query_and_a_trailing_slash_are_kept(proxy):
    client, sent = proxy
    client.get("/api/memories?limit=5&category=lesson")
    client.get("/api/goals/")
    client.get("/api/")
    assert [request.url for request in sent] == [
        "http://aria-api:8000/memories?limit=5&category=lesson",
        "http://aria-api:8000/goals/",
        "http://aria-api:8000/",
    ]


def test_a_segment_is_sent_as_one_segment_whatever_it_holds(proxy):
    client, sent = proxy
    client.get("/api/memories/a%3Ab%20c")
    client.get("/api/memories/%252e%252e")
    assert sent[0].path == "/memories/a:b c"
    assert sent[1].path == "/memories/%2e%2e"   # a literal name for the API, not a step up


def test_a_browser_cannot_send_the_operator_key_or_an_identity_header(proxy):
    client, sent = proxy
    client.get("/api/memories", headers={
        "X-Operator-Key": "typed-by-a-visitor", "X-Aria-Agent": "aria", "X-Aria-Caller-Session": "s-1",
        "X-Aria-Anything-New": "1", "X-Aria-Trace-Id": "trace-1", "X-Aria-Session-Id": "page-1", "X-Aria-Test": "1",
    })
    headers = sent[0].headers
    assert "x-operator-key" not in headers
    assert not {"x-aria-agent", "x-aria-caller-session", "x-aria-anything-new"} & set(headers)
    assert headers["x-aria-trace-id"] == "trace-1" and headers["x-aria-session-id"] == "page-1"
    assert headers["x-aria-test"] == "1"
    assert headers["x-aria-caller"] == "dashboard"   # 16-R: the proxy's own word, never the browser's


WRITES = ["POST", "PUT", "PATCH", "DELETE", "OPTIONS"]


@pytest.mark.parametrize("method", WRITES)
@pytest.mark.parametrize("headers", [
    {},
    {"Origin": "null"},
    {"Origin": "http://elsewhere.example"},
    {"Origin": "http://localhost:8080"},
    {"Origin": "http://localhost@elsewhere.example"},
    {"Origin": "http://[localhost"},
    {"Referer": "http://elsewhere.example/localhost"},
    {"Origin": "http://elsewhere.example", "Referer": OWN + "/memories"},
])
def test_a_write_that_no_page_of_the_dashboard_sent_is_refused_and_nothing_is_forwarded(proxy, method, headers):
    """Z-28. Without an Origin and a Referer too: a browser sends one with every write."""
    client, sent = proxy
    del client.environ_base["HTTP_ORIGIN"]
    assert client.open("/api/memories", method=method, headers=headers).status_code == 403
    assert sent == []


@pytest.mark.parametrize("host, headers", [
    ("localhost", {"Origin": OWN}),
    ("localhost", {"Origin": "https://LOCALHOST"}),          # TLS ends before the dashboard
    ("localhost", {"Referer": OWN + "/proposals?status=proposed"}),
    ("aria.local:5050", {"Origin": "http://aria.local:5050"}),
])
def test_a_write_from_a_page_of_the_dashboard_is_forwarded_and_a_read_needs_neither(proxy, host, headers):
    client, sent = proxy
    del client.environ_base["HTTP_ORIGIN"]
    assert client.post("/api/memories", headers={"Host": host, **headers}).status_code == 200
    assert client.get("/api/memories").status_code == 200
    assert [request.method for request in sent] == ["POST", "GET"]
