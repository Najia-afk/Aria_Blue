"""What is on a page, in lines to read: its text, and a short ref for everything one can use.

A link stands in its sentence, "the manual [e5]"; everything else has its own line, "[e6] button "Send"".
Made from the accessibility tree of Chrome, the one a screen reader gets. No request is made here.
"""
import re
from dataclasses import dataclass
from typing import Any

PART_CHARS = 7000  # of one answer: about 2,000 tokens
NAME_CHARS = 160
OPTIONS = 20
DEEPEST = 400

# What one uses as a whole. The words inside are its name and are not told twice.
FIELDS = {"textbox", "searchbox", "combobox", "listbox", "spinbutton", "slider", "ColorWell", "Date", "DateTime", "InputTime",
          "PopUpButton"}
LEAVES = FIELDS | {"link", "button", "checkbox", "radio", "switch", "menuitem", "menuitemcheckbox", "menuitemradio", "tab",
                   "option", "treeitem", "DisclosureTriangle"}
LISTS = {"combobox", "listbox", "PopUpButton"}
SILENT = {"InlineTextBox", "ListMarker"}
INLINE = {"strong", "emphasis", "code", "mark", "time", "superscript", "subscript", "Abbr", "insertion", "deletion", "LabelText"}
CELLS = {"cell", "gridcell", "columnheader", "rowheader"}


@dataclass
class Element:
    node: int
    frame: str
    role: str
    name: str


def short(text: Any, limit: int = NAME_CHARS) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= limit else text[:limit - 1] + "…"


def said(node: dict, key: str) -> Any:
    return (node.get(key) or {}).get("value")


class Outline:
    """``page`` gets the refs of this outline; an element it knew keeps its ref, a new one gets a number never used before."""

    def __init__(self, page, trees: dict[str, list[dict]], frames: dict[int, tuple[str, str]], passwords: set[int]):
        self.page, self.trees, self.frames, self.passwords = page, trees, frames, passwords
        self.lines, self.refs, self.words, self._now = [], {}, [], []

    def read(self) -> list[str]:
        self._tree(self.page.target)
        self._flush()
        self.page.refs, self.page.words = self.refs, self.words
        self.page.known = {element.node: ref for ref, element in self.refs.items()}
        return self.lines

    def _tree(self, frame: str) -> None:
        nodes = {node["nodeId"]: node for node in self.trees.get(frame, [])}
        if nodes:
            self._walk(next(iter(nodes.values())), nodes, frame, 0)

    def _flush(self, before: str = "") -> None:
        text, self._now = " ".join(self._now).strip("| "), []
        if text:
            self.lines.append(before + short(text, PART_CHARS // 2))

    def _walk(self, node: dict, nodes: dict, frame: str, depth: int) -> None:
        role, name, number = said(node, "role") or "", short(said(node, "name")), node.get("backendDOMNodeId")
        ignored = bool(node.get("ignored"))
        if depth > DEEPEST or role in SILENT:
            return
        children = [nodes[child] for child in node.get("childIds", []) if child in nodes]
        states = {one["name"]: (one.get("value") or {}).get("value") for one in node.get("properties", [])}
        if not ignored:
            if role == "StaticText":
                if name:
                    self._now.append(said(node, "name").strip())
                    self.words.append(Element(number, frame, "text", name))
                return
            if role in ("image", "img"):
                if name:
                    self._now.append(f"(image: {name})")
                return
            if role == "Iframe":
                self._frame(name, number)
                return
            if role == "link":
                self._now.append(f"{name or '(link without words)'} [{self._ref(role, name, number, frame)}]")
                return
            if role in LEAVES or (states.get("focusable") and name and role not in ("RootWebArea", "heading")):
                self._flush()
                self.lines.append(self._element(role, name, number, node, states, children, nodes, frame))
                if role in LEAVES:
                    return
        block = not ignored and role not in INLINE and role not in CELLS
        if block:
            self._flush()
        for child in children:
            self._walk(child, nodes, frame, depth + 1)
        if ignored:
            return
        if role in CELLS:
            self._now.append("|")
        elif role == "heading":
            self._flush("#" * int(states.get("level") or 2) + " ")
        elif block:
            self._flush("- " if role == "listitem" else "")

    def _frame(self, name: str, number: int) -> None:
        self._flush()
        inner, url = self.frames.get(number, ("", ""))
        if inner in self.trees:
            before = len(self.lines)
            self._tree(inner)
            self._flush()
            if len(self.lines) > before:
                self.lines.insert(before, f"--- frame {name}".rstrip())
                self.lines.append("--- end of the frame")
        elif url:
            self.lines.append(f"(a frame of another site, not readable from here: {short(url)})")

    def _ref(self, role: str, name: str, number: int, frame: str) -> str:
        ref = self.page.known.get(number)
        if not ref:
            self.page.last_ref += 1
            ref = f"e{self.page.last_ref}"
        self.refs[ref] = Element(number, frame, role, name)
        return ref

    def _element(self, role, name, number, node, states, children, nodes, frame) -> str:
        line = f'[{self._ref(role, name, number, frame)}] {role} "{name}"'
        if number in self.passwords:
            return line + " (password field: closed to you)"
        if value := short(said(node, "value")):
            line += f' = "{value}"'
        if role in LISTS and (options := self._options(children, nodes)):
            line += f" options: {' | '.join(options[:OPTIONS])}" + (f" … {len(options)} in all" if len(options) > OPTIONS else "")
        checked, expanded = states.get("checked", states.get("pressed")), states.get("expanded")
        told = [word for word, on in (
            ("on", checked in ("true", True)), ("off", checked in ("false", False)), ("selected", states.get("selected")),
            ("unfolded", expanded is True), ("folded", expanded is False and role not in LISTS), ("disabled", states.get("disabled")),
            ("required", states.get("required")), ("invalid", states.get("invalid") == "true")) if on]
        return line + (f" ({', '.join(told)})" if told else "")

    @staticmethod
    def _options(children: list[dict], nodes: dict) -> list[str]:
        found, below = [], list(children)
        while below:
            child = below.pop(0)
            if said(child, "role") in ("option", "menuitem") and said(child, "name"):
                found.append(short(said(child, "name"), 60))
            else:
                below = [nodes[one] for one in child.get("childIds", []) if one in nodes] + below
        return found


def in_parts(lines: list[str]) -> list[str]:
    """The lines in pieces of at most PART_CHARS: one line is never longer than that."""
    parts, size = [[]], 0
    for line in lines:
        if size + len(line) > PART_CHARS and parts[-1]:
            parts.append([])
            size = 0
        parts[-1].append(line)
        size += len(line) + 1
    return ["\n".join(part) for part in parts]
