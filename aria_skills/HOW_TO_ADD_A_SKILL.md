# How to Add a New Skill to Aria

> The one guide for writing a skill. Follow these 3 steps and the system auto-wires everything.
> What a manifest and a skill class must contain is the reference beside it: [SKILL_STANDARD.md](SKILL_STANDARD.md).

---

## Before You Start: Is It a Skill?

Use this decision tree before writing code:

```
Is this capability reusable across multiple agent focuses?
  ├─ YES → Create a skill
  └─ NO
       └─ Does it need its own config, health check, or rate limiting?
            ├─ YES → Create a skill
            └─ NO  → Add it as a helper function in an existing skill
```

**Create a skill when:**
- The feature talks to an external API or service
- It needs independent health monitoring
- Multiple agents or pipelines will call it
- It has its own authentication or rate limits

**Do NOT create a skill when:**
- It is a pure data transform with no side-effects (use a utility module)
- It duplicates an existing skill's responsibility
- It is a one-off script (use `scripts/` instead)
- It has to change the running turn itself, such as the list of tools a request carries. Only the engine can do that: see *Tools of the engine* below.

---

## Step 1: Create the Skill Directory

```bash
cp -r aria_skills/_template aria_skills/my_new_skill
```

You get:
```
aria_skills/my_new_skill/
    __init__.py     # Skill class (edit this)
    skill.json      # Manifest (edit this)
    SKILL.md        # Documentation for Aria to read (edit this)
```

## Step 2: Edit the 3 Files

### skill.json — The Manifest

This is the **only config file** the auto-wiring engine reads. Get this right and everything else follows.

```json
{
  "name": "aria-my-new-skill",
  "version": "1.0.0",
  "description": "Short description of what this skill does.",
  "author": "Your Name",
  "layer": 3,
  "status": "active",
  "dependencies": ["api_client"],
  "focus_affinity": ["data", "devsecops"],
  "tools": [
    {
      "name": "do_thing",
      "description": "What this tool does. When to use it.",
      "input_schema": {
        "type": "object",
        "properties": {
          "param": {
            "type": "string",
            "description": "What this param means"
          }
        },
        "required": ["param"]
      }
    }
  ]
}
```

**Names.** `name` is the canonical name: `aria-` and the directory name in kebab case. A tool's `name` is the name of its Python method; the engine registers it as `<directory>__<name>`, so Aria calls this one as `my_new_skill__do_thing`.

**The description is how a tool is found.** At home Aria carries only the tools she uses; the others she looks for in everyday words, and
`deferred__find_tool` compares them by meaning with the skill's directory name, the tool's name and the first 600 characters of its description. Say what
it does and when to use it in the words somebody would ask with. No word list and no line in a prompt is needed.

**Key fields:**

| Field | What it controls |
|-------|-----------------|
| `layer` | **Who gets it**: 0 = global (must be in allowlist), 1-2 = all agents, 3-4 = affinity-matched only |
| `focus_affinity` | **Which agents**: matches against agent `focus_type`. See table below. |
| `dependencies` | **Auto-included**: if agent gets your skill, dependencies come too |
| `status` | `active`, `stub`, `experimental`, `deprecated` |

**Focus affinity mapping:**

| Agent | focus_type | Matches affinity tags |
|-------|-----------|----------------------|
| aria | orchestrator | `orchestrator` |
| devops | devsecops | `devsecops` |
| analyst | data | `data`, `trader`, `research` |
| creator | social | `social`, `creative`, `journalist` |
| aria_talk | social | `social`, `creative`, `journalist` |
| memory | memory | `memory`, `cognitive` |
| rpg_master | rpg_master | `rpg_master` |

**Example:** `"focus_affinity": ["devsecops"]` → only devops + aria (orchestrator gets L1-L2) get this skill.

### __init__.py — The Skill Class

Follow the template. Key rules:
- Class name: `PascalCase` + `Skill` suffix (e.g. `MyNewSkillSkill`)
- `.name` property must return the directory name (`my_new_skill`)
- Tool methods must match `skill.json` tool names exactly
- Use `@SkillRegistry.register` decorator

### SKILL.md — Documentation for Aria

This file is what Aria reads via `skill_guide__read("my_new_skill")`.

Include:
- **Purpose**: What problem does this solve?
- **Tools**: Name, parameters, return format for each tool
- **Examples**: Input/output examples so Aria knows how to call it
- **Error handling**: Common errors and how to fix them

Use the template in `aria_skills/_template/SKILL.md`.

## Step 3: Restart

```bash
docker restart aria-api
```

That's it. On startup:

1. `ToolRegistry.discover_from_manifests()` scans `aria_skills/*/skill.json` → finds your new skill
2. `build_agent_skill_map()` reads `layer` + `focus_affinity` → computes which agents get it
3. DB is updated with new skill assignments
4. Aria can now call `skill_guide__read("my_new_skill")` to learn how to use it

---

## Layer Reference

| Layer | Name | Who gets it | Examples |
|-------|------|------------|---------|
| 0 | Kernel | All agents (if in allowlist) | `input_guard` |
| 1 | API Client | All agents | `api_client` |
| 2 | Core | All agents | `llm`, `health`, `browser`, `skill_guide` |
| 3 | Domain | Affinity-matched agents | `research`, `market_data`, `ci_cd` |
| 4 | Orchestration | Affinity-matched agents | `schedule`, `pipeline_skill` |

Most new skills are **Layer 3**.

## Safety Limits

- **32 skills max per agent** (the setting `ARIA_MAX_SKILLS_PER_AGENT`) — if exceeded, lower-layer skills are kept, higher are trimmed: within a layer the skill with the most tools falls off first, then by name, so the same skills fall off at every start, and the start log names them
- **L0 allowlist** — only `input_guard` can declare layer 0 (prevents manifest poisoning)
- **Fail-closed** — if an agent has no skills in DB, only L0 tools are available
- **Streaming enforce** — capability is checked both at tool-list time AND at execution time

## Troubleshooting

| Problem | Check |
|---------|-------|
| Skill not discovered | `skill.json` must be valid JSON in `aria_skills/<name>/` |
| Tool not available to agent | Check `layer` and `focus_affinity` in `skill.json` match agent's focus |
| Aria doesn't know how to use it | Create/improve `SKILL.md` with examples |
| Skill removed from agent after restart | `ARIA_SKILL_AUTO_WIRE=false` in env restores manual mode |
| Agent has too many skills (trimmed) | The start log says `Agent … has N skills (cap=32) — trimming: …`. Raise `ARIA_MAX_SKILLS_PER_AGENT` or use `exclude_skills` |

## Environment Variables

| Variable | Default | Effect |
|----------|---------|--------|
| `ARIA_SKILL_AUTO_WIRE` | `true` | Enable/disable auto-wiring. When false, `agents_sync.py` writes skills from AGENTS.md |
| `ARIA_MAX_SKILLS_PER_AGENT` | `32` | The most skills one agent is wired with. It bounds the tool schemas sent with every call; it is not a provider limit. The orchestrator has the most candidates, 29 |

---

## Tools of the engine

A few tools have no folder here: `aria_engine/deferred.py` answers `deferred__find_tool` and its neighbours, because they change the list of the turn
they are called in. To add one:

1. Name it in `deferred.py` beside the others, put it into `OWN`, and give it a schema and an answer there.
2. Describe it, with an example call, in [skill_guide/SKILL.md](skill_guide/SKILL.md): `skill_guide__read` with `deferred` returns that guide.
3. Run `python scripts/generate_reference_docs.py`. `tests/unit/test_deferred_loading.py` fails while the guide or the reference page lacks the tool.

---

## Naming

| Element            | Format                               | Example                   |
|--------------------|--------------------------------------|---------------------------|
| Directory name     | `snake_case`                         | `market_data`             |
| Class name         | PascalCase + `Skill` suffix          | `MarketDataSkill`         |
| `.name` property   | `snake_case` (matches directory)     | `"market_data"`           |
| Canonical name     | `aria-<kebab-case>`                  | `aria-market-data`        |

All four **must** agree. The `canonical_name` property is derived automatically by `BaseSkill`.

## Patterns from Existing Skills

### Pattern A — API Client Usage (Layer 3)

All external HTTP and database access should go through the shared `api_client`:

```python
from aria_skills.api_client import get_api_client

async def initialize(self) -> bool:
    self._api = await get_api_client()
    self._status = SkillStatus.AVAILABLE
    return True
```

### Pattern B — `@logged_method()` Decorator

Automatically logs method calls (duration, success/failure) to the activity log:

```python
from aria_skills.base import logged_method

@logged_method()
async def create_goal(self, title: str) -> SkillResult:
    ...
```

You can pass a custom action name: `@logged_method("goals.create")`.

### Pattern C — Environment Variable Resolution

Use `self._get_env_value(key)` to resolve config values that use the `env:` prefix:

```python
# In the skill's config:  api_key: env:WEATHER_API_KEY
api_key = self._get_env_value("api_key")   # reads os.environ["WEATHER_API_KEY"]
```

### Pattern D — Safe Execution with Retry + Metrics

Wrap unreliable external calls with `self.safe_execute()`:

```python
data = await self.safe_execute(
    self._fetch_data, "fetch_data",
    url, params,
    with_retry=True, max_attempts=3,
)
```

### Pattern E — Graceful Degradation

Return `SkillResult.fail(...)` instead of raising exceptions, so callers always get a predictable response, and log the error first. Reach the API through the public methods of `api_client`: its private `_client` skips the retry and the circuit breaker.

## Anti-Patterns

| Anti-Pattern                    | Why It's Wrong                                | Do This Instead                                |
|---------------------------------|-----------------------------------------------|------------------------------------------------|
| Direct DB/SQL access            | Bypasses Layer 1 gateway                      | Use `api_client` for all data access           |
| Hardcoded URLs                  | Breaks across environments                    | Use config values or `env:` prefix             |
| Returning raw strings           | Callers can't inspect `.success` or `.data`   | Always return `SkillResult`                     |
| Importing higher-layer skills   | Violates layer hierarchy                      | Only import same-layer or lower                |
| Blocking synchronous I/O        | Starves the async event loop                  | Use `httpx.AsyncClient` or `asyncio` wrappers  |
| Swallowing all exceptions       | Hides real errors from monitoring             | Log the error, then return `SkillResult.fail()` |
| Using `SKILL_MAP` dict          | Deprecated pattern                            | Use `@SkillRegistry.register` decorator        |
| Missing `health_check()`        | Skill won't participate in health monitoring  | Always implement — even if it just returns status |
| Giant `__init__` constructors   | Slow startup, hard to test                    | Move setup into `initialize()`                 |

## Tests

Skill tests live in `tests/skills/`, against a mocked API client, and are part of the host suite: [CONTRIBUTING.md, "Running Tests"](../CONTRIBUTING.md#running-tests).

## Checklist Before a Pull Request

- [ ] Directory is `aria_skills/<snake_case_name>/`
- [ ] `skill.json` exists and is valid JSON
- [ ] `skill.json` `name` matches `aria-<kebab-case-name>`
- [ ] `skill.json` `layer` is correct (most new skills → 3)
- [ ] `skill.json` `dependencies` lists only skill directory names
- [ ] `skill.json` `tools` array has one entry per public method
- [ ] `__init__.py` uses `@SkillRegistry.register` decorator
- [ ] Class inherits from `BaseSkill`
- [ ] `.name` property returns directory name (snake_case)
- [ ] `initialize()` is async and returns `bool`
- [ ] `health_check()` is async and returns `SkillStatus`
- [ ] All public methods return `SkillResult`
- [ ] No imports from higher layers
- [ ] No direct DB queries — all data goes through `api_client`
- [ ] No hardcoded URLs — use config or `env:` prefix
- [ ] `@logged_method()` on every public tool method
- [ ] At least one test file with `pytest` + `asyncio`
- [ ] `SKILL.md` tells Aria what each tool does, with an example call
- [ ] No import line was added anywhere: a restart of `aria-api` wires the skill
- [ ] Each tool's description says what it does and when to use it, in the words somebody would ask with
- [ ] `python scripts/generate_reference_docs.py` was run, and `aria_mind/CHANGES.md` tells Aria what is new
- [ ] `ast.parse` succeeds on `__init__.py` (valid Python)
