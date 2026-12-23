"""What a list says of a document: its title, its first sentence and its date, read from the text. No database."""
import re
from datetime import date

_SENTENCE_CHARS = 220
_DATE_LINE = re.compile(r"^[ \t>*_-]*(?:date|created|written)[*_ \t]*:[*_ \t\"']*(\d{4}-\d{2}-\d{2})", re.I | re.M)
_IN_NAME = re.compile(r"(?<!\d)(20\d\d)[-_]?([01]\d)[-_]?([0-3]\d)(?!\d)")
_DAY_FIRST = re.compile(r"_([0-3]\d)([01]\d)(\d\d)(?!\d)")  # aria_v3_181226, SOUVENIR_181226.md


def title_and_sentence(text: str) -> tuple[str | None, str | None]:
    """The first heading of a document and the first sentence of its prose, as plain text."""
    text = re.sub(r"\A---\n.*?\n---\n", "", text.replace("\r\n", "\n"), flags=re.S)
    text = re.sub(r"^```.*?(?:^```|\Z)", "", text, flags=re.S | re.M)
    title, prose, listed = None, [], None
    for raw in text.split("\n"):
        line = raw.strip()
        if title is None and (heading := re.match(r"#{1,3}\s+(.+)", line)):
            title = _plain(heading[1])
            continue
        data = re.match(r"\**[\w /-]{1,30}:\**\s|\**[\w /-]{1,30}\**:\s", line)  # **Date:** ..., Ticket: ...
        if not line or line[0] in "#|<>" or re.fullmatch(r"[-*_=\s]+", line) or data:
            if prose and not prose[-1].endswith(":"):  # "What was done:" says nothing by itself
                break
            prose = []
            continue
        if item := re.match(r"(?:[-*+]|\d+[.)])\s+(.+)", line):
            if prose and not prose[-1].endswith(":"):
                break
            prose = []
            listed = listed or item[1]
            continue
        prose.append(line)
    said = _plain(" ".join(prose) or listed or "")
    sentence = re.match(r".{15,}?[.!?](?=\s|$)", said)
    said = sentence[0] if sentence else said
    if len(said) > _SENTENCE_CHARS:
        said = said[:_SENTENCE_CHARS].rpartition(" ")[0] + " …"
    return title, said or None


def _plain(text: str) -> str:
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(\*{1,3})(?=\S)([^*]+)\1", r"\2", text.replace("`", ""))
    text = re.sub(r"(?<!\w)_([^_]+)_(?!\w)", r"\1", text)
    return re.sub(r"\s+", " ", re.sub(r"^\[[ xX]\]\s+", "", text)).strip(" #")


def _day(year: str, month: str, day: str) -> date | None:
    try:
        return date(int(year), int(month), int(day))
    except ValueError:
        return None


def date_written(path: str, text: str) -> date | None:
    """The date a document names: its Date line, else its file name, else the dated folder it is in. None: it names none."""
    if (line := _DATE_LINE.search(text)) and (found := _day(*line[1].split("-"))):
        return found
    for part in reversed(path.split("/")):
        if (name := _IN_NAME.search(part)) and (found := _day(*name.groups())):
            return found
        if (name := _DAY_FIRST.search(part)) and (found := _day(f"20{name[3]}", name[2], name[1])):
            return found
    return None
