"""S-195: no document and no make target offers pytest on the whole tests/ directory, and no document
holds a private network address. Reads tracked files only; the one command it runs is `git ls-files`."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MAKEFILE = ROOT / "Makefile"
GIT = shutil.which("git")
if not (GIT and MAKEFILE.is_file() and (ROOT / ".git").exists()):
    # The nightly job runs this directory inside aria-engine, where the checkout is not mounted.
    pytest.skip("this tree is not a git checkout with its root documents", allow_module_level=True)

# The agent's own files and the prompts are corrected by other tickets.
EXCLUDED = ("aria_mind/", "aria_souvenirs/", "aria_memories/", "prompts/")
# pytest, any options, then the directory itself: `pytest tests/ -v`, `python -m pytest -q tests`.
WHOLE_DIRECTORY = re.compile(
    r"pytest(?:[ \t]+-[^\s`]+)*[ \t]+tests(?:/(?![\w-]|\.\w)|(?=[ \t]+-|[ \t]*[`\"'|;&)]|[ \t]*$))", re.M)
# pytest with options and no path, alone on a line or in a code span: pyproject.toml sets testpaths to tests.
NO_PATH = re.compile(r"(?:^[ \t]*|`)(?:\S*python\S*[ \t]+-m[ \t]+)?pytest(?:[ \t]+-[^\s`]+)+[ \t]*(?:`|$)", re.M)
EXPLICIT_PATH = re.compile(r"pytest\b.*[ \t]tests/[\w.]")
# 10.x.x.x, 172.16-31.x.x and 192.168.x.x, also with the last parts masked (192.168.0.x).
PRIVATE_ADDRESS = re.compile(
    r"(?<![\w.])(?:10\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}|192\.168\.[\dx*]{1,3})"
    r"\.[\dx*]{1,3}(?!\d|\.\d)")


def _documents():
    """(name, text) of every tracked Markdown file outside the excluded folders."""
    listed = subprocess.run([GIT, "-C", str(ROOT), "ls-files", "-z", "--", "*.md"],
                            capture_output=True, text=True, check=True).stdout
    names = [name for name in listed.split("\0") if name and not name.startswith(EXCLUDED)]
    return [(name, (ROOT / name).read_text(encoding="utf-8", errors="replace"))
            for name in names if (ROOT / name).is_file()]


def _found(pattern, name, text):
    """file:line: match, for every place where the text holds the pattern."""
    places = [(text.count("\n", 0, hit.start()) + 1, hit.group(0).strip()) for hit in pattern.finditer(text)]
    return [f"{name}:{line}: {match}" for line, match in places]


def _offers_the_whole_directory(text):
    return bool(WHOLE_DIRECTORY.search(text) or NO_PATH.search(text))


@pytest.mark.parametrize("line", [
    "pytest tests/ -v", "pytest tests", "python -m pytest tests/", "pytest -x -q tests/", "run `pytest tests/` first",
    'pytest tests/ -k "streaming" -v', "pytest tests/*.py", "never run pytest tests/.",
    "pytest --cov=src --cov-report=html", "re-run with `python -m pytest -q`"])
def test_the_forms_of_the_whole_directory_are_recognised(line):
    assert _offers_the_whole_directory(line)


@pytest.mark.parametrize("line", [
    "python -m pytest tests/unit tests/skills tests/test_backup_delivery.py", "pytest tests/test_health.py -v",
    "pytest aria_skills/<skill_name>/tests/ -v --asyncio-mode=auto",
    "python -m pytest -q -p no:cacheprovider tests/unit", "each skill has pytest tests for its tools",
    "import pytest", "`pytest` + `asyncio`", "pytest on the whole `tests/` directory reaches the live API"])
def test_explicit_paths_and_prose_are_left_alone(line):
    assert not _offers_the_whole_directory(line)


def test_no_document_offers_pytest_on_the_whole_tests_directory():
    documents = _documents()
    assert any(name == "CONTRIBUTING.md" for name, _ in documents), "the tracked documents were not found"
    found = [hit for name, text in documents for pattern in (WHOLE_DIRECTORY, NO_PATH)
             for hit in _found(pattern, name, text)]
    assert found == [], "name the paths: the host suite is stated in CONTRIBUTING.md, Running Tests"


def test_every_make_recipe_that_runs_pytest_names_its_paths():
    text = MAKEFILE.read_text(encoding="utf-8")
    variables = dict(re.findall(r"^(\w+)[ \t]*:?=[ \t]*(.*)$", text, re.M))
    recipes = [re.sub(r"\$\((\w+)\)", lambda use: variables.get(use.group(1), use.group(0)), line)
               for line in text.splitlines() if line.startswith("\t") and "pytest" in line]
    assert recipes, "no make recipe runs pytest any more: this test would prove nothing"
    assert [line for line in recipes if WHOLE_DIRECTORY.search(line) or not EXPLICIT_PATH.search(line)] == []


@pytest.mark.parametrize("text, held", [
    ("ssh admin@192.168.0.10", True), ("SERVICE_HOST=192.168.0.x", True), ("http://10.0.0.7:8000", True),
    ("override on Linux: 172.17.0.1", True), ("bind 0.0.0.0", False), ("http://127.0.0.1:1", False),
    ("NAS_BACKUP_HOST=192.0.2.1", False), ("version 110.0.5481.77", False), ("172.32.0.1 is public", False)])
def test_private_addresses_are_recognised(text, held):
    assert bool(PRIVATE_ADDRESS.search(text)) is held


def test_no_document_holds_a_private_network_address():
    found = [hit for name, text in _documents() for hit in _found(PRIVATE_ADDRESS, name, text)]
    assert found == [], "write <host>: the operator keeps the real value in the untracked stacks/brain/.env"
