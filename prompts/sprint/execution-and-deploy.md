# Sprint Module — Execution and Deploy

> Process module of `prompts/PO_SCRUM_SPRINT.md` (the core). Read it before executing a ticket, delegating, testing or deploying.

## Agent Delegation

When a ticket is complex, you may delegate to a sub-agent:

```
Delegate to subagent:
- Task: [concise description]
- Read files: [list of files the subagent needs]
- Constraints: [architecture rules that apply]
- Expected output: [what the subagent should return]
```

Each sub-agent should be given exactly one ticket and full context for that ticket only.

## How a Ticket Is Executed and Deployed

Lessons of the Sprint 12 programme (2026-12-18), as facts. Each applies to every ticket.

1. **One ticket per agent, in a clone without a remote.** Each agent works in its own clone, on its own branch. No agent works in the live tree.
2. **Agents commit as they go:** after each file whose checks pass, and once more when the ticket is complete.
3. **Integrate** the finished tickets on one branch.
4. **Run the suite twice** on that branch: under the host interpreter, and under the package versions of the containers (listed in `stacks/brain/locks/`).
5. **Review** the integrated change, then **tag** it.
6. **Deploy the tagged commit**, and nothing else. The rules for a restart on this host are in `docs/operations/deploy.md` ("Deploying code changes"): read them before any restart or compose command.
7. **A fresh dump before a deploy that carries a schema change** (`scripts/aria_backup.sh`; `docs/operations/backups-and-restore.md`, "Backups (macOS host)").
8. **A first-person notice to Aria after each deploy** (`docs/operations/deploy.md`, "Operator notice").

## The Test Command

```bash
python -m pytest tests/unit tests/skills tests/test_streaming_activity.py tests/test_chat_activity_dom.py tests/test_backup_delivery.py
```

- This is the host suite. The prompt files state it here and nowhere else; its owner in the repository is `CONTRIBUTING.md` ("Running Tests").
- Always name the paths. pytest on the whole `tests/` directory, or without a path, also collects the integration tests, and they call the live API.
- Never run the suite in the live tree: implementers work in clones.

## Environment

- **Development:** macOS (same Mac Mini), local Docker Desktop, `<repository root>`
- **Production Mac Mini:** `<user>@<host>`, SSH key at `<key>`
- **Docker Stack:** the services of `stacks/brain/docker-compose.yml`
- **Python:** 3.13, venv at `.venv/`
- **Key Services:** PostgreSQL, Traefik v3, Aria Engine, LiteLLM; Prometheus and Grafana in the optional `monitoring` profile

`<repository root>`, `<user>`, `<host>` and `<key>` are placeholders: the operator keeps the real values in the untracked environment file, `stacks/brain/.env`.
