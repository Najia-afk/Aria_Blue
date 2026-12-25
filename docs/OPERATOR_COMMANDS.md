# Operator commands

Commands for the person who runs an Aria instance: set it up, check it, back it up, take it down.
None of them needs the code to be read. Each one that removes or overwrites something prints its
plan first and acts only when told to.

| Step | Command | Changes something |
|------|---------|-------------------|
| New env file | `python3 scripts/aria_doctor.py init` (`make env-init`) | writes `stacks/brain/.env` once; refuses if it exists |
| Check the env file | `python3 scripts/aria_doctor.py check` (`make doctor`) | no |
| Check it and leave the verdicts for the checklist of the home page | `python3 scripts/aria_doctor.py check --report instance/doctor_report.json` | writes that one file (no value in it); each run replaces it |
| Keep the defaults an instance ran with, when it is older than the safe defaults of the compose file ([UPGRADING.md](../UPGRADING.md#safe-defaults-and-the-instance-directory)) | `python3 scripts/aria_doctor.py pin`, then `pin --write` | `pin` no; `pin --write` appends to `stacks/brain/.env` the names it does not set |
| Hand the ports, limits and switches of the env file to the Settings page, once | `python3 scripts/aria_settings.py import` | moves those lines of `stacks/brain/.env` into one block at its end; no value changes |
| Bring a change of the Settings page to Docker | `python3 scripts/aria_settings.py show`, then `apply` | `show` no; `apply` writes that block and recreates the services concerned, never the database |
| Host services | `python3 deploy/templates/render.py --out <folder>` | writes unit files into `<folder>`; installs nothing |
| Rotate backups | `bash scripts/aria_backup_rotate.sh --dry-run` | no (`--dry-run`); without it: copies and removes snapshots |
| Export | `bash scripts/aria_export.sh` | no; with `--yes`: writes one archive |
| Uninstall | `bash scripts/aria_uninstall.sh` | no; with `--yes`: removes the stack and the host units |

## Env file

`init` copies `stacks/brain/.env.example`, writes a random value for every name of its `@generated`
line, blanks the placeholders the example holds, and sets the file mode to 0600. Put your provider
key in the file afterwards.

`check` reads the env file against `.env.example` and `stacks/brain/docker-compose.yml`. It prints a
verdict, a name and a reason, and never a value:

- `FAIL`: a secret holds the example's placeholder or the default written in the compose file, or it
  is empty where the compose file then substitutes that default.
- `WARN`: a secret that a new instance generates is empty; a name is set twice; a name is unknown.
- `NOTE`: a name that the compose file passes to no container. "host only" means a script under
  `scripts/` reads it on the host; otherwise setting it changes nothing in a container.

Exit code 0 without a `FAIL`, 1 with one, 2 when a file is missing. `--all` also lists what is in
order; `--env-file <file>` checks another file.

## Host services

`render.py` fills the templates of `deploy/templates/launchd` (macOS) or `deploy/templates/systemd`
(Linux) with the path of the checkout and prints the commands that install the result.

| Unit | Platform | What it runs |
|------|----------|--------------|
| `com.aria.daily-backup` | macOS | at 03:15 `scripts/aria_backup.sh`, then `scripts/aria_backup_rotate.sh` |
| `aria-backup.service`, `aria-backup.timer` | Linux | the same, as a user unit |
| `com.aria.host-stats` | macOS | `deploy/mac/host-stats-server.py` (it asks `vm_stat` and `sysctl`: no Linux unit) |
| `com.aria.mlx-server` | macOS, Apple Silicon | the local model server; rendered only with `--mlx-python`; the model comes from the catalog |

Backup settings, all in `stacks/brain/.env`; `KEEP_DAYS` and the address, folder and switch of the NAS are changed on the Settings page:

| Name | Meaning |
|------|---------|
| `VAULT_DIR` | where local snapshots are written (default `~/aria_vault`) |
| `KEEP_DAYS` | days a local snapshot is kept by the rotation (default 7); the newest always stays |
| `BACKUP_DEST_DIR` | a directory on any mounted path that receives a verified copy of each snapshot; empty: no copy |
| `BACKUP_DEST_KEEP_DAYS` | days a copy stays at the destination; empty: it is never removed |

With a destination, a local snapshot is removed only after its copy was compared by SHA-256. When
the destination is not mounted nothing is copied and nothing is removed. On macOS a job started by
launchd cannot read a network volume: use a local disk as the destination there.

The files under `deploy/mac/` and the `--nas-only` mode of `scripts/aria_backup.sh` belong to an
installation that delivers to a NAS over SMB. Where `NAS_BACKUP_ENABLED=true`, the rotation script
refuses to run: that installation rotates through its NAS job.

## Export

`bash scripts/aria_export.sh --yes [--out <file>]` runs the local snapshot and packs it into one
`.tar` file (default `~/aria-export-<time>.tar`, mode 0600): the dumps of every database of the
`aria-db` container and `aria_memories.tar.gz`. Your keys are not in it: `private_config.tar.gz` (`.env` and
`stacks/brain/secrets`) stays in the snapshot. Copy it yourself and keep it apart from the data. Nothing
removes an archive: it is yours to keep or delete. To restore on a new instance, unpack the archive, feed
`aria_warehouse.sql.gz` to `psql` in the new `aria-db` container and unpack `aria_memories.tar.gz`
in the checkout.

## Uninstall

`bash scripts/aria_uninstall.sh --yes` runs `docker compose down --volumes --rmi all` for the stack
of this checkout and removes the host units that `deploy/templates` and `deploy/mac` name. The
database is one of the volumes: export first. The checkout, `aria_memories/`, `stacks/brain/.env`
and the backups stay. A stack of the same name that was started from another folder is refused.

## Tests

The host suite needs no running instance: `python -m pytest tests/unit tests/skills`. A test that
reaches a live instance names it: `ARIA_TEST_API_URL=http://<host>:<port>` (and
`ARIA_TEST_WEB_URL` for the dashboard); without it such a test is skipped before any connection.

## Version and upgrades

The version is the one line of `aria_engine/version.py`. What each change set needs when you
upgrade is in [UPGRADING.md](../UPGRADING.md).
