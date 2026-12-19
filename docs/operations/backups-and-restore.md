# Backups and restore

What is saved, when and where, how to check it, and how to restore.

## Backups (macOS host)

Two independent launchd agents, one script (`scripts/aria_backup.sh`):

| Job | When | What |
|---|---|---|
| `com.aria.daily-backup` | login + 03:15 | Local snapshot only: all DB dumps + `aria_memories.tar.gz` into `~/aria_vault/backups/postgres_daily/<timestamp>/`, gzip-tested, then `latest` is updated. Never touches the NAS, never deletes. |
| `com.aria.nas-backup` | 04:00 | `--nas-only`: mounts the NAS backup share, copies every completed run that is not yet verified, checks SHA-256 of each file against the NAS copy, unmounts, then deletes Mac copies older than 7 days **only if** they are NAS-verified. NAS copies are never overwritten or pruned. |

- The NAS job is started through an SSH login to this Mac (`deploy/mac/com.aria.nas-backup.plist`).
  macOS denies shells started by launchd access to network volumes; SSH logins have that access.
  It needs the login key named in the installed plist to stay in `~/.ssh/authorized_keys`.
- A run verified on the NAS gets a `.nas-verified` marker; later runs only re-check file sizes.
- Rotation runs only while `~/aria_vault/backups/postgres_daily/.restore-approved` exists.
  Delete that file to pause all local deletion.
- Any NAS failure (mount, copy, checksum, unmount) exits 1 and keeps every local run.
- Not covered: Git history, `.env`, Docker volumes other than the database.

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
Restore drill: load `aria_warehouse.sql.gz` into a throwaway `pgvector` container with
`--network none`; never restore over production.
