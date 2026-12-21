# Deployment and operations

This guide was split on 2026-12-19. How to run, deploy, back up and restore Aria is one folder, [`docs/operations/`](docs/operations/), with one page for each question. This page stays for one sprint as a pointer, for the notes that name it.

| Question | Page |
|---|---|
| How do I start Aria on a machine where she does not run yet? | [docs/operations/quickstart.md](docs/operations/quickstart.md) |
| How does a change reach a running host, and what are the agents told afterwards? | [docs/operations/deploy.md](docs/operations/deploy.md) |
| What is backed up, when, and how is it checked and restored? | [docs/operations/backups-and-restore.md](docs/operations/backups-and-restore.md) |
| Which keys and settings does the stack need, how is the daily allowance shared, how are seeds loaded? | [docs/operations/configuration.md](docs/operations/configuration.md) |
| Which services run, from which images, on which ports? | [docs/operations/services.md](docs/operations/services.md) |
| Which model servers run on the host, how do they start at login, and how are their launchd or systemd units rendered? | [docs/operations/host-services.md](docs/operations/host-services.md) |
| Which command checks health, restarts a service, finds an error, exports an instance or uninstalls it? | [docs/operations/runbook.md](docs/operations/runbook.md) |
| What must be verified before propagating ticket skill access to existing agents? | [docs/operations/ticket-agent-access.md](docs/operations/ticket-agent-access.md) |

How Aria is built is another place: [ARCHITECTURE.md](ARCHITECTURE.md) and [STRUCTURE.md](STRUCTURE.md). What the owner decided: [docs/decisions/](docs/decisions/README.md). Every document: [docs/index.md](docs/index.md).

The parts of the old guide that no page took over are kept as a record: [docs/archive/DEPLOYMENT_2026-12-18.md](docs/archive/DEPLOYMENT_2026-12-18.md).
