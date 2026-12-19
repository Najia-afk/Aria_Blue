# U-13: The first-run scripts write the key the operator typed
**Epic:** E13 — Sprint 12 | **Priority:** P2 | **Points:** 2 | **Phase:** 4 (scripts and documents, nothing restarts)
**Status:** Implemented on branch `s12/b4-b`, not integrated (written and built 2026-12-18). File-only part: no compose file, no `.env`, no container.

## What this changes for Aria
- None of her tools, arguments, answers, prompts or job texts change. Nothing is withdrawn.
- On this host nothing runs differently: the first-run scripts are run once, by the operator, on a new installation before any container exists. This ticket runs neither script and reads or writes no `.env`.
- On a new installation her sandbox skill works after an interactive first run. Today that run moves the port the sandbox listens on while her skill keeps calling 9999, so every sandbox call is refused.
- On a new installation her model calls carry the key the operator typed. Today the generated file keeps the placeholder of the example while the script says "saved".
- The nightly test job (`pytest_runner.run_tests`, `tests/unit`, inside `aria-engine`) counts one more skipped entry: `stacks/` is not mounted there. Same rule as `tests/unit/test_sandbox_egress_proxy.py:9-11`.

Baseline for every line number and BEFORE line: commit `95ee0a4` of branch `s12/b4-b` (S-194). The two scripts, `README.md`, `stacks/brain/ENV.md`, the compose file and lines 1-208 of `stacks/brain/.env.example` are identical there to tag `pre-s12-programme` (`a5456c1`). Decision: the adopter's seat of the review council; `RESOLUTION.md` section 9, added condition 10 ("In both first-run scripts a typed key replaces the placeholder; the adopter's check that the example key line be empty is withdrawn"). Every line was re-read on 2026-12-18. "Run" below means: an unmodified copy of `scripts/first-run.sh` executed in a scratch folder with stand-ins for `docker`, `ollama` and `python3`.

## Problem
There are two first-run scripts: `scripts/first-run.sh` (macOS, Linux; 252 lines) and `scripts/first-run.ps1` (Windows; 237 lines). Both copy `stacks/brain/.env.example` to `stacks/brain/.env`, fill the required secrets, randomize ports, then ask for two provider keys. `make up` calls the first one with `--auto` (`Makefile:37-40`), which stops before the ports and the keys.

### Repaired by this ticket
1. **A typed OpenRouter key is not written.** `fill_env` substitutes only an empty value, `s|^KEY=$|KEY=value|` (`scripts/first-run.sh:126-130`), and the typed key is passed to it (`:209-213`). The example line is `OPEN_ROUTER_KEY=sk-or-v1-your-main-key-here` (`stacks/brain/.env.example:65`), so nothing is replaced, and line 212 prints "OpenRouter key saved" without looking. Run: the output holds "OpenRouter key saved" and the generated file still holds the placeholder. `Set-EnvValue` has the same rule, `(?m)^KEY=$` (`scripts/first-run.ps1:120-126`), the same call and the same message (`:194-198`): read, not run (no PowerShell on this host).
2. **A typed key is read as sed and shell syntax.** The Moonshot line is empty in the example (`.env.example:62`), so that key is written (`first-run.sh:215-219`), but through `eval` and a sed program that contains the typed text (`:129`). Run: `a&b` is stored as `MOONSHOT_KIMI_KEY=aMOONSHOT_KIMI_KEY=b` with "Moonshot key saved"; `a|b` stops the script with a sed error (exit 1) and `a'b` with an eval error (exit 2), both before the summary. In PowerShell a `$` of the value is a group reference of the replacement (`first-run.ps1:124`; read, not run).
3. **`SANDBOX_PORT` is randomized, and it is not a host port.** `first-run.sh:176` and `:198`; `first-run.ps1:171`, written by the loop at `:182-184`. The compose file passes the name into the sandbox container (`stacks/brain/docker-compose.yml:666`), where it is the port the server listens on (`stacks/sandbox/server.py:109`); the service publishes no port (`docker-compose.yml:659-703` has no `ports:`), and both callers use the fixed address `http://aria-sandbox:9999` (`aria_skills/sandbox/__init__.py:59-62`, `aria_mind/skills/_skill_registry.py:310`; the compose file sets no `SANDBOX_URL`). Run: the generated file holds `SANDBOX_PORT=23456`, the stand-in's number. After an interactive first run the sandbox listens on a random port between 20000 and 60000 and every call of the sandbox skill is refused. `--auto` leaves before the port block (`first-run.sh:147-151`, `first-run.ps1:144-148`) and is not affected.
4. **`README.md:59-60` promise seeding that does not happen**: "Seed clone-safe identity defaults into `aria_memories/memory/`" and "Optionally seed working-memory defaults when `ARIA_SEED_WORKING_MEMORY_ON_FIRST_RUN=true`". Neither script contains the word "seed" (`grep -ci seed scripts/first-run.sh scripts/first-run.ps1` prints 0 and 0) and no file reads that variable: its only occurrences are `README.md:60` and `DEPLOYMENT.md:480`. Seeding is two manual commands, `scripts/seed_identity_memory.sh` (copies three files, missing ones only) and `scripts/import_working_memory_seed.sh` (posts to the running API), listed in `DEPLOYMENT.md:483-499`.
5. **`stacks/brain/ENV.md` says the same wrong thing about `SANDBOX_PORT`**: a row of "Ports (host-exposed)", under "`scripts/first-run.sh` randomizes these automatically" (`ENV.md:341-343, 362`), and "Host-exposed sandbox execution port" in the Sandbox table (`:453`). An operator who follows it and overrides the value by hand breaks the sandbox the same way.
### Found and not repaired here (decided, or another ticket)
| # | Where | What | Why it waits |
|---|---|---|---|
| 6 | `.env.example:65-66` | The two OpenRouter lines ship placeholders. The scripts never ask for `OPEN_ROUTER_KEY_DEEP`: its placeholder stays, and the compose fallback to the main key (`docker-compose.yml:61, 240, 513`) applies only to an empty value | Decided: no key line is emptied (the adopter's check was withdrawn) |
| 7 | `.env.example:138` | `TRAEFIK_HTTP_PORT=8080` is also the port of the local MLX server (`.env.example:44-45`, `README.md:76-77`) | Decided: needs a compose change, waits |
| 8 | `first-run.sh:164, 166, 186, 188, 242`; `first-run.ps1:159, 161, 227` | `LITELLM_PORT` and `BROWSERLESS_PORT` are randomized and the summary prints a LiteLLM address, but no `ports:` entry publishes either (`docker-compose.yml:452` hands `LITELLM_PORT` to `aria-web` only). "Web UI" is the Traefik port in one summary (`first-run.ps1:226`) and `ARIA_WEB_PORT` in the other (`first-run.sh:241`) | Harmless to the stack; the decision names `SANDBOX_PORT` only |
| 9 | `first-run.ps1:124` | On a CRLF checkout (`.gitattributes:5-6`) `=$` stands before `\r`, never at a line end: no generated secret would be written. Read, not run | Not a typed key; needs a Windows run |
| 10 | `first-run.ps1:47-52, 57-65`; `:32` | A native command that fails does not throw, so a stopped daemon or a missing compose plugin is not detected; `RandomNumberGenerator::Fill` is not in Windows PowerShell 5.1, which the header names (`:2`). Read, not run | Needs a Windows run |
| 11 | `first-run.sh:104`; `first-run.ps1:105` | The generated file takes the file mode of the example | Not decided by the council |
| 12 | `DEPLOYMENT.md:479-480` | The same seeding promise as `README.md:59-60` | S-195 owns `DEPLOYMENT.md` |
| 13 | `.env.example:127, 130`; `ENV.md:343, 347` | `DB_PORT` is listed as host-exposed and randomized; neither script touches it and the compose file does not read it | A documents ticket |

## Root Cause
- **One helper for two different jobs.** `fill_env` and `Set-EnvValue` were written for the required secrets, whose lines are empty in the example ("Replace KEY= (empty) with KEY=value", `first-run.sh:128`, `first-run.ps1:123`). The key prompts reuse them, and one of the two prompted lines is not empty. Both scripts arrived in `58637c0` (2026-02-25); the example had held the placeholder since `672da73` (2026-02-06): the OpenRouter prompt has never written a key. The other rule, "overwrite whatever is there", exists in the port block (`set_port`, `first-run.sh:178-182`; `Set-EnvPort`, `first-run.ps1:174-180`).
- **The message does not depend on the result.** "saved" is printed after the call whatever happened (`first-run.sh:212, 218`; `first-run.ps1:197, 203`), so the missing write was invisible. No test ran the scripts: at the baseline `grep -rl "first-run" tests/` prints nothing.
- **Generated values are safe for sed, typed ones are not.** `secrets.token_urlsafe` and the `tr -d '/+='` fallback (`first-run.sh:38-41`) give letters, digits, `-` and `_` only.
- **`SANDBOX_PORT` was taken for a host port by its name.** `92367f9` (2026-02-27, "parameterize all ports") put it in the randomized list although the compose file of that commit already used it only as the listening port inside the container, with no `ports:` entry. `8a8126f` (2026-03-06) then wrote the script's list into `ENV.md` as "host-exposed".
- **The seeding step was written into the documents only.** `45e986c` (2026-03-02) added the two seed scripts and the sentences in `README.md` and `DEPLOYMENT.md`; it did not touch a first-run script, and no later commit did.

## Fix
Five files: two scripts, two documents, one new test. Every BEFORE line is quoted whole; line numbers are the baseline's.
### 1. `scripts/first-run.sh`
- **Delete** line 176, `SANDBOX_PORT=$(random_port)`, and line 198, `set_port "SANDBOX_PORT" "$SANDBOX_PORT"`.
- **Lines 211-212**, BEFORE `    fill_env "OPEN_ROUTER_KEY" "$OR_KEY"` and `    info "OpenRouter key saved"`; AFTER, one line: `    save_typed_key "OPEN_ROUTER_KEY" "OpenRouter" "$OR_KEY"`.
- **Lines 217-218**, BEFORE `    fill_env "MOONSHOT_KIMI_KEY" "$KIMI_KEY"` and `    info "Moonshot key saved"`; AFTER, one line: `    save_typed_key "MOONSHOT_KIMI_KEY" "Moonshot" "$KIMI_KEY"`.
- **Insert after line 203** (the empty line under the header `# ── Optional: prompt for API keys`), followed by one empty line:
```bash
# A key the operator typed ($1 name in .env, $2 label, $3 value) replaces whatever its
# line holds: .env.example ships a placeholder for some keys, and fill_env only fills
# an empty line. Plain bash, so no character of the value is read as sed or shell
# syntax. "saved" is said only when a line was written.
save_typed_key() {
    local key="$1" label="$2" val="$3" line out="" written=false
    while IFS= read -r line || [ -n "$line" ]; do
        if [[ "$line" == "$key="* ]]; then
            line="$key=$val"
            written=true
        fi
        out+="$line"$'\n'
    done < "$ENV_FILE"
    if [[ "$written" == "true" ]]; then
        printf '%s' "$out" > "$ENV_FILE"
        info "$label key saved"
    else
        err "$label key NOT saved: no $key= line in $ENV_FILE. Add it by hand."
    fi
}
```
### 2. `scripts/first-run.ps1`
- **Delete** line 171, `    SANDBOX_PORT         = Get-RandomPort`.
- **Lines 196-197**, BEFORE `    Set-EnvValue "OPEN_ROUTER_KEY" $OrKey` and `    Write-Info "OpenRouter key saved"`; AFTER, one line: `    Save-TypedKey "OPEN_ROUTER_KEY" "OpenRouter" $OrKey`.
- **Lines 202-203**, BEFORE `    Set-EnvValue "MOONSHOT_KIMI_KEY" $KimiKey` and `    Write-Info "Moonshot key saved"`; AFTER, one line: `    Save-TypedKey "MOONSHOT_KIMI_KEY" "Moonshot" $KimiKey`.
- **Insert after line 189** (the empty line under the same header), followed by one empty line:
```powershell
# A key the operator typed replaces whatever its line holds: .env.example ships a
# placeholder for some keys, and Set-EnvValue only fills an empty line. A "$" of the
# value is doubled so that the replacement does not read it as a group reference.
# "saved" is said only when the file has a line to write to.
function Save-TypedKey {
    param([string]$Key, [string]$Label, [string]$Value)
    $content = Get-Content $EnvFile -Raw
    $line = "(?m)^${Key}=.*$"
    if ($content -match $line) {
        $content = $content -replace $line, ("${Key}=" + $Value.Replace('$', '$$'))
        Set-Content $EnvFile -Value $content -NoNewline
        Write-Info "$Label key saved"
    } else {
        Write-Err "$Label key NOT saved: no ${Key}= line in $EnvFile. Add it by hand."
    }
}
```
### 3. `README.md`
- **Delete** lines 59-60: ``- Seed clone-safe identity defaults into `aria_memories/memory/` (missing files only)`` and ``- Optionally seed working-memory defaults when `ARIA_SEED_WORKING_MEMORY_ON_FIRST_RUN=true` ``.
- **Insert after line 62** (``> Use `--auto` (sh) or `-Auto` (ps1) for non-interactive mode (secrets only, default ports).``) these two lines:
```markdown
>
> The first-run scripts seed nothing: identity and working-memory defaults are seeded by `scripts/seed_identity_memory.sh` and `scripts/import_working_memory_seed.sh`, run by hand (see [DEPLOYMENT.md](DEPLOYMENT.md)).
```
### 4. `stacks/brain/ENV.md`
- **Delete** line 362, ``| `SANDBOX_PORT` | `9999` | Aria sandbox |``, the last row of "Ports (host-exposed)".
- **Line 453**, BEFORE ``| `SANDBOX_PORT` | `9999` | — | Host-exposed sandbox execution port |``; AFTER ``| `SANDBOX_PORT` | `9999` | — | Port the sandbox server listens on inside its container. Not published on the host and not randomized by the first-run scripts. Keep `9999`: the sandbox skill calls that port |``.
### 5. NEW FILE `tests/unit/test_first_run.py`
```python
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
```
**Decisions.**
- *Plain bash: no sed, no eval, no temporary file.* The typed value never passes through a program text, and nothing that holds secrets is left beside `.env` (`.gitignore` covers `*.env` and `.env.b*`, not a `.env.new`). `fill_env`, `set_port`, `Set-EnvValue` and `Set-EnvPort` are untouched: the values they write hold no character that sed or a replacement reads.
- *PowerShell.* The pattern is the one `Set-EnvPort` uses for a line that holds a default (`first-run.ps1:178`); on a CRLF checkout `.*` takes the carriage return, so the line is found there too. Not run: no PowerShell on this host. Supporting check only: Python's regex engine, same syntax, finds exactly one line per key with this pattern on LF and on CRLF copies of the example, and none for the placeholder line with the old one.
- *How the tests run the logic.* Shell: the whole script, as a copy in pytest's temporary folder, with stand-ins for `docker`, `ollama` and `python3` first on a `PATH` that otherwise holds `/usr/bin:/bin` (`cp` and `sed` are the system's). A run with keys typed and a run without differ in exactly the two key lines. PowerShell: the function `Save-TypedKey` is cut out of the script by its text and run by `pwsh` on LF and CRLF copies; skipped where `pwsh` is absent.
- *`tests/unit/`, not a new `tests/host/`* (which S-194 planned and did not create): the standard suite collects `tests/unit`, `tests/skills` and three named files. In `aria-engine` the module is skipped: the image holds its own copy of `scripts/` and no `stacks/`. Checked in a scratch tree of that shape: 1 skipped, no error.
- *The README sentence* names the two manual commands instead of only deleting the promise, so a new operator learns that seeding is a step of its own. No test for a sentence: a grep in Verification.

**Not changed, on purpose:** any line of `stacks/brain/.env.example` (no key line emptied, no name added: the wave edits no compose file, so a new name would reach no container); the compose file and the Traefik default; `DEPLOYMENT.md` and the rest of `README.md` (S-195); rows 6 to 13.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ❌ | No layer is touched: two host scripts, two documents, one test. |
| 2 | .env for secrets | ✅ | The scripts write secrets only into the generated `.env`. `.env.example` is not edited. The test types made-up text into a copy in a temporary folder; no real `.env` is read or written. |
| 3 | models.yaml single source of truth | ❌ | No model involved. |
| 4 | Docker-first | ✅ | No compose file, Dockerfile or Traefik template changes. No compose command and no `make` target is run from a clone (`make up` would call `first-run.sh --auto`). |
| 5 | aria_memories only writable path | ❌ | The agent writes nothing; the scripts are the operator's. |
| 6 | No soul modification | ❌ | No file under `aria_mind/` is touched. |

Decision 0: nothing is withdrawn, no gate is added, no text enters a prompt, nothing is stored. No person's name is added: the roles are the operator and the agent.

## Dependencies
- None blocks this ticket. It follows S-194 in the same clone.
- **S-195** owns `DEPLOYMENT.md:479-480` (row 12) and the rest of `README.md`; it keeps or knowingly rewords the sentence of Fix 3. If it writes the host-suite command into a document, that command needs no `tests/host`.
- **A later ticket of the adopter's track** takes rows 6 to 11 and 13; a Windows run of `first-run.ps1` comes first (rows 9 and 10, and this ticket's function). **U-9** (workflows): a runner that has `pwsh` executes the two PowerShell cases.

## Verification
From the root of the clone. Never run `scripts/first-run.sh` or `first-run.ps1` themselves, a `make` target or a compose command.
```bash
# 1. The new tests:
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest tests/unit/test_first_run.py -o addopts="" -rs
# EXPECTED last line: 3 passed, 2 skipped   (both skipped: "PowerShell (pwsh) is not installed here"; 5 passed where pwsh exists)
# 2. No typed key goes through the helper of the generated secrets; each script calls the new function twice:
grep -n 'fill_env "OPEN_ROUTER_KEY"\|fill_env "MOONSHOT_KIMI_KEY"\|Set-EnvValue "OPEN_ROUTER_KEY"\|Set-EnvValue "MOONSHOT_KIMI_KEY"' scripts/first-run.sh scripts/first-run.ps1; grep -c 'save_typed_key "' scripts/first-run.sh; grep -c 'Save-TypedKey "' scripts/first-run.ps1
# EXPECTED: no output, then 2, then 2
# 3. Neither script names the sandbox port:
grep -c SANDBOX_PORT scripts/first-run.sh scripts/first-run.ps1
# EXPECTED: scripts/first-run.sh:0 and scripts/first-run.ps1:0
# 4. The README promises no seeding, and the variable nobody reads is gone from it:
grep -n -i seed README.md | cut -c1-44; grep -c ARIA_SEED_WORKING_MEMORY_ON_FIRST_RUN README.md
# EXPECTED: 62:> The first-run scripts seed nothing: ide   then 0
# 5. The shell script still parses (bash -n executes nothing), what must not change did not, and the files of the ticket:
bash -n scripts/first-run.sh; echo "rc=$?"; git diff --stat 95ee0a4 HEAD -- stacks/brain/.env.example stacks/brain/docker-compose.yml DEPLOYMENT.md; git diff --name-only 95ee0a4 HEAD
# EXPECTED: rc=0, then only: README.md, scripts/first-run.ps1, scripts/first-run.sh, stacks/brain/ENV.md, tests/unit/test_first_run.py
# 6. The whole host suite, the architecture check and the two production-version runs (brief, Method 3):
# EXPECTED: host 1364 passed, 2 skipped; 0 errors; engine and api 1337 passed, 4 skipped, 0 failing ids (after S-194: 1361; 1334 passed, 2 skipped)
```
Checked while building, in scratch trees: with the scripts of the baseline the three shell tests fail (the placeholder stays, `&` is rewritten, `SANDBOX_PORT=23456`); `--auto` still changes only the nine generated values; typed values `-n`, `%s%d\n\t`, `$(touch INJECTED)` and one in backticks are stored as typed and create no file. For the owner, where PowerShell exists: command 1 prints `5 passed`. After the live tree has the commit, the next `nightly_tests` run reports one more skipped entry for this ticket and no error.

## Rollback
`git revert` the commit of this ticket, or by hand: `git checkout 95ee0a4 -- scripts/first-run.sh scripts/first-run.ps1 stacks/brain/ENV.md`, put the two bullets back into `README.md` in place of the sentence of Fix 3 (do not restore the whole file once S-195 has edited it), and `git rm tests/unit/test_first_run.py`. Nothing is stored and nothing restarts. A `.env` that the repaired script generated stays valid.

## Prompt for Agent
You implement U-13 in your own clone of the Aria repository (branch `s12/b4-b` after S-194). You edit two scripts and two documents and create one test. Nothing is restarted.
**Hard limits.** Never read or write `stacks/brain/.env`. Never run `scripts/first-run.sh` or `scripts/first-run.ps1` from the repository, any `make` target or any compose command: a compose command from any copy of this repository addresses the production stack, and `make up` calls the first-run script. The script's logic is run only as a copy inside a temporary folder with stand-ins for `docker`, `ollama` and `python3`, as the test does.

**Read first:** `scripts/first-run.sh` lines 119-130 and 152-219; `scripts/first-run.ps1` lines 120-126 and 150-204; `stacks/brain/.env.example` lines 58-66 and 126-184; `stacks/brain/docker-compose.yml` lines 656-703; `README.md` lines 53-62; `tests/unit/test_sandbox_egress_proxy.py` lines 1-11 (the skip rule).

**Steps**
1. Apply Fix 1 to 4 exactly. Add no comment beyond those shown, no person's name, and touch no other line of the four files. Create `tests/unit/test_first_run.py` exactly as in Fix 5.
2. Run Verification 1 to 6 and compare each output with the expected one. Report the outputs, and say that the PowerShell cases were skipped if `pwsh` is absent.
3. Commit: `U-13: the first-run scripts write the key the operator typed`.

**Do not** edit `stacks/brain/.env.example` (no key line emptied, no name added), any compose file or Traefik template, the Traefik port default, `DEPLOYMENT.md`, any other part of `README.md`, or the helpers `fill_env`, `set_port`, `Set-EnvValue` and `Set-EnvPort`. Rows 6 to 13 of the Problem section stay as they are. If a BEFORE line is not where the ticket says, apply the same change where the line is and report it.
