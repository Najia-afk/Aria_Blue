"""The backup script says what became of each run, and GET /health/degraded turns that into states and sentences.

The script runs in bash on a copy, with stand-ins for Docker and for the tools of macOS. No service, no NAS.
"""
import asyncio
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[2]
SECRETS = ("nas-password-of-the-test", "nas-user-of-the-test", "nas.of.the.test", "share-of-the-test")
TOOLS = """
docker() {
    [ "$mode" != dump_failure ] || case "$*" in *pg_dumpall*) return 1 ;; esac
    echo fixture
}
mount_smbfs() { test "$mode" != mount_failure; }
umount() { test "$mode" != busy; }
mount() { :; }
rsync() { [ "$mode" != copy_failure ] && mkdir -p "$4" && cp -p "$3"* "$4"; }
"""


# ── The script ───────────────────────────────────────────────────────────────

@pytest.fixture
def host(tmp_path):
    """A checkout with only the script in it; run(mode, *arguments) runs it and returns the result and the report."""
    (tmp_path / "scripts").mkdir()
    (tmp_path / "aria_memories").mkdir()
    (tmp_path / "stacks" / "brain").mkdir(parents=True)
    (tmp_path / "stacks" / "brain" / ".env").write_text("SOME_TOKEN=token-of-the-test\n")
    script = (ROOT / "scripts" / "aria_backup.sh").read_text().replace("/tmp/aria_nas_backup.", "$HOME/aria_nas_backup.")
    (tmp_path / "scripts" / "aria_backup.sh").write_text(script)
    report = tmp_path / "instance" / "backup_report.json"

    def run(mode, *arguments, **env):
        password, user, address, share = SECRETS
        result = subprocess.run(
            ["bash", "-c", f"{TOOLS}\nset -e\nsource scripts/aria_backup.sh \"$@\"", "bash", *arguments],
            cwd=tmp_path, capture_output=True, text=True, timeout=60,
            env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "mode": mode, "NAS_BACKUP_ENABLED": "true",
                 "NAS_BACKUP_PASSWORD": password, "NAS_BACKUP_USER": user, "NAS_BACKUP_HOST": address,
                 "NAS_BACKUP_SHARE": share, "ARIA_BACKUP_RETAIN_ALL": "true", **env})
        return result, json.loads(report.read_text()) if report.is_file() else None

    return SimpleNamespace(root=tmp_path, report=report, run=run)


def test_each_job_reports_its_success_in_its_own_part(host):
    result, report = host.run("fine")
    assert result.returncode == 0, result.stderr
    [run] = [folder for folder in (host.root / "aria_vault/backups/postgres_daily").iterdir() if not folder.is_symlink()]
    good = report["local"]["last_success"]
    assert good["run"] == run.name and good["bytes"] == sum(file.stat().st_size for file in run.iterdir()) > 0
    assert abs(datetime.now(timezone.utc) - datetime.fromisoformat(good["at"])) < timedelta(minutes=2)
    assert report["settings_copy_encrypted"] is False and "nas" not in report and "last_failure" not in report["local"]
    # The containers read it as another user; nothing half written is left beside it.
    assert host.report.stat().st_mode & 0o777 == 0o644 and host.report.parent.stat().st_mode & 0o777 == 0o755
    assert os.listdir(host.report.parent) == ["backup_report.json"]

    result, both = host.run("fine", "--nas-only")
    assert result.returncode == 0, result.stderr
    assert both["local"] == report["local"]
    assert (both["nas"]["last_success"]["run"], both["nas"]["last_success"]["bytes"]) == (run.name, good["bytes"])


@pytest.mark.parametrize("mode, job, reason", [
    ("dump_failure", (), "a copy of the database failed"),
    ("mount_failure", ("--nas-only",), "the NAS could not be reached"),
    ("copy_failure", ("--nas-only",), "a copy to the NAS failed or is not the same as the original"),
    ("busy", ("--nas-only",), "the connection to the NAS could not be closed"),
])
def test_a_run_that_fails_reports_one_short_reason_and_keeps_the_last_success(host, mode, job, reason):
    host.run("fine")
    before = host.run("fine", "--nas-only")[1]
    for marker in host.root.glob("aria_vault/backups/postgres_daily/20*/.nas-verified"):
        marker.unlink()   # the size check of a verified run needs the stat of macOS
    time.sleep(0 if job else 1.1)   # a run is named by its second
    result, report = host.run(mode, *job)
    part = "nas" if job else "local"
    assert result.returncode == 1
    assert report[part]["last_failure"]["reason"] == reason
    assert report[part]["last_success"] == before[part]["last_success"]
    written = host.report.read_text()
    assert not [word for word in (*SECRETS, "token-of-the-test", str(host.root)) if word in written]


def test_a_variable_that_is_not_set_still_fails_the_run(host):
    host.run("fine")
    script = host.root / "scripts" / "aria_backup.sh"
    script.write_text(script.read_text().replace("${NAS_BACKUP_USER}", "${NAS_BACKUP_NOBODY}"))
    result, report = host.run("fine", "--nas-only")
    assert result.returncode != 0 and report["nas"]["last_failure"]["reason"] == "the NAS could not be reached"


def test_a_report_that_cannot_be_written_never_fails_a_backup(host):
    host.report.parent.write_text("a file where the folder should be")
    result, report = host.run("fine")
    assert result.returncode == 0 and report is None and "report could not be written" in result.stderr
    assert (host.root / "aria_vault/backups/postgres_daily/latest/aria_export.json").is_file()


def test_the_report_goes_where_compose_mounts_the_instance(host):
    (host.root / "stacks/brain/.env").write_text("ARIA_INSTANCE_DIR=../../elsewhere\n")
    assert host.run("fine")[1] is None
    assert json.loads((host.root / "elsewhere/backup_report.json").read_text())["local"]["last_success"]
    compose = (ROOT / "stacks/brain/docker-compose.yml").read_text()
    for service in ("aria-engine", "aria-api"):   # both say ARIA_INSTANCE_PATH: /instance, so both need the folder
        block = compose.split(f"\n  {service}:\n", 1)[1].split("\n    networks:", 1)[0]
        assert "ARIA_INSTANCE_PATH: /instance" in block, service
        assert "- ${ARIA_INSTANCE_DIR:-../../instance}:/instance:ro" in block, service


# ── The API ──────────────────────────────────────────────────────────────────

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def watch(monkeypatch):
    monkeypatch.setenv("ARIA_OPERATOR_TIMEZONE", "Europe/Zurich")
    import watch_report
    return watch_report


def _part(good=None, bad=None):
    """One part of a report: hours since the last success and since the last failure."""
    entries = {}
    if good is not None:
        entries["last_success"] = {"at": (NOW - timedelta(hours=good)).isoformat(), "run": "20261224_031500", "bytes": 5}
    if bad is not None:
        entries["last_failure"] = {"at": (NOW - timedelta(hours=bad)).isoformat(), "reason": "the NAS could not be reached"}
    return entries


@pytest.mark.parametrize("name, part, state, level, text", [
    ("local", _part(good=8), "ok", "", "The last backup is 8 hours old."),
    ("local", _part(good=36, bad=60), "ok", "", "The last backup is 36 hours old."),
    ("local", _part(good=37), "old", "red", "No backup for 37 hours."),
    ("local", _part(good=80), "old", "red", "No backup for 3 days."),
    ("local", _part(good=20, bad=1), "failed", "amber",
     "The last backup failed on 25 December 2026, 12:00 (Europe/Zurich): the NAS could not be reached. "
     "The newest good one is 20 hours old."),
    ("local", _part(bad=1), "failed", "red", "No backup has succeeded yet. The last try failed on "
     "25 December 2026, 12:00 (Europe/Zurich): the NAS could not be reached."),
    ("nas", _part(good=8), "ok", "", "The newest copy on the NAS is 8 hours old."),
    ("nas", _part(good=31 * 24, bad=8), "failed", "red",
     "The backup did not reach the NAS since 24 November 2026, 13:00 (Europe/Zurich), 31 days ago. "
     "The last try failed on 25 December 2026, 05:00 (Europe/Zurich): the NAS could not be reached."),
    ("nas", {}, "unknown", "", "No delivery to the NAS is recorded."),
    ("nas", {"last_success": {"at": "2026-12-25T03:00:00"}}, "unknown", "", "No delivery to the NAS is recorded."),
    ("nas", ["not", "a", "part"], "unknown", "", "No delivery to the NAS is recorded."),
])
def test_the_state_the_age_and_the_sentence_of_a_part(watch, name, part, state, level, text):
    answer = watch.backup_answer({name: part}, NOW)
    assert (answer[name]["state"], answer[name]["level"], answer[name]["text"]) == (state, level, text)
    assert answer["old_after_hours"] == 36
    assert [notice["text"] for notice in watch.notices(answer, [])] == ([text] if level else [])


def test_an_installation_without_the_script_is_not_alarmed_and_is_told_once_how_to_begin(watch, tmp_path):
    (tmp_path / "backup_report.json").write_text("{not json")
    for report in (watch.read_instance_report("", "backup_report.json"),
                   watch.read_instance_report(str(tmp_path / "absent"), "backup_report.json"),
                   watch.read_instance_report(str(tmp_path), "backup_report.json")):
        answer = watch.backup_answer(report, NOW)
        assert answer["local"]["state"] == answer["nas"]["state"] == "unknown" and watch.notices(answer, []) == []
        assert answer["text"] == answer["set_up"] and "docs/operations/backups-and-restore.md" in answer["set_up"]
    assert watch.backup_answer({"local": _part(good=1)}, NOW)["set_up"] == ""


def test_the_route_says_both_and_puts_the_worst_first(watch, tmp_path, monkeypatch):
    for name in list(sys.modules):   # other unit tests leave a MagicMock in place of the `db` package
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    import routers.engine_allowance as allowance
    import routers.setup_status as status

    now = datetime.now(timezone.utc)
    (tmp_path / "backup_report.json").write_text(json.dumps({
        "local": {"last_success": {"at": (now - timedelta(hours=2)).isoformat(), "run": "r", "bytes": 1}},
        "nas": {"last_success": {"at": (now - timedelta(hours=20)).isoformat(), "run": "r", "bytes": 1},
                "last_failure": {"at": now.isoformat(), "reason": "the NAS could not be reached"}},
        "settings_copy_encrypted": True}))
    monkeypatch.setattr(status, "ARIA_INSTANCE_PATH", str(tmp_path))
    monkeypatch.setattr(status.embeddings, "state", lambda: {"state": "on", "reason": ""})
    refused = datetime(2026, 12, 24, 6, 12, tzinfo=timezone.utc).timestamp()
    monkeypatch.setattr(allowance, "_gateway", SimpleNamespace(provider_keys=lambda: [
        {"provider": "one", "refused_since": refused}, {"provider": "two", "refused_since": None}]))

    answer = asyncio.run(status.degraded())
    assert answer["degraded"] is False and answer["banner"] == ""   # the line of the local model is not touched
    assert answer["backup"]["settings_copy_encrypted"] is True
    assert [(key["provider"], key["state"], key["refused_since"]) for key in answer["provider_keys"]] == [
        ("one", "refused", "2026-12-24T06:12:00+00:00"), ("two", "no_refusal", None)]
    assert [notice["level"] for notice in answer["notices"]] == ["red", "amber"]
    assert answer["notices"][0]["text"] == ("The key for one is refused since 24 December 2026, 07:12 (Europe/Zurich). "
                                            "Put a new one into the settings file and restart.")
    monkeypatch.setattr(allowance, "_gateway", None)   # before the gateway runs
    assert asyncio.run(status.degraded())["provider_keys"] == []
