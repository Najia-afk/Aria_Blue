#!/usr/bin/env python3
"""Bring aria_memories/ into its short set of folders, once. Reports only, unless --apply is given.

Run in the API container, where the tickets and experiments are known (take a backup first):
  docker exec -i aria-api python - [--apply] < scripts/tidy_workspace.py
  docker exec -i aria-api python - --undo /aria_memories/.migration-audits/tidy-<time> [--apply] < scripts/tidy_workspace.py

What it does with a file, first match:
  stay     what artifacts.kept of aria_models/workspace.yaml names, a file marked keep, a machine file within its days,
           a file that an open ticket or an open experiment names
  remove   a machine file past its days (retention.files) that no ticket names
  result   the document of a ticket finished in the last 30 days becomes result.md of that ticket's folder
  archive  a working file whose name holds only tickets or experiments that are closed; reports and conclusions stay
           there for good, the others are removed by the API's clean-up after 90 days
  archive  also, and for good: notes and code of the folders that become drafts/, when nobody changed them for 30 days
  move     the folders below FOLDERS go into the short set
archive/moves.jsonl records each old path, so a read of it still finds the file. A removed file is kept in the run's
own folder, .migration-audits/tidy-<time>/removed/, until you delete that folder; with it, --undo puts everything back.
Copies (same content) are reported, not touched. A second run finds nothing to do.

--state FILE replaces the database for a rehearsal on a copy (--root): {"tickets": [{ticket_id, title, open, done,
completed_at, text, paths}], "experiments": [{id, open, text}], "keep": []}.
"""
import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent.parent if "__file__" in globals() else Path("/")
sys.path[:0] = [str(_HERE), "/", "/app"]

from aria_models import workspace, workspace_files as files  # noqa: E402

STORE = ".migration-audits"
RESULT_DAYS = 30
DRAFT_DAYS = 30
# Overlapping folder -> where its files go. The longest match counts. What the system writes by path is in
# artifacts.kept (deep/patterns, exports, experiments) or a machine kind (surface, medium), and is not moved.
FOLDERS = {
    "moltbook/published": "archive/moltbook/published",  # it went out: a record, not a draft
    "moltbook": "drafts/moltbook", "work": "drafts/work", "sandbox": "drafts/sandbox", "skills": "drafts/skills",
    "plans": "drafts/plans", "medium": "drafts/medium",
    "specs": "knowledge/specs", "bugs": "knowledge/bugs",
    "deep": "research/deep", "deliveries": "research/deliveries", "websites": "research/websites",
}
# Folders that end empty and are not made again by anything that runs.
ENDED = {*(name.split("/")[0] for name in FOLDERS), "income_ops", "backups", "semantic_graph"} - {"medium"}
# Whole folders this run leaves as they are.
LEFT = ("archive", "tickets", "letters", "rpg", "exports", "experiments")
_CODE = (".py", ".sql", ".sh", ".patch", ".tsx", ".js")
_CONCLUDES = re.compile(r"final|closure|conclusion|completion|summary|lesson|report|decision", re.IGNORECASE)
_IDS = (
    re.compile(r"(?<![a-z0-9])(goal)[-_ ]?([0-9a-f]{8})(?![0-9a-z])", re.IGNORECASE),
    re.compile(r"(?<![a-z])(exp|arch)[-_ \u2010\u2011]?0*(\d{1,3})([a-d]?)(?![0-9a-z])", re.IGNORECASE),
    re.compile(r"(?<![a-z])(sp\d+)[-_]?t(\d+)(?!\d)", re.IGNORECASE),
)

README = """# Aria's files

Everything Aria writes. To read what is finished, open the page **Results** of the dashboard, not this folder.

| Folder | What is in it |
|---|---|
| `tickets/` | One folder per ticket: `result.md` is the one file to read, working files lie beside it |
| `letters/` | Letters to a person |
| `knowledge/` | What stays true and is useful again |
| `research/` | What she read and analysed, with sources |
| `memory/` | Her diary, identity and state |
| `drafts/` | Texts and code that are not finished |
| `rpg/` | Campaigns and characters |
| `logs/` | Cycle logs and scans; they clean themselves |
| `archive/` | Put away, by month; `moves.jsonl` says where each file came from |

Written by the system, not for reading: `surface/`, `medium/`, `deep/patterns/`, `exports/`, `experiments/`.
`HEARTBEAT.md` holds her operating rules and belongs to the operator.

Which machine files are removed after how many days, and what is never touched, is written in
`aria_models/workspace.yaml` (`retention.files`, `artifacts.kept`).
"""


OLD_DRAFT = f"not changed for {DRAFT_DAYS} days"


def ids_in(text: str) -> set[str]:
    """The tickets and experiments a text names, written one way: goal-1a2b3c4d, exp-36, arch-4, sp6-t3."""
    found = set()
    for pattern in _IDS:
        for match in pattern.finditer(text or ""):
            word, number, *letter = match.groups()
            joint = "-t" if word.lower().startswith("sp") else "-"
            found.add((word + joint + number + "".join(letter)).lower())
    return found


def _deliverables_of_logs(root: Path) -> dict[str, str]:
    """goal id -> the last file its cycle logs name as deliverable: older goal updates stored it nowhere else."""
    found: dict[str, str] = {}
    for file in sorted((root / "logs").glob("work_cycle_[0-9]*.json")):
        if file.is_symlink():
            continue
        try:
            log = json.loads(file.read_text(encoding="utf-8"))
            path = (log.get("deliverable") or {}).get("path")
        except (OSError, ValueError, AttributeError):
            continue
        if path and log.get("goal_id"):
            found[str(log["goal_id"])] = str(path)
    return found


def _results(root: Path, tickets: list[dict], now: datetime) -> dict[str, tuple[str, str]]:
    """document -> (its new path, the ticket): one for each ticket finished lately that has no result.md yet."""
    settings, logged = workspace.value("artifacts", "results"), _deliverables_of_logs(root)
    there, every, found = files.ticket_folders(root), [ticket["ticket_id"] for ticket in tickets], {}
    for ticket in tickets:
        when = ticket.get("completed_at")
        if not ticket["done"] or not when or datetime.fromisoformat(when) < now - timedelta(days=RESULT_DAYS):
            continue
        folder = files.ticket_folder(ticket["ticket_id"], ticket["title"], there, every)
        target = f"{files.TICKETS}/{folder}/{settings['file']}"
        if (root / target).exists():
            continue
        named = [*reversed(ticket.get("paths") or []), logged.get(ticket["ticket_id"])]
        for path in (str(path).removeprefix("aria_memories/") for path in named if path):
            top = path.split("/")[0]
            if (path.lower().endswith(".md") and path not in found and top not in (*settings["not_from"], *LEFT)
                    and files.is_plain_file(root, path)):
                found[path] = (target, ticket["ticket_id"])
                break
    return found


def decisions(root: Path, state: dict, now: datetime) -> list[dict]:
    """One decision for each file: {path, action, to, kind, why, bytes}. Reads names, dates and the cycle logs only."""
    tickets, experiments = state["tickets"], state["experiments"]
    live = [ticket["text"] for ticket in tickets if ticket["open"]] + [row["text"] for row in experiments if row["open"]]
    ended = [ticket["text"] for ticket in tickets if not ticket["open"]]
    open_names, all_names = files.names_in(live), files.names_in([*live, *ended])
    open_ids = {name for text in live for name in ids_in(text)}
    open_ids |= {name for ticket in tickets if ticket["open"] for name in ids_in(f"{ticket['ticket_id']} {ticket['title']}")}
    closed = {name for ticket in tickets if not ticket["open"] for name in ids_in(f"{ticket['ticket_id']} {ticket['title']}")}
    closed |= {name for row in experiments if not row["open"] for name in ids_in(f"{row['id']} {row['text']}")}
    closed -= open_ids
    keep, results = set(state.get("keep") or []), _results(root, tickets, now)
    past = {file["path"]: file for file in files.past_their_time(root, now) if not file.get("from")}
    month, taken, made = f"archive/{now:%Y-%m}", set(), []
    old_draft = (now - timedelta(days=DRAFT_DAYS)).timestamp()

    def decide(path: str, written: float) -> tuple:
        top, name = path.split("/")[0], path.split("/")[-1]
        if path in keep or files.is_kept(path) or "/" not in path:
            return "stay", None, None, "kept: named in artifacts.kept, marked keep, or in the root"
        if path in past:
            if files.is_named(path, all_names):
                return "stay", None, None, "a ticket names this machine file"
            return "remove", None, past[path]["kind"], f"{past[path]['kind']} written {past[path]['since'][:10]}"
        if files.machine_kind(path):
            return "stay", None, None, "a machine file within its days"
        if files.is_named(path, open_names):
            return "stay", None, None, "an open ticket or experiment names it"
        if path in results:
            return "result", results[path][0], files.MOVED, f"the document of {results[path][1]}, which is done"
        named, code = ids_in(path), name.lower().endswith(_CODE)
        if named & open_ids:
            return "stay", None, None, f"{', '.join(sorted(named & open_ids))} is open"
        # A text in knowledge/ is what was learned: it outlives its experiment. Code beside it does not.
        if named and named <= closed and top not in LEFT and (top != "knowledge" or code):
            concludes = name.lower().endswith((".md", ".txt")) and _CONCLUDES.search(name)
            return ("archive", f"{month}/{path}", files.MOVED if concludes else files.WORKING,
                    f"{', '.join(sorted(named))} closed" + ("; a conclusion, kept for good" if concludes else ""))
        to, why = None, None
        if top == "memory" and code:
            to, why = f"drafts/{path}", "code is not state"
        elif old := max((old for old in FOLDERS if path.startswith(f"{old}/")), key=len, default=None):
            to, why = FOLDERS[old] + path[len(old):], f"{old}/ is now {FOLDERS[old]}/"
        if to and to.startswith("drafts/") and written < old_draft:
            return "archive", f"{month}/{path}", files.MOVED, OLD_DRAFT
        if to:
            return "move", to, files.MOVED, why
        return "stay", None, None, "its folder is one of the short set"

    for path, info in files.walk(root):
        action, to, kind, why = decide(path, info.st_mtime)
        if to and (to.lower() in taken or (root / to).exists()):
            action, to, kind, why = "stay", None, None, f"{to} is there already"
        if to:
            taken.add(to.lower())
        made.append({"path": path, "action": action, "to": to, "kind": kind, "why": why, "bytes": info.st_size})
    return made


def copies(root: Path, plan: list[dict]) -> list[list[str]]:
    """Groups of files with the same content, the largest first. Empty files are not compared."""
    by_size, by_hash = defaultdict(list), defaultdict(list)
    for file in plan:
        if file["action"] != "remove" and file["bytes"]:
            by_size[file["bytes"]].append(file["path"])
    for size, paths in by_size.items():
        for path in paths if len(paths) > 1 else []:
            by_hash[size, hashlib.sha256((root / path).read_bytes()).hexdigest()].append(path)
    return [paths for (size, _), paths in sorted(by_hash.items(), key=lambda item: -item[0][0]) if len(paths) > 1]


def _placeholders(root: Path, plan: list[dict]) -> list[str]:
    """The .gitkeep files of the ended folders that hold nothing else after the run."""
    remain = {file["path"].split("/")[0] for file in plan if file["action"] == "stay"}
    found = []
    for top in sorted(ENDED - remain):
        for here, _, names in os.walk(root / top, followlinks=False) if not (root / top).is_symlink() else ():
            path = (Path(here) / ".gitkeep").relative_to(root).as_posix()
            if ".gitkeep" in names and files.is_plain_file(root, path):
                found.append(path)
    return found


def _write(path: Path, data: dict) -> None:
    part = path.with_suffix(".part")
    part.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(part, path)


def _rename(root: Path, old: str, new: str) -> bool:
    """Rename when the file is still there and the new path is free."""
    if not files.is_plain_file(root, old) or (root / new).exists():
        return False
    (root / new).parent.mkdir(parents=True, exist_ok=True)
    if not (root / new).parent.resolve().is_relative_to(root.resolve()):
        raise OSError(f"{new} leaves {root}")
    os.rename(root / old, root / new)
    return True


def _drop_empty(root: Path, paths: list[str], tops: set[str] | None) -> list[str]:
    """Remove the empty folders above ``paths``, the deepest first; a top folder only when ``tops`` allows it (None: all)."""
    gone, above = [], {parent.as_posix() for path in paths for parent in Path(path).parents} - {"."}
    for folder in sorted(above, key=lambda name: name.count("/"), reverse=True):
        if tops is not None and "/" not in folder and folder not in tops:
            continue
        try:
            (root / folder).rmdir()
            gone.append(folder)
        except OSError:
            continue
    return gone


def apply(root: Path, plan: list[dict], now: datetime) -> Path | None:
    """Do what the plan says; the folder of the run, or None when there was nothing to do.

    The manifest and the record of moves are on disk before the first file moves.
    """
    acts = [file for file in plan if file["action"] != "stay"]
    readme = root / "README.md"
    new_readme = not readme.is_file() or readme.read_text(encoding="utf-8", errors="replace") != README
    empties = _placeholders(root, plan)
    if not (acts or new_readme or empties):
        return None
    run = f"tidy-{now:%Y%m%dT%H%M%SZ}"
    store = root / STORE / run
    if (root / STORE).is_symlink():
        raise OSError(f"{STORE} is a link")
    store.mkdir(parents=True)
    held = f"{STORE}/{run}/removed"
    renames = [{"from": file["path"], "to": file["to"] or f"{held}/{file['path']}", "action": file["action"]} for file in acts]
    renames += [{"from": path, "to": f"{held}/{path}", "action": "remove"} for path in empties]
    if new_readme and readme.is_file():
        renames.append({"from": "README.md", "to": f"{held}/README.md", "action": "remove"})
    manifest = {"run": run, "at": now.isoformat(), "renames": renames, "wrote_readme": new_readme, "folders": [], "ended": False}
    _write(store / "manifest.json", manifest)
    files.record_moves(root, [
        {"from": file["path"], "to": file["to"], "at": now.isoformat(), "by": "tidy_workspace", "reason": file["why"],
         "kind": file["kind"], "run": run} for file in acts if file["to"]])
    for rename in renames:
        if not _rename(root, rename["from"], rename["to"]):
            print(f"  not moved, it changed meanwhile: {rename['from']}")
    if new_readme:
        readme.write_text(README, encoding="utf-8")
    manifest["folders"] = _drop_empty(root, [rename["from"] for rename in renames], ENDED)
    manifest["ended"] = True
    _write(store / "manifest.json", manifest)
    return store


def undo(root: Path, store: Path, act: bool) -> dict:
    """Put back what a run moved or removed. A file that is at its old path again is left, and named."""
    manifest = json.loads((store / "manifest.json").read_text(encoding="utf-8"))
    back, blocked, lost = [], [], []
    if act and manifest["wrote_readme"]:
        (root / "README.md").unlink(missing_ok=True)
    for rename in reversed(manifest["renames"]):
        old, new = rename["from"], rename["to"]
        there = (root / old).exists() and not (old == "README.md" and manifest["wrote_readme"])
        if not files.is_plain_file(root, new):
            (back if there else lost).append(old)
        elif there:
            blocked.append(old)
        else:
            back.append(old)
            if act:
                _rename(root, new, old)
    if act:
        for folder in reversed(manifest["folders"]):
            (root / folder).mkdir(parents=True, exist_ok=True)
        _forget(root, manifest["run"], {*blocked, *lost})
        _drop_empty(root, [rename["to"] for rename in manifest["renames"]], None)
    return {"back": len(back), "in_the_way": blocked, "lost": lost}


def _forget(root: Path, run: str, left: set[str]) -> None:
    """Take the entries of a run out of the record of moves, except those of files that did not come back."""
    record = root / files.MOVES
    if not record.is_file() or record.is_symlink():
        return
    kept = []
    for line in record.read_text(encoding="utf-8").splitlines(keepends=True):
        try:
            entry = json.loads(line)
        except ValueError:
            entry = {}
        if entry.get("run") != run or entry.get("from") in left:
            kept.append(line)
    if kept:
        part = record.with_suffix(".part")
        part.write_text("".join(kept), encoding="utf-8")
        os.replace(part, record)
    else:
        record.unlink()


def _kind_of_reason(file: dict) -> str:
    if file["action"] == "remove":
        return file["kind"]
    if file["action"] == "archive" and file["why"] != OLD_DRAFT:
        return "conclusions, kept for good" if file["kind"] == files.MOVED else "working files, removed after 90 days"
    if file["action"] == "result":
        return "documents of finished tickets"
    if file["why"].endswith(" is open"):
        return "its ticket or experiment is open"
    if file["why"] == OLD_DRAFT:
        return "old notes and code, kept for good"
    return "the new path is taken" if file["why"].endswith(" is there already") else file["why"]


def report(root: Path, plan: list[dict], samples: int) -> str:
    before, after = Counter(file["path"].split("/")[0] for file in plan), Counter()
    for file in plan:
        if file["action"] != "remove":
            after[(file["to"] or file["path"]).split("/")[0]] += 1
    out = [f"{'folder':<22}{'before':>8}{'after':>8}"]
    out += [f"{name:<22}{before[name]:>8}{after[name]:>8}" for name in sorted({*before, *after})]
    out += [f"{'all':<22}{sum(before.values()):>8}{sum(after.values()):>8}", ""]
    for action in ("remove", "result", "archive", "move", "stay"):
        chosen = [file for file in plan if file["action"] == action]
        out.append(f"{action}: {len(chosen)} files, {sum(file['bytes'] for file in chosen)} bytes")
        out += [f"    {count:>5}  {why}" for why, count in Counter(map(_kind_of_reason, chosen)).most_common(16)]
        step = max(1, len(chosen) // samples) if samples else 1
        for file in chosen[::step][:samples]:
            target = f"  ->  {file['to']}" if file["to"] else ""
            out.append(f"  - {file['path']}{target}  ({file['why']})")
    same = copies(root, plan)
    out.append(f"copies: {len(same)} groups, {sum(len(group) - 1 for group in same)} files say what another says (nothing is done)")
    out += [f"  - {' = '.join(group)}" for group in same[:samples]]
    return "\n".join(out)


async def _with_the_database(root: Path | None, act) -> None:
    """Run ``act(root, state)`` with what the API's database knows; then bring its index of files up to date."""
    import artifact_index
    import workspace_retention
    from db.session import AsyncSessionLocal, async_engine
    from routers import artifacts

    root = root or artifacts._storage_root()
    try:
        async with AsyncSessionLocal() as db:
            changed = act(root, await workspace_retention.known(db, root))
            if changed and root == artifacts._storage_root():
                print(f"index of files: {await artifact_index.reconcile(db)}")
                await db.commit()
    finally:
        await async_engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, help="the folder (default: the API's storage root)")
    parser.add_argument("--state", type=Path, help="tickets and experiments from a file, for a rehearsal without the database")
    parser.add_argument("--samples", type=int, default=20, help="decisions of each kind to print")
    parser.add_argument("--undo", type=Path, metavar="RUN_FOLDER", help="put back what this run did")
    parser.add_argument("--apply", action="store_true", help="act; without it nothing is written")
    args = parser.parse_args(argv)
    now = datetime.now(timezone.utc)
    print("ACTING (--apply)" if args.apply else "DRY RUN: nothing is written, moved or removed (act with --apply)")

    if args.undo:
        store = args.undo.resolve()
        root = (args.root or store.parent.parent).resolve()
        if store.parent != root / STORE:
            parser.error(f"--undo takes a folder of {root / STORE}")
        done = undo(root, store, args.apply)
        print(f"{'put back' if args.apply else 'would put back'}: {done['back']} files; in the way: {len(done['in_the_way'])}; "
              f"not found: {len(done['lost'])}")
        for path in [*done["in_the_way"], *done["lost"]][:40]:
            print(f"  - {path}")
        if args.apply:
            print("Now POST /artifact-index/reconcile, so that the index of files says the same.")
        return 1 if done["in_the_way"] or done["lost"] else 0

    def act(root: Path, state: dict) -> bool:
        plan = decisions(root, state, now)
        print(f"{root}: {len(state['tickets'])} tickets and {len(state['experiments'])} experiments known")
        print(report(root, plan, args.samples))
        store = apply(root, plan, now) if args.apply else None
        if args.apply:
            print(f"undo with: --undo {store} --apply" if store else "nothing to do")
        return bool(store)

    if args.state:
        if not args.root:
            parser.error("--state goes with --root")
        act(args.root.resolve(), json.loads(args.state.read_text(encoding="utf-8")))
    else:
        asyncio.run(_with_the_database(args.root and args.root.resolve(), act))
    return 0


if __name__ == "__main__":
    sys.exit(main())
