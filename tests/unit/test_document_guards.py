"""S-195: no document and no make target offers pytest on the whole tests/ directory, and no document
holds a private network address, an account or a key path. Every prompt file is read. Reads tracked
files only; the one command it runs is `git ls-files`.
S-196: every path the sprint prompt (its core and its modules) names exists.
S-197: every relative link of every document resolves, the map (docs/index.md) lists every document,
and a dated document is in docs/archive/ and points to the map.
S-199: running and deploying is one folder that the old guide points to, the pages on how Aria is built
hold no command, and each standing rule of the owner is a dated record.
U-1: one page holds the quick start, the four pages that each gave a procedure point to it, and the
compose recipes of the Makefile name the compose file.
U-14: the README states memory, disk, the daily free requests and what goes to which third party; its
memory figure follows the limits of the stack, and it names each remote model endpoint of the catalog.
S-200: one guide tells how to write a skill and its example manifest has the shape of the template's;
the lessons are grouped by theme, each under the heading of its day."""
import fnmatch
import json
import posixpath
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import unquote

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
# A link in a fenced block or in a code span is an example, not a link.
CODE_SPAN = re.compile(r"`[^`\n]*`")
LINK = re.compile(r"\]\(\s*<?([^)\s>]+)>?[^)]*\)|(?:src|href)=[\"']([^\"']+)[\"']|^[ \t]*\[[^\]]+\]:[ \t]*(\S+)", re.M)
HEADING = re.compile(r"#{1,6}[ \t]+(.*?)[ \t#]*$")
# The dated souvenirs and the agent's run-time store are no documents: not on the map, their links not read.
DATED = ("aria_souvenirs/", "aria_memories/")
# Where the agent writes at run time: git tracks little of it, so a link into it resolves on the host only.
RUNTIME_STORE = "aria_memories/"
MAP = "docs/index.md"
ARCHIVE = "docs/archive/"
OPERATIONS = "docs/operations/"
DECISIONS = "docs/decisions/"
QUICK_START = "docs/operations/quickstart.md"
RESOURCES = "## What it needs, what it costs, where your data goes"
SKILL_GUIDE = "aria_skills/HOW_TO_ADD_A_SKILL.md"
LESSONS = "tasks/lessons.md"
# The marks of a first start: the script that writes the settings file, a clone, a copy of the example
# file, the bare start of every service.
FIRST_START = re.compile(r"first-run\.(?:sh|ps1)|git clone|cp [\w/.]*\.env\.example|compose up -d[ \t]*(?:$|[`#])", re.M)
# What is run on a host: such a line belongs to docs/operations/, not to a page on how Aria is built.
HOST_COMMAND = re.compile(r"docker (?:compose|restart|exec|logs)|launchctl|pg_dump")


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


def _markdown():
    """(name, text) of every tracked Markdown file outside the dated material: the documents of the map."""
    return [(name, (ROOT / name).read_text(encoding="utf-8", errors="replace"))
            for name in _tracked("*.md") if not name.startswith(DATED) and (ROOT / name).is_file()]


def _outside_code(text, spans=True):
    """The text line for line, with fenced blocks emptied and, unless told otherwise, code spans removed."""
    kept, fenced = [], False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            kept.append("")
        else:
            kept.append("" if fenced else CODE_SPAN.sub("", line) if spans else line)
    return "\n".join(kept)


def _anchors(text):
    """The anchors a page offers: one for each heading, formed as the forge forms them, and the named ones."""
    seen, anchors = {}, set(re.findall(r"(?:name|id)=\"([^\"]+)\"", text))
    for line in _outside_code(text, spans=False).splitlines():
        heading = HEADING.match(line)
        if heading:
            title = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading.group(1)).lower()
            slug = re.sub(r"[^\w\- ]", "", title).replace(" ", "-")
            anchors.add(f"{slug}-{seen[slug]}" if slug in seen else slug)
            seen[slug] = seen.get(slug, 0) + 1
    return anchors


def _links(name, text):
    """(line, target, the path from the repository root it leads to, anchor) of each relative link of a document."""
    prose = _outside_code(text)
    for hit in LINK.finditer(prose):
        target = next(part for part in hit.groups() if part)
        if re.match(r"[A-Za-z][A-Za-z0-9+.-]*:|//", target):
            continue
        path, _, anchor = target.partition("#")
        path = unquote(path.split("?")[0])
        if not path:
            place = name
        elif path.startswith("/"):
            place = posixpath.normpath(path.lstrip("/"))
        else:
            place = posixpath.normpath(posixpath.join(posixpath.dirname(name), path))
        yield prose.count("\n", 0, hit.start()) + 1, target, "" if place == "." else place, anchor


def _section(name, heading):
    """The text of one section of a document: from its heading to the next heading of that level."""
    text = (ROOT / name).read_text(encoding="utf-8")
    assert heading in text, f"{name} has no section {heading!r}"
    return text.split(heading, 1)[1].split("\n## ", 1)[0]


def _memory_limits():
    """MiB by service: the mem_limit of each service that starts without a profile. A limit that is a
    setting takes its value from .env.example, as a new instance does."""
    compose = (ROOT / "stacks/brain/docker-compose.yml").read_text(encoding="utf-8")
    settings = dict(re.findall(r"^(\w+)=(\S+)", (ROOT / "stacks/brain/.env.example").read_text(encoding="utf-8"), re.M))
    services = re.split(r"^services:[ \t]*\n", compose, maxsplit=1, flags=re.M)[1]
    services = re.split(r"^(?:volumes|networks|secrets|configs):", services, maxsplit=1, flags=re.M)[0]
    limits = {}
    for block in re.split(r"^  (?=[a-z][\w-]*:[ \t]*$)", services, flags=re.M):
        limit = re.search(r"^    mem_limit:[ \t]*(\S+)", block, re.M)
        if limit and not re.search(r"^    profiles:", block, re.M):
            value = re.sub(r"\$\{(\w+):-([^}]+)\}", lambda use: settings.get(use.group(1), use.group(2)), limit.group(1))
            limits[block.split(":", 1)[0]] = float(value[:-1]) * {"m": 1, "g": 1024}[value[-1].lower()]
    return limits


def _broken_links(documents, tracked):
    """file:line: target, for each relative link that leads to no tracked file, to no folder of tracked files,
    or to an anchor its page does not offer."""
    folders = {""} | {name[:cut] for name in tracked for cut in range(len(name)) if name[cut] == "/"}
    pages, offered, broken = dict(documents), {}, []
    for name, text in documents:
        for line, target, place, anchor in _links(name, text):
            if place.startswith(RUNTIME_STORE):
                continue
            if anchor and place in pages:
                if place not in offered:
                    offered[place] = _anchors(pages[place])
                found = anchor.lower() in offered[place]
            else:
                found = place in tracked or place in folders
            if not found:
                broken.append(f"{name}:{line}: {target}")
    return broken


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


@pytest.mark.parametrize("text, targets", [
    ('see [the map](docs/index.md) and [the rules](../a.md#top "title")', ["docs/index.md", "../a.md#top"]),
    ('<img src="aria_mind/x.png" alt="x">', ["aria_mind/x.png"]),
    ("[ref]: stacks/brain/ENV.md", ["stacks/brain/ENV.md"]),
    ("[site](https://example.org/a.md), [mail](mailto:a@example.org)", []),
    ("`[text](gone.md)` is how a link is written", []),
    ("```\n[text](gone.md)\n```", [])])
def test_relative_links_are_recognised(text, targets):
    assert [target for _, target, _, _ in _links("README.md", text)] == targets


def test_a_link_leads_to_a_tracked_file_a_folder_or_an_anchor_of_its_page():
    tracked = {"README.md", "docs/index.md", "aria_skills/api_client/skill.json"}
    pages = [("README.md", "# Aria\n## Quick Start\n[a](docs/index.md) [b](aria_skills/) [c](#quick-start) [d](docs/gone.md) "
                           "[e](docs/index.md#nowhere) [f](../outside.md) [g](aria_memories/logs/cycle.json)"),
             ("docs/index.md", "# Documents: the map\n[up](../README.md#aria) [code](../aria_skills/api_client/skill.json#l3)")]
    assert _broken_links(pages, tracked) == [
        "README.md:3: docs/gone.md", "README.md:3: docs/index.md#nowhere", "README.md:3: ../outside.md"]


def test_every_relative_link_in_tracked_markdown_resolves():
    documents = _markdown()
    assert len(documents) > 50, "the tracked documents were not found"
    assert _broken_links(documents, set(_tracked())) == [], "correct the target, or drop the link with the page it led to"


def test_the_map_lists_every_document():
    text = (ROOT / MAP).read_text(encoding="utf-8")
    listed = {place for _, _, place, _ in _links(MAP, text)}
    families = [re.sub(r"<[^>]*>", "*", span) for span in re.findall(r"`([^`\n]*[*<][^`\n]*)`", text)]
    unlisted = [name for name, _ in _markdown() if name != MAP and name not in listed
                and not any(fnmatch.fnmatchcase(name, family) for family in families)]
    assert unlisted == [], "one row in docs/index.md for each: the question the page answers"


def test_a_dated_document_is_in_the_archive_and_points_to_the_map():
    documents = _markdown()
    dated = [name for name, _ in documents if re.search(r"20\d\d-?\d\d-?\d\d", name) and not name.startswith(ARCHIVE)]
    assert dated == [], "a document with a date in its name is a record: retire it to docs/archive/"
    archived = [(name, text) for name, text in documents if name.startswith(ARCHIVE)]
    assert archived, "docs/archive/ was not found"
    lost = [name for name, text in archived
            if MAP not in [place for line, _, place, _ in _links(name, text) if line <= 3]]
    assert lost == [], "the first lines of a retired document say that it is one, and link to the map"


def test_operations_are_one_folder_and_how_it_is_built_is_another():
    pointer = (ROOT / "DEPLOYMENT.md").read_text(encoding="utf-8")
    pages = {name for name, _ in _markdown() if name.startswith(OPERATIONS)}
    assert len(pages) >= 6 and pages <= {place for _, _, place, _ in _links("DEPLOYMENT.md", pointer)}, \
        "DEPLOYMENT.md points to every page of docs/operations/"
    assert "```" not in pointer, "the pointer holds no procedure of its own"
    built = {name: HOST_COMMAND.findall((ROOT / name).read_text(encoding="utf-8")) for name in ("ARCHITECTURE.md", "STRUCTURE.md")}
    assert not any(built.values()), f"a command to run, deploy or restore belongs to docs/operations/: {built}"


@pytest.mark.parametrize("name", ["README.md", "ARCHITECTURE.md", "llms.txt"])
def test_no_page_types_the_version_that_version_py_owns(name):
    """The README said 4.4 for six releases."""
    typed = re.findall(r"[Vv]ersion \**\d+\.\d+", (ROOT / name).read_text(encoding="utf-8"))
    assert not typed, f"{name}: {typed}. The version is written once, in aria_engine/version.py."


def test_one_page_holds_the_quick_start_and_the_others_point_to_it():
    page = (ROOT / QUICK_START).read_text(encoding="utf-8")
    assert "make up" in page
    summed_up = set(re.findall(r"`(make [\w-]+)`", _section("README.md", "## Quick Start")))
    assert summed_up <= set(re.findall(r"make [\w-]+", page)), "the README sums up no command the quick start does not hold"
    for name in ("README.md", "CONTRIBUTING.md", "DEPLOYMENT.md", "deploy/README.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert QUICK_START in {place for _, _, place, _ in _links(name, text)}, f"{name} points to the quick start"
        assert FIRST_START.findall(text) == [], f"{name} repeats no step of the quick start"


def test_the_compose_recipes_of_the_makefile_name_a_tracked_compose_file():
    text = MAKEFILE.read_text(encoding="utf-8")
    variables = dict(re.findall(r"^(\w+)[ \t]*:?=[ \t]*(.*)$", text, re.M))
    compose = re.sub(r"\$\((\w+)\)", lambda use: variables.get(use.group(1), use.group(0)), variables["COMPOSE"])
    named = re.search(r"-f[ \t]+(\S+)", compose)
    assert named and named.group(1) in _tracked(), "docker compose finds no file at the repository root: name it"
    assert [line for line in text.splitlines() if line.startswith("\t") and re.search(r"docker[ \t-]compose", line)] == [], \
        "a recipe calls $(COMPOSE), which names the file"


def test_the_memory_the_readme_states_is_the_sum_of_the_limits_of_the_default_services():
    limits = _memory_limits()
    stated = re.search(r"about ([\d.]+) GiB", _section("README.md", RESOURCES))
    assert len(limits) >= 8 and stated, "the README states the sum of the limits as 'about N GiB'"
    assert abs(sum(limits.values()) / 1024 - float(stated.group(1))) <= 0.5, \
        f"the limits now add up to {sum(limits.values()) / 1024:.1f} GiB: {limits}"


def test_the_readme_names_each_remote_model_endpoint_of_the_catalog():
    catalog = (ROOT / "aria_models/models.yaml").read_text(encoding="utf-8")
    remote = {host.split(".")[-2] for host in re.findall(r"api_base:[ \t]*https?://([\w.-]+)", catalog)
              if "." in host and not host.startswith(("host.", "localhost", "127."))}
    remote |= set(re.findall(r"\b(openrouter)/", catalog))
    section = _section("README.md", RESOURCES).lower()
    assert remote and [name for name in sorted(remote) if name not in section] == [], \
        "under 'Where your data goes', name each remote endpoint a model of the catalog is called at"
    assert "allowance:" in section and "50" in section and "1,000" in section, "the daily free requests and who shares them out"


def test_one_guide_tells_how_to_write_a_skill_and_the_others_point_to_it():
    for name in ("aria_skills/SKILL_CREATION_GUIDE.md", "aria_skills/SKILL_STANDARD.md", "SKILLS.md", "CONTRIBUTING.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert SKILL_GUIDE in {place for _, _, place, _ in _links(name, text)}, f"{name} points to the one skill guide"
        assert not re.search(r"cp -r aria_skills/_template|aria_skills/__init__\.py", text), f"{name} repeats no step of the guide"
    guide = (ROOT / SKILL_GUIDE).read_text(encoding="utf-8")
    assert "aria_skills/__init__.py" not in guide, "auto-wiring needs no import line: the guide tells none"
    example = json.loads(re.search(r"```json\n(.*?)\n```", guide, re.S).group(1))
    template = json.loads((ROOT / "aria_skills/_template/skill.json").read_text(encoding="utf-8"))
    assert set(example) == set(template), "the manifest of the guide has the keys of the template's manifest"
    assert example["name"].startswith("aria-") and template["name"].startswith("aria-")
    assert not [tool["name"] for tool in example["tools"] + template["tools"] if "__" in tool["name"]], \
        "a manifest names a tool by its method; the engine adds the skill in front"


def test_the_lessons_are_grouped_by_theme_and_each_keeps_the_heading_of_its_day():
    text = (ROOT / LESSONS).read_text(encoding="utf-8")
    themes = re.findall(r"^- \[(.+?)\]\(#[\w-]+\)$", _section(LESSONS, "## Themes"), re.M)
    headings = [line[3:] for line in _outside_code(text, spans=False).splitlines() if line.startswith("## ")]
    assert len(themes) >= 6 and headings == ["Themes"] + themes, "each second-level heading is a theme of the list at the top"
    assert [title for title in themes if re.search(r"\d{4}|Sprint|S-\d", title)] == [], "a theme is a subject, not a sprint or a day"
    for theme in re.split(r"^## ", text, flags=re.M)[2:]:
        first = [line for line in theme.splitlines()[1:] if line.strip()][0]
        assert first.startswith("### "), f"under '{theme.splitlines()[0]}' a lesson stands below the heading of its day"


def test_each_standing_rule_is_a_dated_record_under_the_title_the_sprint_prompt_gives_it():
    core = (ROOT / SPRINT_PROMPT[0]).read_text(encoding="utf-8")
    titles = {int(number): title for number, title in re.findall(r"^(\d+)\. \*\*(.+?):\*\*", core, re.M)}
    records = {int(name[len(DECISIONS):][:4]): text for name, text in _markdown() if re.match(DECISIONS + r"\d{4}-", name)}
    assert {0, 7, 8, 9, 10} <= set(records), "decision 0 and rules 7 to 10 each have a record"
    for number, text in records.items():
        assert text.splitlines()[0] == f"# {number}. {titles[number]}", "a record carries the number and the title of its rule"
        assert re.search(r"^- \*\*Date:\*\* 20\d\d-\d\d-\d\d$", text, re.M) and re.search(r"^- \*\*Status:\*\* \w", text, re.M)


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
