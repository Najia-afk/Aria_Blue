"""S-213: one inventory of what the stack is made of, a licence policy it is checked against, and
the notices generated from it. Nothing is downloaded: the check reads the tree and installed metadata."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import component_inventory as inventory  # noqa: E402

POLICY = inventory.load_policy(ROOT)


def _component(licence, kind="pypi", name="some-package"):
    return {"kind": kind, "name": name, "version": "1.0", "licence": licence}


def test_the_inventory_and_the_notices_are_what_the_tree_gives_today_and_every_licence_is_inside_the_policy():
    assert inventory.problems(ROOT) == []


def test_every_pinned_package_image_model_and_library_is_in_the_inventory():
    kinds = {row["kind"] for row in inventory.recorded(ROOT)}
    assert kinds == set(inventory.KINDS)
    pinned = {line.split("==")[0] for lock in (ROOT / inventory.LOCKS).glob("*.txt")
              for line in lock.read_text(encoding="utf-8").splitlines() if "==" in line}
    assert pinned == {row["name"] for row in inventory.recorded(ROOT) if row["kind"] == "pypi"}


@pytest.mark.parametrize("licence, kind, name, expected", [
    ("MIT", "pypi", "some-package", "allowed"),
    ("BSL-1.0", "pypi", "some-package", "allowed"),
    ("Apache-2.0 WITH LLVM-exception", "pypi", "some-package", "allowed"),
    ("Apache-2.0 WITH unknown-exception", "pypi", "some-package", "not allowed"),
    ("MIT License", "pypi", "some-package", "allowed"),
    ("Apache-2.0 OR GPL-3.0-only", "pypi", "some-package", "allowed"),
    ("(MIT AND BSD-3-Clause) OR GPL-2.0-only", "pypi", "some-package", "allowed"),
    ("MIT AND GPL-3.0-only", "pypi", "some-package", "not allowed"),
    ("GPL-3.0-only", "pypi", "some-package", "not allowed"),
    ("AGPL-3.0-only", "image", "some/image", "separate service"),
    ("SSPL-1.0", "image", "some/image", "not allowed"),
    ("Free for personal use", "pypi", "some-package", "not allowed"),
    ("MIT AND", "pypi", "some-package", "not allowed"),
    ("LGPL-3.0-only", "pypi", "psycopg", "exception"),
    ("GPL-3.0-only", "pypi", "psycopg", "not allowed"),
    (None, "image", "some/image", "to confirm"),
])
def test_a_licence_stands_where_the_policy_puts_it(licence, kind, name, expected):
    assert inventory.standing(_component(licence, kind, name), POLICY) == expected


@pytest.fixture
def tree(tmp_path):
    """A small tree with one of each owner file, and no installed package to read."""
    files = {
        f"{inventory.LOCKS}/aria-api.txt": "# python 3.13\nleftpad==1.0.0\nown-package @ file:///build\n",
        inventory.COMPOSE: "services:\n  db:\n    image: some/db:1.2@sha256:abc\n  api:\n    build: .\n",
        inventory.MODELS: "models:\n  small:\n    litellm:\n      model: provider/small\n",
        inventory.LIBRARIES: json.dumps({"vendored": [{"name": "chart", "version": "4.4.1", "licence": "MIT", "sha256": "f0"}],
                                         "remote": [{"name": "fonts", "requested": "unpinned", "licence": "OFL-1.1"}]}),
        inventory.POLICY: (ROOT / inventory.POLICY).read_text(encoding="utf-8"),
        **{path: "FROM python:3.14-slim AS builder\nFROM python:3.14-slim\n" for path in inventory.DOCKERFILES},
    }
    for path, text in files.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, encoding="utf-8")
    (tmp_path / "none").mkdir()
    return tmp_path


def test_what_cannot_be_read_offline_is_to_confirm_and_a_second_run_writes_the_same_files(tree):
    rows = {row["name"]: row for row in inventory.write(tree, [tree / "none"])}
    assert set(rows) == {"leftpad", "some/db", "python", "small", "chart", "fonts"}
    assert rows["leftpad"]["licence"] is None and rows["leftpad"]["licence_source"] == "to confirm"
    assert rows["some/db"]["version"] == "1.2" and rows["some/db"]["digest"] == "sha256:abc"
    assert rows["chart"]["licence"] == "MIT"
    paths = (
        inventory.INVENTORY,
        inventory.NOTICES,
        f"{inventory.NOTICES_DIR}/{inventory.NOTICE_FILES['policy']}",
        f"{inventory.NOTICES_DIR}/{inventory.NOTICE_FILES['pypi']}",
        f"{inventory.NOTICES_DIR}/{inventory.NOTICE_FILES['image']}",
        f"{inventory.NOTICES_DIR}/{inventory.NOTICE_FILES['model']}",
        f"{inventory.NOTICES_DIR}/{inventory.NOTICE_FILES['npm']}",
    )
    first = [(tree / name).read_text(encoding="utf-8") for name in paths]
    inventory.write(tree, [tree / "none"])
    assert first == [(tree / name).read_text(encoding="utf-8") for name in paths]
    assert "| leftpad | 1.0.0 | aria-api | – | to confirm | to confirm |" in first[3]
    assert inventory.problems(tree, [tree / "none"]) == []


def test_the_check_names_a_new_package_a_changed_licence_and_a_licence_outside_the_policy(tree, monkeypatch, capsys):
    inventory.write(tree, [tree / "none"])
    lock = tree / inventory.LOCKS / "aria-api.txt"
    lock.write_text(lock.read_text(encoding="utf-8") + "newcomer==2.0\n", encoding="utf-8")
    assert any("out of date" in line for line in inventory.problems(tree, [tree / "none"]))

    inventory.write(tree, [tree / "none"])
    held = json.loads((tree / inventory.INVENTORY).read_text(encoding="utf-8"))
    for row in held["components"]:
        if row["name"] == "newcomer":
            row.update(licence="GPL-3.0-only", licence_source="installed metadata (License-Expression)")
    (tree / inventory.INVENTORY).write_text(inventory.inventory_text(held["components"]), encoding="utf-8")
    found = inventory.problems(tree, [tree / "none"])
    assert "licence outside the policy: newcomer 2.0 (GPL-3.0-only, pypi)" in found

    monkeypatch.setattr(inventory, "installed_licences", lambda paths, names: {("newcomer", "2.0"): ("MIT", "installed metadata")})
    assert "licence changed: newcomer 2.0 was GPL-3.0-only, is MIT" in inventory.problems(tree, [tree / "none"])
    monkeypatch.setattr(inventory, "ROOT", tree)
    assert inventory.main(["--check"]) == 1 and "newcomer" in capsys.readouterr().out

