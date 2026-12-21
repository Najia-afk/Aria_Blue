"""U-7: the host service templates name no person, no home path and no address, and render to units
that parse; the rotation copies snapshots to a destination that is a setting and removes old ones
without a NAS. Everything runs on copies in a temporary folder: no unit is installed and no backup or
env file of this host is read."""
import configparser
import plistlib
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "deploy" / "templates"
ROTATE = ROOT / "scripts" / "aria_backup_rotate.sh"
BASH = shutil.which("bash")
if not (BASH and ROTATE.is_file() and TEMPLATES.is_dir()):
    pytest.skip("bash, the rotation script and the templates are not all in this tree", allow_module_level=True)

# A home path, an account at a host, an address other than "every interface" and the loopback.
HOST_DETAIL = re.compile(r"/(?:Users|home)/\w|\w+@(?:localhost\b|[\w-]+\.\w)"
                         r"|(?<![\d.])(?!0\.0\.0\.0|127\.)\d{1,3}(?:\.\d{1,3}){3}(?![\d.])")
SNAPSHOT_FILES = ("aria_warehouse.sql.gz", "aria_export.json", "aria_memories.tar.gz")


def _render(out, platform, *more):
    return subprocess.run(
        [sys.executable, str(TEMPLATES / "render.py"), "--out", str(out), "--platform", platform,
         "--aria-dir", "/srv/aria", *more],
        capture_output=True, encoding="utf-8", timeout=60, env={"PATH": "/usr/bin:/bin", "HOME": "/srv/home"})


def _tree(folder, settings, ages=(10, 2, 0)):
    """A copy of the rotation script beside an env file of its own, and one snapshot per age in days."""
    (folder / "scripts").mkdir(parents=True)
    (folder / "stacks" / "brain").mkdir(parents=True)
    shutil.copy(ROTATE, folder / "scripts" / ROTATE.name)
    settings = {"VAULT_DIR": folder / "vault", **settings}
    (folder / "stacks" / "brain" / ".env").write_text(
        "".join(f"{name}={value}\n" for name, value in settings.items()), encoding="utf-8")
    runs = [folder / "vault" / "backups" / "postgres_daily" / (datetime.now() - timedelta(days=age)).strftime("%Y%m%d_%H%M%S")
            for age in ages]
    for run in runs:
        run.mkdir(parents=True)
        for name in SNAPSHOT_FILES:
            (run / name).write_text(f"{name} of {run.name}", encoding="utf-8")
    (runs[-1].parent / "latest").symlink_to(runs[-1])
    return runs


def _rotate(folder, *words):
    done = subprocess.run([BASH, str(folder / "scripts" / ROTATE.name), *words], capture_output=True,
                          encoding="utf-8", timeout=120, env={"PATH": "/usr/bin:/bin", "HOME": str(folder)})
    return done.returncode, done.stdout + done.stderr


@pytest.mark.parametrize("text, held", [
    ("/Users/someone/aria/scripts", True), ("/home/someone/aria", True), ("someone@localhost", True),
    ("mount //backup@nas.example/share", True), ("server 192.0.2.10", True), ("--host 0.0.0.0", False),
    ("@ARIA_DIR@/scripts/aria_backup.sh", False), ("<string>@HOME@</string>", False), ("PropertyList-1.0.dtd", False)])
def test_host_details_are_recognised(text, held):
    assert bool(HOST_DETAIL.search(text)) is held


def test_no_template_names_a_person_a_home_path_or_an_address():
    templates = [path for path in TEMPLATES.rglob("*") if path.suffix in (".plist", ".service", ".timer")]
    assert len(templates) >= 5
    assert [f"{path.name}: {hit.group(0)}" for path in templates
            for hit in HOST_DETAIL.finditer(path.read_text(encoding="utf-8"))] == []


def test_the_templates_render_to_units_that_parse_and_no_file_is_written_twice(tmp_path):
    mac = _render(tmp_path / "mac", "launchd")
    assert mac.returncode == 0 and "skipped: com.aria.mlx-server.plist" in mac.stdout
    assert sorted(path.name for path in (tmp_path / "mac").iterdir()) == \
        ["com.aria.daily-backup.plist", "com.aria.host-stats.plist"]
    backup = plistlib.loads((tmp_path / "mac" / "com.aria.daily-backup.plist").read_bytes())
    assert backup["ProgramArguments"][2:] == [
        '/bin/bash "$0/scripts/aria_backup.sh" && /bin/bash "$0/scripts/aria_backup_rotate.sh"', "/srv/aria"]
    assert backup["StandardErrorPath"] == "/srv/home/Library/Logs/aria/backup.err.log"
    again = _render(tmp_path / "mac", "launchd")
    assert again.returncode == 1 and "refused" in again.stderr

    _render(tmp_path / "mlx", "launchd", "--aria-dir", str(ROOT),
            "--mlx-python", "/opt/python/bin/python3")
    server = plistlib.loads((tmp_path / "mlx" / "com.aria.mlx-server.plist").read_bytes())
    assert server["ProgramArguments"] == [
        "/opt/python/bin/python3", "-m", "mlx_vlm.server", "--model",
        "mlx-community/Qwen3.5-4B-MLX-4bit", "--embedding-model",
        "mlx-community/embeddinggemma-2-4bit", "--host", "0.0.0.0",
        "--port", "8080", "--max-num-seqs", "1",
    ]
    assert server["WorkingDirectory"] == "/srv/home"

    assert _render(tmp_path / "linux", "systemd").returncode == 0
    units = {}
    for name in ("aria-backup.service", "aria-backup.timer", "ollama.service"):
        units[name] = configparser.ConfigParser(strict=False, interpolation=None)
        units[name].optionxform = str
        units[name].read_string((tmp_path / "linux" / name).read_text(encoding="utf-8"))
    assert units["aria-backup.service"]["Service"]["WorkingDirectory"] == "/srv/aria"
    assert units["aria-backup.service"]["Service"]["ExecStart"] == "/bin/bash /srv/aria/scripts/aria_backup_rotate.sh"
    assert units["aria-backup.timer"]["Timer"]["OnCalendar"] == "*-*-* 03:15:00"
    assert units["ollama.service"]["Service"]["Environment"] == "OLLAMA_HOST=0.0.0.0:11434"
    assert units["ollama.service"]["Service"]["ExecStart"] == "/usr/bin/env ollama serve"
    rendered = [path for path in tmp_path.rglob("*") if path.is_file()]
    assert len(rendered) == 8 and not [path.name for path in rendered if "@" in path.read_text(encoding="utf-8")]

    unfit = _render(tmp_path / "unfit", "systemd", "--aria-dir", "/srv/my aria")
    assert unfit.returncode == 2 and not (tmp_path / "unfit").exists()


def test_old_snapshots_are_removed_without_a_nas_and_a_dry_run_removes_nothing(tmp_path):
    old, recent, latest = _tree(tmp_path, {"KEEP_DAYS": 7})
    code, said = _rotate(tmp_path, "--dry-run")
    assert code == 0 and f"would remove {old}" in said and len(list(old.iterdir())) == len(SNAPSHOT_FILES)
    code, said = _rotate(tmp_path)
    assert code == 0 and not old.exists()
    assert all(len(list(run.iterdir())) == len(SNAPSHOT_FILES) for run in (recent, latest))


def test_with_a_destination_a_snapshot_is_removed_only_after_its_copy_is_verified(tmp_path):
    destination = tmp_path / "second disk"
    destination.mkdir()
    oldest, old, recent, latest = _tree(
        tmp_path / "host", {"KEEP_DAYS": 7, "BACKUP_DEST_DIR": destination, "BACKUP_DEST_KEEP_DAYS": 30}, ages=(40, 10, 2, 0))
    (old / "aria_export.json").write_text("", encoding="utf-8")  # an incomplete run is never copied, never removed
    code, said = _rotate(tmp_path / "host")
    assert code == 0, said
    assert sorted(path.name for path in destination.iterdir()) == sorted(run.name for run in (recent, latest))
    assert (destination / recent.name / "aria_memories.tar.gz").read_text(encoding="utf-8") == f"aria_memories.tar.gz of {recent.name}"
    assert not oldest.exists() and old.is_dir() and (recent / ".dest-verified").is_file()

    damaged = destination / recent.name / "aria_warehouse.sql.gz"
    damaged.write_text("", encoding="utf-8")  # a copy that changed after it was verified is made again
    code, said = _rotate(tmp_path / "host")
    assert code == 0 and damaged.read_text(encoding="utf-8") == f"aria_warehouse.sql.gz of {recent.name}"


def test_nothing_is_removed_when_the_destination_is_absent_or_the_nas_job_rotates(tmp_path):
    old, *_ = _tree(tmp_path / "absent", {"KEEP_DAYS": 7, "BACKUP_DEST_DIR": tmp_path / "not-mounted"})
    code, said = _rotate(tmp_path / "absent")
    assert code == 1 and old.is_dir() and not (tmp_path / "not-mounted").exists()
    old, *_ = _tree(tmp_path / "nas", {"KEEP_DAYS": 7, "NAS_BACKUP_ENABLED": "true"})
    code, said = _rotate(tmp_path / "nas")
    assert code == 1 and old.is_dir() and "NAS_BACKUP_ENABLED=true" in said
