"""S-194: aria_souvenirs/INDEX.md lists every dated folder, newest first. Reads files only."""
import re
from datetime import date

import pytest

from aria_engine.memory_file_ingest import SNAPSHOT_DATE_RE, SOUVENIRS_ROOT

INDEX = SOUVENIRS_ROOT / "INDEX.md"
# | 2026-12-13 | `aria_v3_131226` | 11 | what it holds | [name](relative/link) |
ROW = re.compile(r"^\| (\d{4}-\d{2}-\d{2}) \| `([^`|]+)` \| ([^|]*) \| [^|]+ \| \[[^\]]+\]\(([^)]+)\) \|$")

pytestmark = pytest.mark.skipif(not SOUVENIRS_ROOT.is_dir(), reason="aria_souvenirs/ is not in this tree")


def _folder_date(name):
    """Date of a dated folder by the rule the memory ingest uses (DDMMYY); None for any other name."""
    match = SNAPSHOT_DATE_RE.match(name)
    if not match:
        return None
    day, month, year = (int(group) for group in match.groups())
    return date(2000 + year, month, day)


def _rows():
    matches = (ROW.match(line) for line in INDEX.read_text(encoding="utf-8").splitlines())
    return [match.groups() for match in matches if match]


def test_every_dated_folder_has_one_row_with_its_own_date():
    rows = _rows()
    listed = [folder for _, folder, _, _ in rows]
    on_disk = sorted(path.name for path in SOUVENIRS_ROOT.iterdir() if path.is_dir() and _folder_date(path.name))
    assert on_disk, "no dated folder found"
    assert [name for name in on_disk if listed.count(name) != 1] == [], "folders without exactly one row"
    wrong = [(day, folder) for day, folder, _, _ in rows
             if _folder_date(folder) is None or _folder_date(folder).isoformat() != day]
    assert wrong == [], "rows whose date is not the date in the folder name"


def test_rows_are_newest_first_so_the_first_row_is_the_latest():
    keys = [(day, folder) for day, folder, _, _ in _rows()]
    assert keys and keys == sorted(keys, reverse=True)


def test_links_and_sprint_numbers_match_the_folders_present():
    for _, folder, sprint, link in _rows():
        root = SOUVENIRS_ROOT / folder
        if not root.is_dir():  # a row may be written before its folder is committed
            continue
        target = (SOUVENIRS_ROOT / link).resolve()
        assert target.exists() and root.resolve() in (target, *target.parents), link
        boards = sorted(int(found.group(1)) for found in
                        (re.fullmatch(r"SPRINT_(\d+)_BOARD\.md", path.name) for path in root.iterdir()) if found)
        assert [int(number) for number in re.findall(r"\d+", sprint)] == boards, folder
