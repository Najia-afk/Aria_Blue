"""Read-only memory-library page contracts with no live service access."""
import importlib.util
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest


@pytest.fixture
def web_app(monkeypatch):
    for name, value in {"SECRET_KEY": "controlled-library-session", "SERVICE_HOST": "localhost", "API_BASE_URL": "/api", "ARIA_API_KEY": "controlled-api-key"}.items():
        monkeypatch.setenv(name, value)
    root = Path(__file__).resolve().parents[1]
    specification = importlib.util.spec_from_file_location("aria_library_runtime", root / "src/web/app.py")
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    application = module.create_app()
    application.template_folder = str(root / "src/web/templates")
    application.config.update(TESTING=True)
    return application


def test_memory_library_is_read_only_and_linked_from_navigation(web_app):
    response = web_app.test_client().get("/memory-library")
    assert response.status_code == 200
    assert b'Memory Library' in response.data
    assert b'href="/memory-library"' in response.data
    assert b'/files/memories' in response.data
    assert b'content.textContent = artifact.content' in response.data
    assert b"method: 'POST'" not in response.data


def test_memory_library_inline_javascript_parses(web_app):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is required for JavaScript syntax validation")
    class Scripts(HTMLParser):
        def __init__(self):
            super().__init__()
            self.collecting = False
            self.parts = []
        def handle_starttag(self, tag, attrs):
            if tag == "script":
                self.collecting = "src" not in dict(attrs)
        def handle_endtag(self, tag):
            if tag == "script":
                self.collecting = False
        def handle_data(self, data):
            if self.collecting:
                self.parts.append(data)
    parser = Scripts()
    response = web_app.test_client().get("/memory-library")
    assert response.status_code == 200
    parser.feed(response.get_data(as_text=True))
    assert parser.parts
    result = subprocess.run([node, "--check"], input="\n".join(parser.parts), text=True, capture_output=True)
    assert result.returncode == 0, result.stderr