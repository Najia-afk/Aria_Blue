"""U-12: the export and the uninstall print what they would do and act only with --yes.

They run here as copies in a temporary checkout, with stand-ins for docker, launchctl, systemctl and
the snapshot script first on the PATH, and with unit names that no real unit has: nothing of this
host is exported, stopped or removed."""
import os
import shutil
import stat
import subprocess
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = [ROOT / "scripts" / name for name in ("aria_export.sh", "aria_uninstall.sh")]
BASH = shutil.which("bash")
if not (BASH and all(path.is_file() for path in SCRIPTS) and (ROOT / "deploy" / "templates").is_dir()):
    pytest.skip("bash, the two scripts and deploy/templates are not all in this tree", allow_module_level=True)

STAND_INS = ("docker", "launchctl", "systemctl")
STAND_IN = '''#!/bin/bash
echo "$(basename "$0") $*" >> "$CALLS"
case " $* " in
    *" ps -a -q "*) echo container-one ;;
    *" inspect "*) echo "$STARTED_FROM" ;;
esac
'''
SNAPSHOT = '''#!/bin/bash
# Stand-in for scripts/aria_backup.sh: one completed run, no docker.
root="${VAULT_DIR}/backups/postgres_daily"
mkdir -p "$root/20260102_030405"
echo dump > "$root/20260102_030405/aria_warehouse.sql.gz"
echo memories > "$root/20260102_030405/aria_memories.tar.gz"
ln -sfn "$root/20260102_030405" "$root/latest"
'''
FOLDERS = ("scripts", "stacks/brain", "deploy/templates/launchd", "deploy/templates/systemd", "deploy/mac",
           "aria_memories", "bin", "home/Library/LaunchAgents", "home/.config/systemd/user")


def _checkout(folder):
    """A temporary checkout; returns (the two installed units its folders name, a unit they do not name)."""
    for part in FOLDERS:
        (folder / part).mkdir(parents=True)
    for script in SCRIPTS:
        shutil.copy(script, folder / "scripts" / script.name)
    (folder / "scripts" / "aria_backup.sh").write_text(SNAPSHOT, encoding="utf-8")
    (folder / "stacks" / "brain" / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
    (folder / "stacks" / "brain" / ".env").write_text(f"VAULT_DIR={folder / 'vault'}\n", encoding="utf-8")
    for name in STAND_INS:
        (folder / "bin" / name).write_text(STAND_IN, encoding="utf-8")
        (folder / "bin" / name).chmod(0o755)
    units = [folder / "home" / "Library" / "LaunchAgents" / "org.example.aria-test.plist",
             folder / "home" / ".config" / "systemd" / "user" / "aria-test-example.timer"]
    (folder / "deploy" / "templates" / "launchd" / units[0].name).write_text("", encoding="utf-8")
    (folder / "deploy" / "templates" / "systemd" / units[1].name).write_text("", encoding="utf-8")
    other = units[0].with_name("org.example.other.plist")
    for unit in units + [other]:
        unit.write_text("unit", encoding="utf-8")
    return units, other


def _run(folder, script, *words, started_from=None):
    """Run a copy of a script; return (exit code, what it said, the commands the stand-ins received)."""
    path = f"{folder / 'bin'}:/usr/bin:/bin"
    assert [shutil.which(name, path=path) for name in STAND_INS] == [str(folder / "bin" / name) for name in STAND_INS]
    done = subprocess.run(
        [BASH, str(folder / "scripts" / script), *map(str, words)], capture_output=True, encoding="utf-8", timeout=120,
        env={"PATH": path, "HOME": str(folder / "home"), "CALLS": str(folder / "calls"),
             "STARTED_FROM": str(started_from or folder / "stacks" / "brain")})
    calls = folder / "calls"
    return done.returncode, done.stdout + done.stderr, calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []


def test_without_yes_both_print_their_plan_and_do_nothing(tmp_path):
    units, other = _checkout(tmp_path)
    for script in ("aria_export.sh", "aria_uninstall.sh"):
        code, said, calls = _run(tmp_path, script)
        assert code == 0 and "Nothing was done" in said and calls == []
    assert "down --volumes --rmi all --remove-orphans" in said and str(units[0]) in said and str(other) not in said
    assert all(unit.is_file() for unit in units) and not (tmp_path / "vault").exists()
    assert not list((tmp_path / "home").glob("aria-export-*"))


def test_uninstall_with_yes_removes_the_stack_of_this_checkout_and_the_units_its_folders_name(tmp_path):
    units, other = _checkout(tmp_path)
    code, said, calls = _run(tmp_path, "aria_uninstall.sh", "--yes")
    compose = f"docker compose -f {tmp_path}/stacks/brain/docker-compose.yml --profile *"
    assert code == 0, said
    assert calls[0] == f"{compose} ps -a -q" and calls[2] == f"{compose} down --volumes --rmi all --remove-orphans"
    assert calls[3:] == [f"launchctl bootout gui/{os.getuid()}/org.example.aria-test",
                         "systemctl --user disable --now aria-test-example.timer"]
    assert not any(unit.exists() for unit in units) and other.is_file()
    assert (tmp_path / "aria_memories").is_dir() and (tmp_path / "stacks" / "brain" / ".env").is_file()


def test_uninstall_refuses_a_stack_that_another_checkout_started(tmp_path):
    units, _ = _checkout(tmp_path)
    code, said, calls = _run(tmp_path, "aria_uninstall.sh", "--yes", started_from="/srv/another/stacks/brain")
    assert code == 1 and "refused" in said and all(unit.is_file() for unit in units)
    assert len(calls) == 2 and not [call for call in calls if " down " in call]


def test_export_with_yes_packs_the_snapshot_and_never_writes_over_a_file(tmp_path):
    _checkout(tmp_path)
    out = tmp_path / "carry.tar"
    code, said, _ = _run(tmp_path, "aria_export.sh", "--out", out, "--yes")
    assert code == 0, said
    with tarfile.open(out) as archive:
        assert sorted(archive.getnames()) == ["20260102_030405", "20260102_030405/aria_memories.tar.gz",
                                              "20260102_030405/aria_warehouse.sql.gz"]
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    before = out.read_bytes()
    code, said, _ = _run(tmp_path, "aria_export.sh", "--out", out, "--yes")
    assert code == 1 and "refused" in said and out.read_bytes() == before
