# Sprint Module — Context to Read

> Process module of `prompts/PO_SCRUM_SPRINT.md` (the core). Read it at session start.
>
> `<latest>` is the folder of the latest souvenir: the one named in the first row of `aria_souvenirs/INDEX.md`.

## Project Context — Read These First

Before any action, read ALL of these files to build full context. Do not skip any.

### Architecture & Constraints
| File | Purpose |
|------|---------|
| `README.md` | Project overview, stack, deployment topology |
| `STRUCTURE.md` | Directory layout and component map |
| `aria_souvenirs/INDEX.md` | Index of the dated souvenir folders, newest first. Open the "Start here" file of its first row: latest full-project review findings, priority issues and follow-up priorities |
| `CHANGELOG.md` | Version history and recent changes |
| `ARCHITECTURE.md` | Architecture: data flow, skill layers, memory, infrastructure. For the violations, run the `architecture check` command |
| `aria_skills/SKILL_STANDARD.md` | Skill Standard v2 specification |
| `deploy/mac/MLX_SETUP.md` | Local model setup (MLX via LiteLLM) |

### Sprint Plan
| File | Purpose |
|------|---------|
| `aria_souvenirs/<latest>/SPRINT_<n>_BOARD.md` | Master sprint plan — the board of the sprint |
| `aria_souvenirs/<latest>/sprint/E*-S*.md` | Individual sprint tickets |

### Soul & Identity (DO NOT MODIFY)
| File | Purpose |
|------|---------|
| `aria_mind/SOUL.md` | Core identity and values (immutable) |
| `aria_mind/IDENTITY.md` | Personal narrative |
| `aria_mind/GOALS.md` | Current goals and priorities |
| `aria_mind/SECURITY.md` | Security principles |

### Operational
| File | Purpose |
|------|---------|
| `tasks/lessons.md` | Lessons learned — update after every sprint |
| `prompts/agent-workflow.md` | Agent workflow standards |
| `aria_mind/cron_jobs.yaml` | Cron job definitions |

Where `prompts/agent-workflow.md` tells a session to ask Aria in chat, `prompts/sprint/working-with-aria.md` applies instead.
