"""The Settings page: values over aria_models/settings.yaml, kept in the database, written for Docker by the host script."""
import importlib.util
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aria_models import settings as catalog

ROOT = Path(__file__).resolve().parents[2]
OWNER = {"X-Operator-Key": "the-admin-key"}


def _script():
    spec = importlib.util.spec_from_file_location("aria_settings_script", ROOT / "scripts/aria_settings.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def client(monkeypatch):
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@127.0.0.1:1/test")
    from deps import get_db
    from routers import settings

    class Database:
        row = None

        async def get(self, _model, _key, **_):
            return self.row

        def add(self, row):
            self.row = row

        async def commit(self):
            pass

    database = Database()
    monkeypatch.setitem(settings.only_the_owner.__globals__, "is_operator_request",
                        lambda request: request.headers.get("X-Operator-Key") == "the-admin-key")
    app = FastAPI()
    app.include_router(settings.router)
    app.dependency_overrides[get_db] = lambda: database
    return TestClient(app)


def _item(answer, name):
    return next(item for group in answer.json()["groups"] for item in group["items"] if item["name"] == name)


def test_every_default_is_the_one_of_the_compose_file_and_no_secret_is_a_setting():
    compose = (ROOT / "stacks/brain/docker-compose.yml").read_text(encoding="utf-8")
    for name, item in catalog.items().items():
        assert isinstance(item["default"], str) and catalog.problem(name, item["default"]) == "", name
        assert not re.search(r"KEY|TOKEN|SECRET|PASSWORD", name.replace("_KEEP_", "")), name
        found = set(re.findall(r"(?<!\$)\$\{%s:-([^}]*)\}" % name, compose))
        assert found == (set() if item.get("read_by") == "host" else {item["default"]}), name
    assert catalog.same_port_twice({}) == ""


@pytest.mark.parametrize("name, good, bad", [
    ("ARIA_WEB_PORT", "5055", ["0", "70000", "80a", "٥٠٥٠"]),
    ("ARIA_API_MEM_LIMIT", "2g", ["2", "2 g", "0m", "2g\nX=1"]),
    ("ARIA_DEFERRED_WINDOW_DAYS", "14", ["0", "1.5", "-1", "many"]),
    ("ARIA_DEFERRED_LOADING", "always", ["yes", "1"]),
    ("ARIA_BACKGROUND_DELEGATION_ENABLED", "false", ["no", "0"]),
    ("API_MEMORY_GUARD", "exit", ["never"]),
    ("MLX_URL", "http://192.0.2.7:8080", ["file:///etc/passwd", "http://x y"]),
    ("TAILNET_NAME", "my-net.ts.net", ["a\nDB_PASSWORD=x", "${DB_PASSWORD}", "a'b", "a # b", "a\n"]),
])
def test_a_value_has_to_fit_its_kind(name, good, bad):
    assert catalog.problem(name, good) == ""
    assert [value for value in bad if not catalog.problem(name, value)] == []


def test_only_the_owner_reads_and_changes_them(client):
    assert client.get("/settings").status_code == 403
    assert client.put("/settings", json={"values": {}}, headers={"X-Operator-Key": "guessed"}).status_code == 403
    assert client.post("/settings/applied", json={"values": {}}).status_code == 403


def test_a_change_waits_until_the_script_applied_it_and_null_takes_it_back(client):
    assert client.get("/settings", headers=OWNER).json()["imported"] is False
    client.post("/settings/applied", json={"values": {}}, headers=OWNER)
    saved = client.put("/settings", json={"values": {"ARIA_API_MEM_LIMIT": "2g", "ARIA_WEB_PORT": "5050"}}, headers=OWNER)
    assert saved.json()["waiting"] == 1 and _item(saved, "ARIA_API_MEM_LIMIT")["waiting"] is True
    assert _item(saved, "ARIA_WEB_PORT")["changed"] is False  # said as the default: not kept
    applied = client.post("/settings/applied", json={"values": {"ARIA_API_MEM_LIMIT": "2g"}}, headers=OWNER)
    assert applied.json()["waiting"] == 0 and _item(applied, "ARIA_API_MEM_LIMIT")["value"] == "2g"
    back = client.put("/settings", json={"values": {"ARIA_API_MEM_LIMIT": None}}, headers=OWNER)
    assert back.json()["waiting"] == 1 and _item(back, "ARIA_API_MEM_LIMIT")["value"] == "1536m"


@pytest.mark.parametrize("values", [{"DB_PASSWORD": "x"}, {"ARIA_WEB_PORT": "8000"}, {"ARIA_API_MEM_LIMIT": "2g", "ARIA_WEB_PORT": "x"}])
def test_one_bad_value_changes_nothing(client, values):
    assert client.put("/settings", json={"values": values}, headers=OWNER).status_code == 422
    assert _item(client.get("/settings", headers=OWNER), "ARIA_API_MEM_LIMIT")["changed"] is False


ENV = """# mine
DB_PASSWORD='se cret#1'
TRAEFIK_HTTP_PORT=8088
CORS_ALLOWED_ORIGINS=http://localhost:${TRAEFIK_HTTP_PORT}
ARIA_API_MEM_LIMIT=1536m
ARIA_WEB_PORT=5060
"""


@pytest.fixture
def host(client, tmp_path, monkeypatch):
    script = _script()
    env = tmp_path / ".env"
    env.write_text(ENV, encoding="utf-8")

    def ask(_args, method, path, body=None):
        answer = client.request(method, path, json=body, headers=OWNER)
        if answer.status_code != 200:
            raise script.Stop(answer.json()["detail"])
        return answer.json()

    calls, state = [], {"hash": lambda: str(hash(env.read_text(encoding="utf-8"))), "fail": False}

    def compose(*words):
        calls.append(words)
        if words[0] == "config":
            return f"aria-web {state['hash']()}\naria-db {state['hash']()}\naria-api same\n"
        if words[0] == "ps":
            return "aria-web\naria-db\naria-api\n"
        if state["fail"]:
            raise script.Stop("no")
        return ""

    monkeypatch.setattr(script, "ask", ask)
    monkeypatch.setattr(script, "compose", compose)
    monkeypatch.setattr(script.time, "sleep", lambda _s: None)
    return SimpleNamespace(run=lambda command: script.main([command, "--env-file", str(env)]), env=env, calls=calls, state=state, script=script)


def test_import_hands_over_what_differs_and_docker_reads_the_same_values(host, client):
    assert host.run("apply") == 1 and host.env.read_text(encoding="utf-8") == ENV
    assert host.run("import") == 0
    assert host.env.read_text(encoding="utf-8") == (
        "# mine\nDB_PASSWORD='se cret#1'\n\n" + host.script.HEAD +
        "\nTRAEFIK_HTTP_PORT=8088\nARIA_WEB_PORT=5060\nCORS_ALLOWED_ORIGINS=http://localhost:8088\n")
    assert client.get("/settings", headers=OWNER).json()["waiting"] == 0
    assert host.calls == [] and host.run("import") == 1


def test_apply_writes_the_block_and_recreates_what_changed_but_never_the_database(host, client, capsys):
    host.run("import")
    client.put("/settings", json={"values": {"ARIA_WEB_PORT": None, "ARIA_WEB_MEM_LIMIT": "512m"}}, headers=OWNER)
    assert host.run("show") == 0 and "ARIA_WEB_PORT=5060" in host.env.read_text(encoding="utf-8")
    assert host.run("apply") == 0
    text = host.env.read_text(encoding="utf-8")
    assert "ARIA_WEB_PORT" not in text and text.count("ARIA_WEB_MEM_LIMIT=512m") == 1 and text.count(host.script.HEAD) == 1
    assert [words[-1] for words in host.calls if words[0] == "up"] == ["aria-web"]
    said = capsys.readouterr().out
    assert "aria-db keeps its old setting" in said and "se cret" not in said
    assert client.get("/settings", headers=OWNER).json()["waiting"] == 0


def test_a_failed_start_puts_the_old_file_back(host, client):
    host.run("import")
    before = host.env.read_text(encoding="utf-8")
    client.put("/settings", json={"values": {"ARIA_WEB_PORT": "5070"}}, headers=OWNER)
    host.state["fail"] = True
    assert host.run("apply") == 1 and host.env.read_text(encoding="utf-8") == before
    assert client.get("/settings", headers=OWNER).json()["waiting"] == 1


def test_a_line_that_leans_on_a_setting_stops_the_import(host):
    host.env.write_text(ENV + "MY_LINK=http://x:${ARIA_WEB_PORT}\n", encoding="utf-8")
    assert host.run("import") == 1 and "MY_LINK" in host.env.read_text(encoding="utf-8")
