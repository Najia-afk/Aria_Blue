# skill_guide

Self-documentation reader for Aria's skill system.

## Purpose

Lets Aria **read any skill's SKILL.md** before calling its tools.
This enables self-onboarding: when a new skill is added with a SKILL.md,
Aria can read it on demand to understand usage, parameters, and examples.

## Layer

**Layer 2 — Core** (available to all agents)

## Tools

### skill_guide__read

Read a skill's documentation.

| Parameter    | Type   | Required | Description                                |
|-------------|--------|----------|--------------------------------------------|
| `skill_name` | string | yes      | The `skill_name` returned by `skill_guide__list` (e.g. `sandbox`); `aria-sandbox` is also accepted |

Returns `tools` (the skill's registered tool names — the only names you can call)
and `content` (the guide text).

**When to use:** Before calling tools from an unfamiliar skill, or when
a tool call fails and you need to understand the expected parameters.

### skill_guide__list

List all available skills with their layer, status, and description.
No parameters required.

**When to use:** To discover what capabilities exist, or to find the
right skill name before calling `skill_guide__read`.

## Tools that are not in your list

When a model at home reads you, your list is short, because every token costs time there: a small core, what you
pinned, and what you called with success in the seven days before today. A cloud model is paid by the call and gets
every tool. Nothing is taken from you: the other tools stand by name in `deferred__find_tool`.

These five come from the engine itself. They are there only while your list is short.

| Tool | Arguments | What it does |
|---|---|---|
| `deferred__find_tool` | `query` | Say in your own words, in any language, what you want to do. The best matches come with your next request in the same turn, so you call them right after. Empty: every name |
| `deferred__pin_tool` | `name` | Keep a tool in your list for good |
| `deferred__unpin_tool` | `name` | Take back a pin |
| `deferred__put_away` | `names`, `agent_id` | Shorten a list that grew too long after much exploring. Without names: what was used and how often |
| `deferred__read_reference` | `part` | A part of your mind files that the server moved out of your prompt, when it did |

```yaml
deferred__find_tool({"query": "note ideas for a name and compare them"})   # brings brainstorm__start_session and its neighbours
deferred__pin_tool({"name": "vision__look_at"})
deferred__put_away({})                                                      # look first: what was used, how often
deferred__put_away({"names": "browser, knowledge_graph__query"})            # a whole skill and one tool
deferred__put_away({"names": "browser", "agent_id": "analyst"})             # for an agent of your team
```

When it does not work:

- *You hold no tool named ...*: the answer names the closest ones. Another agent may hold it: `agent_manager__who_can`.
- *None of these was used lately or pinned, or it belongs to the core*: there is nothing to put away under that name.
- `matched_by: words` in a search: the search by meaning is still getting ready after a start, or its model is silent. Use words of the tool's name.

- **You know the name?** Call the tool directly, without a search.
- **Tidying costs one call.** Name whole skills (`browser, health`) and do it in one go. What you call again is back the
  day after, and the core stays. With `agent_id` you tidy the list of an agent of your team, when you lead it.
- **A vote about it** is a roundtable, and that costs several requests: worth it for a large clear-out you doubt, not for a few tools.
- **Handing work on** is often the lighter way: an agent with the right focus carries only what it uses.

## Example Workflow

1. User asks Aria to do something unfamiliar
2. Aria calls `skill_guide__list` to find which skill handles it
3. Aria calls `skill_guide__read(skill_name="the_skill")` to learn usage
4. Aria calls the skill's tools with correct parameters
