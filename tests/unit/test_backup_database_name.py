import gzip
import subprocess
import tarfile
from pathlib import Path

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/aria_backup.sh"

FAKE_DOCKER_RUNNER = r"""
docker() {
    [ "$1" = exec ] && [ "$2" = aria-db ] || return 1
    local command="$3" db="" arg
    case "$command" in pg_isready|pg_dumpall|pg_dump|psql) ;; *) return 1 ;; esac
    shift 3
    while [ "$#" -gt 0 ]; do
        arg="$1"; shift
        if [ "$arg" = "-d" ]; then db="$1"; shift; fi
    done
    printf "%s|%s\n" "$command" "$db" >> "$FIXTURE/docker.log"
    if [ "$command" = pg_dump ] && [ "$FAIL_DUMP" = 1 ]; then return 1; fi
    printf "fixture output\n"
}
source "$FIXTURE/scripts/aria_backup.sh"
"""


def run_snapshot(tmp_path, config, db_name=None, fail_dump=False):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "stacks/brain").mkdir(parents=True)
    (tmp_path / "aria_memories").mkdir()
    (tmp_path / "aria_memories/fixture.txt").write_text("fixture memory\n")
    (tmp_path / "home").mkdir()

    source = SCRIPT.read_text()
    config_line = 'ENV_FILE="${ARIA_DIR}/stacks/brain/.env"'
    assert source.count(config_line) == 1
    source = source.replace(config_line, 'ENV_FILE="${ARIA_DIR}/stacks/brain/fixture.conf"')
    (tmp_path / "scripts/aria_backup.sh").write_text(source)
    (tmp_path / "stacks/brain/fixture.conf").write_text(config)

    environment = {
        "HOME": str(tmp_path / "home"),
        "PATH": "/usr/bin:/bin",
        "FIXTURE": str(tmp_path),
        "FAIL_DUMP": "1" if fail_dump else "0",
    }
    if db_name is not None:
        environment["DB_NAME"] = db_name
    result = subprocess.run(
        ["bash", "-c", FAKE_DOCKER_RUNNER],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )
    backup_root = tmp_path / "home/aria_vault/backups/postgres_daily"
    commands = (tmp_path / "docker.log").read_text().splitlines()
    return result, backup_root, commands


@pytest.mark.parametrize(
    ("config", "db_name", "expected"),
    [
        ("", None, "aria_warehouse"),
        ("DB_NAME=first\nDB_NAME=custom_db\n", None, "custom_db"),
        ("DB_NAME=file_db\n", "custom database", "custom database"),
        ("DB_NAME=file_db\n", "", "aria_warehouse"),
        ("DB_NAME=\n", None, "aria_warehouse"),
    ],
    ids=["default", "config", "environment", "empty-environment", "empty-config"],
)
def test_snapshot_uses_configured_database(tmp_path, config, db_name, expected):
    result, backup_root, commands = run_snapshot(tmp_path, config, db_name)
    assert result.returncode == 0, result.stderr
    assert commands == [
        "pg_isready|",
        "pg_dumpall|",
        "pg_dumpall|",
        *[f"pg_dump|{expected}"] * 4,
        f"psql|{expected}",
    ]

    snapshot = backup_root / "latest"
    assert snapshot.is_symlink()
    for name in (
        "postgres_globals",
        "postgres_all_databases",
        "aria_warehouse",
        "aria_data_schema",
        "aria_engine_schema",
        "litellm_schema",
    ):
        with gzip.open(snapshot / f"{name}.sql.gz", "rt") as dump:
            assert dump.read() == "fixture output\n"
    assert (snapshot / "aria_export.json").read_text() == "fixture output\n"
    with tarfile.open(snapshot / "aria_memories.tar.gz", "r:gz") as archive:
        assert archive.extractfile("aria_memories/fixture.txt").read() == b"fixture memory\n"


def test_failed_dump_does_not_publish_snapshot(tmp_path):
    result, backup_root, commands = run_snapshot(
        tmp_path, "DB_NAME=custom_db\n", fail_dump=True
    )
    assert result.returncode != 0
    assert commands == [
        "pg_isready|",
        "pg_dumpall|",
        "pg_dumpall|",
        "pg_dump|custom_db",
    ]
    assert not (backup_root / "latest").is_symlink()
    assert not (backup_root / "latest").exists()
