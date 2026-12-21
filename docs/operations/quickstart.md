# Quick start: from a clone to a running instance

The one procedure that starts Aria on a machine where she does not run yet. `README.md`, `CONTRIBUTING.md`, `DEPLOYMENT.md` and `deploy/README.md` point here and repeat none of it. Every command is given from the repository root.

On a host where the stack already runs, this page does not apply: a change goes in service by service ([deploy.md](deploy.md)), and `make up` refuses to run there.

## Before you start

- Docker with Compose v2, running; `git`, `make` and `bash`.
- Memory, disk, cost and where your data goes: the README, ["What it needs, what it costs, where your data goes"](../../README.md#what-it-needs-what-it-costs-where-your-data-goes).
- A key for a provider enabled by [`aria_models/models.yaml`](../../aria_models/models.yaml): [configuration.md, "API Keys"](configuration.md#api-keys).

## The path

```bash
git clone <repository URL> aria
cd aria
make check-env                          # 1. writes stacks/brain/.env: generated secrets, default ports
"${EDITOR:-nano}" stacks/brain/.env     # 2. set OPEN_ROUTER_KEY to your key
make up                                 # 3. builds the images and starts the services
make ps                                 # 4. every service is running, or healthy
curl -s http://localhost:8000/health    # 5. the API answers
```

6. Open the chat using `ARIA_WEB_PORT` from `stacks/brain/.env` (the default is `5050`): `/chat/` on that host.

Two more commands belong to this path: `make env-init` sets up the settings file in place of step 1, and `make doctor` checks it after step 2, before anything starts. Both, with the other operator commands, are described in `docs/OPERATOR_COMMANDS.md`; upgrading an instance is `UPGRADING.md`.

A new instance says so: the home page shows a set-up checklist and three things to say first, and the Sprint Board says that no goal exists yet. Both go away with the first conversation and the first goal. The checklist's first line is the doctor's verdict once the instance directory is mounted ([UPGRADING.md](../../UPGRADING.md#safe-defaults-and-the-instance-directory-prepared-not-applied)): `python3 scripts/aria_doctor.py check --report instance/doctor_report.json`.

## What each step does

1. `make check-env` runs `scripts/first-run.sh --auto`. It checks that Docker and Compose answer, copies `stacks/brain/.env.example` to `stacks/brain/.env` and writes a generated value for each secret of the stack. It asks nothing, keeps the default ports, and does nothing when the file exists.
2. The key of the model provider is the one value no script can generate.
3. `make up` is `docker compose -f stacks/brain/docker-compose.yml up -d`. The first run builds the images of this repository and downloads the others; allow it time.
4. `make ps` lists the services with their state. `certs-init` runs once and exits: that is expected.
5. `8000` is the default of `ARIA_API_PORT` and `5050` of `ARIA_WEB_PORT`. The other ports: [services.md](services.md).

## What happens next

She starts working on her own. The scheduled jobs of `aria_mind/cron_jobs.yaml` are synced when the API starts, the first work cycle runs 15 minutes after the engine starts, and each cycle spends requests of the daily allowance ([configuration.md, "API Keys"](configuration.md#api-keys)).

## Afterwards

| To | See |
|---|---|
| Give her semantic memory and model-based sentiment: MLX on Apple Silicon, or select optional Ollama models for another host. Until the selected embedding endpoint answers, semantic recall and writes stay unavailable | [host-services.md](host-services.md) |
| Load the identity and working-memory seeds | [configuration.md, "Seeds"](configuration.md#seeds) |
| Back up the database and her memories | [backups-and-restore.md](backups-and-restore.md) |
| Look at logs, health and the database | [runbook.md](runbook.md) |
| Change a running stack | [deploy.md](deploy.md) |
| Stop | `make down` removes the containers and keeps the volumes |

Monitoring and tracing are optional profiles. Start them by name, so that no running service is touched:

```bash
docker compose -f stacks/brain/docker-compose.yml --profile monitoring up -d --no-deps prometheus grafana pgadmin
docker compose -f stacks/brain/docker-compose.yml --profile tracing up -d --no-deps jaeger
```

On Windows, give the commands of this page in WSL; `scripts/first-run.ps1 -Auto` is the PowerShell form of step 1.
