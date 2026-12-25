#!/usr/bin/env python3
"""Bring the settings of the Settings page to Docker. Runs on the host, needs nothing but Python and Docker.

    python3 scripts/aria_settings.py import    once: hand the values of stacks/brain/.env to the page
    python3 scripts/aria_settings.py show      which settings differ from what Docker reads now
    python3 scripts/aria_settings.py apply     write them into .env and recreate the services they concern

The page keeps its changes in the database. This script writes them as one block at the end of .env, below the keys,
because Docker reads that file and no other. A setting that is as its default is not written. Keys and passwords are
never sent as settings, changed or printed. The database is never recreated here: when a change concerns it, the
script says so.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

STACK = Path(__file__).resolve().parent.parent / "stacks" / "brain"
HEAD = "# --- Settings page (/settings). Written by scripts/aria_settings.py: change them there, not here. ---"
LINE = re.compile(r"\s*(?:export\s+)?([A-Za-z_]\w*)=(.*)$")
BY_HAND = ("aria-db", "certs-init")


class Stop(Exception):
    """Said to the owner in one line."""


def read(text):
    """name -> value as Compose takes it: the last line of a name counts, quotes and a comment after a blank do not."""
    found = {}
    for line in text.splitlines():
        if match := LINE.match(line):
            value = match[2].strip()
            quoted = re.match(r"""(["'])(.*?)\1""", value)
            found[match[1]] = quoted[2] if quoted else re.sub(r"\s+#.*$", "", value)
    return found


def plain(value, env, defaults):
    """The value with each ${NAME} filled in: in the block a name may stand below the one that uses it."""
    return re.sub(r"\$\{(\w+)(?::?-([^}]*))?\}", lambda m: env.get(m[1]) or defaults.get(m[1]) or m[2] or "", value)


def written(text, names, values):
    """The file without the lines of ``names``, and ``values`` as one block at its end."""
    kept = [line for line in text.splitlines() if line != HEAD and not ((m := LINE.match(line)) and m[1] in names)]
    if used := sorted({name for line in kept if LINE.match(line) for name in re.findall(r"\$\{(\w+)", line)} & set(names)):
        raise Stop(f"A line of .env uses ${{{used[0]}}}, which moves to the Settings page. Write its value there first. Nothing was changed.")
    while kept and not kept[-1].strip():
        kept.pop()
    block = ["", HEAD, *(f"{name}={value}" for name, value in values.items())] if values else []
    return "\n".join(kept + block) + "\n"


def ask(args, method, path, body=None):
    env = read(args.env_file.read_text(encoding="utf-8"))
    base = args.api or f"http://127.0.0.1:{env.get('ARIA_API_PORT') or 8000}"
    request = urllib.request.Request(base + path, method=method, data=None if body is None else json.dumps(body).encode(), headers={
        "Content-Type": "application/json", "X-API-Key": env.get("ARIA_API_KEY", ""), "X-Operator-Key": env.get("ARIA_ADMIN_KEY", "")})
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as exc:
        try:
            detail = json.load(exc).get("detail")
        except ValueError:
            detail = ""
        raise Stop(f"The API refused it ({exc.code}): {detail}") from None
    except (OSError, ValueError) as exc:
        raise Stop(f"The API does not answer at {base} ({type(exc).__name__}).") from None


def compose(*words):
    done = subprocess.run(["docker", "compose", *words], cwd=STACK, capture_output=True, text=True)
    if done.returncode:
        raise Stop(f"docker compose {words[0]} failed: {done.stderr.strip()[-300:]}")
    return done.stdout


def fingerprints():
    return dict(line.split()[:2] for line in compose("config", "--hash", "*").splitlines() if line.strip())


def write(path, text):
    """In place of the old file, readable by its owner only, in one step."""
    new = path.with_name(path.name + ".new")
    handle = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as out:
        out.write(text)
    os.replace(new, path)


def held(args):
    """name -> setting, as the API lists them, and whether .env was handed over once."""
    data = ask(args, "GET", "/settings")
    return {item["name"]: item for group in data["groups"] for item in group["items"]}, data["imported"]


def bring_in(args):
    text = args.env_file.read_text(encoding="utf-8")
    env, (known, done) = read(text), held(args)
    if done:
        raise Stop("That was done before, and the page is what counts now. Use: apply")
    defaults = {name: item["default"] for name, item in known.items()}
    values = {name: plain(env[name], env, defaults) for name in known if env.get(name)}
    values = {name: value for name, value in values.items() if value != defaults[name]}
    after = written(text, known, values)
    ask(args, "PUT", "/settings", {"values": {**dict.fromkeys(known), **values}})
    write(args.env_file, after)
    ask(args, "POST", "/settings/applied", {"values": values})
    print(f"{len(values)} settings differ from their default and are on the page now: {', '.join(values) or 'none'}.")
    print("Docker reads the same values as before. No service was touched.")


def apply(args):
    text = args.env_file.read_text(encoding="utf-8")
    env, (known, done) = read(text), held(args)
    if not done:
        raise Stop("First hand over what stands in .env: python3 scripts/aria_settings.py import")
    wanted = {name: item["value"] for name, item in known.items() if item["value"] != item["default"]}
    changes = [(name, env.get(name) or item["default"], item["value"]) for name, item in known.items()
               if (env.get(name) or item["default"]) != item["value"]]
    for name, old, new in changes:
        print(f"{known[name]['title']} ({name}): {old or 'empty'} -> {new or 'empty'}")
    if args.command == "show":
        print(f"{len(changes)} settings wait. Nothing was changed.")
        return
    if changes:
        before = fingerprints() if args.restart else {}
        write(args.env_file, written(text, known, wanted))
        try:
            if args.restart:
                recreate(before)
        except Stop:
            write(args.env_file, text)
            raise
    for left in range(59, -1, -1):  # the API may be one of the services that just started anew
        try:
            ask(args, "POST", "/settings/applied", {"values": wanted})
            break
        except Stop:
            if not left:
                raise
            time.sleep(3)
    print("Done." if args.restart or not changes else "Written. They count when you recreate the services.")


def recreate(before):
    running, after = set(compose("ps", "--services", "--status", "running").split()), fingerprints()
    changed = [name for name in after if name in running and after[name] != before.get(name)]
    if services := [name for name in changed if name not in BY_HAND]:
        print("Recreating: " + ", ".join(services))
        compose("up", "-d", "--no-deps", "--no-build", "--pull", "never", *services)
    for name in set(changed) & set(BY_HAND):
        print(f"{name} keeps its old setting until you recreate it yourself.")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Bring the settings of the Settings page to Docker.")
    parser.add_argument("command", choices=("import", "show", "apply"))
    parser.add_argument("--env-file", type=Path, default=STACK / ".env")
    parser.add_argument("--api", help="address of the API, when it is not on this computer's usual port")
    parser.add_argument("--no-restart", dest="restart", action="store_false", help="write .env only, recreate nothing")
    args = parser.parse_args(argv)
    try:
        bring_in(args) if args.command == "import" else apply(args)
    except (Stop, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
