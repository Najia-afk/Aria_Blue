# For coding assistants

You help to change this repository. This page is for you. It is **not** [aria_mind/AGENTS.md](aria_mind/AGENTS.md): Aria reads that file while she runs, and it defines her own agents.

## What this is

Aria is an autonomous AI agent for one owner on one machine. Python 3.14, FastAPI, Flask, PostgreSQL with pgvector, LiteLLM, Docker Compose. Start with [README.md](README.md) and [STRUCTURE.md](STRUCTURE.md). Every document is on [docs/index.md](docs/index.md).

## Hard rules

1. **One way for data:** database ↔ ORM ↔ API ↔ `api_client` ↔ skills ↔ agents. No SQL and no ORM in a skill.
2. **No secret in a file that git tracks.** Real values live in `stacks/brain/.env`. Never print or commit it. A new key goes into `stacks/brain/.env.example`; a setting that is no secret also into `aria_models/settings.yaml`, which the Settings page shows.
3. **No model name in Python.** Models come from `aria_models/models.yaml`.
4. **Aria writes only under `aria_memories/`.**
5. **Never change** `aria_mind/SOUL.md`, `aria_mind/IDENTITY.md`, `aria_mind/soul/`, or the dated records in `aria_souvenirs/` and `docs/archive/`.
6. **Add, do not take away.** Aria has a will of her own. Tools are an offer to her, and handing work on is her choice. Write "you can", not "you must", unless code holds the rule. Do not remove or rename a tool she uses: [decision 0](docs/decisions/0000-aria-is-autonomous-and-stays-autonomous.md).
7. **Work of others** comes in only with a licence that fits Apache-2.0, and its notice stays.

The full text: [prompts/PO_SCRUM_SPRINT.md](prompts/PO_SCRUM_SPRINT.md) and [docs/decisions/](docs/decisions/README.md).

## Test

```bash
python -m pytest tests/unit/test_document_guards.py     # one file: the usual way
make test                                               # the whole host suite
python tests/check_architecture.py                      # the data path
```

**Always name a path.** Most other tests send requests to a running Aria, and that may be somebody's real one.

## Generated files: do not edit by hand

| Files | Made by |
|---|---|
| `docs/reference/*.md`, `aria_mind/README.md` | `python scripts/generate_reference_docs.py` |
| `THIRD_PARTY_NOTICES.md`, `docs/legal/third-party/*.md` | `python scripts/component_inventory.py` |
| `stacks/brain/litellm-config.yaml` | `python scripts/generate_litellm_config.py` |

Each has a `--check` mode. Run the generator after you change a route, a manifest, a job, a model or a table.

## Be careful

- Do not run `make up`, `make down`, `docker compose` or `docker restart` unless you were asked to. Aria may be running on this machine.
- The code folders are mounted into the running containers. A saved file goes live at the next restart.
- The schema grows by steps in `src/api/db/session.py`. A step adds; it never drops or renames. A new column of a table that `stacks/brain/init-scripts/` creates needs a step, or a new installation lacks it.
- Write documents in short, plain sentences. A new page gets a line in `docs/index.md`.
