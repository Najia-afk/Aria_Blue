"""What the page Soul & Identity offers to read: the documents of `reading` in workspace.yaml, by group.

Read-only and without a database. Which files count, in which group and what is never one, is declared in
the catalog; the roots are those of the file browser (routers/admin.py). Links are not followed.
"""
import hashlib
from datetime import datetime, timezone
from pathlib import Path

from aria_models import workspace, workspace_files
from document_head import date_written, title_and_sentence

_MOST_BYTES = 2_000_000     # a larger text is no document a person reads here
_HEAD_CHARS = 8000
IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
          ".svg": "image/svg+xml"}


def _kind_of(place: str, declared: dict) -> dict | None:
    if workspace_files.matches(place, declared["never"]):
        return None
    return next((entry for entry in declared["kinds"] if workspace_files.matches(place, entry["patterns"])), None)


def _described(root: Path, name: str, path: str, info, kind: dict, by_file: bool) -> dict:
    from aria_mind.operator_profile import render_operator_profile

    image = Path(path).suffix.lower() in IMAGES
    data = f"{info.st_size}-{info.st_mtime_ns}".encode() if image else (root / path).read_bytes()
    head = "" if image else render_operator_profile(data.decode("utf-8-sig", "replace")[:_HEAD_CHARS])
    title, sentence = (kind["title"], kind.get("what")) if kind.get("title") else title_and_sentence(head)
    written = date_written(path, head)
    if written is None and by_file:  # a moment, where a date the document names is a day
        written = datetime.fromtimestamp(info.st_mtime, tz=timezone.utc)
    return {
        "id": f"{name}/{path}", "root": name, "path": path, "kind": kind["kind"], "group": kind["group"], "image": image,
        "title": title or Path(path).stem.replace("_", " ").strip().capitalize(), "summary": sentence,
        "date": written.isoformat() if written else None,
        # Of the content: a copy with a new file time is not a new document.
        "version": hashlib.sha256(data).hexdigest()[:12],
    }


def reading_list(roots: dict[str, str], hidden) -> dict:
    """Every document of the page. ``hidden(path)`` is true for a file the file browser does not show."""
    declared = workspace.value("reading")
    order = {entry["kind"]: place for place, entry in enumerate(declared["kinds"])}
    newest = {group["key"] for group in declared["groups"] if group["sort"] == "newest"}
    asked = {glob.split("/")[0] for entry in declared["kinds"] for glob in entry["patterns"]}
    found = []
    for name, base in roots.items():
        if not workspace_files.matches(name, asked):
            continue
        root = Path(base)
        for path, info in workspace_files.walk(root):
            kind = _kind_of(f"{name}/{path}", declared)
            if kind is None or not 0 < info.st_size or hidden(str(root / path)):
                continue
            if info.st_size > _MOST_BYTES and Path(path).suffix.lower() not in IMAGES:
                continue
            try:
                found.append(_described(root, name, path, info, kind, name in declared["dated_by_file"]))
            except OSError:  # gone, or not readable, since it was listed
                continue
    found.sort(key=lambda item: item["id"])
    found.sort(key=lambda item: (item["date"] or "") if item["group"] in newest else "", reverse=True)
    found.sort(key=lambda item: 0 if item["group"] in newest else order[item["kind"]])
    return {
        "groups": [{name: group.get(name) for name in ("key", "label", "what", "sort", "unread", "links", "sections")} for group in declared["groups"]],
        "kinds": [{"kind": entry["kind"], "group": entry["group"], "label": entry["label"], "routine": bool(entry.get("routine"))}
                  for entry in declared["kinds"]],
        "items": found, "total": len(found),
    }
