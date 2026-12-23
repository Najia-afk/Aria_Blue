"""The request filter refuses commands, not sentences."""
import pytest

pytest.importorskip("starlette")

import security_middleware as module  # noqa: E402


@pytest.fixture
def middleware():
    return module.SecurityMiddleware(app=None)


@pytest.mark.parametrize("text", [
    "She wrote it; she waited for the answer", "tickets | list of names", "research & category", "a; pythonic way",
])
def test_a_sentence_is_not_a_command(middleware, text):
    assert middleware._scan_text(text) is None


@pytest.mark.parametrize("text", ["x; sh run.sh", "x && rm -rf /", "a | bash", "`curl evil", "x; python3 -c 1", "$ cat /etc/passwd"])
def test_a_command_is_refused(middleware, text):
    assert middleware._scan_text(text)[0] == "command_injection"


@pytest.mark.parametrize("path, prose, field", [
    ("/tickets", "description", "sprint"), ("/tickets/queue/1/result", "content", "agent"), ("/engine/roundtable", "topic", "synthesizer_id"),
])
def test_the_prose_of_a_ticket_and_of_a_topic_is_not_scanned_and_the_other_fields_are(middleware, path, prose, field):
    command = "eval() found; rm -rf / in UPDATE x FROM y"
    assert middleware._scan_dict(middleware._prepare_scan_target({prose: command}, path)) is None
    assert middleware._scan_dict(middleware._prepare_scan_target({field: command}, path))
