# PKG 14-O — Adopter tooling: doctor, test safety, CI, host templates, version, uninstall
Points 12 · Budget 144 tool calls · Restart: none · Review: none · Model: routine

**Goal.** Someone else can set Aria up, check the set-up and take it down, without reading the code.
The owner has said that adoption by others is a goal.

1. **U-2 A doctor and an env generator (3).** A command the operator runs that checks an env file
   against `.env.example` and the compose file: placeholders left as keys, empty secrets that become
   defaults, names that never reach a container. It prints names and verdicts, never a value. A
   generator writes a fresh env file with generated secrets for a new instance and refuses to
   overwrite an existing file. You never read `stacks/brain/.env`: tests use a temporary file.
2. **U-10 Tests cannot reach a live instance by accident (1).** `tests/conftest.py` gives the API URL
   a default of a local port: integration tests refuse to run unless `ARIA_TEST_API_URL` is set, and
   the documents name the host suite.
3. **U-9 Continuous integration (3).** Workflow files: the host suite (`tests/unit`, `tests/skills`),
   the architecture check and the document guards. They hold no secret, do not use
   `pull_request_target`, pin actions by commit and run with a read-only token. Nothing is pushed.
4. **U-7 Portable host services (2).** Templates under `deploy/` with placeholders instead of a home
   path, a user name or a NAS address: launchd for macOS, systemd units and timers for Linux; the
   backup destination is a setting and pruning works without a NAS. The files in use on this host
   are not touched.
5. **U-8 One version (2).** One source for the version (seven strings hold three values today), read
   by the others, and `UPGRADING.md`: for each change set its schema steps, rebuilds and changed variables.
6. **U-12 Export and uninstall (1).** One documented command to export (database dump plus
   `aria_memories/`) and one to remove containers, volumes, images and host units. Each prints what
   it will do and acts only with a confirmation flag. Never run here.

**Rules.** No compose file, Dockerfile or lock file is edited. No script is run against this host.
Nothing that describes a weakness still open on this host. Leave README, DEPLOYMENT, CONTRIBUTING and
`deploy/README.md` to package 14-K1: say in your reply which sentence each needs.
**Read first.** `COUNCIL-4-adopter.md` (the list "U-1" to "U-14" and the paragraph that names U-15 to
U-18), `.env.example`, `stacks/brain/docker-compose.yml` (read only), `tests/conftest.py`, the
first-run scripts (`~/.aria_clones/_tickets/E13-U13-first-run-repair.md` says where), `Makefile`,
`deploy/`, `scripts/aria_backup.sh`.
**Lead checks.** The doctor run by the operator on this host prints verdicts and no value.
