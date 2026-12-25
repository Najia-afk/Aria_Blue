"""U-2: the doctor names what is wrong in an env file and never prints a value; the generator writes a
fresh file once. Every env file here is a temporary one: stacks/brain/.env is never read."""
import importlib.util
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DOCTOR = ROOT / "scripts" / "aria_doctor.py"
EXAMPLE = ROOT / "stacks" / "brain" / ".env.example"
COMPOSE = ROOT / "stacks" / "brain" / "docker-compose.yml"
FIRST_RUN = ROOT / "scripts" / "first-run.sh"
if not all(path.is_file() for path in (DOCTOR, EXAMPLE, COMPOSE, FIRST_RUN)):
    pytest.skip("the doctor, .env.example, the compose file and first-run.sh are not all in this tree",
                allow_module_level=True)

TYPED_KEY = "sk-or-v1-0123456789abcdef-typed-by-the-operator"
NAS_ADDRESS = "198.51.100.77"
# A value pasted on a line of its own: its "=" padding makes it look like a name.
STRAY = "c2VjcmV0dmFsdWU0NTY3ODkwYWJj"


def _doctor(*words):
    done = subprocess.run([sys.executable, str(DOCTOR), *map(str, words)], capture_output=True, encoding="utf-8",
                          timeout=60)
    return done.returncode, done.stdout + done.stderr


def _module():
    spec = importlib.util.spec_from_file_location("aria_doctor", DOCTOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _values(path):
    return {name: values[-1] for name, values in _module().read_env(path.read_text(encoding="utf-8")).items()}


def _verdicts(output):
    """name -> [(verdict, reason)] of the lines the doctor printed."""
    found = {}
    for verdict, name, reason in re.findall(r"^(FAIL|WARN|NOTE|OK) +(\w+) +(.+)$", output, re.M):
        found.setdefault(name, []).append((verdict, reason))
    return found


def _set(path, **lines):
    """Rewrite the NAME= lines of an env file; a name the file does not hold is added."""
    text = path.read_text(encoding="utf-8")
    for name, value in lines.items():
        text, done = re.subn(rf"^{name}=.*$", lambda _: f"{name}={value}", text, flags=re.M)
        text += "" if done else f"{name}={value}\n"
    path.write_text(text, encoding="utf-8")


def test_init_writes_a_file_that_passes_the_check_and_is_never_written_twice(tmp_path):
    env, module = tmp_path / "new.env", _module()
    code, said = _doctor("init", "--env-file", env)
    values, generated = _values(env), module.generated_names(EXAMPLE.read_text(encoding="utf-8"))
    assert code == 0 and stat.S_IMODE(env.stat().st_mode) == 0o600
    assert generated and all(len(values[name]) >= 40 and values[name] not in said for name in generated)
    assert values["LITELLM_MASTER_KEY"].startswith("sk-") and values["OPEN_ROUTER_KEY"] == ""
    assert [name for name, value in values.items() if module.is_secret(name) and value and name not in generated] == []
    assert _doctor("check", "--env-file", env)[0] == 0

    before = env.read_bytes()
    code, said = _doctor("init", "--env-file", env)
    assert code == 1 and "refused" in said and env.read_bytes() == before
    _doctor("init", "--env-file", tmp_path / "second.env")
    assert _values(tmp_path / "second.env")["DB_PASSWORD"] != values["DB_PASSWORD"]


def test_check_names_a_placeholder_an_empty_secret_and_a_name_no_container_gets_and_prints_no_value(tmp_path):
    env = tmp_path / "instance.env"
    _doctor("init", "--env-file", env)
    example = _values(EXAMPLE)
    _set(env, OPEN_ROUTER_KEY=example["OPEN_ROUTER_KEY"], DB_PASSWORD="", LITELLM_MASTER_KEY="sk-change-me",
         MOONSHOT_KIMI_KEY="<your key>", ARIA_ADMIN_TOKEN="", OPENROUTER_KEY=TYPED_KEY, NAS_BACKUP_HOST=NAS_ADDRESS)
    with env.open("a", encoding="utf-8") as more:
        more.write(f"{STRAY}=\n")
    code, said = _doctor("check", "--env-file", env)
    found = _verdicts(said)
    assert code == 1
    assert STRAY not in said and re.search(r"^WARN +line \d+ +unknown", said, re.M)
    assert found["OPEN_ROUTER_KEY"][0] == ("FAIL", "holds the placeholder of .env.example, not a key")
    assert found["DB_PASSWORD"][0][0] == "FAIL" and "aria-db" in found["DB_PASSWORD"][0][1]
    assert [found[name][0][0] for name in ("LITELLM_MASTER_KEY", "MOONSHOT_KIMI_KEY", "ARIA_ADMIN_TOKEN")] == \
        ["FAIL", "FAIL", "WARN"]
    assert ("WARN", "unknown: not in .env.example, and the compose file passes it to no container") in found["OPENROUTER_KEY"]
    assert found["NAS_BACKUP_HOST"][0][0] == "NOTE" and "scripts/aria_backup.sh" in found["NAS_BACKUP_HOST"][0][1]
    assert found["USER_DISPLAY_NAME"][0][0] == "NOTE" and "passes it to no container" in found["USER_DISPLAY_NAME"][0][1]
    assert "ARIA_API_KEY" not in found and "DB_USER" not in found
    secret = [value for name, value in _values(env).items() if value and _module().is_secret(name)]
    assert len(secret) >= 9 and not [value for value in secret + [NAS_ADDRESS, "sk-change-me"] if value in said]


def test_a_missing_env_file_is_an_error_and_not_a_clean_bill(tmp_path):
    code, said = _doctor("check", "--env-file", tmp_path / "absent.env")
    assert code == 2 and "missing" in said


def test_the_compose_file_is_read_for_the_names_it_substitutes():
    found = _module().compose_references(COMPOSE.read_text(encoding="utf-8"))
    assert found["DB_PASSWORD"]["defaults"] == {"admin"}
    assert {"aria-db", "aria-engine", "litellm", "aria-brain", "aria-api"} <= set(found["DB_PASSWORD"]["services"])
    assert found["WEB_SECRET_KEY"]["services"] == ["aria-web"] and found["ARIA_API_KEY"]["defaults"] == set()
    assert "OPENROUTER_API_KEY_DEEP" in found, "a name inside another name's default is a reference too"
    assert "POSTGRES_USER" not in found, "$${NAME} is the container's own variable"
    assert "NAS_BACKUP_PASSWORD" not in found


def test_the_generator_and_first_run_fill_the_same_names():
    filled = re.findall(r'^fill_env "(\w+)"', FIRST_RUN.read_text(encoding="utf-8"), re.M)
    assert sorted(_module().generated_names(EXAMPLE.read_text(encoding="utf-8"))) == sorted(filled)


# ── U-3: a changed default is first written down by the instance that already runs ──────────────

PATCH = ROOT / "deploy" / "compose-safe-defaults.patch"


def _pinned():
    return _module().pinned_values(EXAMPLE.read_text(encoding="utf-8"))


def test_pin_names_the_old_defaults_and_writes_them_only_when_told_and_only_once(tmp_path):
    env = tmp_path / ".env"
    before = "DB_USER=admin\nARIA_BIND_ADDRESS=\nARIA_SOUVENIRS_DIR=/srv/kept"
    env.write_text(before, encoding="utf-8")
    pinned = _pinned()
    assert pinned["ARIA_BIND_ADDRESS"] == "0.0.0.0" and pinned["CRON_JOBS_START_DISABLED"] == "false"

    code, shown = _doctor("pin", "--env-file", env, "--example", EXAMPLE)
    assert code == 0 and "Nothing was changed" in shown and env.read_text(encoding="utf-8") == before
    assert "0.0.0.0" not in shown and "/srv/kept" not in shown  # names and verdicts, never a value
    said = {line[5:43].strip(): (line[:5].strip(), line[43:]) for line in shown.splitlines()}
    assert said["ARIA_ENV"][0] == "PIN" and said["ARIA_SOUVENIRS_DIR"] == ("KEEP", "set in the file: left as it is")
    assert said["ARIA_BIND_ADDRESS"][0] == "KEEP" and "the new default applies" in said["ARIA_BIND_ADDRESS"][1]

    assert _doctor("pin", "--env-file", env, "--example", EXAMPLE, "--write")[0] == 0
    values = _values(env)
    # What the file set is the operator's; every other name holds the default the instance ran with.
    assert values["ARIA_BIND_ADDRESS"] == "" and values["ARIA_SOUVENIRS_DIR"] == "/srv/kept"
    assert {name: values[name] for name in pinned if name not in ("ARIA_BIND_ADDRESS", "ARIA_SOUVENIRS_DIR")} == \
        {name: value for name, value in pinned.items() if name not in ("ARIA_BIND_ADDRESS", "ARIA_SOUVENIRS_DIR")}
    written = env.read_text(encoding="utf-8")
    assert written.startswith(before + "\n")
    _doctor("pin", "--env-file", env, "--example", EXAMPLE, "--write")
    assert env.read_text(encoding="utf-8") == written


def test_a_new_env_file_holds_no_pinned_value(tmp_path):
    env = tmp_path / ".env"
    assert _doctor("init", "--env-file", env, "--example", EXAMPLE)[0] == 0
    values = _values(env)
    assert [name for name in _pinned() if values.get(name)] == []


def test_the_compose_patch_fits_the_compose_file_and_reads_every_pinned_setting():
    if not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")

    def fits(*flags):
        return subprocess.run(["git", "-C", str(ROOT), "apply", "--check", *flags, str(PATCH)],
                              capture_output=True, timeout=60).returncode == 0

    assert fits() or fits("-R"), "deploy/compose-safe-defaults.patch neither applies nor is applied"
    lines = PATCH.read_text(encoding="utf-8").splitlines()
    added = [line[1:] for line in lines if line.startswith("+") and not line.startswith("+++")]
    removed = [line[1:] for line in lines if line.startswith("-") and not line.startswith("---")]
    pinned = _pinned()
    assert [name for name in pinned if not any("${" + name + ":-" in line for line in added)] == []
    # Every port the patch touches is published on the loopback address unless the operator says otherwise.
    ports = [line for line in removed if re.search(r"_PORT:-\d+\}:\$\{", line)]
    assert len(ports) >= 10
    assert len([line for line in added
                if '"${ARIA_BIND_ADDRESS:-127.0.0.1}:${' in line
                or '"${ARIA_ADMIN_BIND_ADDRESS:-127.0.0.1}:${' in line]) == len(ports)
    # The pinned ranges are the default the browser skill has today.
    browser = (ROOT / "aria_skills" / "browser" / "__init__.py").read_text(encoding="utf-8")
    assert f'"{pinned["ARIA_BROWSER_LAN_CIDRS"]}"' in browser
    # No port of the compose file is left out of the patch.
    compose = COMPOSE.read_text(encoding="utf-8")
    published = re.findall(
        r'^\s+- "(?:\$\{(?:ARIA_BIND_ADDRESS|ARIA_ADMIN_BIND_ADDRESS):-127\.0\.0\.1\}:)?'
        r'\$\{[A-Z_]+_PORT:-\d+\}:\$\{',
        compose,
        re.M,
    )
    assert len(published) == len(ports)


def test_check_leaves_its_verdicts_for_the_checklist_and_no_value(tmp_path):
    import json
    env = tmp_path / ".env"
    assert _doctor("init", "--env-file", env, "--example", EXAMPLE)[0] == 0
    env.write_text(env.read_text(encoding="utf-8") + f"OPEN_ROUTER_KEY={TYPED_KEY}\nDB_PASSWORD=change-me\n",
                   encoding="utf-8")
    report = tmp_path / "instance" / "doctor_report.json"
    code, shown = _doctor("check", "--env-file", env, "--example", EXAMPLE, "--report", report)
    text = report.read_text(encoding="utf-8")
    data = json.loads(text)
    assert code == 1 and data["counts"]["FAIL"] >= 1 and set(data["counts"]) == {"FAIL", "WARN", "NOTE", "OK"}
    assert {row["verdict"] for row in data["findings"]} <= {"FAIL", "WARN"}
    assert len(data["findings"]) == data["counts"]["FAIL"] + data["counts"]["WARN"]
    assert "DB_PASSWORD" in [row["name"] for row in data["findings"] if row["verdict"] == "FAIL"]
    assert TYPED_KEY not in text and "change-me" not in text and TYPED_KEY not in shown
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\dZ", data["checked_at"])
    # Without --report the doctor writes no file.
    report.unlink()
    _doctor("check", "--env-file", env, "--example", EXAMPLE)
    assert not report.exists()
