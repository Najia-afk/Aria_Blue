# Skills

A skill is a small package that gives Aria tools: search the web, write a memory, run a test, send a message. Each skill is one folder in `aria_skills/`:

```
aria_skills/<skill>/
├── skill.json    the manifest: its tools, its layer, what it needs
├── __init__.py   the code, a class that extends BaseSkill
└── SKILL.md      the guide Aria reads
```

The folder is the list. All tools with their arguments: [docs/reference/tools.md](docs/reference/tools.md), generated from the manifests.

## Layers

A lower layer never uses a higher one. Only `api_client` talks to the API, and only the API talks to the database.

| Layer | What it holds | Examples |
|---|---|---|
| 0 | Safety | `input_guard` |
| 1 | The way to the API | `api_client` |
| 2 | Basic services | `health`, `litellm`, `session_manager` |
| 3 | Her work | `research`, `moltbook`, `goals`, `agent_manager`, `sandbox` |
| 4 | Planning | `schedule`, `pipeline_skill` |

`python tests/check_architecture.py` checks this.

## When something fails

A skill answers with `SkillResult.ok(...)` or `SkillResult.fail(...)`. A call to the API that fails is tried again after a growing pause. When the API keeps failing, calls to it stop for a while.

## Write one

Follow the one guide: [aria_skills/HOW_TO_ADD_A_SKILL.md](aria_skills/HOW_TO_ADD_A_SKILL.md). What a manifest and a class must contain: [aria_skills/SKILL_STANDARD.md](aria_skills/SKILL_STANDARD.md).
