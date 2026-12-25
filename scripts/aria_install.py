#!/usr/bin/env python3
"""The questions of the installer, and the settings file they lead to.

install.ps1 (Windows) and install.sh (macOS, Linux) look at the computer, run this file in a small
Python container and then build and start the containers. Nothing but Docker is needed on the host.

    python scripts/aria_install.py --facts '{"os": "windows", ...}' --page PORT      a page in the browser asks
    python scripts/aria_install.py --facts '{"os": "windows", ...}' [--setup NAME] [--server ADDRESS]
                                   [--modules a,b] [--pictures on|off] [--name NAME] [--timezone ZONE] [--jobs on|off]
                                   [--yes] [--dry-run]

Both ways go through look(), decide() and write(); scripts/aria_setup_page.py is the page.

What can be chosen is read from aria_models/models.yaml (setups) and aria_models/modules.yaml.
A settings file that exists keeps every secret and every line nobody was asked about: running the
installer again changes the choices only. The OpenRouter key is taken from the environment
(OPEN_ROUTER_KEY) or typed; no key is ever printed or sent to the page.
"""
import argparse
import getpass
import json
import os
import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import aria_doctor  # noqa: E402
import own_server  # noqa: E402

STACK = ROOT / "stacks" / "brain"
KEY = "OPEN_ROUTER_KEY"
# Host ports of the core services: a busy one moves to the next free number.
PORTS = ("ARIA_API_PORT", "ARIA_WEB_PORT", "TRAEFIK_HTTP_PORT", "TRAEFIK_HTTPS_PORT", "TRAEFIK_DASH_PORT", "STRATA_PORT")
OLLAMA_CONTAINER = "http://aria-ollama:11434"
SEES = ("on", "yes", "true", "1", "gpu", "cpu")  # what a setting such as STRATA_VISION says when pictures are read


def load(name):
    import yaml

    return yaml.safe_load((ROOT / "aria_models" / name).read_text(encoding="utf-8"))


# ── What fits this computer ──────────────────────────────────────────────────

def misfits(setup, facts):
    """Why this computer cannot run a setup; empty when it can. A fact that is not known is no reason."""
    needs, gpu, why = setup.get("needs") or {}, facts.get("gpu") or {}, []
    if needs.get("os") and facts.get("os") and facts["os"] != needs["os"]:
        why.append("it needs a Mac with an Apple chip")
    if needs.get("os") == "darwin" and facts.get("arch") and facts["arch"] not in ("arm64", "aarch64"):
        why.append("it needs an Apple chip, not Intel")
    if needs.get("nvidia_vram_gb"):
        if not gpu:
            why.append("no NVIDIA card that Docker can use was found")
        elif gpu.get("vram_gb", 0) < needs["nvidia_vram_gb"]:
            why.append(f"the card has {gpu.get('vram_gb')} GB, it needs {needs['nvidia_vram_gb']} GB")
        elif gpu.get("driver") and gpu["driver"] < needs.get("driver", 0):
            why.append(f"the NVIDIA driver is {gpu['driver']}, it needs {needs['driver']} or newer")
    for name, label in (("docker_ram_gb", "Docker has {have} GB of memory, it needs {need} GB"),
                        ("disk_gb", "{have} GB of disk are free, it needs {need} GB")):
        if needs.get(name) and facts.get(name) is not None and facts[name] < needs[name]:
            why.append(label.format(have=facts[name], need=needs[name]))
    return why


def recommended(setups, facts):
    """The setup proposed: the Mac's own on a Mac, everything local where a card can do it, else the one for any computer."""
    order = ["openrouter-mlx", "strata", "openrouter-ollama"]
    return next((name for name in [*order, *setups] if name in setups and not misfits(setups[name], facts)), "openrouter-ollama")


def standing_setup(env, catalog):
    """The setup a settings file runs today: the one it names, else the catalog's default."""
    return env["ARIA_MODEL_SETUP"] if env.get("ARIA_MODEL_SETUP") in catalog["setups"] else catalog["default_setup"]


def standing_modules(env, modules):
    """The parts a settings file has on today. Without its line every one the app can switch is on."""
    profiles = {p.strip() for p in env.get("COMPOSE_PROFILES", "").split(",")}
    named = {m.strip() for m in env.get("ARIA_MODULES", "all").split(",")}
    return {name for name, m in modules.items()
            if (m["compose_profile"] in profiles if m.get("compose_profile") else name in named or "all" in named)}


def looks_at_pictures(setup, env):
    """Whether the settings file has pictures on for this setup; None when the setup has no such choice."""
    asked = setup.get("pictures")
    return env.get(asked["setting"], "").strip().lower() in SEES if asked else None


def with_brought(names, modules):
    """The chosen parts and those they bring with them, in the order of the catalog."""
    wanted = {*names, *(more for name in names for more in modules[name].get("brings") or [])}
    return [name for name in modules if name in wanted]


def free_port(wanted, busy):
    while wanted in busy:
        wanted += 1
    return wanted


# ── The settings file ────────────────────────────────────────────────────────

def literal(name, value):
    """The value as Compose reads it back: "$" and "#" mean something there unless the value is quoted."""
    value = str(value)
    if any(ord(c) < 32 for c in value):
        raise CannotInstall(f"{name}: a value is one line of text.")
    if not re.search(r"[$#\\]|^['\"]", value):
        return value
    if "'" in value:
        raise CannotInstall(f"{name}: a value with a quote together with $, # or \\ cannot be written into the settings file.")
    return f"'{value}'"


def set_lines(text, values):
    """The text with each NAME=value written on its own line; a name the file lacks is added at the end.

    A name that stands twice keeps its first line only: Compose would use the last.
    """
    lines, left = [], dict(values)
    for line in text.splitlines():
        name = aria_doctor._assignment(line)[0]
        if name in left:
            lines.append(f"{name}={left.pop(name)}")
        elif name not in values:
            lines.append(line)
    if left:
        lines += ["", "# Written by the installer", *(f"{name}={value}" for name, value in left.items())]
    return "\n".join(lines) + "\n"


def settings_for(setup_name, setup, module_names, modules, env, facts, *, new):
    """The lines that carry the choices. ``env``: name -> value as the file has it now."""
    profiles = [*(setup.get("profiles") or []), *(modules[m]["compose_profile"] for m in module_names if modules[m].get("compose_profile"))]
    known = {p for s in load("models.yaml")["setups"].values() for p in s.get("profiles") or []}
    known |= {m["compose_profile"] for m in modules.values() if m.get("compose_profile")}
    kept = [p for p in env.get("COMPOSE_PROFILES", "").split(",") if p.strip() and p.strip() not in known]
    values = {
        "ARIA_MODEL_SETUP": setup_name,
        "ARIA_MODULES": ",".join(module_names),
        "COMPOSE_PROFILES": ",".join(dict.fromkeys([*profiles, *kept])),
        "MLX_ENABLED": "true" if setup_name == "openrouter-mlx" else "false",
    }
    if "local-models" in profiles:
        values |= {"OLLAMA_URL": OLLAMA_CONTAINER, "OLLAMA_API_BASE": OLLAMA_CONTAINER}
    draws = next((modules[m]["image_model"] for m in module_names if modules[m].get("image_model")), "")
    if draws or env.get("ARIA_IMAGE_MODEL") in [m.get("image_model") for m in modules.values() if m.get("image_model")]:
        values["ARIA_IMAGE_MODEL"] = draws  # one the owner wrote himself stays
    if new:  # a running installation keeps its ports: its own containers are what keeps them busy
        taken = set(facts.get("busy_ports") or [])
        for name in PORTS:
            port = free_port(int(env[name]), taken)
            taken.add(port)
            if port != int(env[name]):
                values[name] = str(port)
    return values


# ── The questions ────────────────────────────────────────────────────────────

def ask(question, default=""):
    try:
        return input(f"{question}{f' [{default}]' if default else ''}: ").strip() or default
    except EOFError:
        return default


def ask_yes(question, default):
    return ask(f"{question} ({'Y/n' if default else 'y/N'})").lower()[:1] in (("", "y") if default else ("y",))


def choose_setup(setups, facts, proposed):
    names = list(setups)
    print("\nWhich models shall Aria think with?\n")
    for number, name in enumerate(names, 1):
        why = misfits(setups[name], facts)
        mark = "  <- fits this computer best" if name == proposed else f"  (not here: {'; '.join(why)})" if why else ""
        print(f"  {number}. {setups[name]['title']}{mark}\n     {setups[name]['about']}")
    while True:
        answer = ask("\nNumber", str(names.index(proposed) + 1))
        if answer.isdigit() and 1 <= int(answer) <= len(names):
            name = names[int(answer) - 1]
            if not misfits(setups[name], facts) or ask_yes("That may not run on this computer. Take it all the same?", False):
                return name


def choose_modules(modules, on):
    print("\nThe core is always installed: chat, memory, goals, agents, browser, sandbox, schedule.\nWhich extras do you want?\n")
    return [name for name, module in modules.items() if ask_yes(f"  {module['title']}: {module['about']}", name in on)]


def ask_server(env, found):
    """The terminal's questions about a server of the owner; asked again until it answers or the owner insists."""
    if found:
        print("\nFound on this computer: " + "; ".join(f"{s['base']} ({', '.join(m['id'] for m in s['models'][:4])})" for s in found))
    while True:
        base = own_server.address(ask("Address of your model server", env.get("OWN_MODEL_API_BASE") or (found[0]["base"] if found else "http://localhost:1234/v1")))
        key = getpass.getpass("Its key (not shown; Enter when it asks for none or to keep the one you gave): ").strip()
        try:
            models = own_server.models(base, key or env.get("OWN_MODEL_API_KEY", ""))
        except own_server.NoAnswer as exc:
            print(f"  {exc}")
            if not ask_yes("Take this address all the same?", False):
                continue
            models = []
        for model in models:
            print(f"  - {model['id']}")
        name = ask("Name of the model", env.get("OWN_MODEL_NAME") or (models[0]["id"] if models else ""))
        size = next((m["context"] for m in models if m["id"] == name and m["context"]), None)
        context = ask("How much text it holds at once, in tokens", env.get("OWN_MODEL_CONTEXT") or str(size or "128k"))
        if name:
            return {"base": base, "name": name, "key": key, "context": context}


# ── From the answers to the file ─────────────────────────────────────────────

class CannotInstall(Exception):
    """Said to the owner as it is; nothing was written."""


def look(args):
    """What this computer, the catalog and the settings file say: all the questions are asked from this."""
    facts, catalog, modules = json.loads(args.facts), load("models.yaml"), load("modules.yaml")["modules"]
    new = not args.env_file.exists()
    if new and facts.get("old_database"):
        raise CannotInstall(
            "There is a database of an earlier Aria on this computer (volume brain_aria_pg_data), but not its settings\n"
            "file stacks/brain/.env. A new file has a new password, and the old database would refuse it.\n"
            "  Keep the old one:  put its .env back, then run the installer again.\n"
            "  Start over:        docker volume rm brain_aria_pg_data   (this deletes her memories)\n"
            "Nothing was written.")
    text = aria_doctor.fresh_env(args.example.read_text(encoding="utf-8"))[0] if new else args.env_file.read_text(encoding="utf-8")
    env = {name: values[-1] for name, values in aria_doctor.read_env(text).items()}
    return {
        "facts": facts, "setups": catalog["setups"], "modules": modules, "new": new, "text": text, "env": env, "env_file": args.env_file,
        # Another setup may bring another embedding model: an installation never changes it unasked.
        "proposed": recommended(catalog["setups"], facts) if new else standing_setup(env, catalog),
        "on": {name for name, m in modules.items() if m.get("default")} if new else standing_modules(env, modules),
        "has_key": bool(env.get(KEY)) and not aria_doctor.PLACEHOLDER.search(env[KEY]),
    }


def decide(seen, answers):
    """The settings the answers lead to: {NAME: value}. answers: setup, modules, pictures, key, name, timezone, jobs, server."""
    env, setup = seen["env"], seen["setups"].get(answers.get("setup"))
    if setup is None:
        raise CannotInstall(f"There is no setup {answers.get('setup')!r}; there are {', '.join(seen['setups'])}.")
    if unknown := [name for name in answers["modules"] if name not in seen["modules"]]:
        raise CannotInstall(f"There is no part {', '.join(unknown)}; there are {', '.join(seen['modules'])}.")
    parts = with_brought(answers["modules"], seen["modules"])
    values = settings_for(answers["setup"], setup, parts, seen["modules"], env, seen["facts"], new=seen["new"])
    if answers.get("pictures") in ("on", "off") and setup.get("pictures") and (answers["pictures"] == "on") != looks_at_pictures(setup, env):
        values[setup["pictures"]["setting"]] = answers["pictures"]  # "cpu" or "gpu", written by hand, stays while it is on
    if (setup.get("needs") or {}).get("server"):
        server = answers.get("server") or {}
        base, name = own_server.address(server.get("base") or env.get("OWN_MODEL_API_BASE", "")), server.get("name") or env.get("OWN_MODEL_NAME", "")
        if not base or not name:
            raise CannotInstall("This setup needs the address of your model server and the name of its model.")
        size = str(server.get("context") or env.get("OWN_MODEL_CONTEXT") or "")
        if size and not re.fullmatch(r"\d+k?", size.lower()):
            raise CannotInstall(f"{size!r} is no number of tokens. Write it as 131072 or 128k.")
        values |= {"OWN_MODEL_API_BASE": base, "OWN_MODEL_NAME": name, "OWN_MODEL_CONTEXT": size.lower()}
        # The key of another server does not go to this one.
        kept = env.get("OWN_MODEL_API_KEY") if base == env.get("OWN_MODEL_API_BASE") else ""
        values["OWN_MODEL_API_KEY"] = server.get("key") or kept or own_server.NO_KEY
    if "strata" in values["COMPOSE_PROFILES"].split(",") and not env.get("STRATA_API_KEY"):
        values["STRATA_API_KEY"] = secrets.token_urlsafe(32)  # a settings file from before there was Strata
    if "images" in values["COMPOSE_PROFILES"].split(",") and not env.get("IMAGES_API_KEY"):
        values["IMAGES_API_KEY"] = secrets.token_urlsafe(32)
    if answers.get("key"):
        values[KEY] = answers["key"]
    values |= {k: v for k, v in (("ARIA_OPERATOR_NAME", answers.get("name")), ("ARIA_OPERATOR_TIMEZONE", answers.get("timezone"))) if v}
    if answers.get("jobs"):
        values["CRON_JOBS_START_DISABLED"] = "false" if answers["jobs"] == "on" else "true"
    return {name: literal(name, value) for name, value in values.items()}


def summary(seen, answers, values):
    """What the choice means, line by line."""
    env, setup = seen["env"], seen["setups"][answers["setup"]]
    lines = [f"Models:   {setup['title']}",
             f"Extras:   {', '.join(seen['modules'][m]['title'] for m in with_brought(answers['modules'], seen['modules'])) or 'none'}",
             f"Profiles: {values['COMPOSE_PROFILES'] or 'core only'}"]
    if "OWN_MODEL_NAME" in values:
        lines.append(f"Server:   {values['OWN_MODEL_NAME']} at {values['OWN_MODEL_API_BASE']}")
        if 0 < own_server.tokens(values["OWN_MODEL_CONTEXT"]) < own_server.NEEDED:
            lines.append(f"Note:     {values['OWN_MODEL_CONTEXT']} tokens are few: her own prompt and tools take 45,000 to 70,000")
    if setup.get("pictures"):
        lines.append(f"Pictures: {'she can look at them' if looks_at_pictures(setup, {**env, **values}) else 'she cannot look at them'}")
    lines += [f"Port:     {name} = {values[name]} ({env[name]} is in use)" for name in PORTS if name in values]
    lines += [f"Note:     {reason}" for reason in misfits(setup, seen["facts"])]
    have, more = seen["facts"].get("docker_ram_gb"), sum(seen["modules"][m].get("ram_gb", 0) for m in answers["modules"])
    needs = (setup.get("needs") or {}).get("docker_ram_gb", 0) + more
    if more and have is not None and have < needs:
        lines.append(f"Note:     with the extras it takes {needs} GB of memory, Docker has {have}: while she draws, her other model may slow down or stop")
    if (setup.get("needs") or {}).get("key") == KEY and not answers.get("key") and not seen["has_key"]:
        lines.append(f"Note:     no OpenRouter key: she cannot answer before one stands on the line {KEY}= of {seen['env_file'].name}")
    return lines


def write(seen, values):
    """Write the settings file, and make the folders the containers need."""
    for folder in ("aria_memories", "instance/souvenirs", "stacks/brain/secrets"):
        (ROOT / folder).mkdir(parents=True, exist_ok=True)
    text = set_lines(seen["text"], values)
    if not seen["new"]:
        seen["env_file"].write_text(text, encoding="utf-8", newline="\n")
    elif not aria_doctor.write_once(seen["env_file"], text):
        raise CannotInstall(f"{seen['env_file']} appeared meanwhile. Nothing was written.")


def ask_all(args, seen):
    """The answers: what the command line gives, and for the rest a question, or the proposal with --yes."""
    setups, modules, env, new = seen["setups"], seen["modules"], seen["env"], seen["new"]
    answers = {"setup": args.setup, "name": args.name, "timezone": args.timezone, "jobs": args.jobs, "key": os.environ.get(KEY, "").strip()}
    found = [] if args.yes else own_server.found(seen["facts"].get("busy_ports"))
    answers["setup"] = args.setup or (seen["proposed"] if args.yes else choose_setup(setups, seen["facts"], seen["proposed"]))
    needs = (setups.get(answers["setup"]) or {}).get("needs") or {}
    if needs.get("server"):
        server = {"base": args.server, "name": args.server_model, "context": args.server_context, "key": os.environ.get("OWN_MODEL_API_KEY", "").strip()}
        if args.server and not args.server_model:
            try:
                there = own_server.models(own_server.address(args.server), server["key"])
            except own_server.NoAnswer as exc:
                raise CannotInstall(str(exc)) from exc
            if len(there) != 1:
                raise CannotInstall(f"--server-model: the server has {', '.join(m['id'] for m in there) or 'no model'}. Name one.")
            server |= {"name": there[0]["id"], "context": args.server_context or there[0]["context"]}
        answers["server"] = server if args.yes or args.server else ask_server(env, found)
    asked = (setups.get(answers["setup"]) or {}).get("pictures")
    if args.pictures or (asked and not args.yes):
        answers["pictures"] = args.pictures or ("on" if ask_yes(f"\n{asked['about']}\nSwitch it on?", looks_at_pictures(setups[answers["setup"]], env)) else "off")
    if args.modules is not None:
        answers["modules"] = list(modules) if args.modules == "all" else [m.strip() for m in args.modules.split(",") if m.strip()]
    else:
        answers["modules"] = [name for name in modules if name in seen["on"]] if args.yes else choose_modules(modules, seen["on"])
    if not answers["key"] and not seen["has_key"] and not args.yes:
        print(f"\nOpenRouter gives access to free cloud models. {'This setup needs a key' if needs.get('key') == KEY else 'Optional here: they step in when your own model fails'}: "
              "https://openrouter.ai/settings/keys\nA new account has 50 free requests a day; with 10 credits bought once it is 1,000.")
        answers["key"] = getpass.getpass("Key (sk-or-v1-..., not shown; Enter to leave it out): ").strip()
    if new:
        zone = args.timezone or seen["facts"].get("timezone")
        if not args.yes:
            answers["name"] = args.name or ask("\nYour name, so that she knows who she talks to", env.get("ARIA_OPERATOR_NAME", ""))
            zone = args.timezone or ask("Your time zone", zone or "UTC")
            if args.jobs is None:
                print("\nHer schedule wakes her to work on her own: goals, reviews, tidying. Each run uses model requests.")
                answers["jobs"] = "on" if ask_yes("Start it now? You can switch every job later under Operations, Cron jobs", False) else "off"
        answers["timezone"] = zone
    return answers


def main(argv=None):
    parser = argparse.ArgumentParser(description="Ask what to install and write stacks/brain/.env.")
    parser.add_argument("--facts", default="{}", help="what the wrapper found out about the computer, as JSON")
    parser.add_argument("--env-file", type=Path, default=STACK / ".env")
    parser.add_argument("--example", type=Path, default=STACK / ".env.example")
    parser.add_argument("--setup", help="a setup of aria_models/models.yaml")
    parser.add_argument("--server", help="address of a model server of your own; its key is read from OWN_MODEL_API_KEY")
    parser.add_argument("--server-model", help="the name it gives the model; not needed when it has one only")
    parser.add_argument("--server-context", help="how many tokens it holds, such as 128k")
    parser.add_argument("--modules", help="optional parts, comma separated; '' for none, 'all' for every one")
    parser.add_argument("--pictures", choices=("on", "off"), help="whether her own model reads pictures (setups with Strata or a server of yours)")
    parser.add_argument("--name", help="your name, so that she knows who she talks to")
    parser.add_argument("--timezone", help="your time zone, such as Europe/Zurich")
    parser.add_argument("--jobs", choices=("on", "off"), help="whether her scheduled jobs start switched on")
    parser.add_argument("--yes", action="store_true", help="ask nothing: take what is given and the proposals")
    parser.add_argument("--dry-run", action="store_true", help="say what would be written, write nothing")
    parser.add_argument("--page", type=int, metavar="PORT", help="ask on a page in the browser; its token is read from SETUP_TOKEN")
    args = parser.parse_args(argv)
    try:
        seen = look(args)
        if args.page:
            import aria_setup_page

            return aria_setup_page.serve(seen, args.page, os.environ["SETUP_TOKEN"])
        answers = ask_all(args, seen)
        values = decide(seen, answers)
        print("\n" + "\n".join(summary(seen, answers, values)))
        if args.dry_run:
            print("Nothing was written.")
            return 0
        write(seen, values)
    except CannotInstall as exc:
        print(exc, file=sys.stderr)
        return 3
    print(f"{'Written' if seen['new'] else 'Updated'}: {args.env_file.relative_to(ROOT) if args.env_file.is_relative_to(ROOT) else args.env_file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
