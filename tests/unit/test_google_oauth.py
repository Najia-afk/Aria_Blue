from src.web.app import google_oauth_settings, google_oauth_enabled, create_app


def test_google_oauth_is_disabled_by_default(monkeypatch):
    monkeypatch.delenv("GOOGLE_OAUTH_ENABLED", raising=False)
    assert google_oauth_enabled() is False


def test_google_oauth_allowed_emails_are_normalized(monkeypatch):
    monkeypatch.setenv("GOOGLE_OAUTH_ALLOWED_EMAILS", " Owner@Example.com,second@example.com ")
    settings = google_oauth_settings()
    assert settings["allowed_emails"] == {"owner@example.com", "second@example.com"}


def test_google_login_redirect_requires_config(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "test-secret")
    monkeypatch.setenv("SERVICE_HOST", "localhost")
    monkeypatch.setenv("API_BASE_URL", "/api")
    monkeypatch.setenv("GOOGLE_OAUTH_ENABLED", "true")
    monkeypatch.delenv("GOOGLE_OAUTH_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_OAUTH_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("GOOGLE_OAUTH_ALLOWED_EMAILS", raising=False)

    app = create_app()
    app.config.update(TESTING=True)
    response = app.test_client().get("/", follow_redirects=False)
    assert response.status_code == 503
