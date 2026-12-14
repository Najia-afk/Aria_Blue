# Sprint 11 — Recovery, Persona, Chat Display & Supply Chain
**Sprint:** 11
**Created:** 2026-12-13
**Base commit:** `7267710` (2026-10-18)
**Theme:** Make sure Aria cannot be lost (backups reach the NAS, restore proven), then fix what the two months of unattended running exposed: persona switching that never worked, a search bug that sent Aria chasing a phantom index problem, a consent loophole, end-of-life images, and the chat display.

Tickets with their own file are in [sprint/](sprint/). Tickets marked "board only" were found and fixed during the session and are described below.

---

## Board

| ID | Title | Priority | Pts | Status | Ticket |
|----|-------|----------|-----|--------|--------|
| S-100 | NAS backups: separate local and NAS jobs, verified delivery, 7-day Mac rotation | P0 | 5 | ✅ Done | [E12-S100](sprint/E12-S100-backup.md) |
| S-101 | Persona (focus) switching takes effect | P1 | 8 | ✅ Done | [E12-S101](sprint/E12-S101-persona.md) |
| S-102 | Chat: separate thinking blocks and tool cards, in order | P1 | 5 | ✅ Done | [E12-S102](sprint/E12-S102-chat.md) |
| S-103 | Freeze images by digest, stage upgrades | P1 | 5 | 🟡 Partly done | [E12-S103](sprint/E12-S103-images.md) |
| S-110 | Semantic search returned nothing (response key mismatch) | P0 | 2 | ✅ Done | board only |
| S-111 | Consent gate accepted model-supplied consent | P0 | 1 | ✅ Done | board only |
| S-112 | Schedule skill reported rejected jobs as created | P1 | 1 | ✅ Done | board only |
| S-113 | TLS 1.3 minimum on Traefik | P1 | 1 | ✅ Done | board only |
| S-114 | Agent GET/PATCH 404 after every API restart | P1 | 1 | ✅ Done | board only |
| S-115 | Sprint board did not refresh | P3 | 1 | ✅ Done | board only |
| S-116 | Review and classify Aria's work since `7267710` | P1 | 3 | ✅ Done | [report](sprint/ARIA-WORK-REVIEW-2026-12-13.md) |
| S-117 | Providers rejected tool calls (missing `type`); transcript hygiene | P0 | 3 | ✅ Fixed in code | board only |
| S-104 | Artifact read/list contract and path containment (2,536 failures) | P1 | 5 | ✅ Done | [E12-S104](sprint/E12-S104-artifact-read-contract.md) |
| S-105 | Prompt documents advertised 78 tools that do not exist (618 failures) | P1 | 5 | ✅ Done (safe direction only) | [E12-S105](sprint/E12-S105-advertised-tools-not-registered.md) |
| S-106 | Guardrail blocks counted as skill failures (1,016) | P2 | 3 | ✅ Done | [E12-S106](sprint/E12-S106-guardrail-blocks-counted-as-failures.md) |
| S-107 | `skill_guide` listed names that `read` rejected (198) | P2 | 2 | ✅ Done | [E12-S107](sprint/E12-S107-skill-guide-name-contract.md) |
| S-108 | Bare tool-name resolver (67) | P3 | 2 | ⏸ Held (product review: may be unnecessary after S-105) | [E12-S108](sprint/E12-S108-tool-name-canonicalisation.md) |
| S-109 | `input_guard` crashed on every detection (30) | P1 | 2 | ✅ Done | [E12-S109](sprint/E12-S109-input-guard-crashes-on-detection.md) |
| S-118 | Tool arguments could reach any API route (`../` in ids) | P0 | 1 | ✅ Done | board only |
| S-119 | Artifact writes: one canonical path, operator-controlled files | P1 | 3 | ✅ Done | [E12-S119](sprint/E12-S119-artifact-write-hardening.md) |
| S-120 | `conversation_summary` result not serializable | P1 | 2 | ✅ Done | [E12-S120](sprint/E12-S120-tool-result-serialization.md) |
| S-121 | Work-cycle contract: progress by acceptance criteria | P0 | 5 | ✅ Done, first cycles observed | [E12-S121](sprint/E12-S121-work-cycle-contract.md) |
| S-122 | Goal update verifies a named deliverable exists | P2 | 2 | ✅ Done (opt-in) | [E12-S122](sprint/E12-S122-deliverable-gate.md) |
| S-123 | Prompt documents use real tool names; prompt file cache never refreshed | P1 | 2 | ✅ Done | board only |
| S-124 | Read-only access to her own source | P1 | 5 | ✅ Done | [E12-S124](sprint/E12-S124-source-read-access.md) |
| S-125 | Sandbox could read every container's secrets (security review, HIGH) | P0 | 3 | ✅ Done | board only |
| S-126 | Only the operator can take a goal off hold (security review, LOW) | P1 | 2 | ✅ Done | board only |
| S-127 | Bug review: goal prose rejected by body scanner, pairing per exchange, pool reload | P1 | 2 | ✅ Done | board only |
| S-128 | Governance actions: 19 obsolete goals parked, operator notice to Aria | P1 | 1 | ✅ Done | board only |
| S-129 | Sandbox internet through a filtering egress proxy (2026-12-14) | P1 | 3 | ✅ Done | board only |
| S-130 | Browser may open the dashboard and LAN again (2026-12-14) | P1 | 1 | ✅ Done | board only |
| S-131 | Truncated tool-call arguments broke later turns (2026-12-14) | P1 | 1 | ✅ Done | board only |
| S-132 | Chat layout on phones, light mode (2026-12-14) | P2 | 1 | ✅ Done | board only |
| S-133 | `GOALS.md` / `SECURITY.md` tool names, validated by Najia (2026-12-14) | P2 | 1 | ✅ Done | board only |
| S-134 | Proposals tool restored; review is operator-only (2026-12-14) | P1 | 2 | ✅ Done | board only |
| S-135 | Legacy OpenClaw / clawdbot gateway removed from the host (2026-12-14) | P2 | 1 | ✅ Done | board only |
| S-136 | Host cleanup; unused models archived to the NAS and removed (2026-12-14) | P2 | 2 | ✅ Done | board only |
| S-137 | Agent and prompt model names resolve through `models.yaml` (2026-12-14) | P1 | 2 | ✅ Done | board only |
| S-138 | Moltbook posting restored through an isolated publisher agent (2026-12-14) | P1 | 5 | ✅ Done | board only |
| S-139 | X skill with a monthly budget; account connected, first post sent (2026-12-14) | P2 | 3 | ✅ Done | board only |
| S-140 | Scheduled jobs run as the agent that owns the work; delegation reaches real agents (2026-12-14) | P1 | 5 | ✅ Done | board only |
| S-141 | Local models limited to embeddings and sentiment; `ollama` skill default fixed (2026-12-14) | P2 | 2 | ✅ Done | board only |
| S-142 | Social loop led by the orchestrator: daily brief, knowledge graph of readers, drafts for X (2026-12-14) | P1 | 3 | ✅ Done | board only |

Reviews: tickets S-100 to S-102 were reviewed by an SRE persona and a Product Owner persona before implementation (both held them; the gaps they named were closed, see each ticket's "Review gates"). Tickets S-103 to S-109 were reviewed by a security/reliability persona and a product/Aria-advocate persona: [REVIEW-1](sprint/REVIEW-1-security-reliability.md), [REVIEW-2](sprint/REVIEW-2-product-aria.md). Their required changes were applied when the tickets were implemented. The complete change set then went through a bug review and a security review before deployment; their findings are S-125, S-126 and S-127.

---

## S-100 · NAS backups
**Priority:** P0 · **Points:** 5 · **Status:** ✅ Done

**Problem:** Last NAS run was 2026-09-26. The launchd job exited 0 every night.

**Root cause:** macOS denies shells started by launchd access to network volumes; the script only logged warnings and pruned local runs before the NAS step.

**Fix:** One script, two agents. `com.aria.daily-backup` (03:15) makes a local snapshot only, now including `aria_memories.tar.gz`. `com.aria.nas-backup` (04:00) runs `--nas-only` through an SSH login to this Mac, verifies SHA-256 on the NAS, unmounts, then rotates verified local runs older than 7 days. Failure exits 1 and deletes nothing.

**Verification:** Both agents run through launchd with exit 0; 11 runs verified on the NAS; two restore drills into a network-less pgvector container. `tests/test_backup_delivery.py` covers mount failure, copy failure, corrupt copy, busy unmount, rotation hold and success.

**Not done:** SFTP. The NAS accepts the backup account over SSH but refuses its SFTP subsystem.

## S-101 · Persona switching
**Priority:** P1 · **Points:** 8 · **Status:** ✅ Done

**Root cause:** Four defects, see SOUVENIR. The decisive one: `load_focus_profile()` had no caller, so no prompt ever contained a persona.

**Fix:** `aria_engine/focus_overlay.py` resolves the session agent's enabled profile on every turn and both context builders append it. The skill uses the shared API client and targets `aria`.

**Verification:** Aria's own `focus__list` and `focus__status` calls succeed. On `rpg_npc`, the API log shows `focus=creative` then `focus=rpg_master` on consecutive turns of one session with no restart. `tests/unit/test_persona_switch.py`.

## S-102 · Chat display
**Priority:** P1 · **Points:** 5 · **Status:** ✅ Done

**Fix:** The engine stores `activity_steps` (where each iteration's reasoning ends and which tool call it starts at). The page creates one thinking panel per iteration and places tool cards between them, live and on reload. Old messages without boundaries fall back to grouped display. The answer bubble is replaced whenever the stored answer differs from the last streamed text.

**Verification:** Real page, Chromium: reload and live stream both show graph → thinking → tool → thinking → tool → thinking → answer. `tests/test_streaming_activity.py`, `tests/test_chat_activity_dom.py`. Other browsers not checked.

## S-103 · Images
**Priority:** P1 · **Points:** 5 · **Status:** 🟡 Partly done

**Done:** Six running third-party images pinned to the digest on this host (each pin proven equal to the running image). Traefik 3.1.7 → 3.8.2 and browserless 2.42.0 → 2.66.0 after side-by-side rehearsal, with rollback lines in the compose file. Running app images tagged `aria-rollback/<service>:20261213`; their package versions saved in `stacks/brain/locks/`.

**Compromise check:** No hijacked registry account found for any image. The 2026 LiteLLM compromise affected PyPI 1.82.7 and 1.82.8 only; the pinned image and the `==1.82.0` SDK pin are outside it.

**Open:** LiteLLM proxy 1.81.12 (critical CVEs, not LAN-reachable, one-way schema migration), pgvector 0.8.2, docker-socket-proxy 0.2.0, Python base digests, the four profile images never pulled here, `torproxy:latest`.

## S-110 · Semantic search key mismatch
**Priority:** P0 · **Points:** 2 · **Status:** ✅ Done

**Problem:** Every semantic search by Aria returned zero results; she opened 20 experiment IDs and spent about 660 cycles on index rebuilds and fallbacks.

**Root cause:** `GET /memories/search` returns `{"memories": [...]}` (`src/api/routers/memories.py`), but `aria_skills/unified_search/__init__.py` and `aria_mind/cognition.py` read `results`/`items`. `api_client.search_archived_conversations` called `/memories/archive-search`; the route is `/archive-search`.

**Fix:** Both callers read `memories` first; the client path is corrected. Contract test with the real response shape in `tests/skills/test_unified_search.py`.

**Verification:** Index is fine: `idx_semantic_embedding_hnsw` has 4,008 scans, the planner uses it, no invalid indexes.

## S-111 · Consent gate
**Priority:** P0 · **Points:** 1 · **Status:** ✅ Done

**Problem:** `ToolRegistry._has_explicit_consent()` let a high-impact call through if its arguments contained `consent: true` or four similar keys. The model writes the arguments.

**Fix:** Removed. In enforced mode a high-impact call is always blocked and queued, and the message says only the operator can perform it and not to retry. All 279 gated calls in telemetry had been blocked anyway; nothing that worked changes. Test in `tests/unit/test_tool_contracts.py`.

**Open:** There is still no way for the operator to approve a queued action.

## S-112 · Schedule skill phantom jobs
**Priority:** P1 · **Points:** 1 · **Status:** ✅ Done

`create_job` posted to a route that does not exist, then stored the job in process memory and returned success. It now returns a failure that says the job was not created.

## S-113 · TLS 1.3
**Priority:** P1 · **Points:** 1 · **Status:** ✅ Done

`minVersion: VersionTLS13` in `traefik-dynamic.template.yaml`. Verified on production port 443: TLS 1.2 refused, TLS 1.3 accepted. Certificate is RSA 4096, valid to 2036.

## S-114 · Agent pool empty after restart
**Priority:** P1 · **Points:** 1 · **Status:** ✅ Done

The API's fallback agent pool starts empty; only the list route loaded it. Single-agent `GET`/`PATCH` returned 404 until someone opened the agents page, which also broke focus switching after every restart. All agent routes now load the pool.

## S-115 · Sprint board refresh
**Priority:** P3 · **Points:** 1 · **Status:** ✅ Done

Aria reported it in the check-in. The board reloads every 30 s unless a card is being dragged or a dialog is open. Her other claim ("NULL sprint values") is not supported by the data: no goal has a NULL sprint.

## S-117 · Providers rejected Aria's tool calls (missing `type`)
**Priority:** P0 · **Points:** 3 · **Status:** ✅ Fixed in code, see INDEX for deploy state

**Problem:** Cron jobs show 47–77% failed runs over their lifetime (Work Cycle 11,790 of 17,383), mostly "LLM call failed". The API log shows providers rejecting requests with `No function call found for function call output with call_id ...`, `Tool-call assistant message produced no valid function calls but is followed by tool result messages` and `messages[2]: missing field type`. The fallback model then hits the free tier's 20 requests per minute. It happens inside a fresh session with four messages, so history is not the cause.

**Root cause:** `LLMGateway.complete()` (`aria_engine/llm_gateway.py`) and the streamed path build tool calls as `{"id", "function"}` without `"type": "function"`. The engine sends them back on the next iteration. Lenient providers accept that; strict ones (Meta, Google AI Studio behind OpenRouter) ignore the call and then reject its result. Which provider serves a free model varies per request, hence the intermittent failures.

**Fix:** `complete()` emits `type`, and `_normalize_messages_for_provider()` adds it to every outbound assistant tool call, which also repairs rows already stored. Test in `tests/unit/test_llm_gateway_envelope.py`.

**Also fixed (hygiene, not the cause):** the final assistant row of a turn repeats the tool calls of its intermediate rows, so replayed history carried each call twice, and token-budget eviction could separate a call from its result. `aria_engine/transcript.py::normalize_tool_transcript()` is now the last step of both context builders. `tests/unit/test_tool_transcript.py`. A first deploy of this alone did not stop the rejections (9 in 6 minutes), which is how the real cause was found.

**Verification:** Count of `BadRequestError` in the API log and the cron failure counters over the following days.

## S-104 to S-109 · Skill failures
Each has its own ticket with the as-applied section. In short: the artifact read route now accepts exactly what the list route returns and cannot leave `aria_memories`; 78 advertised-but-unregistered tool names were removed from `TOOLS.md`, `SKILLS.md` and `AGENTS.md` and a test fails if one comes back; guardrail blocks are labelled (`ConsentRequired`, `CapabilityDenied`, `FailureCapExceeded`, `DelegationBlocked`) and counted separately from real failures, with `UnclassifiedToolError` as the fallback; `skill_guide` returns names it accepts; `input_guard` no longer crashes when it detects something. No tool that runs commands or SQL was registered.

## S-118 · Route escape through tool arguments
**Priority:** P0 · **Points:** 1 · **Status:** ✅ Done

**Problem (found by the security review, existed before tonight):** `api_client` interpolates model-written ids into URL paths and httpx collapses `../`. `update_goal(goal_id="../engine/agents/aria", ...)` became `PATCH /engine/agents/aria` (skills, system prompt); `goal_id="../proposals/<id>", status="approved"` approved a proposal recorded as the operator.

**Fix:** `_request_with_retry` refuses any path with a dot segment, also percent-encoded. Verified live: the escape now fails before a request is sent.

## S-119 · Artifact write hardening
One canonical path per file (no more `X/X/` nesting); `memory/HEARTBEAT.md` and root `HEARTBEAT.md` answer 403 to write and delete with a message telling her to write a proposal. Verified live. Her rewritten copy is unchanged and still in force.

## S-121 · Work-cycle contract
**Priority:** P0 · **Points:** 5 · **Status:** ✅ Done

**Problem:** The contract credited 10–15% per file written, so any goal reached 100% in about seven cycles; a consent refusal produced "progress" through proposals; goals were re-created under new IDs.

**Fix:** Progress = criteria met / criteria total, with criteria written in the goal. A goal that needs the operator is parked with one note and never retried or re-created. Stall cap of 3 cycles. No "execute/deploy/register" goals without a tool that does it. Public posts may say deployed, fixed or live only with operator confirmation or cited evidence. Goal selection now names the exact calls: the old text asked for `in_progress` goals, a status no open goal has, so every cycle fell through to "create a goal".

**Verification:** Cycle 1 under the new contract logged `no_progress` instead of claiming credit, but re-created an EXP-055 goal, so the selection step was made explicit. Cycle 2 picked an existing backlog goal, reworded it as a proposal and passed the deliverable check, but completed it on one file without acceptance criteria and used 11 tool calls. Compliance is partial.

## S-123 · Real tool names in prompt documents, prompt cache
**Problem:** Asked to store a note, Aria replied with the text `aria-api-client.set_memory({...})` instead of calling the tool; nothing was stored. `TOOLS.md` and `SKILLS.md` showed 90 examples in that non-callable shorthand. Separately, `PromptAssembler` used one shared timestamp for all cached files, so after the first reload every other document stayed stale until a restart.

**Fix:** All 90 examples now use the registered name (`api_client__set_memory`), and the cache keeps a timestamp per file. In a fresh session she then stored the operator notice with a real tool call. `GOALS.md` still has 21 shorthand examples; it is on the do-not-modify list.

## S-124 · Read-only source access
`api_client__list_source` and `api_client__read_source` over `GET /source/tree` and `/source/file`. Roots: `aria_skills`, `aria_engine`, `aria_agents`, `aria_models`, `aria_mind`, `src/api`. Secrets-shaped names, dotfiles, `aria_memories` copies and anything outside the roots are refused. Verified live: she listed `aria_engine`, read `transcript.py` and quoted its docstring correctly.

## S-125 · Sandbox network isolation
**Priority:** P0 · **Points:** 3 · **Status:** ✅ Done

**Problem (security review, HIGH, existed before tonight):** `aria-sandbox` runs arbitrary Python and was on the `backend` network, where the unauthenticated Docker socket proxy also sat. Container inspect returns each container's environment, including the API key, admin key, database URL and LiteLLM key. From there every guardrail could be bypassed.

**Fix:** The sandbox is only on its internal network; the socket proxy is on a new internal network shared with the API alone; the engine joined the sandbox network. The browser skill refuses internal addresses. On 2026-12-14 the two side effects were relaxed without reopening the hole: see S-129 and S-130.

**Verification (live):** From the sandbox, the socket proxy, database, LiteLLM, browser, web and the internet are unreachable; the API answers 401 without a key. The API still reaches the socket proxy, the engine still reaches the sandbox.

## S-126 · Operator-only resume
`PATCH /goals/{id}` and `/move` refuse to take a goal off hold unless the request carries the admin key, which the dashboard proxy adds and the agent's processes do not hold. Verified live: the agent's client gets 403 for resume and for completing a parked goal; the dashboard resumed and restored a test goal.

## S-127 · Bug review findings
- Goal titles and descriptions are prose; the request body scanner rejected words like "update", "guidance" and `content=`. `/goals` now scans metadata fields only.
- Tool call/result pairing is done per exchange, because some models number call ids from 0 every turn. The duplicated pairing code in both context builders was replaced by `normalize_tool_transcript()`.
- The agent pool is rebuilt aside and swapped, so a concurrent request never sees it half-filled.

## S-128 · Governance actions
19 open goals were parked as operator, each with the reason in its description: 10 built on the search bug (index rebuilds, re-embedding, fallbacks), 9 that need operator-only actions or continue the rejected EXP-055 pipeline. Aria stored an operator notice (`operator_notice_2026-12-13`) summarising what changed.

## S-129 · Sandbox internet through a filtering proxy
**Problem:** S-125 left the sandbox with no internet at all; Najia's brief asked for Docker with internet. Putting the sandbox back on a routed network would let arbitrary code reach the dashboard and Traefik on the host, which add the API key (and, for goal changes, the operator key) to requests.

**Fix:** `sandbox-egress`, a 150-line asyncio proxy (CONNECT and plain HTTP). It resolves the destination, requires every address to be public, connects to the address it checked, and allows ports 80/443. The sandbox stays on the internal network and gets `HTTP(S)_PROXY`.

**Verification (live, from the sandbox):** PyPI 200, `pip download` ok, plain HTTP ok; dashboard, host, NAS, containers, socket proxy and port 22 answer 403; direct sockets blocked. `tests/unit/test_sandbox_egress_proxy.py` (24 cases).

## S-130 · Browser: dashboard and LAN
Public web plus LAN ranges are allowed; container names, loopback, link-local and Docker bridge addresses are refused. `tests/skills/test_browser_addresses.py`.

## S-131 · Truncated tool-call arguments
Three overnight runs failed with `tool_calls[0].function.arguments must be a valid JSON object string`. The model had been cut off mid-call; the stored call was replayed on every later turn. The gateway now wraps such arguments in a valid object before sending.

## S-132 · Chat on phones
Full-width chat below 768 px, model selector kept inside the header, no shadow from the hidden session drawer. Checked at 382 px in light and dark; desktop unchanged.

## S-137 · Model names
`AGENTS.md` set five agents to a paid model with no key and the agent table held seven fallback names missing from `models.yaml`. All agents now name `trinity`, `trinity_backup` or `qwen3.5_mlx`; `tests/unit/test_prompt_docs_registered_tools.py::test_agent_models_exist_in_models_yaml` keeps it so.

## S-138 · Isolated publisher
**Problem:** the posting job ran as an agent without the Moltbook skill, and Moltbook's verification question defeated the skill's parser, so nothing had been visible since March while the database said otherwise.

**Fix:** `isolated: true` in `AGENTS.md` gives an agent exactly its declared skills (`ToolRegistry.build_agent_skill_map`); skills marked `"exclusive": true` (`moltbook`, `x`) are held by isolated agents only. `creator` drafts (`moltbook_draft`, `moltbook_reply_draft`), `publisher` checks, sends and verifies, then writes a digest (`moltbook_feedback`). `POST /social` labels a row `moltbook` or `x` only with a real platform id. `aria_skills/outbound_guard.py` refuses credentials, private addresses and host paths.

**Verification (live):** post `346db215…` verified and in the public feed; only `publisher` holds `moltbook` and `x`; job `social_publish` succeeded in 128 s. Tests: `tests/unit/test_isolated_agent_and_drafts.py`, `tests/skills/test_moltbook.py`.

## S-140 · Orchestrator and specialists
**Problem:** all scheduled jobs ran as `aria`; delegation created `sub-<focus>` sessions holding only core tools; several job texts named tools that did not exist (`security_scan scan_directory`, `api_client__post`, a roundtable command), so the runs reported success without doing the work.

**Fix:** `aria_mind/cron_jobs.yaml` assigns each job to its owning agent and names registered tools only. `aria_skills/agent_manager`: `spawn_focused_agent` maps the focus (or an explicit `agent`) to `devops`, `analyst`, `creator` or `memory`, refuses isolated agents, and sets a `tool_budget` that `ChatEngine._turn_budget` enforces. New tools `security_scan__scan_directory` and `agent_manager__start_roundtable`. Work-cycle step 6 delegates the action.

**Verification:** `tests/unit/test_cron_jobs_agents_hold_their_tools.py` (one case per enabled job), `tests/unit/test_delegated_turn_budget.py`, `tests/skills/test_agent_manager.py`, `tests/skills/test_security_scan.py`; five jobs and one full delegated work cycle run live.

## S-142 · Social loop
`aria_mind/cron_jobs.yaml`: `social_brief` (aria, 17:40 UTC), `social_post` (creator, 18:00), `social_publish` and `social_x` (publisher, 18:20 and 18:45). Draft rows (`moltbook_draft`, `moltbook_reply_draft`, `x_draft`, `x_reply_draft`) become the published records when the platform returns an id (`draft_id` on the publishing tools). X refuses replies to posts that do not mention the account, so there is no tool for joining other threads. Dashboard: budget badge and tabs in `src/web/templates/social.html`. Verified by one full scheduled run on 2026-12-14.

## S-141 · Local models
`TOOLS.md` and `ARIA.md` no longer steer work to local models. `aria_models.loader.get_ollama_model_name` gives the `ollama` skill a model Ollama serves; `OLLAMA_MODEL` is removed from compose and `.env.example`.

## S-139 · X within a budget
`aria_skills/x`: official API v2 with OAuth 2.0 (X disabled OAuth 1.0a for new apps; the first version signed with it and was replaced the same day), one-time authorization by `scripts/x_authorize.py`, automatic token renewal, a monthly ledger released pro rata, links refused unless explicitly allowed and capped at two a week. Connected as @AriaBlue365127 on 2026-12-14; first post `2132528221040037891`. The ledger is stored as text in memory key `x_budget_YYYY-MM`; a save that fails pauses X. `tests/skills/test_x.py`.

---

## Carried to Sprint 12

- Which `HEARTBEAT.md` is authoritative; her rewritten copy is now frozen as it is.
- Operator approval path for queued consent actions (proposals now reach the Proposals page; approving one still triggers nothing by itself).
- LiteLLM upgrade and a full-stack rebuild rehearsal, after raising Docker memory above 2 GiB.
- Remaining image pins from S-103; scheduled recreate of `aria-db`/`litellm` so they run from the pinned reference.
- Security events containing attack text are still rejected by the body scanner (now logged).
- `schedule__list_jobs` always reports zero jobs; sandbox access for `sub-<focus>` agents; S-108.
- Other prompt files that still teach unregistered names: `MEMORY.md`, `HEARTBEAT.md`, `ORCHESTRATION.md`, the `memeothy` cron text.
