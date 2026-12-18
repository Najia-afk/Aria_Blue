"""S-150: the Telegram webhook requires its secret; unused, the channel is not mounted.

Everything runs on a minimal FastAPI app that mounts only the Telegram routers.
The engine helpers and httpx are replaced in every test, so nothing here can
reach Telegram, the chat engine, a database or the live API.
"""
from __future__ import annotations

import ast
import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

import auth
from routers import telegram

MAIN = Path(telegram.__file__).resolve().parents[1] / "main.py"
HEADER = "X-Telegram-Bot-Api-Secret-Token"
SECRET = "webhook-secret-for-tests"
UPDATE = {
    "update_id": 1,
    "message": {"chat": {"id": 1001}, "from": {"id": 1001}, "text": "hello there"},
}


@pytest.fixture(autouse=True)
def engine(monkeypatch):
    """Every test starts configured (allowed user 1001) and cut off from Telegram and the engine."""
    fakes = SimpleNamespace(
        session=AsyncMock(return_value="session-1"),
        chat=AsyncMock(return_value="hello back"),
        reply=AsyncMock(),
        httpx=MagicMock(),
    )
    monkeypatch.setattr(telegram, "_get_or_create_session", fakes.session)
    monkeypatch.setattr(telegram, "_chat", fakes.chat)
    monkeypatch.setattr(telegram, "_send_reply", fakes.reply)
    monkeypatch.setattr(telegram, "httpx", fakes.httpx)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "bot-token-for-tests")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_ID", "1001")
    return fakes


def _client(router, dependencies=None) -> TestClient:
    app = FastAPI()
    app.include_router(router, dependencies=dependencies)
    return TestClient(app)


@pytest.fixture
def client():
    return _client(telegram.router)


def _post(client, presented=None):
    headers = {} if presented is None else {HEADER: presented}
    return client.post("/telegram/webhook", json=UPDATE, headers=headers)


def _assert_nothing_ran(engine):
    engine.session.assert_not_awaited()
    engine.chat.assert_not_awaited()
    engine.reply.assert_not_awaited()
    engine.httpx.AsyncClient.assert_not_called()


# ── The webhook secret ───────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "presented", [None, "", "anything", SECRET], ids=["absent", "empty", "anything", "plausible"],
)
def test_no_secret_configured_refuses_every_update(client, engine, monkeypatch, presented):
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "")

    response = _post(client, presented)

    assert response.status_code == 403
    assert response.json() == {"detail": "Invalid webhook secret"}
    _assert_nothing_ran(engine)


@pytest.mark.parametrize(
    "presented", [None, "", "wrong", SECRET + "x", SECRET[:-1]],
    ids=["absent", "empty", "wrong", "one-character-more", "one-character-less"],
)
def test_wrong_or_missing_secret_is_refused(client, engine, presented):
    response = _post(client, presented)

    assert response.status_code == 403
    assert response.json() == {"detail": "Invalid webhook secret"}
    _assert_nothing_ran(engine)


def test_right_secret_and_allowed_sender_reaches_the_engine(client, engine):
    response = _post(client, SECRET)

    assert response.status_code == 200 and response.json() == {"ok": True}
    engine.chat.assert_awaited_once_with("session-1", "hello there")
    engine.reply.assert_awaited_once_with("1001", "hello back")


# ── The sender check and the log ─────────────────────────────────────────────

@pytest.mark.parametrize("allowed_user", ["2002", ""], ids=["someone-else", "nobody-configured"])
def test_right_secret_is_not_enough_without_the_allowed_sender(client, engine, monkeypatch, allowed_user):
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_ID", allowed_user)

    response = _post(client, SECRET)

    assert response.status_code == 200  # Telegram gets its 200 and does not retry
    _assert_nothing_ran(engine)


def test_message_text_and_sender_id_are_not_logged(client, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)

    _post(client, SECRET)
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_ID", "2002")
    _post(client, SECRET)

    logged = "\n".join(caplog.messages)
    assert "Telegram incoming: 11 characters" in logged
    assert "Blocked Telegram message" in logged
    assert "hello there" not in logged and "1001" not in logged


# ── Mounted only when configured; operator routes behind the admin key ───────

@pytest.mark.parametrize("token, secret, enabled", [
    ("bot-token-for-tests", SECRET, True),
    ("bot-token-for-tests", "", False),
    ("", SECRET, False),
    (None, None, False),
    ("bot-token-for-tests", "   ", False),
], ids=["both", "token-only", "secret-only", "neither", "secret-of-spaces"])
def test_channel_is_enabled_only_with_token_and_secret(monkeypatch, token, secret, enabled):
    for name, value in (("TELEGRAM_BOT_TOKEN", token), ("TELEGRAM_WEBHOOK_SECRET", secret)):
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)

    assert telegram.telegram_enabled() is enabled


def _routes(router) -> set[tuple[str, str]]:
    return {(method, route.path) for route in router.routes for method in route.methods}


def test_operator_routes_are_separate_and_refused_without_the_admin_key(engine, monkeypatch):
    assert _routes(telegram.router) == {("POST", "/telegram/webhook")}
    assert _routes(telegram.admin_router) == {
        ("POST", "/telegram/register-webhook"),
        ("GET", "/telegram/webhook-info"),
        ("DELETE", "/telegram/webhook"),
    }

    monkeypatch.setattr(auth, "ARIA_API_KEY", "api-key-for-tests")
    monkeypatch.setattr(auth, "ARIA_ADMIN_KEY", "admin-key-for-tests")
    http = _client(telegram.admin_router, dependencies=[Depends(auth.require_admin_key)])
    for headers in ({}, {"X-API-Key": "api-key-for-tests"}):  # the standard key is not enough
        answers = [
            http.post("/telegram/register-webhook", params={"url": "https://bot.example"}, headers=headers),
            http.get("/telegram/webhook-info", headers=headers),
            http.delete("/telegram/webhook", headers=headers),
        ]
        assert [answer.status_code for answer in answers] == [403, 403, 403]
    engine.httpx.AsyncClient.assert_not_called()

    # The admin key is what opens them: the same request then reaches the (replaced) Telegram client.
    telegram_client = engine.httpx.AsyncClient.return_value.__aenter__.return_value
    telegram_client.get.return_value = MagicMock(**{"json.return_value": {"ok": True}})
    answer = http.get("/telegram/webhook-info", headers={"X-API-Key": "admin-key-for-tests"})
    assert answer.status_code == 200 and answer.json() == {"ok": True}


def test_a_webhook_is_never_registered_without_the_secret(engine, monkeypatch):
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "")

    response = _client(telegram.admin_router).post(
        "/telegram/register-webhook", params={"url": "https://bot.example"},
    )

    assert response.status_code == 503
    assert "TELEGRAM_WEBHOOK_SECRET" in response.json()["detail"]
    engine.httpx.AsyncClient.assert_not_called()


def test_main_mounts_telegram_only_when_enabled():
    module = ast.parse(MAIN.read_text(encoding="utf-8"))
    switch = next(
        node for node in module.body
        if isinstance(node, ast.If) and ast.unparse(node.test) == "telegram_enabled()"
    )
    mounts = [
        node for node in ast.walk(module)
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "include_router"
        and node.args and getattr(node.args[0], "id", "").startswith("telegram_")
    ]
    when_enabled, otherwise = ([ast.unparse(line) for line in branch] for branch in (switch.body, switch.orelse))

    assert mounts == [switch.body[0].value, switch.body[1].value]
    assert when_enabled == [
        "app.include_router(telegram_router)",
        "app.include_router(telegram_admin_router, dependencies=_admin_deps)",
        "_logger.warning('Telegram webhook mounted: bot token and webhook secret are set')",
    ]
    # A deploy is checked by looking for this line in the start-up log.
    assert otherwise == [
        "_logger.warning('Telegram webhook NOT mounted: TELEGRAM_BOT_TOKEN and TELEGRAM_WEBHOOK_SECRET "
        "must both be set; /api/telegram/* answers 404')",
    ]
