# S-236: The calls she gets wrong: `model` in a delegation works, a wrong status name is answered with the valid ones, a turn cannot open a session of an isolated agent
**Epic:** E13 — Sprint 12 | **Priority:** P1 | **Points:** 3 | **Phase:** 1 (deploy batch 1, no schema change)
**Status:** Implemented in clone `b1-l`, branch `s12/b1-l` (written and built 2026-12-18)

## What this changes for Aria
- **`model` in a delegation works.** `agent_manager__spawn_focused_agent` (and `agent_manager__spawn_agent`) accept `model` when it is a model id of the catalog that supports tool calling and is not of the paid tier: today `trinity` and `trinity_backup` (also written `litellm/<id>`). The delegate's session runs on that model and the answer's `model` field says what ran. Until now every call with `model` failed: 22 of 22 in four days, all with "Unknown or disabled model: trinity".
- **Any other value is refused before anything starts**: the paid model, the embedding model, the local models, a provider's own model name, a name that does not exist. No session is created and no request is sent. The answer says why and lists the ids she can name. The skill's two-minute pause is not started by a refusal; the engine counts it like any failed call of the turn, as it counted the 22.
- **The paid model.** A model named in a delegation becomes the delegate's own model, and the daily spend cap looks at fallbacks only, so naming the paid model would spend money. Whether she may name it is the owner's decision. It is **not** taken in this ticket, and the refusal says so.
- **A status name that is no status.** `api_client__get_goals` and `goals__list_goals` with a name that is not a goal status and matches nothing still answer an empty list, and now also `status_filter`: the name asked, the valid ones, and which names return the same goals. A call with a real status, and any call that returns goals, answers exactly as today. The description of `get_goals.status` names the valid ones.
- **Sessions she cannot open or drive from a turn.** A session of an isolated agent (today `publisher`) or a session without an agent: `agent_manager__spawn_agent` with such an `agent_type` and `agent_manager__send_to_agent` to such a session are refused with a reason that names `aria_mind/AGENTS.md`, without the two-minute pause. Measured by the lead on 2026-12-18 (read-only): in 30 days she opened no such session through her tools; the 9 `publisher` sessions of that period are scheduled jobs. Nothing she uses is taken away.
- **Unchanged:** delegation without `model`; `agent` and `focus`; persistent sessions and follow-ups to her own delegates; roundtables; the transcript read; the goal list with a real status; the publisher's scheduled jobs; the operator's chat. No tool is added or removed: the isolated agent holds the tools it holds today.

Baseline for every line number and BEFORE block: commit `9914278` (branch `s12/b1-l`: batch 1 with S-167). Sources: `reviews/REVIEW-9-workspace-and-endpoints.md` (F2, C1, R9-6), the council seats on S-236, `RESOLUTION.md` B-40 and its correction. Every line below was re-read at the baseline.

## Problem
1. **`model` fails every time.** `spawn_focused_agent` and `spawn_agent` check a named model with `_validate_model` (`aria_skills/agent_manager/__init__.py:80-95`, called at `:166-170` and `:498-502`). It asks `GET /models` with the client of Aria's own API (`:83`). That API has no such route: its model routes are `/models/config`, `/models/available`, `/models/pricing`, `/models/reload` (`src/api/routers/models_config.py:63, 99, 174, 206`) and `/models/db…` (`src/api/routers/models_crud.py:155-255`). The answer is 404; `api_client.get` returns a failed result (`aria_skills/api_client/__init__.py:1457-1463`); a failed result is falsy (`aria_skills/base.py:112-113`); line `:84` returns False. Measured: 22 calls with `model` of 212 in 3.98 days, 22 failures (REVIEW-9 F2). The manifest offers the argument (`aria_skills/agent_manager/skill.json:94`).
2. **Nothing else checks a model name.** The session route stores what it receives (`src/api/routers/engine_chat.py:45, 229` → `aria_engine/chat_engine.py:222`). The gateway sends a name that is no catalog id to the provider library as it is (`aria_engine/llm_gateway.py:171`), and its spend cap filters `candidates[1:]`, the fallbacks, never the session's own model (`:246-276`). The catalog holds one model of tier `paid` (`aria_models/models.yaml:218-226`).
3. **A status name that is no status returns an empty list and says nothing.** `GET /goals` filters on the name as given unless it is one of four names it reads in pairs (`src/api/routers/goals.py:94-103`). `todo`, `backlog`, `doing` and `all` returned nothing in 52 of 52 calls; 188 of 475 `get_goals` calls in four days were empty (REVIEW-9 C1). She has these names from her other list tool: `goals__list_goals` accepts board columns, `archived` and `all` (`aria_skills/goals/skill.json:22-35`, `aria_skills/goals/__init__.py:283-304`), and the description of `get_goals.status` names three statuses (`aria_skills/api_client/skill.json:234`).
4. **Her tools can open and drive a session they should not reach.** `spawn_agent` sends any `agent_type` as the session's agent (`agent_manager/__init__.py:173, 182`) and `send_to_agent` sends a message to any session id (`:710-718`). The session route accepts any agent id, the empty one included (`engine_chat.py:44, 228`). A session without an agent is offered every tool (`aria_engine/chat_engine.py:428-430`, `aria_engine/streaming.py:699-701`), the public-channel skills included; a session of `publisher` holds the publishing tools (`aria_mind/AGENTS.md:194-200`). `spawn_focused_agent` and `start_roundtable` already refuse such a target (`agent_manager/__init__.py:507-510, 644-649`), and `aria_mind/AGENTS.md:18` says "never delegated to". Security review finding; no such call was observed.

## Root Cause
1. `_validate_model` was written for the list that `GET /models/available` serves: it reads `models`, `id` or `model_id`, and `enabled` (`agent_manager/__init__.py:86-89`; `models_config.py:99-172`). Its path is the one an OpenAI-compatible server answers (`aria_skills/litellm/__init__.py:88`), sent to the wrong service. The comment "fail-open" (`:93`) covers an exception only; a 404 is not one here, so the check failed closed for every value. No test passed a `model` to either tool.
2. The session route is not the cause of the 22 failures (the request never reached it), but it is why a check must exist: it is the only place where a model name enters a session, and it has no rule of its own.
3. Goal statuses have no single definition: the six stored names are a local set of the history chart (`goals.py:336`), the pairs a local dict of the list (`:96-101`), and the two list tools accept different names. A filter on a name that is no status is a valid query without rows, so nothing could tell her.
4. Isolation (S-151) is enforced where an agent's prompt, memory and tools are built. Which session a turn may open was left to the skill, and two of its four session tools do not check the target.

## Fix
As built. A replacement is given as BEFORE and AFTER; new code is printed where it carries a decision; docstrings and section comments are in the commit, and the tests of Fix 8 hold the behaviour.

### 1. Which ids: `aria_models/loader.py`, new function after line 498
```python
def get_delegation_models(catalog: dict[str, Any] | None = None) -> dict[str, str | None]:
    catalog = catalog or load_catalog()
    models = catalog.get("models", {}) if catalog else {}
    verdicts: dict[str, str | None] = {}
    for model_id, entry in models.items():
        if not isinstance(entry, dict) or entry.get("tool_calling") is not True:
            verdicts[model_id] = "no_tool_calling"
        elif not entry.get("tier"):
            verdicts[model_id] = "no_tier"
        else:
            verdicts[model_id] = "paid" if str(entry["tier"]).strip().lower() == "paid" else None
    return verdicts
```
`None` means a delegation may name the id. No id is typed: a new catalog entry is judged by its own fields. Today: `trinity` and `trinity_backup` → `None`; `kimi` → `paid`; `qwen3.5_mlx`, `sentiment_tiny`, `embedding` → `no_tool_calling`. `no_tier` cannot occur in a valid catalog (`tier` is required, `models.yaml:7`); such an entry is refused because what it costs is not stated. `paid` is the catalog's tier name (`routing.tier_order`), as in `llm_gateway.py:218`.

### 2. The check: `aria_skills/agent_manager/__init__.py`
**BEFORE** (lines 80-95, `_validate_model`; the decisive lines 83-85)
```python
            result = await self._api.get("/models")
            if not result or not result.data:
                return False
```
**AFTER** (the method is replaced by `MODEL_REFUSALS`, `MODEL_UNKNOWN` and this)
```python
    def _delegation_model(self, model: Any) -> tuple[str | None, str | None]:
        asked = str(model).strip()
        if not asked:
            return None, None
        try:
            from aria_models.loader import get_delegation_models, normalize_model_id

            verdicts = get_delegation_models()
            model_id = normalize_model_id(asked)
        except Exception as exc:
            return None, (
                f"Nothing was started: the model catalog could not be read ({type(exc).__name__}), so "
                f"model {asked[:60]!r} was not accepted. Leave `model` out to use the default model."
            )
        usable = [name for name, why_not in verdicts.items() if why_not is None]
        if model_id in usable:
            return model_id, None
        reason = self.MODEL_REFUSALS.get(verdicts.get(model_id), self.MODEL_UNKNOWN)
        return None, (
            f"Nothing was started: model {asked[:60]!r} {reason}. Model ids a delegation can name: "
            f"{', '.join(usable) or 'none'}. Leave `model` out to use the default model."
        )
```
| Lines | BEFORE | AFTER |
|---|---|---|
| 166-170 in `spawn_agent`, 498-502 in `spawn_focused_agent` (the same five lines) | `# Validate model if specified` · `if model:` · `valid = await self._validate_model(model)` · `if not valid:` · `return SkillResult.fail(f"Unknown or disabled model: {model}")` | `# A named model must be one a delegation may name; refused before anything is sent (S-236)` · `if model:` · `model, refusal = self._delegation_model(model)` · `if refusal:` · `return SkillResult.fail(refusal)` |

- The session is asked for the catalog id, never for the text she wrote: `normalize_model_id` is the loader's own rule for a model name (an alias, a `provider/` prefix), the one the gateway applies to every model. A provider's own name of a model she may name (`openrouter/…`) does not resolve to an id and is refused.
- The reasons: `no_tool_calling` "does not support tool calling, which a delegated task needs"; `paid` "is of the paid tier: named in a delegation it becomes the delegate's own model and spends money, and whether a delegation may name it is the owner's decision, which is not taken yet"; `no_tier` "has no tier in the catalog, so what it costs is not known"; any other name "is not a model id of the catalog (aria_models/models.yaml); a provider's own model name is not accepted". At most 60 characters of her own text are quoted.
- No API call is made, so a refusal costs no request. It is returned before the session request and outside the `try` that opens the skill's circuit. An unreadable catalog refuses a named model (the old comment said fail-open; with money and raw provider names at stake it now fails closed) and leaves a delegation without `model` untouched. The two docstrings say what `model` is.

### 3. One definition of the goal statuses, and the note: `src/api/routers/goals.py`
Inserted before the decorator of `list_goals` (line 86); the dict holds the four entries of lines 97-100, unchanged:
```python
GOAL_STATUSES = ("pending", "active", "completed", "paused", "on_hold", "cancelled")
STATUS_FILTER_GROUPS: dict[str, tuple[str, ...]] = {"active": ("active", "in_progress"), ...}  # as lines 97-100
STATUS_FILTER_NAMES = (*GOAL_STATUSES, *(name for name in STATUS_FILTER_GROUPS if name not in GOAL_STATUSES))

def _status_filter_note(status: str | None, total: int) -> dict | None:
    asked = (status or "").strip().lower()
    if not asked or total or asked in STATUS_FILTER_NAMES:
        return None
    return {
        "asked": asked if re.fullmatch(r"[a-z0-9_-]{1,40}", asked) else None,  # echoed only as a plain word
        "valid": list(STATUS_FILTER_NAMES),
        "read_together": [list(group) for group in sorted(set(STATUS_FILTER_GROUPS.values()))],
        "note": (
            "That name is not a goal status, so no goal matched. Use one of `valid` (the names in one "
            "list of `read_together` return the same goals), or leave status out for goals of every "
            "status. A board column is not a status: the goal board lists goals by column."
        ),
    }
```
| `goals.py` line | BEFORE | AFTER |
|---|---|---|
| 96-102 | the local dict `status_aliases` (the four entries above) and `allowed_statuses = status_aliases.get(normalized, (normalized,))` | `allowed_statuses = STATUS_FILTER_GROUPS.get(normalized, (normalized,))` |
| 112 | `return build_paginated_response(items, total, page, limit)` | `answer = build_paginated_response(items, total, page, limit)`, then `if note := _status_filter_note(status, total):` `answer["status_filter"] = note`, then `return answer` |
| 336 | `all_statuses = {"pending", "active", "completed", "paused", "on_hold", "cancelled"}` | `all_statuses = set(GOAL_STATUSES)` |

The two locals are lifted unchanged, so the filter and the chart do what they did. The note is added only when nothing matched and the name is none of the seven: an answer with goals, and an empty answer for a real status, stay byte for byte what they were (188 of the 475 calls were empty; only the wrong names get the note). The answer stays 200: `goals__list_goals` sends board-column names to this route before it reads the board, and a 400 would send it to its fallback.

### 4. Manifests, the goals skill and the skill document
| File, line | BEFORE | AFTER |
|---|---|---|
| `aria_skills/agent_manager/skill.json` 94 | `"description": "Optional LLM model ID (defaults to system model)"` | `"description": "Optional. A model id of the catalog (aria_models/models.yaml) that supports tool calling and is not of the paid tier; leave it out for the default model. Any other value is refused before anything starts, with the reason and the ids you can name."` |
| same file, 26 | `"description": "Spawn a new agent session with context protocol.",` | the same sentence, then `A session of an isolated agent or without an agent is refused from a turn (aria_mind/AGENTS.md says which agents are isolated).` |
| `aria_skills/api_client/skill.json` 234 | `"description": "Filter by status (pending, in_progress, completed)"` | `"description": "Filter by goal status (pending, active, completed, paused, on_hold, cancelled, in_progress). Leave it out for goals of every status. A board column or 'all' is not a status: when such a name matches nothing, the answer lists the valid names in status_filter"` |
| `aria_skills/goals/__init__.py` 282, 304, 328 | — | `status_note = None` before the branches; in the last branch (the answer is the API list) `status_note = resp.data.get("status_filter") if isinstance(resp.data, dict) else None`; in the answer `**({"status_filter": status_note} if status_note else {})` |

No model id is typed in a manifest: the refusal and the notice carry today's ids. A test keeps the names in the `get_goals` description equal to `STATUS_FILTER_NAMES`. `aria_skills/agent_manager/SKILL.md` gains a section "The `model` argument" and one clause each on `spawn_agent` and `send_to_agent`.

### 5. The refusal on the server: `src/api/deps.py`, appended after line 111 (blank lines between the functions omitted here)
```python
ISOLATED_SESSION_REFUSED = (
    "Refused: a session of an isolated agent, or a session without an agent, is not opened or driven "
    "from an agent's turn; its scheduled jobs and the operator run it. Agents and their `isolated` flag "
    "are declared in aria_mind/AGENTS.md. An agent whose declaration cannot be read counts as isolated."
)
def names_a_turn(request: Request) -> bool:
    from aria_skills.turn_identity import AGENT_HEADER, SESSION_HEADER
    return any((request.headers.get(name) or "").strip() for name in (AGENT_HEADER, SESSION_HEADER))
async def _is_isolated_session(agent_id: str | None, session_id: str | None) -> bool:
    from aria_engine.tool_registry import is_agent_isolated
    async with AsyncSessionLocal() as db:
        if session_id is not None:
            stored, agent_id = await _agent_of_stored_session(db, session_id)
            if not stored:
                return False
        return await is_agent_isolated(db, agent_id)
async def refuse_isolated_session_on_a_turn(
    request: Request | None, *, agent_id: str | None = None, session_id: str | None = None,
) -> None:
    if request is not None and names_a_turn(request) and await _is_isolated_session(agent_id, session_id):
        raise HTTPException(403, ISOLATED_SESSION_REFUSED)
```
`_agent_of_stored_session` selects `EngineChatSession.agent_id` by the session's UUID and answers `(False, None)` for an id that is no UUID or names no stored row. The comment at lines 53-54 names the third reader of the headers.
- **Who is refused.** A request that carries either header of S-220a with a value: `api_client` sends both on every request of a turn, and a tool argument cannot set them. A name that is not a registered agent, or not a session id, still names a turn: the names are used to refuse only (S-220a). The browser's trace header `X-Aria-Session-Id` is not one of the two.
- **Who is not looked at.** The scheduler sends its key only (`aria_engine/scheduler.py:705-708, 769-773, 790-798`); the dashboard proxy drops both names (`src/web/app.py:91-129`). For such a request the function returns at the first test: no query, no new failure.
- **One rule for "isolated".** `is_agent_isolated` (S-151, `aria_engine/tool_registry.py:81-104`): an empty agent id and a failed lookup count as isolated; an agent id without a row is not (it is offered core infrastructure only). A session lookup that fails is the API's ordinary database error: nothing is sent either way.
- **The lookup has a database session of its own**, closed before the route goes on: the message route runs a whole turn, and a request-scoped session would hold a connection for minutes.
- The reason is one line of 293 characters: `api_client` keeps the first 300 of a refusal (`api_client/__init__.py:318`).

### 6. The two routes: `src/api/routers/engine_chat.py`
| Line | BEFORE | AFTER |
|---|---|---|
| 200 | `from deps import metadata_with_starter` | `from deps import metadata_with_starter, refuse_isolated_session_on_a_turn`, a blank line, `await refuse_isolated_session_on_a_turn(request, agent_id=body.agent_id)` |
| after 386 | `engine: ChatEngine = Depends(_get_engine),` (in `send_message`) | adds `request: Request = None,` |
| after 393 | `from aria_engine.exceptions import SessionError, LLMError` | adds `from deps import refuse_isolated_session_on_a_turn`, a blank line, `await refuse_isolated_session_on_a_turn(request, session_id=session_id)` |

Both calls stand before the route's `try`: inside it, `except Exception` would turn the 403 into a 500. Both docstrings gain two lines. `request` has a default as in `create_session` (S-167): two tests call the route function without one.

### 7. Her tools answer the refusal in words: `aria_skills/agent_manager/__init__.py`
```python
    ISOLATED_SESSION_MARK = "aria_mind/AGENTS.md"

    def _isolated_session_refusal(self, result: Any) -> str | None:
        error = getattr(result, "error", None)
        if not isinstance(error, str) or "HTTP 403: " not in error or self.ISOLATED_SESSION_MARK not in error:
            return None
        return (
            f"{error.split('HTTP 403: ', 1)[1]} Agents you can delegate to: "
            f"{', '.join(self.DELEGATE_AGENTS)} (agent_manager__spawn_focused_agent)."
        )
```
| After baseline line | Inserted |
|---|---|
| 182 (`spawn_agent`: `result = await self._api.post("/engine/chat/sessions", data=body)`) | `if refused := self._isolated_session_refusal(result):`, `self._log_usage("spawn_agent", False, error=refused)`, `return SkillResult.fail(f"No session was opened. {refused}")` |
| 718 (`send_to_agent`: the `)` that closes the message request) | the same test on `msg_result`, `self._log_usage("send_to_agent", False, error=refused)`, `return SkillResult.fail(f"The message was not sent. {refused}")` |

In `send_to_agent` the return comes before the `raise` that opens the circuit for two minutes. `spawn_focused_agent` and `start_roundtable` cannot name such a target and are not touched.

### 8. Tests (58 new cases; none needs a database, the network or a model)
| File | Cases | What they hold |
|---|---|---|
| `tests/skills/test_delegation_model.py` (new) | 20 | The verdict on nine made-up entries. In the real catalog: the default model can be named, every paid entry is `paid`, the embedding model is refused, every entry is judged. Each id she may name, written three ways, becomes the session's model in both tools, with no `GET`. Without `model`, or with a blank one, the body has none. Every paid and toolless id of the catalog, a provider's own name of a model she may name, an unknown name and 300 characters are refused by both tools before any request, with the reason, every id she can name, at most 60 of her characters, the circuit closed and none of the engines' blocking markers. The paid refusal names the owner's decision. An unreadable catalog. No model id is typed. |
| `tests/unit/test_goal_status_filter.py` (new) | 17 | Six wrong names: 200, the same five keys plus `status_filter`, the filter applied as before. Every name in `valid` gets no note. Six answers that stay what they were (no status, a real status with no rows, both pairs, an unknown name that matched rows). Text that is not a plain word is not echoed. The chart keeps its six keys. The `get_goals` description names exactly the names the route knows. `goals__list_goals` passes the note on from the API list and not from a board column. |
| `tests/unit/test_turn_cannot_open_isolated_session.py` (new) | 21 | Real routes, real skill and API client; the isolated agents are computed from `aria_mind/AGENTS.md`. Five ways to name a turn × every isolated agent and the empty agent: 403 with the reason on both routes, nothing opened, nothing sent. The same five × every other declared agent and an undeclared delegate: 201 and 200, and the lookup's database session is closed before the engine is called. Four requests that name no turn (none, the key, the browser's trace header, blank names): every agent is opened and driven and **no query is made**. **The real `EngineScheduler._dispatch_to_agent` for each isolated agent against the real routes: session, message, close, key header only, no query.** An unknown session is the engine's 404. A failed agent lookup is 403; a failed session lookup is 500 and nothing is sent. Through the skill on a turn: the whole reason, uncut, the delegates, the circuit closed, no blocking marker; her delegation, follow-up and raw session work; outside a turn the same skill is answered as before. |
| `tests/unit/test_delegate_transcript.py` | 0 | One fixture: the app of these S-167 tests has no agent table, so the lookup of Fix 5 answers "not isolated" there. |

At the baseline all three new files fail. With the refusal of Fix 5 switched off, 8 cases of the third file fail.

### 9. For the deploy notice (S-277 owns the file)
> `agent_manager__spawn_focused_agent` now accepts `model` for a catalog id that supports tool calling and is not paid, today `trinity` and `trinity_backup`; any other value is refused before anything starts, with the reason and these ids.
> `api_client__get_goals` with a name that is not a goal status (`todo`, `backlog`, `doing`, `all`) still returns an empty list, now with `status_filter`, which lists the valid names: pending, active, completed, paused, on_hold, cancelled, in_progress.
> From a turn you cannot open or drive a session of an isolated agent (`publisher`) or a session without an agent: `agent_manager__spawn_agent` and `agent_manager__send_to_agent` answer a refusal that names `aria_mind/AGENTS.md`; you opened none in 30 days, and the publisher's scheduled jobs run as before.

### Not changed, and why
- **The session route keeps taking any `model`**, from a turn too: the scheduler's jobs and the operator's chat choose their model there, the paid one included, and her only way to that route is this skill. A rule on the route would be a second copy; say so if the security seat wants it.
- **Writes of a status** (`create_goal`, `update_goal`) store the name as given: the table held only the six names on 2026-12-18 (REVIEW-8a), and the brain writes `in_progress` (`aria_mind/heartbeat.py:661`). **The job texts and `GOALS.md`** keep their status names (S-152, S-153 own them). **The enum of `goals__list_goals`** stays.
- **`terminate_agent` and `prune_stale_sessions`** end and archive; they neither open nor drive. **The roundtable routes**: the skill's tool admits the four delegates only, and participants hold no tools. **The WebSocket chat** is the operator's; no tool reaches it.
- **No `/models` route is added**: nothing needs one.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | The skill reads the catalog through its loader: no SQL, no ORM, no other skill. The two lookups of the refusal are ORM selects in the API layer; the skill learns of it through `api_client`. |
| 2 | .env for secrets | ❌ | No secret, no setting, no env file. |
| 3 | models.yaml single source of truth | ✅ | The ids are derived from `tool_calling` and `tier`. No model id is typed in Python, in a manifest or in a test. |
| 4 | Docker-first | ✅ | Tests in the host venv and under both production library sets. No compose change. |
| 5 | aria_memories only writable path | ❌ | Nothing is written. |
| 6 | No soul modification | ❌ | No file under `aria_mind/` is edited; `AGENTS.md` is read by a test. |

Decision 0: additive. Two refusals are new and both concern authority over the running system, not her judgment of her work: money (the owner's decision, stated in the answer) and the public channel (decided by the security review, no use of hers is lost). Each has a reason she can read. No schema, no store, no retention rule. Text that reaches a prompt is written by the server; her own text is quoted, at most 60 characters, or as one plain word.

## Dependencies
- **S-220a** (the two headers) and **S-287** (the dashboard proxy drops them) are in the baseline; **S-151** gives `is_agent_isolated`; **S-167** is the baseline of the skill and of both routes.
- **S-216** and **S-284** edited `goals.py` before this ticket; it applies after them. **S-277** carries the three notice lines.
- **S-220** (signed identity): until then the headers can only refuse. **S-221** replaces the status definition with the work-state catalog.
- **The owner's decision** on the paid model: one clause of `get_delegation_models` and one reason text change if it is yes.

## Verification
Run from the root of the clone; the interpreter is the host venv of the live checkout.
```bash
# 1. The new tests and the tests of every edited file.
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest \
  tests/skills/test_delegation_model.py tests/unit/test_goal_status_filter.py tests/unit/test_turn_cannot_open_isolated_session.py \
  tests/skills/test_agent_manager.py tests/unit/test_delegate_transcript.py tests/unit/test_delegated_turn_budget.py \
  tests/unit/test_goal_list_order.py tests/unit/test_goal_hold_gate.py tests/unit/test_goal_write_truth.py tests/skills/test_goals.py \
  tests/unit/test_model_loader.py tests/unit/test_tool_contracts.py tests/unit/test_turn_identity.py \
  tests/unit/test_isolated_agent_gets_no_memory.py tests/unit/test_operator_notice.py -o addopts="" -q -p no:cacheprovider
# EXPECTED last line contains: 328 passed

# 2. The ids a delegation may name, derived from the catalog.
~/aria/.venv/bin/python -c "
from aria_models.loader import get_delegation_models as g
print(sorted(m for m, why in g().items() if why is None), sorted((m, why) for m, why in g().items() if why))"
# EXPECTED: ['trinity', 'trinity_backup'] [('embedding', 'no_tool_calling'), ('kimi', 'paid'), ('qwen3.5_mlx', 'no_tool_calling'), ('sentiment_tiny', 'no_tool_calling')]

# 3. The old check is gone, and the reason fits what api_client keeps.
grep -c '_validate_model\|"/models"' aria_skills/agent_manager/__init__.py
PYTHONPATH=src/api DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -c "
import deps; print(len(deps.ISOLATED_SESSION_REFUSED), 'aria_mind/AGENTS.md' in deps.ISOLATED_SESSION_REFUSED)" 2>/dev/null
# EXPECTED: 0 then 293 True

# 4. The whole host suite, the architecture check, and both production library sets.
DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x ~/aria/.venv/bin/python -m pytest tests/unit tests/skills \
  tests/test_streaming_activity.py tests/test_chat_activity_dom.py tests/test_backup_delivery.py -o addopts="" -q -p no:cacheprovider
# EXPECTED last line contains: 1562 passed, 2 skipped   (baseline 1504 passed, 2 skipped)
~/aria/.venv/bin/python tests/check_architecture.py | tail -3
# EXPECTED: 0 errors, 206 warnings (as at the baseline)
~/.aria_clones/run_suite.sh engine "$PWD" S-236; ~/.aria_clones/run_suite.sh api "$PWD" S-236
# EXPECTED twice: 1516 passed, 6 skipped … / failing ids: 0   (baseline 1458 passed, 6 skipped)

# 5. AFTER THE OWNER'S RESTART (the lead's steps; no HTTP request, no model call).
docker exec aria-api python -c "
from aria_skills.agent_manager import AgentManagerSkill as S
from aria_skills.base import SkillConfig
s = S(SkillConfig(name='agent_manager'))
print(s._delegation_model('trinity'), s._delegation_model('kimi')[1][:44])"
# EXPECTED: ('trinity', None) Nothing was started: model 'kimi' is of the
docker logs aria-engine --since 26h 2>&1 | grep -c "created session .* (agent=publisher)"
# EXPECTED after the next 17:40 UTC chain: 1 or more, and no "HTTP 403" in the same log.
# In skill_invocations, after her first cycles: no new error text "Unknown or disabled model".
```
The implementing agent runs steps 1 to 4. Step 5 is the lead's; the tool names held by the isolated agent are equal before and after (no tool was added: the resolution's isolation check).

## Rollback
`git revert <the commit of this ticket>` in the checkout, then `docker restart aria-api` and `aria-engine` under the deploy rule. Nothing is stored and no schema changes, so there is nothing to undo in the database. After a rollback `model` fails again for every value and the two session tools accept any target again.

## Prompt for Agent
You implement S-236 in the clone you were given (a copy of the repository without a remote). Change code, manifests and tests only. Restart nothing, make no HTTP request, run no model call, write nothing to the database.

**Read first**
- `aria_skills/agent_manager/__init__.py`: `_validate_model` (80-95), `spawn_agent` (143-190), `spawn_focused_agent` (462-630), `send_to_agent` (678-743); `aria_skills/agent_manager/skill.json`.
- `aria_models/loader.py` (`normalize_model_id`, `list_models_with_reasoning`) and `aria_models/models.yaml` (`tool_calling`, `tier`).
- `src/api/routers/engine_chat.py`: `create_session` (184-250), `send_message` (382-430). `src/api/deps.py` (the identity readers). `aria_skills/turn_identity.py`. `aria_engine/tool_registry.py:72-104`.
- `src/api/routers/goals.py`: `list_goals` (87-112), `goal_history` (300-352). `aria_skills/goals/__init__.py:212-345`.
- Tests to model yours on: `tests/unit/test_delegate_transcript.py` (routes with a stand-in engine, the skill over an ASGI transport), `tests/unit/test_goal_list_order.py` (the real model without a database), `tests/unit/test_isolated_agent_gets_no_memory.py` (the scheduler against a scripted API).

**Steps**
1. Fix 1: add `get_delegation_models` to the loader, as printed.
2. Fix 2: replace `_validate_model` and its two call sites. No model id in Python. No API call.
3. Fix 3 and 4: lift the two status definitions in `goals.py`, add the note, change the three manifest lines, pass the note on in `goals__list_goals`, extend `SKILL.md`.
4. Fix 5 and 6: append the block to `deps.py`; call the refusal first in both routes, before their `try`.
5. Fix 7: answer the refusal in `spawn_agent` and `send_to_agent` before the circuit can open.
6. Fix 8: write the three test files and the one fixture. Compute the isolated agents from `aria_mind/AGENTS.md` and every model id from the catalog.
7. Run Verification 1 to 4 and compare with the expected output. Commit with the title `S-236: the model argument of delegation works for the models she may use`.

**Do not** add a `/models` route; change what a request without identity headers receives; hold the refusal's database session while a turn runs; type a model id; edit a file under `aria_mind/`, a job text or the engines. If a BEFORE block does not match, stop and report what the line holds.

**Constraints that apply:** (1) the skill uses the loader and `api_client` only; the lookups are in the API layer. (3) ids are derived from the catalog. (4) tests in the host venv with explicit paths and under both production library sets; never `pytest tests/`; no docker or compose command. (6) nothing under `aria_mind/` is edited. Never read or print `.env`, `stacks/brain/.env` or `stacks/brain/secrets/`.

**Deploy rule (owner's action):** with batch 1, outside 17:30 to 19:00 UTC and with no job running: `docker restart aria-api`, then `aria-engine` with the batch. Then Verification 5. The notice of the batch (S-277) carries the three lines of Fix 9.
