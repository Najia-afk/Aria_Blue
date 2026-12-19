"""U-5: the curated memory comes from the instance. The source of the mount is a setting; the path
inside the container and the stored keys stay; an empty folder is a quiet start. No database, no model."""
from __future__ import annotations

import asyncio
import re
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[2]
PATCH = ROOT / "deploy" / "compose-safe-defaults.patch"
EXAMPLE = ROOT / "stacks" / "brain" / ".env.example"
INSIDE = ":/aria_souvenirs:ro"


@pytest.fixture
def ingest(monkeypatch):
    # Other unit tests leave a MagicMock in place of the `db` package.
    for name in list(sys.modules):
        if name.split(".")[0] == "db" and isinstance(sys.modules[name], MagicMock):
            monkeypatch.delitem(sys.modules, name)
    import aria_engine.memory_file_ingest as module
    return module


def _no_database():
    raise AssertionError("the database was opened")


def test_an_empty_folder_of_a_new_instance_is_a_quiet_start(ingest, tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, "SOUVENIRS_ROOT", tmp_path)
    stats = asyncio.run(ingest.ingest_markdown_memories(_no_database))
    assert "error" not in stats and not any(stats.values())


def test_files_without_their_include_list_are_still_refused(ingest, tmp_path, monkeypatch):
    (tmp_path / "note.md").write_text("kept", encoding="utf-8")
    monkeypatch.setattr(ingest, "SOUVENIRS_ROOT", tmp_path)
    stats = asyncio.run(ingest.ingest_markdown_memories(_no_database))
    assert stats["error"].startswith("include list not readable") and stats["inserted"] == 0


def test_the_patch_changes_the_source_of_the_mount_and_nothing_inside_the_container(ingest):
    lines = PATCH.read_text(encoding="utf-8").splitlines()
    [before] = [line[1:].strip() for line in lines if line.startswith("-") and line.endswith(INSIDE)]
    [after] = [line[1:].strip() for line in lines if line.startswith("+") and line.endswith(INSIDE)]
    setting = re.fullmatch(r"- \$\{ARIA_SOUVENIRS_DIR:-([^}]+)\}" + re.escape(INSIDE), after)
    assert setting and setting.group(1) == "../../instance/souvenirs"
    # What a running instance pins is the source it has today.
    pinned = re.search(r"^#[ \t]*@pinned .*\bARIA_SOUVENIRS_DIR=(\S+)", EXAMPLE.read_text(encoding="utf-8"), re.M)
    assert before == f"- {pinned.group(1)}{INSIDE}"
    # The key of a file is its path from the folder above the mount point, whatever the host folder is.
    assert ingest.SOUVENIRS_ROOT.name == "aria_souvenirs"
    assert ingest._relative_path(ingest.SOUVENIRS_ROOT / "letters" / "one.md") == "aria_souvenirs/letters/one.md"
