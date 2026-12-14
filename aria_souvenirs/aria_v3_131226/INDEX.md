# Aria v3 Souvenir — 2026-12-13

## What's Here

### Main Souvenir
- **[SOUVENIR_131226.md](SOUVENIR_131226.md)** — Recovery and hardening after two months unattended: NAS backups that had silently stopped, the missing field behind two-thirds of failed scheduled runs, the search bug behind 660 wasted work cycles, persona switching, guardrail holes, the work-cycle contract, chat display, image freeze.

### Sprint Record
- **[SPRINT_11_BOARD.md](SPRINT_11_BOARD.md)** — Sprint 11: 41 tickets done (14 of them in the follow-up of 2026-12-14), 1 partly done (image freeze), 1 held.

### Tickets, reviews and analysis ([sprint/](sprint/))
- **[ARIA-WORK-REVIEW-2026-12-13.md](sprint/ARIA-WORK-REVIEW-2026-12-13.md)** — What Aria did between 2026-10-18 and 2026-12-13, initiative by initiative, with verdicts and governance findings.
- **[REVIEW-1-security-reliability.md](sprint/REVIEW-1-security-reliability.md)**, **[REVIEW-2-product-aria.md](sprint/REVIEW-2-product-aria.md)** — The two persona reviews of tickets S-103 to S-109.
- **[RECOVERY-2026-12-13.md](sprint/RECOVERY-2026-12-13.md)** — The first hours of the session (backup investigation), kept as written at the time; superseded by SOUVENIR where they differ.
- `E12-S1xx-*.md` — One file per ticket, AA+ format, each with an as-applied section.
- `E12-S105-S107-applied.patch` — Reverse patch for the prompt-document changes.

### Aria's Files (copied for preservation, [aria_files/](aria_files/))
40 files from `aria_memories/`, scanned for credentials, addresses and chat content:
- `bugs/` (7) — her reports that match a real defect
- `analysis/` (7) — self-analysis, including the phantom-progress investigation
- `governance/` (7) — the consent record, gate findings, her rewritten `HEARTBEAT.md`
- `code/` (7), `initiatives/` (5) — proposed code and plans, kept as evidence, not merged
- `research/` (2), `identity/` (5)

### Ticket Summary

| ID | Title | Status |
|----|-------|--------|
| S-100 | NAS backups: separate local and NAS jobs, verified delivery, rotation | ✅ Done |
| S-101 | Persona (focus) switching takes effect | ✅ Done |
| S-102 | Chat: separate thinking blocks and tool cards | ✅ Done |
| S-103 | Freeze images by digest, stage upgrades | 🟡 Partly done |
| S-104 | Artifact read/list contract and path containment | ✅ Done |
| S-105 | Prompt documents advertised tools that do not exist | ✅ Done |
| S-106 | Guardrail blocks counted as skill failures | ✅ Done |
| S-107 | `skill_guide` name contract | ✅ Done |
| S-108 | Bare tool-name resolver | ⏸ Held |
| S-109 | `input_guard` crash on detection | ✅ Done |
| S-110 | Semantic search returned nothing (response key) | ✅ Done |
| S-111 | Consent gate accepted model-supplied consent | ✅ Done |
| S-112 | Schedule skill reported rejected jobs as created | ✅ Done |
| S-113 | TLS 1.3 minimum | ✅ Done |
| S-114 | Agent routes 404 after an API restart | ✅ Done |
| S-115 | Sprint board refresh | ✅ Done |
| S-116 | Review and classify Aria's work | ✅ Done |
| S-117 | Providers rejected tool calls (missing `type`) | ✅ Done |
| S-118 | Tool arguments could reach any API route | ✅ Done |
| S-119 | Artifact write hardening, operator-controlled files | ✅ Done |
| S-120 | Tool result serialization | ✅ Done |
| S-121 | Work-cycle contract | ✅ Done |
| S-122 | Deliverable check on goal updates | ✅ Done |
| S-123 | Real tool names in prompt documents; prompt cache | ✅ Done |
| S-124 | Read-only access to her own source | ✅ Done |
| S-125 | Sandbox and socket-proxy isolation | ✅ Done |
| S-126 | Operator-only resume of on-hold goals | ✅ Done |
| S-127 | Bug-review findings | ✅ Done |
| S-128 | Parked obsolete goals, operator notice | ✅ Done |
| S-129 | Sandbox internet through a filtering egress proxy | ✅ Done |
| S-130 | Browser may open the dashboard and LAN | ✅ Done |
| S-131 | Truncated tool-call arguments | ✅ Done |
| S-132 | Chat layout on phones | ✅ Done |
| S-133 | `GOALS.md` / `SECURITY.md` tool names | ✅ Done |
| S-134 | Proposals tool restored; review is operator-only | ✅ Done |
| S-135 | Legacy OpenClaw / clawdbot gateway removed | ✅ Done |
| S-136 | Host cleanup; unused models archived to the NAS | ✅ Done |
| S-137 | Agent and prompt model names resolve through `models.yaml` | ✅ Done |
| S-138 | Moltbook posting through an isolated publisher agent | ✅ Done |
| S-139 | X skill with a monthly budget; account connected | ✅ Done |
| S-140 | Scheduled jobs run as their owning agent; delegation reaches real agents | ✅ Done |
| S-141 | Local models limited to embeddings and sentiment | ✅ Done |
| S-142 | Social loop led by the orchestrator (brief, readers in the knowledge graph, drafts for X) | ✅ Done |

### Verification at commit time
- Host test suite: 1,045 passed at the first commit, 1,074 after the follow-up, 1,102 after the publisher work, 1,124 after the orchestrator work, 1,127 after the X connection, 1,130 after the social loop (`tests/unit`, `tests/skills`, streaming, chat DOM, backup). Architecture check: 0 errors.
- Production: all ten containers healthy; the checks listed in SOUVENIR were run against the live system.

### Branch
- `main`, on top of `7267710`.

### Files Modified (by area)
- **Backups:** `scripts/aria_backup.sh`, `deploy/mac/com.aria.nas-backup.plist`, `tests/test_backup_delivery.py`
- **Engine:** `aria_engine/llm_gateway.py`, `transcript.py` (new), `focus_overlay.py` (new), `agent_pool.py`, `chat_engine.py`, `streaming.py`, `tool_registry.py`, `prompts.py`
- **API:** `src/api/routers/artifacts.py`, `source.py` (new), `goals.py`, `skills.py`, `engine_agents.py`, `src/api/auth.py`, `main.py`, `security_middleware.py`
- **Skills:** `aria_skills/api_client/`, `focus/`, `schedule/`, `unified_search/`, `skill_guide/`, `input_guard/`, `conversation_summary/`, `browser/`, 28 `SKILL.md` files
- **Mind:** `aria_mind/cron_jobs.yaml`, `TOOLS.md`, `SKILLS.md`, `AGENTS.md`, `cognition.py`
- **Web:** `src/web/app.py`, `templates/engine_chat.html`, `templates/sprint_board.html`
- **Stack:** `stacks/brain/docker-compose.yml`, `traefik-dynamic.template.yaml`, `locks/`
- **Docs:** `DEPLOYMENT.md`, `CHANGELOG.md`, `STRUCTURE.md`, `API.md`, `tasks/lessons.md`
- **Not modified:** `.env`, `aria_mind/soul/`, `SOUL.md`, `IDENTITY.md`. `GOALS.md` and `SECURITY.md` were edited on 2026-12-14 after Najia's validation (tool names only).
