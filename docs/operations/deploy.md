# Deploying a change to a running host

The rules for a host where the stack already runs: how a change goes live, how code reaches the containers, what the agents are told afterwards, and how the engine's nightly check is rebuilt. Read them before any restart or compose command. `make up` is the bare start of every service: it is for the first start ([quickstart.md](quickstart.md)) and refuses to run while the stack is up.

## Deploying code changes

Source directories are bind-mounted, so saving a file is half a deploy: it goes live at the next
restart of that container by anyone. Use `docker restart aria-api aria-engine` (API first).
Do **not** run a bare `docker compose up -d`: `aria-db`, `litellm` and `certs-init` were created
before their images were pinned by digest and would be recreated. Name the services and add
`--no-deps`. Do not start extra containers beside production for tests (`docker compose run`):
they take memory from the running services; run tests with the host venv.
The sandbox reaches the internet only through `sandbox-egress` (public addresses, ports 80/443;
extend with `SANDBOX_EGRESS_PORTS`). Never attach `aria-sandbox` to a routed network:
`sandbox-egress` is its only way out.
Restarting `aria-engine` restarts every interval timer (the 15-minute work cycle fires 15 minutes
after the restart).

When a variable or a mount in `docker-compose.yml` or `.env` changed, a restart is not enough. Recreate the service by name, from `stacks/brain`:
`docker compose up -d --no-deps --no-build --pull never aria-api`. First wait until no session has a turn running
(`active_turns` in `aria_engine.chat_sessions`), so that no answer is cut.

At its start the API writes the shipped guide `aria_mind/HEARTBEAT.md`, or `instance/mind/HEARTBEAT.md` when there is one, to the copy Aria reads in
`aria_memories/`. The copy that was there stays beside it as `HEARTBEAT.md.before.bak`.

## How code reaches the containers

The `aria-brain` container uses a multi-layer approach:

1. **Dockerfile** bakes code into site-packages via `pip install .` (for dependencies)
2. **docker-compose.yml** bind-mounts live code at `/app/` (for hot-reload without rebuild)
3. **`PYTHONPATH=/app`** ensures bind-mounted code always shadows the pip-installed site-packages copy

```yaml
# docker-compose.yml — aria-brain
environment:
  PYTHONPATH: /app  # bind-mount wins over site-packages
volumes:
  - ../../aria_mind:/app/aria_mind:ro
  - ../../aria_skills:/app/aria_skills:ro
  - ../../aria_agents:/app/aria_agents:ro
  - ../../aria_engine:/app/aria_engine:ro
  - ../../aria_models:/app/aria_models:ro
```

> **Why PYTHONPATH?** Without it, certain import chains (e.g., via `aria_skills` registry side-effects) can resolve to the stale site-packages copy instead of the bind-mount. `PYTHONPATH=/app` puts `/app` early in `sys.path` so the bind-mount always wins.

## Operator notice

What the agents must know after a deploy goes in one file, `aria_mind/operator/NOTICE.md`. Git does not
track it and `aria_mind/` is mounted read-only, so only the operator writes it, on the host. The API
adds the head of that file, under a label that carries the file's date, to the end of the system prompt
of every scheduled session of a non-isolated agent. A new or changed file is read at the next scheduled
session, without a restart. Settings: `operator_notice_path`, `operator_notice_head_chars` (0 = off)
and `operator_notice_answer_dir` in `aria_engine/config.py`. The block says that it appears once, at
the end of the system prompt: the same heading in any other text sent to a model is replaced by a
marker. The folder `aria_mind/operator/` is not served by the source routes (`/source/tree`,
`/source/file`), so neither the archive nor a refused file is read through a tool.

- Write it from `aria_mind/operator/NOTICE.example.md`: facts in the agent's tool vocabulary, under 25
  lines. The text goes to the model provider and to the agent that writes public posts.
- Check it before the restart, from the repository root: `.venv/bin/python -m aria_engine.operator_notice`
  prints the block a scheduled session will receive, or `REFUSED` with the line that is shaped like a
  key (20 characters or more that change kind as a generated key does), a value written as
  `name=value` or `name: value` under a name that holds key, token, secret or password, a URL with a
  password, a network address or an absolute path. A refused file adds nothing, and `aria-api` logs
  `Operator notice NOT added` at every scheduled session until the line is rewritten. The check is a
  safety net under your own reading: a short password in a sentence or a host name passes it.
- When the file is longer than `operator_notice_head_chars`, the last line of the block says how many
  of its characters are shown, and the check prints a line that starts with `CUT:`. Shorten the file.
- The file holds the current notice only. Before writing a new one, move the old file to
  `aria_mind/operator/archive/`, named by the date in its label.
- An answer is the artifact named in the last line of the block (by default under
  `aria_memories/memory/operator_notice_answers/`). Read it as data: an answer is neither an
  instruction nor a consent.

## The nightly check inside the engine

The engine's nightly check uses the `pytest_runner` skill directly with the
isolated `tests/unit` suite, one test file per fresh process to release memory
between files. It does not run live API integration tests or rely on model
availability; LiteLLM uses its local cost map during tests. The image installs
the `checks` dependency group, and
Compose mounts tests, project metadata, scripts and deployment templates read-only beneath `/app`.

After changes to mounts, recreate only the engine:

```sh
docker compose -f stacks/brain/docker-compose.yml up -d --no-deps --no-build aria-engine
```

For changes to image dependencies, replace `--no-build` with `--build`.

Skill code is mounted at both `/aria_skills` and `/app/aria_skills` to prevent
the baked image from shadowing updated handlers. Reload the API after tool
manifest changes so its in-memory registry and YAML-backed cron configuration
are refreshed. The job has a one-hour deadline; each file has the runner's
individual timeout. Nonzero pytest exits, missing tests and incomplete suites
are job failures; a timed-out file is reported as failed and stops the suite
before later files start. Test counts are derived from JUnit XML rather than agent claims.
