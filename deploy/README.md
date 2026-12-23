# deploy/ — host files

Files for the machine that runs the stack; nothing here starts it. From a clone to a running instance: [the quick start](../docs/operations/quickstart.md). Everything else about running Aria: [`docs/operations/`](../docs/operations/).

`deploy/templates/` holds the portable launchd and systemd units; `deploy/mac/` holds the guide for the model server on a Mac, and an example for backups to a network disk.

| Path | What it is |
|---|---|
| `compose-safe-defaults.patch` | The safe defaults of a first run and the instance directory, kept as the patch that brought them into the compose file. Already applied: [UPGRADING.md](../UPGRADING.md#safe-defaults-and-the-instance-directory) |
| `mac/MLX_SETUP.md` | [How to run the local MLX model server](mac/MLX_SETUP.md) on an Apple Silicon host |
| `templates/` | Portable launchd/systemd units rendered with `deploy/templates/render.py`; no account or home path |
| `mac/com.aria.nas-backup.plist` | A placeholder-based NAS launchd example: replace `@...@` values before installation |
| `mac/host-stats-server.py` | The small server that reports host figures to the API |
| `grafana/` | Grafana files of the monitoring profile |
