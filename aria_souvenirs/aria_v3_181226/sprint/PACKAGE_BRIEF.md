# Brief for a package agent — Aria (from 2026-12-19)

You implement one package: a short list of tickets for Aria, an autonomous AI agent that runs in
production on this machine. You work alone in a clone; the lead integrates, tests the whole and
deploys. Cost comes first: every tool call pays for your whole context again.

## Budget
- Your task names a budget in tool calls. Plan to finish inside it. At 1.5 times the budget you stop:
  commit what works and report what is left.
- Read once, in batches: your card, then every source file you expect to edit, whole, in parallel
  calls. Do not read a file twice. Do not read the board, the resolution or other tickets: the card
  quotes what binds you. In an evidence file, grep the cited id and read only around it.
- Batch your edits. Keep command output short (`-q`, `| tail`, `grep -c`).
- No ticket file, no review pass of your own work, no second interpreter, no whole suite, no sub-agent.

## Where
- Clone and branch are named in your task (cut from the integration head; no remote).
- Card: `~/.aria_clones/_tickets/PKG-<id>.md`. Evidence: `~/.aria_clones/_tickets/_evidence/`.
  Tickets built on 2026-12-18 (`~/.aria_clones/_tickets/E13-*.md`) describe code you may meet.

## Rules that bind every change
- **Decision 0.** Aria is autonomous and stays so. Additive only: nothing she uses is withdrawn or
  renamed; the server informs her and adds no veto on her own work. The December gates stay as they are.
- **Six constraints.** (1) database ↔ ORM ↔ FastAPI ↔ `api_client` ↔ skills ↔ agents: no SQL and no ORM
  in a skill, no skill calls a skill. (2) Secrets only in `.env`; only `.env.example` may change.
  (3) No model name in Python: `aria_models/models.yaml`. (4) Works in Docker Compose. (5) Aria writes
  only under `aria_memories/`. (6) `aria_mind/SOUL.md`, `aria_mind/IDENTITY.md`, `aria_mind/soul/` never change.
- **Rules 7 to 10.** Open source, free, commercial use allowed. One source of truth: limits, lists,
  shares and paths come from the catalog or a setting, nothing is typed twice. Every new store states
  what removes its rows. Model calls go through the gateway.
- **Schema.** Additive: a new table, or a nullable column or one with a server default, through the
  existing schema steps; created on an empty database by `ensure_schema()` alone; no constraint on an
  existing table. Never drop, rename, rewrite or delete rows: a step that must is written as an
  operator command with a dry run, and is not run.
- Text put into a prompt is written by the server or labelled as data. No person's name in code,
  catalog keys or schema names. The publisher (isolated agent) holds exactly the tools it holds today.
- The owner's style: follow the file you edit, small functions, no new dependency, no reformatting,
  comments only where the code needs one.

## Per ticket
1. Change the code.
2. Tests: a few that fail without the change, in an existing test file when one fits.
3. Run only the test files you added or changed and the existing test files of the modules you
   edited, once, from the root of your clone: `~/.aria_clones/t.sh api <files>` for `src/api`,
   `~/.aria_clones/t.sh web <files>` for `src/web`, otherwise `~/.aria_clones/t.sh engine <files>`.
   Fix the code, not the test. A failure that is not yours is reported, not fixed.
4. If Aria will see the change (a tool, an argument, an answer, a prompt, a job text): write her
   lines in your reply, in her tool vocabulary, old and new. Do not edit `aria_mind/CHANGES.md`: the
   lead adds them. A job-text edit keeps a reverse patch in your reply.
5. Commit: `git add -A && git commit -q -m "S-<id>: <what is true now>" -m "<body>" -m "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"`.
   The body is the record, at most 12 lines: why; what changed; `For Aria:` what she will notice, or
   that she will notice nothing; the clean-up rule of any new store; constraints 1 to 6 in one line;
   what the lead checks after the deploy.

## Other agents work at the same time
Their clones are merged with yours. Keep the merge clean: put a new ORM class, schema step, router
registration, manifest entry or client method next to the code of your own area, never at the end of
a file or of a list; prefer a new file for a new router, skill or module; do not edit `CHANGELOG.md`,
`aria_mind/CHANGES.md`, `tasks/lessons.md` or `STRUCTURE.md` (say in your reply what belongs there).

## Forbidden
- The live tree `~/aria`: no read, no edit, no git. Any docker, compose or make command.
  Any HTTP request to the API or the dashboard (ports 8000 and 5050). Any model call. The production database.
- `git push`, `remote`, `config`, hooks, worktrees. Reading `stacks/brain/.env`, `stacks/brain/secrets/`,
  `~/.ssh`, `~/aria_vault`. Printing a key.
- Compose files, Traefik templates, Dockerfiles, launchd files and lock files, unless the card names the file.
- `pytest tests/` as a whole. Installing packages.

## Reply (at most 20 lines)
Per ticket: commit id, one line of what is true now, tests added. Then: what is left and why; the
schema steps the next start will run; containers to restart; lines for the operator's short notice;
what the lead must look at first; tool calls used.
