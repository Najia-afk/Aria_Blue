# deploy/ — host files

Files for the machine that runs the stack; nothing here starts it. From a clone to a running instance: [the quick start](../docs/operations/quickstart.md). Everything else about running Aria: [`docs/operations/`](../docs/operations/).

`deploy/templates/` holds the portable launchd and systemd units; `deploy/mac/` belongs to the NAS installation.

| Path | What it is |
|---|---|
| `compose-safe-defaults.patch` | The safe defaults of a first run and the instance directory, as a patch of the compose file that is not applied yet: [UPGRADING.md](../UPGRADING.md#safe-defaults-and-the-instance-directory-prepared-not-applied) |
| `mac/MLX_SETUP.md` | [How to run the local MLX model server](mac/MLX_SETUP.md) on an Apple Silicon host |
| `mac/com.aria.mlx-server.plist` | The launchd agent of the MLX server |
| `mac/com.aria.nas-backup.plist` | The launchd agent of the NAS backup: [backups and restore](../docs/operations/backups-and-restore.md) |
| `mac/com.aria.host-stats.plist`, `mac/host-stats-server.py` | The launchd agent and the small server that report host figures to the API |
| `grafana/` | Grafana files of the monitoring profile |
