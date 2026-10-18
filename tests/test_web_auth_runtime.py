"""Offline operator authentication contracts for the dashboard proxy."""
import importlib.util
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


@pytest.fixture
def app(monkeypatch):
    for name, value in {"SECRET_KEY": "controlled-session-secret", "SERVICE_HOST": "localhost", "API_BASE_URL": "/api", "ARIA_API_KEY": "controlled-standard-key", "ARIA_ADMIN_KEY": "controlled-operator-key"}.items():
        monkeypatch.setenv(name, value)
    path = Path(__file__).resolve().parents[1] / "src/web/app.py"
    specification = importlib.util.spec_from_file_location("aria_web_auth_runtime", path)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    application = module.create_app()
    application.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    return application


def test_anonymous_dashboard_redirects_to_login(app):
    response = app.test_client().get("/embedding-explorer")
    assert response.status_code == 302
    assert "/login" in response.location


def test_anonymous_proxy_does_not_inject_credentials(app):
    with patch("requests.request") as upstream:
        response = app.test_client().get("/api/memories/semantic/stats")
    assert response.status_code == 401
    upstream.assert_not_called()


def test_operator_login_allows_proxy_and_logout_revokes_session(app):
    client = app.test_client()
    assert client.post("/login", data={"operator_key": "wrong"}).status_code == 401
    response = client.post("/login", data={"operator_key": "controlled-operator-key", "next": "https://untrusted.invalid/"})
    assert response.status_code == 302
    assert response.location == "/"
    assert b'action="/logout"' in client.get("/embedding-explorer").data
    upstream_response = MagicMock(content=b'{"ok":true}', status_code=200, headers={"Content-Type": "application/json"})
    with patch("requests.request", return_value=upstream_response) as upstream:
        assert client.get("/api/memories/semantic/stats").status_code == 200
    assert upstream.call_args.kwargs["headers"]["X-API-Key"] == "controlled-standard-key"
    assert client.get("/auth/check").status_code == 200
    assert client.post("/logout").status_code == 302
    assert client.get("/auth/check").status_code == 401


def test_forward_auth_accepts_explicit_api_key_but_not_spoofed_headers(app):
    client = app.test_client()
    assert client.get("/auth/check", headers={"X-Forwarded-User": "operator"}).status_code == 401
    assert client.get("/auth/check", headers={"X-API-Key": "controlled-standard-key"}).status_code == 200


def test_authenticated_https_proxy_preserves_same_origin_writes(app):
    client = app.test_client()
    client.post("/login", data={"operator_key": "controlled-operator-key"})
    upstream_response = MagicMock(content=b'{}', status_code=200, headers={"Content-Type": "application/json"})
    with patch("requests.request", return_value=upstream_response):
        response = client.post("/api/controlled", json={}, headers={"Origin": "https://localhost", "X-Forwarded-Proto": "https"})
    assert response.status_code == 200


def test_login_requires_csrf(app):
    app.config["WTF_CSRF_ENABLED"] = True
    assert app.test_client().post("/login", data={"operator_key": "controlled-operator-key"}).status_code == 400


def test_operator_login_page_is_public_but_does_not_expose_api_keys(app):
    response = app.test_client().get("/login")
    assert response.status_code == 200
    assert b"controlled-standard-key" not in response.data
    assert b"controlled-operator-key" not in response.data


def test_traefik_routes_preserve_operator_boundary():
    import yaml

    root = Path(__file__).resolve().parents[1]
    config = yaml.safe_load((root / "stacks/brain/traefik-dynamic.template.yaml").read_text())
    routers = config["http"]["routers"]
    for name in ("api-http", "api"):
        assert routers[name]["service"] == "portal"
        assert "api-auth-inject" not in routers[name].get("middlewares", [])
        assert "api-strip" not in routers[name].get("middlewares", [])
    for name in ("ws-http", "ws", "traefik-api-http", "traefik-api"):
        assert "operator-session" in routers[name]["middlewares"]
    assert config["http"]["middlewares"]["operator-session"]["forwardAuth"]["address"].endswith("/auth/check")