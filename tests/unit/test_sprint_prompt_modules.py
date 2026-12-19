"""S-196: the sprint prompt is a core, prompts/PO_SCRUM_SPRINT.md, that names its process modules under
prompts/sprint/. Nothing of the single file it replaced is lost. Reads files only."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CORE = "prompts/PO_SCRUM_SPRINT.md"
if not (ROOT / CORE).is_file():
    # The nightly job runs this directory inside aria-engine, where prompts/ is not mounted.
    pytest.skip("the sprint prompt is not in this tree", allow_module_level=True)

# Every section heading of the prompt as it was before S-196: one file of 285 lines.
OLD_SECTIONS = (
    "# Aria Sprint — PO / Scrum Master Prompt", "## Role & Identity", "## Project Context — Read These First",
    "### Architecture & Constraints", "### Sprint Plan", "### Soul & Identity (DO NOT MODIFY)",
    "### Operational", "## Hard Constraints (NEVER Violate)", "## Sprint Ceremonies", "### 🗓️ Sprint Planning",
    "### 📊 Sprint Standup", "### 🔨 Ticket Execution", "### 🔄 Sprint Review / Retrospective",
    "## Ticket Format — AA+ Standard (for new tickets)", "### AA+ Quality Criteria",
    "### Ticket Quality Checklist", "## Agent Delegation", "## Quick Commands", "## Environment",
    "## Session Start Checklist",
)
# The headings of the AA+ ticket template, which that file held inside a code block.
OLD_TEMPLATE = (
    "# S-XX: [Title]", "## Problem", "## Root Cause", "## Fix", "## Constraints", "## Dependencies",
    "## Verification", "## Prompt for Agent",
)
FENCE = re.compile(r"^ {0,3}(`{3,})(.*)$")


def _texts():
    """name -> text, for the core and every module beside it."""
    files = [ROOT / CORE, *sorted((ROOT / "prompts" / "sprint").glob("*.md"))]
    return {path.relative_to(ROOT).as_posix(): path.read_text(encoding="utf-8") for path in files}


def _headings(text):
    """(headings outside code blocks, lines that start with # inside code blocks). A block ends at a bare
    fence at least as long as the one that opened it: a shorter fence inside it is content."""
    outside, inside, opened = [], [], 0
    for line in text.splitlines():
        fence = FENCE.match(line)
        if fence and not opened:
            opened = len(fence.group(1))
        elif fence and len(fence.group(1)) >= opened and not fence.group(2).strip():
            opened = 0
        elif line.startswith("#"):
            (inside if opened else outside).append(line.rstrip())
    return outside, inside


def test_every_section_of_the_old_file_is_a_heading_of_the_core_or_of_one_module():
    headings = {name: _headings(text)[0] for name, text in _texts().items()}
    places = {section: [name for name, found in headings.items() if section in found] for section in OLD_SECTIONS}
    assert {section: names for section, names in places.items() if len(names) != 1} == {}


def test_the_ticket_template_keeps_its_headings_and_opens_with_what_changes_for_aria():
    inside = [line for text in _texts().values() for line in _headings(text)[1]]
    assert [heading for heading in OLD_TEMPLATE if inside.count(heading) != 1] == []
    assert inside[inside.index(OLD_TEMPLATE[0]) + 1] == "## What this changes for Aria"


def test_the_core_names_every_module():
    texts = _texts()
    core = texts.pop(CORE)
    assert texts, "no module under prompts/sprint/"
    assert [name for name in texts if f"`{name}`" not in core] == []


def test_the_ticket_template_has_a_row_for_every_constraint_of_the_core():
    texts = _texts()
    constraints = texts[CORE].split("\n## Hard Constraints (NEVER Violate)\n")[1].split("\n## ")[0]
    numbered = re.findall(r"^(\d+)\. \*\*", constraints, re.M)
    rows = re.findall(r"^\| (\d+) \| ", "\n".join(texts.values()), re.M)
    assert numbered and rows == numbered


def test_the_host_suite_is_stated_once_with_the_paths_of_the_makefile():
    suite = re.search(r"^HOST_SUITE[ \t]*=[ \t]*(.+)$", (ROOT / "Makefile").read_text(encoding="utf-8"), re.M)
    stated = [line.strip() for text in _texts().values() for line in text.splitlines()
              if re.search(r"pytest\b.*\btests/unit\b", line)]
    assert suite and stated == [f"python -m pytest {suite.group(1).strip()}"]
