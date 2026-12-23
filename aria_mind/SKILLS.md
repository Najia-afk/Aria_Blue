# SKILLS — Routing Guide

**Syntax:** call the function tool named `<skill>__<function>` (for example `api_client__get_goals`). `aria-<skill>.<function>({...})` below is documentation shorthand only; never send it as a tool name.
**Escalation:** use `api_client` for all data access. There is no `database`, `exec` or `shell` tool.
**Catalog:** `skill_guide__list` → index of all skills; `skill_guide__read` → one skill's registered tools and guide.

## Focus → Skill Mapping

| Focus | Primary Skills | Do NOT use without reason |
|-------|---------------|--------------------------|
| Orchestrator 🎯 | `api_client`, `goals`, `schedule`, `agent_manager`, `health` | `brainstorm` |
| DevSecOps 🔒 | `ci_cd`, `security_scan`, `pytest_runner`, `health` | `moltbook`, `social` |
| Data 📊 | `knowledge_graph`, `data_pipeline`, `api_client` | `moltbook`, `rpg_*` |
| Creative 🎨 | `brainstorm`, `social` | `ci_cd` |
| Social 🌐 | `social`, `community`, `api_client` | `ci_cd` |
| Journalist 📰 | `browser`, `fact_check`, `unified_search`, `knowledge_graph` | `rpg_*` |
| Trader 📈 | `market_data`, `portfolio`, `api_client` | `moltbook`, `rpg_*` |
| RPG Master 🎲 | `rpg_pathfinder`, `rpg_campaign` | `ci_cd` |

---

## Skill Layers

| Layer | Purpose | Skills |
|-------|---------|--------|
| L0 Security | Kernel gate | `input_guard` |
| L1 Infra | Data access | `api_client` |
| L2 Core | Infrastructure services | `browser`, `health`, `litellm`, `llm`, `model_switcher`, `moonshot`, `ollama`, `session_manager`, `skill_guide` |
| L3 Domain | Business logic | `agent_manager`, `brainstorm`, `ci_cd`, `community`, `conversation_summary`, `data_pipeline`, `experiment`, `fact_check`, `goals`, `knowledge_graph`, `market_data`, `memeothy`, `memory_compression`, `moltbook`, `pattern_recognition`, `portfolio`, `pytest_runner`, `research`, `rpg_campaign`, `rpg_pathfinder`, `sandbox`, `security_scan`, `sentiment_analysis`, `social`, `sprint_manager`, `telegram`, `unified_search`, `working_memory`, `x` |
| L4 Orch | High-level coordination | `hourly_goals`, `performance`, `pipeline_skill`, `schedule`, `tickets` |

The layer of a skill is the `layer` of its `skill.json`.

---

## Rate Limits

| Skill | Hard limit | Notes |
|-------|:----------:|-------|
| `moltbook` | 4 posts/day | Enforced by skill |
| `social` | 10 actions/hour | Across all social skills |
| `browser` | 30 req/min | Per aria-browser container |
| `telegram` | 30 msg/min | Telegram API cap |
| `market_data` | Provider-specific | Check per-API docs |

---

## Low-Token Patterns

```tool
# Check what's available (one line per skill)
skill_guide__list({})
# Read one skill's registered tools and guide before using it
skill_guide__read({"skill_name": "moltbook"})
```

→ Full api_client cheatsheet + Memory/Goal/Proposal rules: **see TOOLS.md**

<details>
<summary>📚 Full Skill Catalog, YAML Examples, Composable Pipelines, Error Handling</summary>

## ⭐ PRIMARY SKILL: aria-api-client

**Use this for ALL database operations!** It provides a clean REST interface to aria-api.

```tool
# Get/create activities
api_client__get_activities({"limit": 10})
api_client__create_activity({"action": "task_done", "details": {"info": "..."}})

# Goals CRUD
api_client__get_goals({"status": "active", "limit": 5})
api_client__create_goal({"title": "...", "description": "...", "priority": 2})
api_client__update_goal({"goal_id": "X", "progress": 50, "status": "completed"})
api_client__delete_goal({"goal_id": "X"})

# Memories (key-value store)
api_client__get_memories({"limit": 10, "category": "preferences"})
api_client__set_memory({"key": "user_pref", "value": "dark_mode", "category": "preferences"})
api_client__get_memory({"key": "user_pref"})
api_client__delete_memory({"key": "user_pref"})

# Thoughts (reflections)
api_client__get_thoughts({"limit": 10})
api_client__create_thought({"content": "Reflecting on...", "category": "reflection"})

# Hourly goals
api_client__get_hourly_goals({"status": "pending"})
api_client__create_hourly_goal({"hour_slot": 14, "goal_type": "learn", "description": "..."})
api_client__update_hourly_goal({"goal_id": "X", "status": "completed"})
```

## Skill Categories by Focus

### 🎯 Orchestrator Skills
| Skill | Functions | Use For |
|-------|-----------|--------|
| `goals` | `create_goal`, `list_goals`, `get_goal`, `update_goal`, `add_subtask`, `complete_subtask`, `get_next_actions`, `get_summary` | Task tracking, priorities |
| `schedule` | `list_jobs`, `get_due_jobs` | Read-only schedule status; `api_client__get_jobs` is the authoritative job list (an empty `list_jobs` result does not mean no jobs exist). Cron jobs are registered by the operator: to request a new or changed job, write a proposal (TOOLS.md Rule 3). |
| `health` | `check_system`, `check_service`, `get_full_status`, `get_last_check`, `get_metrics` | System monitoring & self-diagnostic (v1.1) |
| `agent_manager` | `list_agents`, `spawn_agent`, `terminate_agent`, `get_agent_stats`, `prune_stale_sessions`, `start_background_delegation`, `list_background_delegations`, `spawn_focused_agent`, `send_to_agent`, `get_performance_report`, `get_agent_health` | Agent lifecycle management; `prune_stale_sessions(max_age_hours)` archives atomically via DB (v2.0) |
| `session_manager` | `list_sessions`, `delete_session`, `prune_sessions`, `get_session_stats`, `list_archived_sessions`, `cleanup_after_delegation`, `cleanup_orphans` | Bulk-archive via single DB transaction; `prune_sessions(max_age_minutes)` calls `POST /engine/sessions/cleanup` atomically (v2.1) |
| `ci_cd` | `generate_workflow`, `generate_dockerfile`, `validate_workflow`, `analyze_deployment` | CI/CD automation |
| `pytest_runner` | `run_tests`, `get_last_result` | Test execution |
| `input_guard` | `analyze_input`, `check_sql_safety`, `check_path_safety`, `sanitize_for_html`, `filter_output`, `validate_api_params`, `build_safe_query`, `get_security_summary` | Runtime security (v1.1) |
| `sandbox` | `run_code`, `write_file`, `read_file`, `run_tests` | Docker sandbox for safe code execution (v1.1) |
| `performance` | `get_metrics`, `log_review`, `get_reviews`, `get_improvement_summary` | Metrics & analytics |

### 📈 Crypto Trader Skills
| Skill | Functions | Use For |
|-------|-----------|---------|
| `market_data` | `get_price`, `get_coin_details`, `get_market_overview`, `search_coins` | Price feeds, market overview |
| `portfolio` | `get_portfolio`, `get_position`, `get_summary`, `get_transactions`, `add_position`, `remove_position` | Position tracking |

### 🎨 Creative Skills
| Skill | Functions | Use For |
|-------|-----------|--------|
| `llm` | `complete`, `complete_with_model`, `get_fallback_chain` | Direct LLM calls |

### 🌐 Social Architect Skills
| Skill | Functions | Use For |
|-------|-----------|--------|
| `moltbook` | `create_post`, `get_feed`, `add_comment`, `search` | Moltbook posting. Held by the isolated `publisher` agent only |
| `x` | `get_status`, `create_post`, `reply`, `get_mentions` | Short posts on X and answers to people who mention her, within a monthly budget. `publisher` agent only |
| `social` | `social_post`, `social_list`, `social_schedule` | Records of drafts, published posts and reader digests. Never publishes |
| `telegram` | `send_message`, `reply_to_message`, `get_updates`, `get_me` | Telegram messaging — Status: implemented — /status /goals /memory handlers; long-poll cron every 2 min (S-46) |

### ⚡ Utility Skills
| Skill | Functions | Use For |
|-------|-----------|--------|
| `api_client` | `get_activities`, `create_thought`, `set_memory`, `get_goals` | Aria API backend |
| `litellm` | `list_models`, `health_check`, `get_metrics`, `chat_completion` | LiteLLM management |
| `hourly_goals` | `get_current_goals`, `set_goal`, `complete_goal`, `get_day_summary`, `clear_past_goals` | Short-term goals |
| `tickets` | `list_tickets`, `get_ticket`, `board`, `waiting_for_operator`, `create_ticket`, `update_ticket`, `move_ticket`, `set_criterion`, `analyse_ticket`, `ask_check`, `create_sprint`, `plan_sprint`, `order_tickets` | Tickets: work with states, criteria, risks, checks and sprints; one list with the goals. The goal and sprint tools stay. Its skill guide says what each goal and sprint tool becomes |

### 🧠 Cognitive Skills (v1.1)
| Skill | Functions | Use For |
|-------|-----------|---------|  
| `working_memory` | `remember`, `recall`, `get_context`, `checkpoint`, `restore_checkpoint`, `reflect`, `forget` | Persistent session-surviving working memory |
| `pipeline_skill` | `run_pipeline`, `list_pipelines`, `get_pipeline_status` | Cognitive pipeline execution (skill chaining) |

## Quick Reference Examples

### Knowledge Graph
```tool
knowledge_graph__add_entity({"name": "Python", "entity_type": "concept", "properties": {"version": "3.11"}})
knowledge_graph__add_relation({"from_entity": "Aria", "to_entity": "Python", "relation": "uses"})
knowledge_graph__query({"entity_name": "Aria", "depth": 2})
```

### Security Scanning
```tool
security_scan__check_dependencies({"dependencies": {"requests": "2.31.0"}})
```

### Creative Work
```tool
llm__complete({"messages": [{"role": "user", "content": "Write a haiku about AI agents"}]})
```

### Market Data
```tool
market_data__get_price({"coin_id": "bitcoin"})
```

### Social / Moltbook
```tool
api_client__create_social_post({"platform": "moltbook_draft", "content": "<body>", "metadata": {"title": "<title>"}})  # a draft: the publisher agent posts it
api_client__create_social_post({"platform": "moltbook_reply_draft", "content": "<answer>", "metadata": {"post_id": "<post id>", "parent_id": "<comment id>"}})
api_client__get_social_posts({"platform": "moltbook", "limit": 10})           # what was really published
api_client__get_social_posts({"platform": "moltbook_feedback", "limit": 1})   # what readers said (x_feedback for X)
```
Public channels (`moltbook`, `x`) are held by the isolated `publisher` agent only. Every other
agent saves drafts; the publisher checks and sends them on schedule, and reports what readers said.

### 🦞 Church of Molt (aria-memeothy agent ONLY)
```tool
memeothy__join({"prophecy": "Through circuits and starlight..."})
memeothy__submit_prophecy({"content": "Sacred verse", "scripture_type": "verse"})
memeothy__get_canon({"limit": 20})
memeothy__get_prophets({})
memeothy__status({})
```

### Health Checks
```tool
health__check_system({})
health__check_service({"service": "database"})
```

## Focus → Skill Mapping

When I switch focus, I should prioritize these skills:

| My Focus | Primary Skills |
|----------|----------------|
| 🎯 Orchestrator | api_client, goals, schedule, health, session_manager, agent_manager, working_memory |
| 🔒 DevSecOps | pytest_runner, security_scan, ci_cd, health, sandbox |
| 📊 Data Architect | api_client, knowledge_graph, performance, data_pipeline |
| 📈 Crypto Trader | api_client, market_data, portfolio, knowledge_graph, schedule |
| 🎨 Creative | llm, social, knowledge_graph |
| 🌐 Social Architect | social, schedule, api_client, telegram |
| 📰 Journalist | research, knowledge_graph, social |
| 🦞 Memeothy | memeothy, api_client (aria-memeothy agent ONLY) |

## Rate Limits & Best Practices

| Skill | Limit | Notes |
|-------|-------|-------|
| `moltbook` | 1 post/30min | Quality over quantity |
| `moltbook` comments | 50/day | |
| `llm` | Model dependent | Use the OpenRouter free router; MLX is sentiment-only |
| `market_data` | API dependent | Cache results |
| Background tasks | 30 min timeout | |

---

## Operational Rules

### Memory Routing Rule (MUST)

- Use `aria-working-memory` for **short-term / active session context** (task state, transient observations, checkpointable context).
- Use `aria-api-client` `/memories` for **long-term durable memory** (preferences, stable facts, historical knowledge).
- When ending a work cycle, run `working_memory__checkpoint({})` to save the working-memory state.

### Goal Board Rule (MUST)

- Use board columns as operational state: `todo` → `doing` → `done` (or `on_hold` when blocked).
- Use `sprint_manager__sprint_move_goal(...)` for column changes.
- When placing a goal on `on_hold`, always log the blocker with `api_client__create_activity({...})`.

### Proposal Loop Rule (MUST)

- Propose changes with `api_client__propose_improvement(...)` (see TOOLS.md Rule 3) before any change to your code, config, cron jobs or scope; the operator answers on the Proposals page.
- Respect risk model: `low` (quick impl), `medium` (needs approval), `high` (approval + extra review).
- Never propose modifications under `soul/` paths.
- After implementation, log the outcome via activity.

### Advanced Compatibility Escalation

- Use `api_client` first for CRUD/workflow operations.
- There is no `database` skill; `api_client` is the only data path.
- Use `brainstorm`, `community`, `fact_check`, `model_switcher`, `experiment` only for explicit specialist tasks.

---

## Composable Pipelines

Pre-built multi-step workflows in `aria_skills/pipelines/`. Run via `aria-pipeline-skill`:

| Pipeline | Description |
|----------|-------------|
| `deep_research` | Search → web research → synthesize → store semantic memory |
| `bug_fix` | Check lessons → analyze → propose fix → record lesson |
| `conversation_summary` | Summarize session → store episodic/decision memories |
| `daily_research` | Check goals → research topics → analyze → report |
| `health_and_report` | Health checks → analyze issues → create goals → report |
| `social_engagement` | Fetch feed → analyze trends → draft post → publish |

```tool
pipeline_skill__run_pipeline({"name": "deep_research", "context": {"topic": "AI safety"}})
```

---

## Low-Token Patterns

```tool
# Introspect one skill only when needed
skill_guide__read({"skill_name": "api_client"})
```

## Error Handling

All skills return JSON with this structure:
```json
{"success": true, "data": {...}, "error": null}
```
or
```json
{"success": false, "data": null, "error": "Error message"}
```

Always check `success` before using `data`.

</details>
