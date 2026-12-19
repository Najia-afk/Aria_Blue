"""S-195: no document and no make target offers pytest on the whole tests/ directory, and no document
holds a private network address, an account or a key path. Every prompt file is read. Reads tracked
files only; the one command it runs is `git ls-files`.
S-196: every path the sprint prompt (its core and its modules) names exists."""
import fnmatch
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

# The agent's own files have their own tickets; the dated souvenirs and her runtime store are no documents.
EXCLUDED = ("aria_mind/", "aria_souvenirs/", "aria_memories/")
# The core of the sprint prompt and the modules it names.
SPRINT_PROMPT = ("prompts/PO_SCRUM_SPRINT.md", "prompts/sprint/")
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
# An account in a home path, a key file, an SSH line with a real key. A <placeholder> or a [placeholder]
# is none of them, and neither is the list of the keys that may log in.
HOST_DETAIL = re.compile(r"/(?:Users|home)/\w|\.ssh/(?!authorized_keys\b)\w|ssh[ \t]+-i[ \t]+[^<\[\s]")
# A word that can be a path of this repository; <placeholders> and * are part of the word.
PATH_WORD = re.compile(r"[\w.<>*-]+(?:/[\w.<>*-]+)*/?")
# Named on purpose although git never tracks it: the operator keeps it on the host.
HOST_ONLY = ("stacks/brain/.env",)


def _tracked(*patterns):
    """Names of the tracked files, all of them or those that match the patterns."""
    listed = subprocess.run([GIT, "-C", str(ROOT), "ls-files", "-z", "--", *patterns],
                            capture_output=True, text=True, check=True).stdout
    return [name for name in listed.split("\0") if name]


def _documents():
    """(name, text) of every tracked Markdown file outside the excluded folders."""
    names = [name for name in _tracked("*.md") if not name.startswith(EXCLUDED)]
    return [(name, (ROOT / name).read_text(encoding="utf-8", errors="replace"))
            for name in names if (ROOT / name).is_file()]


def _sprint_prompt():
    """(name, text) of the core of the sprint prompt and of each of its modules."""
    prompt = [(name, text) for name, text in _documents() if name.startswith(SPRINT_PROMPT)]
    assert {name for name, _ in prompt} > {SPRINT_PROMPT[0]}, "the core and its modules were not found"
    return prompt


def _named_paths(text, top_level):
    """The words of a text that name a file or a folder of this repository: a document by its name,
    anything else by a first part that is a tracked entry of the repository root."""
    words = {word.rstrip(".:") for word in re.split(r"[\s`|()\"',;]+", text)}
    return sorted(word for word in words if PATH_WORD.fullmatch(word)
                  and (word.endswith(".md") or ("/" in word and word.split("/")[0] in top_level)))


def _missing(words, tracked):
    """The named paths that are no tracked file, no folder of tracked files and no pattern that matches one."""
    def exists(word):
        pattern = re.sub(r"<[^>]*>|X{2,}", "*", word).rstrip("/")
        return any(fnmatch.fnmatchcase(name, pattern) or fnmatch.fnmatchcase(name, pattern + "/*")
                   for name in tracked)
    return [word for word in words if word not in HOST_ONLY and not exists(word)]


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
    assert found == [], "write [address]: the operator keeps the real value in the untracked stacks/brain/.env"


@pytest.mark.parametrize("text, held", [
    ("checkout at `/Users/someone/aria`", True), ("SSH key at `~/.ssh/some_key`", True),
    ("ssh -i some_key someone@server", True), ("logs under /home/someone/aria", True),
    ("`<user>@<host>`, SSH key at `<key>`", False), ("ssh -i <key> <user>@<host>", False),
    ("/Users/<user>/aria", False), ("venv at `.venv/`", False),
    ("ssh -i [key] [account]@[address]", False), ("checkout at `/Users/[account]/aria`", False),
    ("the login key stays in `~/.ssh/authorized_keys`", False)])
def test_host_details_are_recognised(text, held):
    assert bool(HOST_DETAIL.search(text)) is held


def test_no_document_holds_an_account_or_a_key_path():
    documents = _documents()
    assert any(name.startswith("prompts/") for name, _ in documents), "the prompt files were not read"
    found = [hit for name, text in documents for hit in _found(HOST_DETAIL, name, text)]
    assert found == [], "write [account], [address], [key]: the operator keeps the real values in stacks/brain/.env"


@pytest.mark.parametrize("text, named", [
    ("Review `plans/SPRINT_OVERVIEW.md` for state", ["plans/SPRINT_OVERVIEW.md"]),
    ("ORM models in `src/database/`.", ["src/database/"]),
    ("| `AUDIT_REPORT.md` | Latest audit |", ["AUDIT_REPORT.md"]),
    ("Run `python tests/check_architecture.py`", ["tests/check_architecture.py"]),
    ("| `lessons` | Review and update tasks/lessons.md |", ["tasks/lessons.md"]),
    ("the ticket `aria_souvenirs/<latest>/sprint/E*-SXX-*.md`", ["aria_souvenirs/<latest>/sprint/E*-SXX-*.md"]),
    ("accept/reject deliverables, the affected skill/tool, ✅/❌", []),
    ("the page `/goals`, the route `GET /api/engine/chat`", []),
    ("`.env` and `.env.example`, venv at `.venv/`, `skill.json`", []),
    ("`<user>@<host>` and `docker logs aria-engine --tail=100`", []),
    ("see https://example.org/tests/unit", [])])
def test_the_words_that_name_a_repository_path_are_recognised(text, named):
    assert _named_paths(text, {"plans", "src", "tests", "tasks", "aria_souvenirs"}) == named


def test_a_named_path_is_a_tracked_file_a_folder_or_a_pattern_that_matches_one():
    tracked = _tracked()
    here = ["README.md", "tests/unit", "aria_mind/soul/", "aria_skills/<skill>/skill.json",
            "aria_souvenirs/<latest>/SPRINT_<n>_BOARD.md", "aria_souvenirs/<latest>/sprint/E*-SXX-*.md", HOST_ONLY[0]]
    gone = ["plans/SPRINT_OVERVIEW.md", "plans/sprint/E*-S*.md", "src/database/", "AUDIT_REPORT.md"]
    assert _missing(here + gone, tracked) == gone


def test_the_sprint_prompt_names_only_paths_that_exist():
    tracked = _tracked()
    top_level = {name.split("/")[0] for name in tracked}
    missing = {name: _missing(_named_paths(text, top_level), tracked) for name, text in _sprint_prompt()}
    assert {name: words for name, words in missing.items() if words} == {}, "name what replaced the path, or drop it"
