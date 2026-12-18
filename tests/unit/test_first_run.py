"""U-13: the first-run scripts write the key the operator typed and leave the sandbox port alone.

scripts/first-run.sh is run as a copy, in a temporary folder that holds a copy of
stacks/brain/.env.example, with stand-ins for docker, ollama and python3 first on a PATH that
otherwise holds /usr/bin and /bin only: no container, no file of the repository and no real .env
is touched. The function of scripts/first-run.ps1 is run on such a copy where PowerShell is installed.
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SHELL_SCRIPT = ROOT / "scripts" / "first-run.sh"
POWERSHELL_SCRIPT = ROOT / "scripts" / "first-run.ps1"
EXAMPLE = ROOT / "stacks" / "brain" / ".env.example"
if not (SHELL_SCRIPT.is_file() and POWERSHELL_SCRIPT.is_file() and EXAMPLE.is_file()):
    # The nightly job runs this directory inside aria-engine, where stacks/ is not mounted.
    pytest.skip("the first-run scripts and stacks/brain/.env.example are not all in this tree", allow_module_level=True)

BASH, POWERSHELL = shutil.which("bash"), shutil.which("pwsh")
needs_bash = pytest.mark.skipif(os.name != "posix" or BASH is None, reason="bash is not installed here")
needs_powershell = pytest.mark.skipif(POWERSHELL is None, reason="PowerShell (pwsh) is not installed here")

# Characters that sed, eval and a .NET replacement would read as syntax.
OPENROUTER = "typed|by&the\\operator's\"$1`key"
MOONSHOT = "second&key"
STAND_INS = {
    "docker": "#!/bin/sh\nexit 0\n",  # the script only asks whether docker and compose answer
    "ollama": "#!/bin/sh\nexit 0\n",
    # the script asks python3 for a secret or for a port number
    "python3": '#!/bin/sh\ncase "$2" in\n*secrets*) echo generated-by-the-stand-in ;;\n'
               "*random*) echo 23456 ;;\n*) exit 1 ;;\nesac\n",
}


def _example():
    return EXAMPLE.read_text(encoding="utf-8").splitlines()


def _placeholder():
    line = next(line for line in _example() if line.startswith("OPEN_ROUTER_KEY="))
    assert line != "OPEN_ROUTER_KEY=", "the example ships no placeholder any more: these tests would prove nothing"
    return line


def _first_run(folder, answers, without=None):
    """Run a copy of scripts/first-run.sh in `folder`; return (the finished process, the lines of the file
    it generated). `without` names a variable whose line is left out of the copy of the example."""
    for name in ("scripts", "stacks/brain", "bin"):
        (folder / name).mkdir(parents=True)
    shutil.copy(SHELL_SCRIPT, folder / "scripts")
    example = folder / "stacks" / "brain" / ".env.example"
    shutil.copy(EXAMPLE, example)
    if without:
        kept = [line for line in example.read_text(encoding="utf-8").splitlines(keepends=True)
                if not line.startswith(f"{without}=")]
        example.write_text("".join(kept), encoding="utf-8")
    for name, body in STAND_INS.items():
        (folder / "bin" / name).write_text(body)
        (folder / "bin" / name).chmod(0o755)
    done = subprocess.run(
        [BASH, str(folder / "scripts" / "first-run.sh")], input=answers, capture_output=True, encoding="utf-8",
        env={"PATH": f"{folder / 'bin'}:/usr/bin:/bin", "HOME": str(folder)}, timeout=120,
    )
    generated = folder / "stacks" / "brain" / ".env"
    return done, generated.read_text(encoding="utf-8").splitlines() if generated.is_file() else []


@needs_bash
def test_a_typed_key_replaces_whatever_its_line_holds_and_no_other_line_moves(tmp_path):
    typed, lines = _first_run(tmp_path / "typed", f"{OPENROUTER}\n{MOONSHOT}\n")
    skipped, untouched = _first_run(tmp_path / "skipped", "\n\n")
    assert typed.returncode == 0 and skipped.returncode == 0, typed.stdout + typed.stderr + skipped.stderr
    assert "OpenRouter key saved" in typed.stdout and "Moonshot key saved" in typed.stdout
    assert "key saved" not in skipped.stdout
    assert len(lines) == len(untouched) == len(_example())
    assert [(old, new) for old, new in zip(untouched, lines) if old != new] == [
        ("MOONSHOT_KIMI_KEY=", f"MOONSHOT_KIMI_KEY={MOONSHOT}"),
        (_placeholder(), f"OPEN_ROUTER_KEY={OPENROUTER}"),
    ]


@needs_bash
def test_a_key_whose_line_is_missing_is_reported_and_not_called_saved(tmp_path):
    done, lines = _first_run(tmp_path, f"{OPENROUTER}\n\n", without="OPEN_ROUTER_KEY")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "OpenRouter key NOT saved" in done.stdout and "key saved" not in done.stdout
    assert not any(OPENROUTER in line for line in lines)


@needs_bash
def test_the_sandbox_port_is_not_randomized(tmp_path):
    """SANDBOX_PORT is the port the sandbox listens on inside its container, not a host port:
    its callers use the address aria-sandbox:9999 whatever the generated file says."""
    done, lines = _first_run(tmp_path, "\n\n")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "ARIA_API_PORT=23456" in lines  # the host ports are randomized in this run
    sandbox = [line for line in _example() if line.startswith("SANDBOX_PORT=")]
    assert sandbox and [line for line in lines if line.startswith("SANDBOX_PORT=")] == sandbox
    assert "SANDBOX_PORT" not in POWERSHELL_SCRIPT.read_text(encoding="utf-8")


@needs_powershell
@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_the_powershell_function_replaces_the_placeholder_too(tmp_path, newline):
    source = POWERSHELL_SCRIPT.read_text(encoding="utf-8")
    function = re.search(r"^function Save-TypedKey \{.*?^\}", source, flags=re.M | re.S).group(0)
    generated = tmp_path / "generated.env"
    generated.write_bytes((newline.join(_example()) + newline).encode("utf-8"))
    harness = tmp_path / "harness.ps1"
    harness.write_text(
        '$ErrorActionPreference = "Stop"\n$EnvFile = $env:FIRST_RUN_ENV_FILE\n'
        "function Write-Info { param($Msg) Write-Output $Msg }\n"
        "function Write-Err { param($Msg) Write-Output $Msg }\n"
        f"{function}\nSave-TypedKey OPEN_ROUTER_KEY OpenRouter $env:FIRST_RUN_TYPED\n",
        encoding="utf-8",
    )
    done = subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-File", str(harness)], capture_output=True, encoding="utf-8",
        env={**os.environ, "FIRST_RUN_ENV_FILE": str(generated), "FIRST_RUN_TYPED": OPENROUTER}, timeout=120,
    )
    assert done.returncode == 0 and "OpenRouter key saved" in done.stdout, done.stdout + done.stderr
    lines = generated.read_text(encoding="utf-8").splitlines()
    assert [(old, new) for old, new in zip(_example(), lines) if old != new] == [
        (_placeholder(), f"OPEN_ROUTER_KEY={OPENROUTER}"),
    ]
