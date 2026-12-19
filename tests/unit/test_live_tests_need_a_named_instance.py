"""U-10: a test reaches a live instance only when its address is named. Without ARIA_TEST_API_URL
(ARIA_TEST_WEB_URL for the dashboard) the live tests are skipped before a connection is opened.

The live test files are run by a child pytest whose sockets cannot connect: every attempt is written
down and refused, so no instance is reached whatever the code under test does."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

if os.path.exists("/.dockerenv"):
    # Inside a container of the stack the two services of that stack stay the default (tests/conftest.py).
    pytest.skip("on a host only: a container of the stack tests the services it runs beside", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
LIVE = ["tests/integration/test_health.py", "tests/test_websocket.py", "tests/test_health.py",
        "tests/test_web_routes.py"]
NAMED = "http://127.0.0.1:9"
REFUSE_CONNECTIONS = '''
import os
import socket


def _refused(sock, address, *rest):
    with open(os.environ["CONNECTIONS_FILE"], "a", encoding="utf-8") as tried:
        tried.write(f"{address[0]}:{address[1]}\\n")
    raise ConnectionRefusedError("this test opens no connection")


socket.socket.connect = _refused
socket.socket.connect_ex = _refused
'''


def _live_tests(folder, files, **named):
    """Run the live test files in a child pytest; return (its output, the addresses it tried to reach)."""
    (folder / "refuse_connections.py").write_text(REFUSE_CONNECTIONS, encoding="utf-8")
    tried = folder / "tried"
    kept = {name: value for name, value in os.environ.items()
            if not name.startswith("ARIA_TEST_") and name not in ("ARIA_WEB_URL", "ARIA_API_URL")}
    done = subprocess.run(
        [sys.executable, "-m", "pytest", *files, "-q", "-rs", "-p", "refuse_connections", "-p", "no:cacheprovider",
         "-o", "addopts="],
        cwd=ROOT, capture_output=True, encoding="utf-8", timeout=300,
        env={**kept, **named, "PYTHONPATH": str(folder), "CONNECTIONS_FILE": str(tried), "PYTHONDONTWRITEBYTECODE": "1"})
    return done.stdout + done.stderr, tried.read_text(encoding="utf-8").split() if tried.exists() else []


def test_without_a_named_instance_every_live_test_is_skipped_and_nothing_is_opened(tmp_path):
    output, tried = _live_tests(tmp_path, LIVE)
    counts = output.strip().splitlines()[-1]
    assert tried == [], f"a live test opened a connection although no instance was named: {tried}"
    assert " skipped" in counts and not any(word in counts for word in ("passed", "failed", "error")), output[-2000:]
    assert "ARIA_TEST_API_URL is not set" in output and "ARIA_TEST_WEB_URL is not set" in output


def test_a_named_instance_is_the_only_address_a_live_test_reaches(tmp_path):
    output, tried = _live_tests(tmp_path, LIVE[:1] + LIVE[2:], ARIA_TEST_API_URL=NAMED, ARIA_TEST_WEB_URL=NAMED)
    assert tried and set(tried) == {NAMED.removeprefix("http://")}, output[-2000:]


@pytest.mark.parametrize("name", ["tests/conftest.py", "tests/integration/conftest.py", "tests/e2e/conftest.py",
                                  "tests/e2e/test_chat_flow.py", "tests/test_websocket.py"])
def test_no_live_test_configuration_names_a_local_port_as_its_default(name):
    code = [line for line in (ROOT / name).read_text(encoding="utf-8").splitlines() if "getenv" in line or "environ" in line]
    assert code and not [line for line in code if "localhost" in line or "127.0.0.1" in line]
