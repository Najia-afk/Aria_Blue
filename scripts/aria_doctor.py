#!/usr/bin/env python3
"""Aria doctor: check an env file, or write a fresh one (U-2).

    python3 scripts/aria_doctor.py check [--env-file F] [--example F] [--compose F] [--all] [--report F]
    python3 scripts/aria_doctor.py init  [--env-file F] [--example F]
    python3 scripts/aria_doctor.py pin   [--env-file F] [--example F] [--write]

check compares an env file with .env.example and the compose file and prints one line per finding:
a verdict, a name, a reason. It never prints a value and changes nothing.
  FAIL  a secret holds a placeholder or a default, or is empty where the compose file then
        substitutes a default
  WARN  a secret that a new instance generates is empty; a name is set twice; a name is unknown
  NOTE  a name the compose file passes to no container
Exit code: 0 without a FAIL, 1 with one, 2 when a file is missing.
With --report F it also writes the verdicts to F: the counts, and the name and reason of every FAIL
and WARN, no value. The set-up checklist of the home page reads instance/doctor_report.json (U-11).
Each run replaces the file; nothing else removes it.

init writes a new env file from .env.example, mode 0600, with a random value for every name of the
example's "@generated" line. It refuses to overwrite a file that exists.

pin is for an instance that already runs, before a product default changes under it (U-3). It names
every setting of the example's "@pinned" lines that the env file does not set; with --write it appends
each with the default the instance ran with. A name the file sets is never touched.

Standard library only: it runs before anything is installed.
"""
import argparse
import json
import os
import re
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STACK = ROOT / "stacks" / "brain"
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# What a setting is called. An unknown name of another shape may be a pasted value: it is not printed.
SETTING = re.compile(r"[A-Z][A-Z0-9_]*")
# A secret is recognised by its name, never by its value.
SECRET_NAME = re.compile(r"(PASSWORD|SECRET|TOKEN|BEARER|KEY)(_|$)")
PLACEHOLDER = re.compile(r"your[-_ ].*here|change[-_ ]?me|replace[-_ ]?with|^<.*>$|^x{3,}$|\.\.\.$", re.I)
GENERATED = re.compile(r"^#[ \t]*@generated[ \t]+(.+)$", re.M)
PINNED = re.compile(r"^#[ \t]*@pinned[ \t]+(.+)$", re.M)
PIN_COMMENT = "# Written by aria_doctor.py pin: the defaults this instance ran with before they changed (UPGRADING.md)"
REFERENCE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)(:?[-?+])?(.*)", re.S)
HOST_SCRIPTS = (".sh", ".py", ".ps1")
ORDER = ("FAIL", "WARN", "NOTE", "OK")


def is_secret(name):
    return bool(SECRET_NAME.search(name)) and not name.endswith("_PATH")


def _assignment(line):
    """(name, value) of a NAME=value line, quotes removed; (None, None) for any other line."""
    line = line.strip()
    if line.startswith("export "):
        line = line[7:].lstrip()
    name, sign, value = line.partition("=")
    if not sign or not NAME.fullmatch(name.strip()):
        return None, None
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return name.strip(), value


def read_env(text):
    """name -> its values in file order: a name set twice keeps both, Compose uses the last."""
    found = {}
    for line in text.splitlines():
        name, value = _assignment(line)
        if name:
            found.setdefault(name, []).append(value)
    return found


def first_lines(text):
    """name -> the number of the first line that sets it."""
    found = {}
    for number, line in enumerate(text.splitlines(), 1):
        found.setdefault(_assignment(line)[0], number)
    return found


def _closing(text, start):
    """Index of the } that closes the ${ whose content starts at `start`."""
    depth, at = 1, start
    while at < len(text):
        if text.startswith("${", at):
            depth, at = depth + 1, at + 2
            continue
        if text[at] == "}":
            depth -= 1
            if depth == 0:
                return at
        at += 1
    return len(text)


def _references(text):
    """(name, operator, default) of every ${NAME}, ${NAME:-default} and ${NAME-default}, nested ones too."""
    found, at = [], text.find("$")
    while at >= 0:
        if text.startswith("$$", at):
            at = text.find("$", at + 2)
            continue
        if text.startswith("${", at):
            end = _closing(text, at + 2)
            hit = REFERENCE.fullmatch(text[at + 2:end])
            if hit:
                found.append(hit.groups())
                found.extend(_references(hit.group(3)))
            at = end
        at = text.find("$", at + 1)
    return found


def compose_references(text):
    """name -> its services and its literal defaults, for every ${NAME} the compose file substitutes.
    `defaults` replace an empty value (${NAME:-x}); `unset_defaults` only a missing name (${NAME-x}).
    $${NAME} is left to the container's own shell: it is no reference."""
    found, section, service = {}, "", ""
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" "):
            section, service = line.split(":")[0], ""
        elif section == "services" and re.match(r"  [^\s#][^:]*:\s*$", line):
            service = line.strip().rstrip(":").strip()
        for name, operator, default in _references(line):
            entry = found.setdefault(name, {"services": [], "defaults": set(), "unset_defaults": set()})
            if service and service not in entry["services"]:
                entry["services"].append(service)
            if default and "$" not in default and operator in (":-", "-"):
                entry["defaults" if operator == ":-" else "unset_defaults"].add(default)
    return found


def host_readers(folder, names):
    """name -> the host scripts of `folder` that mention it (this script is not one of them)."""
    texts = {path.name: path.read_text(encoding="utf-8", errors="replace") for path in sorted(folder.glob("*"))
             if path.suffix in HOST_SCRIPTS and path.is_file() and path.resolve() != Path(__file__).resolve()}
    return {name: [script for script, text in texts.items()
                   if re.search(rf"(?<![A-Za-z0-9_]){name}(?![A-Za-z0-9_])", text)] for name in names}


def generated_names(example_text):
    """name -> prefix, from the "# @generated" line of .env.example: the one list of what init writes."""
    listed = {}
    for line in GENERATED.findall(example_text):
        for word in line.split():
            name, _, prefix = word.partition(":")
            listed[name] = prefix
    return listed


def pinned_values(example_text):
    """name -> value, from the "# @pinned" lines of .env.example: the default each name had before the
    product default changed. The one list of what pin writes."""
    return dict(word.partition("=")[::2] for line in PINNED.findall(example_text) for word in line.split())


def _judge_secret(name, values, example_value, reference, generated):
    value = values[-1] if values else ""
    reference = reference or {"services": [], "defaults": set(), "unset_defaults": set()}
    if value:
        if value == example_value:
            return "FAIL", "holds the placeholder of .env.example, not a key"
        if value in reference["defaults"] | reference["unset_defaults"]:
            return "FAIL", "holds the default written in the compose file, the same on every installation"
        if PLACEHOLDER.search(value):
            return "FAIL", "looks like a placeholder, not a key"
        return "OK", "set"
    if reference["defaults"] | (set() if values else reference["unset_defaults"]):
        return "FAIL", ("empty: the compose file then gives its own default, the same on every installation, to "
                        + ", ".join(reference["services"]))
    if name in generated:
        return "WARN", "empty: a new instance gets a generated value here (aria_doctor.py init)"
    return "OK", "empty: optional"


def _judge_unpassed(in_example, scripts):
    if scripts:
        return "NOTE", "host only: read by " + ", ".join(f"scripts/{name}" for name in scripts) + \
            "; the compose file passes it to no container"
    if not in_example:
        return "WARN", "unknown: not in .env.example, and the compose file passes it to no container"
    return "NOTE", "the compose file passes it to no container"


def findings(env, example, references, readers, generated, where):
    """(verdict, name, reason) for every name of the env file and of .env.example. No value is part of it:
    a name that neither file knows and that is not shaped like a setting is shown as its line number."""
    found = []
    for name in list(example) + [name for name in env if name not in example]:
        values, reference = env.get(name), references.get(name)
        known = name in example or reference is not None or SETTING.fullmatch(name)
        shown = name if known else f"line {where.get(name, '?')}"
        if values and len(values) > 1:
            found.append(("WARN", shown, f"set {len(values)} times: the last line is the one Compose uses"))
        if is_secret(name):
            verdict, reason = _judge_secret(name, values, (example.get(name) or [""])[-1], reference, generated)
            found.append((verdict, shown, reason))
        if reference is None:
            verdict, reason = _judge_unpassed(name in example, readers.get(name))
            found.append((verdict, shown, reason))
        elif not is_secret(name):
            found.append(("OK", shown, "passed to " + ", ".join(reference["services"])))
    return found


def write_report(path, found):
    """The verdicts as the file the set-up checklist reads (U-11). No value is part of it."""
    report = {"checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
              "counts": {verdict: sum(row[0] == verdict for row in found) for verdict in ORDER},
              "findings": [{"verdict": verdict, "name": name, "reason": reason}
                           for verdict, name, reason in found if verdict in ORDER[:2]]}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")


def check(args):
    for path in (args.env_file, args.example, args.compose):
        if not path.is_file():
            print(f"missing: {path}", file=sys.stderr)
            return 2
    env_text = args.env_file.read_text(encoding="utf-8", errors="replace")
    env = read_env(env_text)
    example_text = args.example.read_text(encoding="utf-8", errors="replace")
    example = read_env(example_text)
    references = compose_references(args.compose.read_text(encoding="utf-8", errors="replace"))
    names = set(env) | set(example)
    readers = host_readers(args.scripts, names - set(references)) if args.scripts.is_dir() else {}
    found = findings(env, example, references, readers, generated_names(example_text), first_lines(env_text))
    for verdict in ORDER[:None if args.all else -1]:
        for _, name, reason in [row for row in found if row[0] == verdict]:
            print(f"{verdict:<5}{name:<38}{reason}")
    counts = ", ".join(f"{sum(row[0] == verdict for row in found)} {verdict}" for verdict in ORDER)
    print(f"{len(names)} names in {args.env_file} and {args.example.name}: {counts}. Nothing was changed.")
    if args.report:
        write_report(args.report, found)
        print(f"report written: {args.report} (verdicts, names and reasons; no value)")
    return 1 if any(row[0] == "FAIL" for row in found) else 0


def fresh_env(example_text):
    """(text of a new env file, the names that got a generated value, the names left to the operator)."""
    generated, written, left, lines = generated_names(example_text), [], [], []
    for line in example_text.splitlines():
        name, value = _assignment(line)
        if name in generated and not value:
            line = f"{name}={generated[name]}{secrets.token_urlsafe(32)}"
            written.append(name)
        elif name and value and is_secret(name):
            line = f"{name}="  # the placeholder of the example never becomes a key
            left.append(name)
        lines.append(line)
    return "\n".join(lines) + "\n", written, left, sorted(set(generated) - set(written))


def write_once(path, text):
    """Create the file with mode 0600; False when something is already there."""
    try:
        handle = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as out:
        out.write(text)
    return True


def init(args):
    if not args.example.is_file():
        print(f"missing: {args.example}", file=sys.stderr)
        return 2
    text, written, left, absent = fresh_env(args.example.read_text(encoding="utf-8", errors="replace"))
    if absent or not written:
        print(f"{args.example}: its @generated line names no empty NAME= line for: {', '.join(absent) or 'any name'}",
              file=sys.stderr)
        return 2
    if not write_once(args.env_file, text):
        print(f"refused: {args.env_file} exists. Nothing was written; move it away first if you want a new one.",
              file=sys.stderr)
        return 1
    print(f"written: {args.env_file} (mode 0600)")
    print("generated: " + ", ".join(written))
    if left:
        print("left empty, the example held a placeholder: " + ", ".join(left))
    print(f"next: put your provider key in the file, then run: python3 scripts/aria_doctor.py check "
          f"--env-file {args.env_file}")
    return 0


def pin(args):
    for path in (args.env_file, args.example):
        if not path.is_file():
            print(f"missing: {path}", file=sys.stderr)
            return 2
    env_text = args.env_file.read_text(encoding="utf-8", errors="replace")
    env = read_env(env_text)
    pinned = pinned_values(args.example.read_text(encoding="utf-8", errors="replace"))
    missing = [name for name in pinned if name not in env]
    for name in pinned:
        if name not in env:
            reason = ("written" if args.write else "would be written") + " with the default this instance ran with"
        elif env[name][-1]:
            reason = "set in the file: left as it is"
        else:
            reason = "set in the file and empty: left as it is, the new default applies to it"
        print(f"{'KEEP' if name in env else 'PIN':<5}{name:<38}{reason}")
    if args.write and missing:
        lines = [PIN_COMMENT] + [f"{name}={pinned[name]}" for name in missing]
        with open(args.env_file, "a", encoding="utf-8", newline="\n") as out:
            out.write(("" if not env_text or env_text.endswith("\n") else "\n") + "\n".join(lines) + "\n")
    print(f"{len(missing)} of {len(pinned)} names " + ("written to" if args.write else "to write to")
          + f" {args.env_file}." + ("" if args.write else " Nothing was changed; add --write to write them."))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check an env file, or write a fresh one. Never prints a value.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, run in (("check", check), ("init", init), ("pin", pin)):
        command = commands.add_parser(name)
        command.set_defaults(run=run)
        command.add_argument("--env-file", type=Path, default=STACK / ".env")
        command.add_argument("--example", type=Path, default=STACK / ".env.example")
        if name == "check":
            command.add_argument("--compose", type=Path, default=STACK / "docker-compose.yml")
            command.add_argument("--scripts", type=Path, default=ROOT / "scripts")
            command.add_argument("--all", action="store_true", help="also print the names that are in order")
            command.add_argument("--report", type=Path, help="also write the verdicts to this file (no value)")
        if name == "pin":
            command.add_argument("--write", action="store_true", help="append the names to the env file")
    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
