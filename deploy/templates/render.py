#!/usr/bin/env python3
"""Render the host service templates of this folder (U-7).

    python3 deploy/templates/render.py --out DIR [--platform launchd|systemd] [--aria-dir PATH]
                                       [--log-dir PATH] [--mlx-python PATH --mlx-model ID
                                       --mlx-embedding-model ID]

Writes one file per template of launchd/ (macOS) or systemd/ (Linux) into DIR with every @NAME@
word replaced, then prints the commands that install them. It installs nothing, starts nothing and
refuses to write over a file that exists. MLX model IDs default to aria_models/models.yaml.
"""
import argparse
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLACEHOLDER = re.compile(r"@([A-Z_]+)@")
# A value goes into XML and onto a systemd command line: none of these characters is carried.
CARRIED = re.compile(r"[^\s\"'%$\\<>&]+")
INSTALL = {
    "launchd": ["mkdir -p {log_dir} ~/Library/LaunchAgents",
                "cp -n {files} ~/Library/LaunchAgents/   # -n: a unit that is installed is kept",
                "for unit in {names}; do launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/$unit; done"],
    "systemd": ["mkdir -p ~/.config/systemd/user",
                "cp -n {files} ~/.config/systemd/user/   # -n: a unit that is installed is kept",
                "systemctl --user daemon-reload",
                "systemctl --user enable --now {units}",
                'loginctl enable-linger "$USER"   # the timer then runs without a login session'],
}


def _mlx_model_from_catalog(aria_dir, task):
    """Get the MLX model for a task from the canonical catalog."""
    import yaml

    catalog_path = Path(aria_dir) / "aria_models" / "models.yaml"
    catalog = yaml.safe_load(catalog_path.read_text(encoding="utf-8")) or {}
    models = catalog.get("models") or {}
    model_id = (catalog.get("task_models") or {}).get(task)
    model = models.get(model_id) or {}
    if model.get("provider_label") != "local/mlx":
        raise ValueError(f"task_models.{task} must select an MLX model to render the MLX service")
    model_ref = (model.get("litellm") or {}).get("model", "")
    if not model_ref.startswith("openai/"):
        raise ValueError(f"MLX model for task '{task}' must use the OpenAI-compatible route")
    return model_ref.removeprefix("openai/")


def given_values(args):
    """@NAME@ -> the text that replaces it; None when the operator gave none."""
    home = Path.home()
    mlx_model = args.mlx_model
    mlx_embedding_model = args.mlx_embedding_model
    if args.mlx_python:
        mlx_model = mlx_model or _mlx_model_from_catalog(args.aria_dir, "sentiment")
        mlx_embedding_model = mlx_embedding_model or _mlx_model_from_catalog(args.aria_dir, "embedding")
    return {"ARIA_DIR": str(args.aria_dir), "HOME": str(home),
            "LOG_DIR": str(args.log_dir or home / "Library" / "Logs" / "aria"),
            "MLX_PYTHON": args.mlx_python, "MLX_MODEL": mlx_model,
            "MLX_EMBEDDING_MODEL": mlx_embedding_model}


def render(text, given):
    """The template with every @NAME@ replaced, or None when a value it needs was not given."""
    if any(given.get(name) is None for name in PLACEHOLDER.findall(text)):
        return None
    return PLACEHOLDER.sub(lambda hit: given[hit.group(1)], text)


def write_once(path, text):
    """Create the file; False when something is already there."""
    try:
        handle = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        return False
    with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as out:
        out.write(text)
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description="Render the host service templates. Installs nothing.")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--platform", choices=sorted(INSTALL), default="launchd" if sys.platform == "darwin" else "systemd")
    parser.add_argument("--aria-dir", type=Path, default=HERE.parents[1])
    parser.add_argument("--log-dir", type=Path)
    parser.add_argument("--mlx-python")
    parser.add_argument("--mlx-model")
    parser.add_argument("--mlx-embedding-model")
    args = parser.parse_args(argv)
    given = given_values(args)
    unfit = sorted(name for name, value in given.items() if value is not None and not CARRIED.fullmatch(value))
    if unfit:
        print(f"refused: {', '.join(unfit)} holds a space, a quote or one of % $ \\ < > &, which the templates "
              "do not carry. Use another path, or write the unit by hand.", file=sys.stderr)
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    written = []
    for template in sorted((HERE / args.platform).iterdir()):
        text = render(template.read_text(encoding="utf-8"), given)
        if text is None:
            print(f"skipped: {template.name} (needs --mlx-python, --mlx-model and --mlx-embedding-model)")
        elif not write_once(args.out / template.name, text):
            print(f"refused: {args.out / template.name} exists. Nothing more was written.", file=sys.stderr)
            return 1
        else:
            written.append(template.name)
            print(f"written: {args.out / template.name}")
    words = {"log_dir": given["LOG_DIR"], "files": " ".join(str(args.out / name) for name in written),
             "names": " ".join(written),
             "timers": " ".join(name for name in written if name.endswith(".timer")),
             "units": " ".join(written)}
    print("to install (nothing was installed):")
    for line in INSTALL[args.platform]:
        print("  " + line.format(**words))
    return 0


if __name__ == "__main__":
    sys.exit(main())
