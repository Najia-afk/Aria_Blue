# Backups and restore

What is saved, when and where, how to check it, and how to restore.

## Backups (macOS host)

Two independent launchd agents, one script (`scripts/aria_backup.sh`):

| Job | When | What |
|---|---|---|
| `com.aria.daily-backup` | login + 03:15 | Local snapshot only: all DB dumps, `aria_memories.tar.gz` and the settings into `~/aria_vault/backups/postgres_daily/<timestamp>/`, gzip-tested, then `latest` is updated. Never touches the NAS, never deletes. |
| `com.aria.nas-backup` | 04:00 | `--nas-only`: mounts the NAS backup share, copies every completed run that is not yet verified, checks SHA-256 of each file against the NAS copy, unmounts, then deletes Mac copies older than 7 days **only if** they are NAS-verified. NAS copies are never overwritten or pruned. |

- The NAS job is started through an SSH login to this Mac (`deploy/mac/com.aria.nas-backup.plist`).
  macOS denies shells started by launchd access to network volumes; SSH logins have that access.
  It needs the login key named in the installed plist to stay in `~/.ssh/authorized_keys`.
- A run verified on the NAS gets a `.nas-verified` marker; later runs only re-check file sizes.
- Rotation runs only while `~/aria_vault/backups/postgres_daily/.restore-approved` exists.
  Delete that file to pause all local deletion.
- For NAS verification without deleting recovery assets, run `--nas-only` with
  `ARIA_BACKUP_RETAIN_ALL=true`. Copying, SHA-256 verification and unmounting still
  run; retention is skipped and `.restore-approved` is left unchanged.
- Any NAS failure (mount, copy, checksum, unmount) exits 1 and keeps every local run.
- `private_config.tar.gz` holds `stacks/brain/.env` and `stacks/brain/secrets`. `scripts/aria_export.sh` leaves it out.
  As it is, it is **not encrypted**: whoever reads a snapshot has every key. With a public key at
  `~/aria_vault/backup_public.pem` the snapshot holds only `private_config.tar.gz.enc`, which neither this host
  nor the NAS account can open. Make the pair once, on another computer, and keep the private key where the
  backup account cannot read it. **Without it the copy of the settings is lost**, so keep it at two places:

  ```bash
  openssl req -x509 -newkey rsa:4096 -nodes -days 36500 -subj /CN=aria-backup -keyout backup_private.pem -out backup_public.pem
  # to open a copy
  openssl smime -decrypt -inform DER -inkey backup_private.pem -in private_config.tar.gz.enc -out private_config.tar.gz
  ```
- Not covered: Git history, Docker volumes other than the database.

The local job uses `DB_NAME` for the application database, matching Compose's
`DB_NAME` setting; the default is `aria_warehouse`. Set the same value in
`stacks/brain/.env` or in the job's environment. A value present in the job's
environment takes precedence over the file (an empty value selects the default).
The script's file parser accepts unquoted `KEY=VALUE` lines without spaces; it
does not interpret shell quoting or Compose interpolation. Ensure the job sees
the name actually used by the running database; changing configuration alone
does not rename an existing PostgreSQL database.

The application dump is still named `aria_warehouse.sql.gz`, even for a
nondefault database. Restore it into the intended database name, not necessarily
the filename; the schema dumps and JSON export also target `DB_NAME`. The
all-databases and globals dumps remain cluster-wide. Record the configured
database name separately, as the snapshot filename does not identify it.

The script captures the database dumps and `aria_memories` sequentially. A
shared timestamp is not proof of a consistent cross-store checkpoint while
writers are active. Gzip and tar checks, and a NAS verification marker, do not
prove that a database restores, that artifacts remain intact at time of use,
or that database references match managed files.

### Matched recovery preflight

Before a schema deployment, the operator must establish and document a fresh
matched database and managed-files capture using controlled quiescence of all
relevant writers or another proven consistent snapshot protocol. Record the
actual application database name and capture scope. Generate and retain hashes
for the captured artifacts and verify them again against the artifacts used for
the rehearsal; resolve any mismatch before proceeding.

Rehearse the database restore in an isolated environment with no production
mounts or network access. Inspect the memory archive for unsafe paths and links,
then extract it safely into a separate isolated directory. Check database
attachment references against the restored managed files, including missing and
unexpected files, and verify private, orphan and final-session cleanup behavior
on disposable restored copies. Record the results and unresolved discrepancies.
Never restore over production. A database-only drill or a restore plan alone
does not satisfy this gate; this description is not evidence that a capture or
rehearsal has occurred.

Check:

```bash
launchctl print gui/$(id -u)/com.aria.daily-backup | grep 'last exit code'   # 0
launchctl print gui/$(id -u)/com.aria.nas-backup   | grep 'last exit code'   # 0
tail -2 ~/aria_vault/backups/nas.out.log     # "NAS delivery verified for N run(s); latest=<today>"
cat ~/aria_vault/backups/nas.err.log         # empty
```

Install the NAS agent on a new host: copy the plist to `~/Library/LaunchAgents/`, replace
`REPLACE_WITH_LOGIN_KEY` with the key file name, then
`launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.aria.nas-backup.plist`.
For the database part of a restore drill, load `aria_warehouse.sql.gz` into a
throwaway `pgvector` container with `--network none`, using the actual application
database name. Complete the matched recovery preflight above as well.

## Did it run? The report of each run

At the end of every run, also a failed one, the script writes `instance/backup_report.json` (the folder of
`ARIA_INSTANCE_DIR` when that is set). It holds one part for the local snapshot and one for the NAS: the last success
(time, name of the run, bytes) and the last failure (time, one short reason), and whether the copy of the settings is
encrypted. It holds no path, address, user or key. A report that cannot be written never fails a backup.

`GET /health/degraded` reads it and gives each part a state:

| State | Meaning | Home page |
|---|---|---|
| `ok` | The newest good copy is at most 36 hours old | nothing |
| `old` | It is older: the job no longer runs | red: "No backup for 3 days." or "The backup did not reach the NAS since ..." |
| `failed` | The last run failed | red without a good copy in time, else amber, with the reason |
| `unknown` | Nothing is recorded | nothing; System health says once how to begin |

The 36 hours are `retention.backups.old_after_hours` in `aria_models/workspace.yaml`. **Operations > System health** always
shows both parts, and Aria reads the same sentences with her health tool. The same answer says which provider refuses its key.

- **To begin**, let the script run every night: the two agents above, or the rendered units of
  [OPERATOR_COMMANDS.md](../OPERATOR_COMMANDS.md). The first run writes the report. Nothing else is needed.
- A run that is killed at once (power loss) writes nothing. It is seen when the last good copy becomes old.
- The copy that `scripts/aria_backup_rotate.sh` makes to `BACKUP_DEST_DIR` is not in the report, only `--nas-only` is.
- The API sees the folder at `/instance`. An `aria-api` that was created before this mount existed says `unknown` until it is recreated.

## Semantic memory and index maintenance

Removing a normal engine session from the live session list first archives its session and
messages. A private session is never archived; removing it deletes its messages and the work it handed on.

Semantic memories are retained in PostgreSQL. Re-embedding changes their vectors, not their text;
it requires a verified backup, a tested embedding endpoint and an approved maintenance plan.
Vectors from different embedding spaces must not be compared. Existing PostgreSQL indexes are
updated as rows change; do not schedule nightly reindexing without evidence that it is needed.
Before applying a re-embedding batch, the migration checks that the original input of sentiment
rows whose stored text is only a summary can be recovered. It refuses to run if that input is
missing or ambiguous. Its private audit records the old vectors and metadata; keep it with the
verified database backup. Only rows with existing vectors are migrated; unembedded archived
conversations remain stored but are not given vectors by this operation.

### Archived conversation embeddings

`scripts/embed_archive.py` preserves a bounded backfill worker for nonempty user and assistant
messages in archived sessions. Tool output and sessions in a refused sensitivity class are not
selected. The worker checks the archive column's dimension against the catalog and the
gateway's reported local model configuration. Those checks do not prove transport locality,
trusted model identity or embedding-space compatibility. Its provider-direct dispatch
bypasses the required LiteLLM accounting path and is therefore blocked.
The default is a dry run. Provider-direct embedding requests are now refused
before creating a transport, so archive semantic queries return unavailable.
The `--apply` command is also refused before database or audit access. These
runtime holds do not implement protected, accounted archive inference.
Existing vectors and messages changed during processing are left alone.
Separately, in source-review candidate `88df1eb`, archive semantic-search queries also discover
the local endpoint through LiteLLM metadata and send inference directly to it. Neither path
satisfies the all-model-calls-through-LiteLLM rule; their proposed routing changes are held
pending review and compatibility checks. This is not a claim about a deployed revision.

**Technical hold:** Standing operator authorization does not resolve the missing
approved LiteLLM accounting, privacy and embedding-space contract. The commands
below preserve the historical procedure; `--apply` cannot run while that
implementation is missing. A verified backup or dry run does not establish
the contract. If a reviewed implementation lifts the hold, use a **new private
audit file for each batch**:

```bash
docker exec -i aria-api python - --apply \
  --audit /aria_memories/.migration-audits/archive-batch-001.jsonl \
  --limit 1000 --delay 0.1 < scripts/embed_archive.py
```

The audit records previous metadata and hashes, not conversation text, and is written with mode
`0600` before each update. Keep it with the backup. A batch commits rows individually; after an
interruption, use a new audit name and run again. The summary distinguishes updated and skipped
rows. To undo a batch, use its audit file:

```bash
docker exec -i aria-api python - --rollback \
  --audit /aria_memories/.migration-audits/archive-batch-001.jsonl \
  --limit 1000 < scripts/embed_archive.py
```

Rollback clears only vectors whose content, vector and post-write metadata still match the audit;
changed or absent rows are reported as skipped. For a smaller rollback limit, pass `--offset` to
advance through the audit. It restores the prior metadata and does not delete conversation text.
Backfilling vectors does not change automatic chat recall, which still searches text. Aria can
choose `unified_search__semantic_archive_search` to search indexed messages by meaning.

Semantic duplicate cleanup is an explicit operator command, not a scheduled index rebuild.
It exports rows before removal and only groups duplicates with the same owner and sensitivity
class. Automatic working-memory TTL cleanup is disabled by the workspace retention policy.
Expired rows and checkpoint copies remain in PostgreSQL but expired rows are excluded from
normal reads. Explicit cleanup and deletion can still remove rows; when cleanup runs, it
exports rows before removal. A policy change takes effect only after the updated configuration
is deployed and the API is restarted.
