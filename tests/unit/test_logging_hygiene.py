"""S-246: a key in the query string of a URL never reaches a log line, and the access line is quiet."""
from __future__ import annotations

import logging

import pytest

import access_log
from aria_mind.logging_config import (
    CredentialRedactingFilter,
    CredentialRedactingFormatter,
    redact_server_loggers,
)

SOCKET_URL = "/ws/chat/0b1c?api_key=not-a-real-key&trace_id=t-1"


def _record(name: str, message: str, *args) -> logging.LogRecord:
    return logging.LogRecord(name, logging.INFO, __file__, 1, message, args, None)


def test_the_formatter_takes_the_key_out_of_a_logged_url():
    rendered = CredentialRedactingFormatter("%(message)s").format(
        _record("aria.api", "connect %s", f"ws://aria-api:8000{SOCKET_URL}"),
    )
    assert "not-a-real-key" not in rendered
    assert rendered == "connect ws://aria-api:8000/ws/chat/0b1c?api_key=[REDACTED]&trace_id=t-1"


def test_the_filter_redacts_the_servers_socket_line_and_keeps_the_shape_of_its_arguments():
    record = _record("uvicorn.error", '%s - "WebSocket %s" [accepted]', "172.18.0.9:51234", SOCKET_URL)
    assert CredentialRedactingFilter().filter(record) is True
    assert len(record.args) == 2  # the server's access formatter unpacks them
    assert record.getMessage() == '172.18.0.9:51234 - "WebSocket /ws/chat/0b1c?api_key=[REDACTED]&trace_id=t-1" [accepted]'


def test_the_servers_loggers_get_the_filter_once():
    server = logging.getLogger("uvicorn.error")
    before = list(server.filters)
    try:
        redact_server_loggers()
        redact_server_loggers()
        assert sum(isinstance(f, CredentialRedactingFilter) for f in server.filters) == 1
    finally:
        server.filters[:] = before


@pytest.mark.parametrize("status, elapsed_ms, level", [
    (200, 12.0, logging.DEBUG),
    (200, access_log.SLOW_MS + 1, logging.INFO),
    (401, 3.0, logging.INFO),
    (503, 3.0, logging.WARNING),
])
def test_only_a_refusal_a_slow_request_or_an_error_is_louder_than_debug(status, elapsed_ms, level):
    assert access_log.level_of(status, elapsed_ms) == level


def test_the_access_line_is_method_path_status_and_duration(caplog):
    with caplog.at_level(logging.DEBUG, logger="aria.access"):
        access_log.log_request("POST", "/memories/search-by-vector", 401, 3.21)
    assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
        (logging.INFO, "POST /memories/search-by-vector 401 3.2ms"),
    ]
