"""The installer: what it proposes for a computer, and what it writes into the settings file."""
import json
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "stacks" / "brain" / ".env.example"
if not EXAMPLE.is_file():
    pytest.skip("stacks/brain/.env.example is not in this tree", allow_module_level=True)

from aria_models import modules as parts  # noqa: E402
from scripts import aria_doctor, aria_install  # noqa: E402
import aria_setup_page  # noqa: E402  (scripts/ is on the path once aria_install is imported)
import own_server  # noqa: E402

PC = {"os": "windows", "arch": "AMD64", "docker_ram_gb": 31, "disk_gb": 140, "busy_ports": [],
      "gpu": {"name": "RTX", "vram_gb": 12, "driver": 610}}
SETUPS = yaml.safe_load((ROOT / "aria_models/models.yaml").read_text(encoding="utf-8"))["setups"]


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setattr(aria_install, "ROOT", tmp_path)
    monkeypatch.setattr(aria_install, "load", lambda name: yaml.safe_load((ROOT / "aria_models" / name).read_text(encoding="utf-8")))
    monkeypatch.delenv("OPEN_ROUTER_KEY", raising=False)
    monkeypatch.delenv("OWN_MODEL_API_KEY", raising=False)
    env_file = tmp_path / ".env"

    def install(*words, facts=PC):
        code = aria_install.main(["--facts", json.dumps(facts), "--env-file", str(env_file), "--example", str(EXAMPLE), "--yes", *words])
        env = aria_doctor.read_env(env_file.read_text(encoding="utf-8")) if env_file.exists() else {}
        assert all(len(values) == 1 for values in env.values())
        return code, {name: values[0] for name, values in env.items()}

    install.env_file = env_file
    return install


@pytest.mark.parametrize("facts, setup", [
    (PC, "strata"),
    ({**PC, "gpu": None}, "openrouter-ollama"),
    ({**PC, "gpu": {**PC["gpu"], "vram_gb": 8}}, "openrouter-ollama"),
    ({**PC, "docker_ram_gb": 16}, "openrouter-ollama"),
    ({**PC, "gpu": {**PC["gpu"], "driver": 551}}, "openrouter-ollama"),
    ({"os": "darwin", "arch": "arm64"}, "openrouter-mlx"),
    ({"os": "darwin", "arch": "x86_64"}, "openrouter-ollama"),
])
def test_the_proposal_fits_the_computer(facts, setup):
    assert aria_install.recommended(SETUPS, facts) == setup


def test_a_new_installation_has_its_secrets_its_containers_and_no_role_play(run):
    code, env = run()
    assert code == 0 and env["ARIA_MODEL_SETUP"] == "strata" and env["COMPOSE_PROFILES"] == "strata,local-models"
    assert env["OLLAMA_API_BASE"] == "http://aria-ollama:11434"
    assert len(env["DB_PASSWORD"]) > 30 and len(env["STRATA_API_KEY"]) > 30 and env["OPEN_ROUTER_KEY"] == ""
    assert "rpg" not in env["ARIA_MODULES"].split(",") and env["CRON_JOBS_START_DISABLED"] == ""


def test_a_busy_port_moves_and_two_never_meet(run):
    _, env = run(facts={**PC, "busy_ports": [8000, 8081, 8082, 8083]})
    assert env["ARIA_API_PORT"] == "8001" and (env["TRAEFIK_DASH_PORT"], env["STRATA_PORT"]) == ("8084", "8085")


def test_running_it_again_keeps_secrets_and_ports_and_changes_the_choice(run):
    _, before = run()
    _, after = run("--setup", "openrouter-ollama", "--modules", "rpg,monitoring", facts={**PC, "busy_ports": [8000, 5050]})
    changed = {name for name in after if after[name] != before.get(name)}
    assert changed == {"ARIA_MODEL_SETUP", "ARIA_MODULES", "COMPOSE_PROFILES"}
    assert after["COMPOSE_PROFILES"] == "local-models,monitoring"


def test_an_installation_from_before_keeps_its_models_and_every_part_unasked(run):
    run.env_file.write_text("DB_PASSWORD=old\nOPEN_ROUTER_KEY=sk-or-v1-abc\n", encoding="utf-8")
    _, env = run()
    assert env["ARIA_MODEL_SETUP"] == "openrouter-mlx" and env["COMPOSE_PROFILES"] == ""
    assert {"rpg", "publishing", "market", "images"} == set(env["ARIA_MODULES"].split(",")) and env["DB_PASSWORD"] == "old"


def test_an_old_database_without_its_settings_stops_the_installer(run, capsys):
    code, env = run(facts={**PC, "old_database": True})
    assert code == 3 and env == {} and "Nothing was written" in capsys.readouterr().err


def test_the_key_is_written_and_never_printed(run, monkeypatch, capsys):
    monkeypatch.setenv("OPEN_ROUTER_KEY", "sk-or-v1-typed")
    _, env = run()
    said = capsys.readouterr()
    assert env["OPEN_ROUTER_KEY"] == "sk-or-v1-typed" and "sk-or-v1-typed" not in said.out + said.err


def test_an_old_settings_file_gets_the_key_a_new_choice_needs_and_a_doubled_line_has_one_answer(run):
    run.env_file.write_text("ARIA_MODEL_SETUP=openrouter-mlx\nDB_PASSWORD=old\nARIA_MODEL_SETUP=openrouter-ollama\n", encoding="utf-8")
    _, env = run("--setup", "openrouter-strata")
    assert env["ARIA_MODEL_SETUP"] == "openrouter-strata" and len(env["STRATA_API_KEY"]) > 30 and env["DB_PASSWORD"] == "old"


def test_she_looks_at_pictures_when_the_owner_says_so_and_a_choice_by_hand_stays(run, capsys):
    assert run()[1]["STRATA_VISION"] == "off" and "cannot look" in capsys.readouterr().out
    assert run("--pictures", "on")[1]["STRATA_VISION"] == "on" and "she can look" in capsys.readouterr().out
    run.env_file.write_text(run.env_file.read_text(encoding="utf-8").replace("STRATA_VISION=on", "STRATA_VISION=gpu"), encoding="utf-8")
    assert run()[1]["STRATA_VISION"] == "gpu" and run("--pictures", "on")[1]["STRATA_VISION"] == "gpu"
    assert run("--pictures", "off")[1]["STRATA_VISION"] == "off"
    env = run("--setup", "own-server", "--server", "http://one:1/v1", "--server-model", "m", "--pictures", "on")[1]
    assert env["OWN_MODEL_VISION"] == "on" and env["STRATA_VISION"] == "off"


def test_the_model_that_draws_brings_its_tool_and_its_key_and_goes_again(run, capsys):
    _, env = run("--modules", "image_server")
    assert "it takes 34 GB of memory, Docker has 31" in capsys.readouterr().out
    assert set(env["ARIA_MODULES"].split(",")) == {"images", "image_server"} and "images" in env["COMPOSE_PROFILES"].split(",")
    assert env["ARIA_IMAGE_MODEL"] == "home_image" and len(env["IMAGES_API_KEY"]) > 30
    _, env = run("--modules", "images")
    assert env["ARIA_IMAGE_MODEL"] == "" and "images" not in env["COMPOSE_PROFILES"].split(",")


@pytest.mark.parametrize("typed, written", [("plain-key", "plain-key"), ("a$b#c", "'a$b#c'"), ("it's", "it's")])
def test_a_value_is_written_so_that_compose_reads_the_same(typed, written):
    assert aria_install.literal("X", typed) == written
    assert aria_doctor.read_env(f"X={written}")["X"] == [typed]


@pytest.mark.parametrize("typed", ["a\nDB_PASSWORD=x", "it's $5"])
def test_a_value_that_would_become_another_setting_is_refused(typed):
    with pytest.raises(aria_install.CannotInstall):
        aria_install.literal("X", typed)


# ── A model server of the owner ──────────────────────────────────────────────

@pytest.fixture
def model_server(monkeypatch):
    """A server that speaks the OpenAI protocol, wants the key "k" and calls tools unless told otherwise."""
    says = {"tools": True, "seen": []}

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, body):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            says["seen"].append(self.headers.get("Authorization"))
            if self.headers.get("Authorization") != "Bearer k":
                return self.reply(401, {})
            return self.reply(200, {"data": [{"id": "org/big-model", "max_model_len": 98304}, {"id": "text-embedding-x"}]})

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.reply(200, {"choices": [{"message": {"tool_calls": [{"id": "1"}]} if says["tools"] else {"content": "noon"}}]})

        def log_message(self, *_):
            pass

    monkeypatch.setattr(own_server, "HERE", "127.0.0.1")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    says["base"] = f"http://127.0.0.1:{server.server_port}/v1"
    yield says
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("typed, used", [
    ("localhost:1234", "http://host.docker.internal:1234/v1"),
    ("http://127.0.0.1:8080/v1/", "http://host.docker.internal:8080/v1"),
    ("http://192.168.1.50:1234", "http://192.168.1.50:1234/v1"),
    ("https://models.example.org/api/v1/chat/completions", "https://models.example.org/api/v1"),
    ("", ""),
])
def test_an_address_is_one_a_container_can_use(typed, used):
    assert own_server.address(typed) == used


def test_a_server_of_ones_own_needs_an_address_and_the_only_model_it_has_is_taken(run, model_server, monkeypatch, capsys):
    assert run("--setup", "own-server")[0] == 3 and not run.env_file.exists()
    assert run("--setup", "own-server", "--server", model_server["base"])[0] == 3
    assert "asks for a key" in capsys.readouterr().err
    monkeypatch.setenv("OWN_MODEL_API_KEY", "k")
    code, env = run("--setup", "own-server", "--server", model_server["base"])
    assert code == 0 and env["COMPOSE_PROFILES"] == "local-models"
    assert (env["OWN_MODEL_NAME"], env["OWN_MODEL_CONTEXT"], env["OWN_MODEL_API_KEY"]) == ("org/big-model", "98304", "k")


def test_the_key_of_one_server_is_not_kept_for_another(run, monkeypatch):
    monkeypatch.setenv("OWN_MODEL_API_KEY", "k")
    run("--setup", "own-server", "--server", "http://one:1/v1", "--server-model", "m")
    monkeypatch.delenv("OWN_MODEL_API_KEY")
    assert run("--modules", "")[1]["OWN_MODEL_API_KEY"] == "k"
    assert run("--server", "http://two:1/v1", "--server-model", "m")[1]["OWN_MODEL_API_KEY"] == own_server.NO_KEY


def test_a_model_that_ignores_its_tools_is_told_apart(model_server):
    assert own_server.try_out(model_server["base"], "org/big-model", "k")["ok"] is True
    model_server["tools"] = False
    assert own_server.try_out(model_server["base"], "org/big-model", "k")["ok"] is False


# ── The page ─────────────────────────────────────────────────────────────────

@pytest.fixture
def page(run, tmp_path):
    """page(facts) -> ask(path, body, token): the page of an installer that waits for the owner."""
    waiting = []

    def open_page(facts=PC):
        import argparse
        seen = aria_install.look(argparse.Namespace(facts=json.dumps(facts), env_file=run.env_file, example=EXAMPLE))
        with ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as free:
            port = free.server_port
        done = {}
        thread = threading.Thread(target=lambda: done.update(code=aria_setup_page.serve(seen, port, "secret", "127.0.0.1")), daemon=True)
        thread.start()

        def ask(path, body=None, token="secret"):
            request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=None if body is None else json.dumps(body).encode(),
                                             headers={"X-Setup-Token": token})
            for _ in range(50):
                try:
                    with urllib.request.urlopen(request, timeout=10) as answer:
                        return answer.status, answer.read().decode()
                except urllib.error.HTTPError as exc:
                    return exc.code, exc.read().decode()
                except urllib.error.URLError:
                    time.sleep(0.05)
            raise AssertionError("the page did not start")

        ask.code = lambda: (thread.join(5), done.get("code"))[1]
        waiting.append(ask)
        return ask

    yield open_page
    for ask in waiting:
        if ask.code() is None:
            ask("/api/cancel", {})


def test_the_page_answers_only_with_its_token_and_tells_no_key(run, page):
    run()
    run.env_file.write_text(run.env_file.read_text(encoding="utf-8").replace("OPEN_ROUTER_KEY=\n", "OPEN_ROUTER_KEY=sk-or-v1-mine\n"), encoding="utf-8")
    ask = page()
    assert ask("/")[0] == 200 and ask("/api/state", token="x")[0] == 403 and ask("/api/save", {}, token="")[0] == 403
    status, body = ask("/api/state")
    secret = [value for name, values in aria_doctor.read_env(run.env_file.read_text(encoding="utf-8")).items()
              for value in values if value and aria_doctor.is_secret(name)]
    assert status == 200 and json.loads(body)["has_key"] is True and len(secret) > 5 and not [s for s in secret if s in body]
    ask("/api/cancel", {})
    assert ask.code() == aria_setup_page.CANCELLED


def test_the_page_writes_what_was_chosen_and_the_installer_goes_on(run, page):
    ask = page({**PC, "busy_ports": [5050], "timezone": "Europe/Zurich"})
    assert ask("/api/save", {"setup": "own-server", "modules": []})[0] == 422 and not run.env_file.exists()
    status, body = ask("/api/save", {"setup": "openrouter-ollama", "modules": ["rpg"], "key": " sk-or-v1-typed ", "name": "Ada",
                                     "timezone": "Europe/Zurich", "jobs": "on"})
    env = {name: values[0] for name, values in aria_doctor.read_env(run.env_file.read_text(encoding="utf-8")).items()}
    assert status == 200 and json.loads(body)["web"] == "http://127.0.0.1:5051" and "sk-or-v1-typed" not in body and ask.code() == 0
    assert (env["ARIA_MODEL_SETUP"], env["ARIA_MODULES"], env["OPEN_ROUTER_KEY"]) == ("openrouter-ollama", "rpg", "sk-or-v1-typed")
    assert (env["ARIA_OPERATOR_NAME"], env["ARIA_OPERATOR_TIMEZONE"], env["CRON_JOBS_START_DISABLED"]) == ("Ada", "Europe/Zurich", "false")


def test_the_parts_name_things_that_exist():
    agents = (ROOT / "aria_mind/AGENTS.md").read_text(encoding="utf-8")
    jobs = {job["name"] for job in yaml.safe_load((ROOT / "aria_mind/cron_jobs.yaml").read_text(encoding="utf-8"))["jobs"]}
    profiles = {p for s in yaml.safe_load((ROOT / "stacks/brain/docker-compose.yml").read_text(encoding="utf-8"))["services"].values()
                for p in s.get("profiles") or []}
    for module in parts.list_modules().values():
        assert all(f"\nid: {agent}\n" in agents for agent in module.get("agents") or [])
        assert all((ROOT / "aria_skills" / skill / "skill.json").is_file() for skill in module.get("skills") or [])
        assert set(module.get("jobs") or []) <= jobs
        assert module.get("compose_profile") is None or module["compose_profile"] in profiles
    assert {p for s in SETUPS.values() for p in s.get("profiles") or []} <= profiles


@pytest.mark.parametrize("value, on", [(None, {"rpg", "publishing", "market"}), ("all", {"rpg", "publishing", "market"}), ("", set()), (" RPG , nothing", {"rpg"})])
def test_which_parts_the_setting_names(monkeypatch, value, on):
    monkeypatch.delenv(parts.SETTING, raising=False)
    if value is not None:
        monkeypatch.setenv(parts.SETTING, value)
    assert parts.chosen() & {"rpg", "publishing", "market"} == on