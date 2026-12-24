#!/usr/bin/env python3
"""The component inventory, its licence check and the third-party notices (S-213).

One inventory of what the stack is made of: the Python packages of the locks, the images of the
compose file and the Dockerfiles, the models of the catalog and the front-end libraries. Each
component is read from the file that owns it and is typed nowhere else:

    stacks/brain/locks/*.txt                  package and version, per image
    stacks/brain/docker-compose.yml, FROM     image, tag and digest
    aria_models/models.yaml                   model
    src/web/static/vendor/versions.json       front-end library, version and licence

Nothing is downloaded. The licence of a package is the one its installed metadata gives at the
locked version; a licence already in the inventory stays when the package is not installed here;
an image or a model has the licence src/api/data/component_policy.yaml states for it. What can be
read from none of these is "to confirm".

    python scripts/component_inventory.py                    write the inventory and the notices
    python scripts/component_inventory.py --check            exit 1 when either is out of date, a
                                                             licence changed or is outside the policy
    python scripts/component_inventory.py --metadata DIR...  read package metadata from these
                                                             site-packages folders, not from this interpreter

The files hold no date and no detail of a host: the same tree always gives the same files.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from importlib import metadata
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = "scripts/component_inventory.py"
POLICY = "src/api/data/component_policy.yaml"
INVENTORY = "src/api/data/stack_components.json"
NOTICES = "THIRD_PARTY_NOTICES.md"
NOTICES_DIR = "docs/legal/third-party"
NOTICE_FILES = {
    "policy": "policy.md",
    "pypi": "python-packages.md",
    "image": "images.md",
    "model": "models.md",
    "npm": "front-end.md",
}
LOCKS = "stacks/brain/locks"
COMPOSE = "stacks/brain/docker-compose.yml"
DOCKERFILES = ("Dockerfile", "src/api/Dockerfile", "src/web/Dockerfile", "stacks/sandbox/Dockerfile")
MODELS = "aria_models/models.yaml"
LIBRARIES = "src/web/static/vendor/versions.json"
TO_CONFIRM = "to confirm"
KINDS = {"pypi": "Python packages", "image": "Images", "model": "Models", "npm": "Front-end libraries"}
STANDINGS = ("allowed", "separate service", "exception", TO_CONFIRM, "not allowed")
_PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s;#]+)")
_FROM = re.compile(r"^FROM\s+(\S+)", re.I | re.M)
_TOKEN = re.compile(r"\(|\)|[A-Za-z0-9.+-]+")


def _key(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _component(kind, name, version, where, licence=None, source=TO_CONFIRM, digest=""):
    return {"kind": kind, "name": name, "version": version, "where": [where], "digest": digest,
            "licence": licence, "licence_source": source if licence else TO_CONFIRM}


def load_policy(root: Path = ROOT) -> dict:
    return yaml.safe_load((root / POLICY).read_text(encoding="utf-8"))


# ── What is installed ──────────────────────────────────────────────────────────

def _published(found: metadata.Distribution, names: dict) -> tuple:
    """The licence a distribution publishes: its expression, else its classifiers, else a short field."""
    expression = found.metadata.get("License-Expression")
    if expression:
        return expression.strip(), "installed metadata (License-Expression)"
    classified = sorted({line.rsplit("::", 1)[1].strip() for line in found.metadata.get_all("Classifier") or []
                         if line.startswith("License ::")})
    known = [names.get(name, name) for name in classified if name != "OSI Approved"]
    if known:
        return " AND ".join(known), "installed metadata (classifier)"
    stated = (found.metadata.get("License") or "").strip()
    if stated and len(stated) <= 60 and "\n" not in stated:
        return names.get(stated, stated), "installed metadata (License)"
    return None, TO_CONFIRM


def installed_licences(paths, names: dict) -> dict:
    """(package, version) → (licence, source) of every distribution found in `paths` (None: this interpreter)."""
    found = metadata.distributions(path=[str(path) for path in paths]) if paths else metadata.distributions()
    licences = {}
    for distribution in found:
        name = distribution.metadata.get("Name")
        if name:
            licences.setdefault((_key(name), distribution.version), _published(distribution, names))
    return licences


# ── The owners of the facts ────────────────────────────────────────────────────

def _packages(root: Path) -> list:
    rows = []
    for lock in sorted((root / LOCKS).glob("*.txt")):
        for line in lock.read_text(encoding="utf-8").splitlines():
            pin = _PIN.match(line.strip())
            if pin:
                rows.append(_component("pypi", pin.group(1), pin.group(2), lock.stem))
    return rows


def _image(reference: str, where: str) -> dict:
    reference, _, digest = reference.partition("@")
    name, colon, tag = reference.rpartition(":")
    if not colon or "/" in tag:
        name, tag = reference, ""
    return _component("image", name, tag, where, digest=digest)


def _images(root: Path) -> list:
    services = yaml.safe_load((root / COMPOSE).read_text(encoding="utf-8")).get("services", {})
    rows = [_image(service["image"], f"{COMPOSE}: {name}") for name, service in services.items() if service.get("image")]
    for path in DOCKERFILES:
        rows += [_image(reference, path) for reference in _FROM.findall((root / path).read_text(encoding="utf-8"))]
    return rows


def _models(root: Path) -> list:
    catalog = yaml.safe_load((root / MODELS).read_text(encoding="utf-8"))
    models = {**catalog.get("models", {}), **(catalog.get("optional_models") or {})}
    return [_component("model", name, str((entry.get("litellm") or {}).get("model", "")), MODELS)
            for name, entry in models.items()]


def _libraries(root: Path) -> list:
    listed = json.loads((root / LIBRARIES).read_text(encoding="utf-8"))
    rows = [_component("npm", entry["name"], entry["version"], LIBRARIES, entry.get("licence"), LIBRARIES, entry.get("sha256", ""))
            for entry in listed["vendored"]]
    return rows + [_component("npm", entry["name"], entry["requested"], f"{LIBRARIES} (remote)", entry.get("licence"), LIBRARIES)
                   for entry in listed["remote"]]


def _merged(rows: list) -> list:
    """One row per kind, name and version; `where` holds every place that names it."""
    merged = {}
    for row in rows:
        same = merged.setdefault((row["kind"], _key(row["name"]), row["version"]), row)
        same["where"] = sorted(set(same["where"]) | set(row["where"]))
        same["digest"] = same["digest"] or row["digest"]
    return [merged[key] for key in sorted(merged)]


def recorded(root: Path = ROOT) -> list:
    path = root / INVENTORY
    return json.loads(path.read_text(encoding="utf-8"))["components"] if path.exists() else []


def build(root: Path = ROOT, paths=None) -> list:
    """The inventory as the tree and the installed metadata give it today."""
    policy = load_policy(root)
    installed = installed_licences(paths, policy.get("names") or {})
    kept = {(row["kind"], _key(row["name"]), row["version"]): row for row in recorded(root)}
    stated = {(row["kind"], row["name"]): row for row in policy.get("stated") or []}
    components = _merged(_packages(root) + _images(root) + _models(root) + _libraries(root))
    for row in components:
        if row["kind"] == "pypi":
            licence, source = installed.get((_key(row["name"]), row["version"]), (None, TO_CONFIRM))
            before = kept.get((row["kind"], _key(row["name"]), row["version"]), {})
            if not licence and before.get("licence"):
                licence, source = before["licence"], before["licence_source"]
            row.update(licence=licence, licence_source=source if licence else TO_CONFIRM)
        elif (row["kind"], row["name"]) in stated:
            entry = stated[(row["kind"], row["name"])]
            row.update(licence=entry["licence"], licence_source=f"{POLICY}: {entry['source']} ({entry['read']})")
    return components


# ── The licence check ──────────────────────────────────────────────────────────

def _grade(tokens: list, allowed: set, service: set, allowed_with: set) -> int:
    """2: every part is allowed; 1: allowed for a separate service; 0: not allowed. OR takes the best, AND the worst."""
    def leaf():
        token = tokens.pop(0)
        if token == "(":
            grade = either()
            tokens.pop(0)
            return grade
        if tokens and tokens[0] == "WITH":
            tokens.pop(0)
            exception = tokens.pop(0)
            if f"{token} WITH {exception}" not in allowed_with:
                return 0
        return 2 if token in allowed else 1 if token in service else 0

    def both():
        grade = leaf()
        while tokens and tokens[0] == "AND":
            tokens.pop(0)
            grade = min(grade, leaf())
        return grade

    def either():
        grade = both()
        while tokens and tokens[0] == "OR":
            tokens.pop(0)
            grade = max(grade, both())
        return grade

    grade = either()
    return grade if not tokens else 0


def standing(component: dict, policy: dict) -> str:
    """Where a component stands under the policy: one of STANDINGS."""
    licence = component.get("licence")
    if not licence:
        return TO_CONFIRM
    licence = (policy.get("names") or {}).get(licence, licence)
    service = set(policy["copyleft"]) if component["kind"] in policy["service_kinds"] else set()
    try:
        grade = _grade(_TOKEN.findall(licence), set(policy["allowed"]), service,
                       set(policy.get("allowed_with") or [])) if _TOKEN.sub("", licence).strip() == "" else 0
    except IndexError:
        grade = 0
    if grade == 2:
        return "allowed"
    if grade == 1:
        return "separate service"
    excepted = any(_key(entry["name"]) == _key(component["name"]) and entry["licence"] == component["licence"]
                   for entry in policy.get("exceptions") or [])
    return "exception" if excepted else "not allowed"


# ── The files ──────────────────────────────────────────────────────────────────

def inventory_text(components: list) -> str:
    note = (f"S-213. Generated by {SCRIPT} from the locks, the compose file, the Dockerfiles, the model catalog and "
            f"the front-end version file; its --check mode fails when this file is out of date. Do not edit: "
            f"a licence that is 'to confirm' is stated in {POLICY}.")
    return json.dumps({"_": note, "components": components}, indent=1, ensure_ascii=False, sort_keys=True) + "\n"


def _cell(value) -> str:
    return str(value or "–").replace("|", "\\|")


def notices_index_text(components: list, policy: dict) -> str:
    graded = [(row, standing(row, policy)) for row in components]
    lines = [
        "# Third-party notices", "",
        f"This is the purpose page for dependency information. Generated details are in the policy and the "
        f"Python, image, model and front-end pages below. The source inventory is `{INVENTORY}`; "
        f"`{SCRIPT}` writes all files and `--check` verifies them.", "",
        "Use this page to understand what the inventory means and where to find a component. It is not a list "
        "of every dependency. A licence source is an installed package, repository metadata or the image/model "
        "policy; it is never fetched at generation time.", "",
        "| Standing | Components |", "|---|---|",
        *[f"| {name} | {sum(1 for _, found in graded if found == name)} |" for name in STANDINGS], "",
        "## Read the details", "",
        "| Subject | File |",
        "|---|---|",
        f"| Policy, decisions and exceptions | [policy.md]({NOTICES_DIR}/policy.md) |",
        f"| Python packages | [python-packages.md]({NOTICES_DIR}/python-packages.md) |",
        f"| Container images | [images.md]({NOTICES_DIR}/images.md) |",
        f"| Models | [models.md]({NOTICES_DIR}/models.md) |",
        f"| Front-end libraries | [front-end.md]({NOTICES_DIR}/front-end.md) |",
        "",
    ]
    return "\n".join(lines)


def notices_section_text(kind: str, title: str, components: list, policy: dict) -> str:
    graded = [(row, standing(row, policy)) for row in components if row["kind"] == kind]
    lines = [
        f"# {title}", "",
        f"Generated from `{INVENTORY}` by `{SCRIPT}`. Edit the inventory owners, not this file.",
        "",
        "| Component | Version | Where | Licence | Read from | Standing |",
        "|---|---|---|---|---|---|",
    ]
    lines += [f"| {_cell(row['name'])} | {_cell(row['version'])} | {_cell(', '.join(row['where']))} | "
              f"{_cell(row['licence'])} | {_cell(row['licence_source'])} | {found} |"
              for row, found in graded]
    return "\n".join(lines) + "\n"


def notices_policy_text(policy: dict) -> str:
    lines = [
        "# Licence policy and exceptions", "",
        f"Policy source: `{POLICY}`. The inventory is `{INVENTORY}`.",
        "",
        "Components must be open source/free and commercially usable for this project. Copyleft licences "
        "are accepted only for an image or other separate service that runs unmodified.",
        "",
        "## Exceptions", "",
        "| Component | Licence | Since | Decision | Reason |",
        "|---|---|---|---|---|",
    ]
    excepted = [entry for entry in policy.get("exceptions") or []]
    lines += [f"| {_cell(e['name'])} | {_cell(e['licence'])} | {e['date']} | {_cell(e['decision'])} | {_cell(e['reason'])} |"
              for e in excepted]
    lines += ["", "## Still to confirm", "",
              "A component with no licence source is marked `to confirm`. It is not automatically approved."]
    return "\n".join(lines) + "\n"


def notices_text(components: list, policy: dict) -> str:
    """Compatibility wrapper for callers that render only the short notice index."""
    return notices_index_text(components, policy)


def _identity(row: dict) -> tuple:
    return row["kind"], row["name"], row["version"], tuple(row["where"]), row["digest"]


def problems(root: Path = ROOT, paths=None) -> list:
    """What the check mode reports: a file out of date, a changed licence, a licence outside the policy."""
    policy, kept, fresh = load_policy(root), recorded(root), build(root, paths)
    found = []
    if [_identity(row) for row in kept] != [_identity(row) for row in fresh]:
        found.append(f"{INVENTORY} is out of date: run `python {SCRIPT}`")
    before = {_identity(row)[:3]: row for row in kept}
    for row in fresh:
        was = before.get(_identity(row)[:3], {}).get("licence")
        if was and row["licence"] != was:
            found.append(f"licence changed: {row['name']} {row['version']} was {was}, is {row['licence'] or TO_CONFIRM}")
    found += [f"licence outside the policy: {row['name']} {row['version']} ({row['licence']}, {row['kind']})"
              for row in kept if standing(row, policy) == "not allowed"]
    notices = root / NOTICES
    expected = {
        notices: notices_index_text(kept, policy),
        root / NOTICES_DIR / NOTICE_FILES["policy"]: notices_policy_text(policy),
        root / NOTICES_DIR / NOTICE_FILES["pypi"]: notices_section_text("pypi", "Python packages", kept, policy),
        root / NOTICES_DIR / NOTICE_FILES["image"]: notices_section_text("image", "Container images", kept, policy),
        root / NOTICES_DIR / NOTICE_FILES["model"]: notices_section_text("model", "Models", kept, policy),
        root / NOTICES_DIR / NOTICE_FILES["npm"]: notices_section_text("npm", "Front-end libraries", kept, policy),
    }
    for path, text in expected.items():
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            found.append(f"{path.relative_to(root)} is out of date: run `python {SCRIPT}`")
    return found


def write(root: Path = ROOT, paths=None) -> list:
    components = build(root, paths)
    policy = load_policy(root)
    (root / INVENTORY).write_text(inventory_text(components), encoding="utf-8")
    (root / NOTICES).write_text(notices_index_text(components, policy), encoding="utf-8")
    notices_dir = root / NOTICES_DIR
    notices_dir.mkdir(parents=True, exist_ok=True)
    (notices_dir / NOTICE_FILES["policy"]).write_text(notices_policy_text(policy), encoding="utf-8")
    for kind, title in (("pypi", "Python packages"), ("image", "Container images"),
                        ("model", "Models"), ("npm", "Front-end libraries")):
        (notices_dir / NOTICE_FILES[kind]).write_text(
            notices_section_text(kind, title, components, policy), encoding="utf-8"
        )
    return components


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="exit 1 when a file is out of date or a licence is outside the policy")
    parser.add_argument("--metadata", nargs="+", metavar="DIR", help="site-packages folders to read licences from")
    args = parser.parse_args(argv)
    if args.check:
        found = problems(ROOT, args.metadata)
        print("\n".join(found) or "component inventory: up to date, every licence inside the policy")
        return 1 if found else 0
    policy = load_policy(ROOT)
    counts = {}
    for row in write(ROOT, args.metadata):
        name = standing(row, policy)
        counts[name] = counts.get(name, 0) + 1
    print(", ".join(f"{counts.get(name, 0)} {name}" for name in STANDINGS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
