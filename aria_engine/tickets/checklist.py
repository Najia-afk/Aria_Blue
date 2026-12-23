"""The criteria of a ticket as the checklist lines of its text ("- [ ] ..."), which the work cycle reads and ticks.

A criterion is a row of ticket_criteria; its line in the text is the same criterion, found by its words. Older
tickets hold lines without a row: they are read, never rewritten.
"""
import re
from typing import NamedTuple

HEADING = "Acceptance criteria:"
_LINE = re.compile(r"^(\s*[-*+]\s+\[)([ xX])(\]\s+)(\S.*?)\s*$")
_HEADING = re.compile(r"^\W*acceptance criteria\W*$", re.IGNORECASE)


class Line(NamedTuple):
    at: int
    text: str
    met: bool


def one_line(text: str | None) -> str:
    return " ".join((text or "").split())


def same(text: str | None) -> str:
    """What two wordings of one criterion share: case and spaces do not count."""
    return one_line(text).casefold()


def lines(description: str | None) -> list[Line]:
    """The checklist lines of a text, in their order."""
    found = ((at, _LINE.match(line)) for at, line in enumerate((description or "").split("\n")))
    return [Line(at, line[4], line[2] != " ") for at, line in found if line]


def with_criteria(description: str | None, criteria: list[tuple[str, bool]]) -> str | None:
    """The text with every criterion as one line, ticked when it is met. A line that is there is not written twice."""
    text = (description or "").split("\n")
    there = {same(line.text): line.at for line in lines(description)}
    missing: dict[str, str] = {}
    for criterion, met in criteria:
        at = there.get(same(criterion))
        if at is None:
            missing[same(criterion)] = f"- [{'x' if met else ' '}] {one_line(criterion)}"
        else:
            text[at] = _LINE.sub(lambda line: f"{line[1]}{'x' if met else ' '}{line[3]}{line[4]}", text[at])
    if not missing:
        return "\n".join(text) if criteria else description
    headings = [at for at, line in enumerate(text) if _HEADING.match(line)]
    if headings:
        last = headings[-1]
        while last + 1 < len(text) and _LINE.match(text[last + 1]):
            last += 1
        text[last + 1:last + 1] = missing.values()
        return "\n".join(text)
    body = "\n".join(text).rstrip()
    return "\n".join([*([body, ""] if body else []), HEADING, *missing.values()])


def reworded(description: str | None, old: str, new: str) -> str | None:
    """The text with the line of one criterion in its new words."""
    text = (description or "").split("\n")
    for line in lines(description):
        if same(line.text) == same(old):
            text[line.at] = _LINE.sub(lambda found: f"{found[1]}{found[2]}{found[3]}{one_line(new)}", text[line.at])
            return "\n".join(text)
    return description


def without_criteria(description: str | None) -> str:
    """The words of a text apart from its checklist and the heading above it."""
    return "\n".join(line for line in (description or "").split("\n")
                     if not _LINE.match(line) and not _HEADING.match(line)).strip()
