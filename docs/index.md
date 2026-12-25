# Documents: the map

One row for every document of the repository, with the question it answers.

- **A page is on this map, or the guard fails.** `tests/unit/test_document_guards.py` checks that every Markdown file is listed here and that every relative link in every document resolves.
- **A fact has one owner, and a page does not copy it.** Models: `aria_models/models.yaml`. Tools: the `skill.json` of each skill. Agents: `aria_mind/AGENTS.md`. Scheduled jobs: `aria_mind/cron_jobs.yaml`. Services, images and ports: `stacks/brain/docker-compose.yml`. Keys and the names of all variables: `stacks/brain/.env.example`. Ports, limits and switches: `aria_models/settings.yaml`. Tables: `src/api/db/models.py`. Routes: `src/api/routers/`. Ticket states, kinds and checks: `aria_engine/tickets/tickets.yaml`. Pages of the dashboard and their menu: the registry `NAVIGATION` in `src/web/app.py`. Focus personas: `aria_mind/soul/focus.py`. Agent roles: `aria_agents/base.py`.
- **A dated document is a record.** It is retired to `docs/archive/` and listed at the end of this page. The souvenir folders (`aria_souvenirs/`) and Aria's own store (`aria_memories/`) are not documents and are not listed.

## Start here

| Document | The question it answers |
|---|---|
| [README.md](../README.md) | What is Aria, what can she do, how do I start, what does she need and cost, where does my data go, and under which licence? |
| [docs/operations/quickstart.md](operations/quickstart.md) | How do I install her, step by step, and what do I do when something goes wrong? Also local models, Telegram, phone, update and removal. |
| [CHANGELOG.md](../CHANGELOG.md) | What changed, and when? |
| [UPGRADING.md](../UPGRADING.md) | What must I do when I move to a newer version? Schema steps, rebuilds and changed variables of each change set. |
| [docs/OPERATOR_COMMANDS.md](OPERATOR_COMMANDS.md) | Which commands does the operator run: doctor, env generator, export, uninstall? |
| [CONTRIBUTING.md](../CONTRIBUTING.md) | How can I help? Set-up for development, tests, pull requests, licence of a contribution. |
| [SECURITY.md](../SECURITY.md) | What are the known limits, and how do I report a security problem? |
| [CODE_OF_CONDUCT.md](../CODE_OF_CONDUCT.md) | How do we treat each other here? |
| [AGENTS.md](../AGENTS.md) | I am a coding assistant: what are the hard rules, and how do I test? Not to be confused with `aria_mind/AGENTS.md`, which defines Aria's own agents. |
| [llms.txt](../llms.txt) | The short overview for language models that read this repository. |
| [.github/PULL_REQUEST_TEMPLATE.md](../.github/PULL_REQUEST_TEMPLATE.md) | What does a pull request say? |

## Running it

How to run, deploy, back up and restore: one folder, `docs/operations/`.

| Document | The question it answers |
|---|---|
| [docs/operations/deploy.md](operations/deploy.md) | How does a change reach a running host, and what are the agents told afterwards? |
| [docs/operations/backups-and-restore.md](operations/backups-and-restore.md) | What is backed up, when, and how is it checked and restored? |
| [docs/operations/configuration.md](operations/configuration.md) | Which keys and settings does the stack need, how is the daily allowance shared, how are seeds loaded? |
| [docs/copilot.md](copilot.md) | What does it look like when Claude or Copilot hands work to Aria, and what is it good for? With pictures. |
| [docs/operations/editor.md](operations/editor.md) | How do I use Aria from VS Code, Continue or another editor, as a chat model or as an MCP server, and how could a full agent mode be built? |
| [docs/operations/pictures.md](operations/pictures.md) | How can she look at a picture and make one, what does it cost, and which model draws on which machine? |
| [docs/operations/services.md](operations/services.md) | Which services run, from which images, on which ports? |
| [docs/operations/host-services.md](operations/host-services.md) | Which model servers run on the host, how do they start at login, and how are their launchd or systemd units rendered? |
| [docs/operations/runbook.md](operations/runbook.md) | Which command checks health, restarts a service, finds an error, exports an instance or uninstalls it? |
| [DEPLOYMENT.md](../DEPLOYMENT.md) | Where did the deployment guide go? A pointer to the pages above. |
| [deploy/README.md](../deploy/README.md) | Which host files are in the `deploy/` folder? |
| [deploy/mac/MLX_SETUP.md](../deploy/mac/MLX_SETUP.md) | How do I run the local MLX model server on an Apple Silicon host? |
| [stacks/brain/ENV.md](../stacks/brain/ENV.md) | What does each environment variable of the stack mean? |
| [stacks/sandbox/README.md](../stacks/sandbox/README.md) | What is the code sandbox container? |

## How it is built

| Document | The question it answers |
|---|---|
| [ARCHITECTURE.md](../ARCHITECTURE.md) | How does Aria think, and how do the parts fit: layers, data path, memory, safety? |
| [STRUCTURE.md](../STRUCTURE.md) | Which directory holds what? |
| [API.md](../API.md) | How are the REST API, GraphQL and the dashboard organised, and which page is in which menu? |
| [src/api/db/MODELS.md](../src/api/db/MODELS.md) | What did the ORM models hold in February 2026? Superseded on 19 December 2026 by [docs/reference/data-model.md](reference/data-model.md). |
| [MODELS.md](../MODELS.md) | How are models chosen and routed? |
| [aria_models/README.md](../aria_models/README.md) | How does code load the model catalog? |
| [docs/RPG_SYSTEM.md](RPG_SYSTEM.md) | How does the role-play engine work? |
| [docs/external-actor-contract.md](external-actor-contract.md) | How do independently authenticated peers discover scoped tasks, exchange/replay events, request Aria explicitly and retain attributable records without gaining operator authority? |

## Reference, generated

Written by `scripts/generate_reference_docs.py` from the owners named at the top of this page, never by hand. After a change to a route, a manifest, a job, the catalog or a model, run the script; `python scripts/generate_reference_docs.py --check` fails when a page is out of date, and `tests/unit/test_reference_docs.py` runs that check.

| Document | The question it answers |
|---|---|
| [docs/reference/api.md](reference/api.md) | Which routes does the API serve, from which file, behind which key? |
| [docs/reference/tools.md](reference/tools.md) | Which tools does each skill declare, with which arguments, in which layer? |
| [docs/reference/jobs.md](reference/jobs.md) | Which jobs are scheduled, when, for which agent, on whose share of the daily requests? |
| [docs/reference/models.md](reference/models.md) | Which models does the catalog hold, in which tier, for which tasks, called where? |
| [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) | Which third-party packages, images, models and front-end libraries is the stack made of, in which version, under which licence, and which licences are still to confirm? Written by `scripts/component_inventory.py`, checked by its `--check` mode. |
| [docs/legal/third-party/policy.md](legal/third-party/policy.md) | Which licence policy applies, and which exceptions or confirmations remain? |
| [docs/legal/third-party/python-packages.md](legal/third-party/python-packages.md) | Which Python packages are used, by which image, at which version and licence? |
| [docs/legal/third-party/images.md](legal/third-party/images.md) | Which container images are used, with which tags or digests and licence state? |
| [docs/legal/third-party/models.md](legal/third-party/models.md) | Which local and hosted models are declared in the catalog? |
| [docs/legal/third-party/front-end.md](legal/third-party/front-end.md) | Which vendored or remote front-end libraries are used? |
| [docs/legal/vendored-licences.md](legal/vendored-licences.md) | What are the full licence texts of the JavaScript libraries kept in this repository? |
| [docs/reference/data-model.md](reference/data-model.md) | Which tables exist, with which columns and keys, which code writes each, and what removes its rows? |

## Decisions

What the owner decided, written down once.

| Document | The question it answers |
|---|---|
| [docs/decisions/README.md](decisions/README.md) | Which decisions are on record, and how is a new one written? |
| [docs/decisions/0000-aria-is-autonomous-and-stays-autonomous.md](decisions/0000-aria-is-autonomous-and-stays-autonomous.md) | May a change take something from Aria, or overrule her? |
| [docs/decisions/0007-open-source-and-free-commercial-use-possible.md](decisions/0007-open-source-and-free-commercial-use-possible.md) | Which licence may a dependency, an image, a model or a tool have? |
| [docs/decisions/0008-modular-one-source-of-truth-nothing-hardcoded.md](decisions/0008-modular-one-source-of-truth-nothing-hardcoded.md) | Where does a fact live, and may it be typed twice? |
| [docs/decisions/0009-every-store-states-its-retention-and-clean-up.md](decisions/0009-every-store-states-its-retention-and-clean-up.md) | What must a ticket that adds a store say? |
| [docs/decisions/0010-every-model-call-goes-through-the-litellm-proxy.md](decisions/0010-every-model-call-goes-through-the-litellm-proxy.md) | May code call a model provider directly? |
| [docs/decisions/0011-aria-is-published-under-apache-2-0.md](decisions/0011-aria-is-published-under-apache-2-0.md) | Under which licence is Aria published, and under which does a contribution come in? |

## Skills

| Document | The question it answers |
|---|---|
| [SKILLS.md](../SKILLS.md) | What is a skill, what are the five layers, how does a skill heal itself? |
| [aria_skills/HOW_TO_ADD_A_SKILL.md](../aria_skills/HOW_TO_ADD_A_SKILL.md) | How do I write a skill? The one guide. |
| [aria_skills/SKILL_CREATION_GUIDE.md](../aria_skills/SKILL_CREATION_GUIDE.md) | Where did the tutorial go? A pointer to the guide above. |
| [aria_skills/SKILL_STANDARD.md](../aria_skills/SKILL_STANDARD.md) | What must a skill manifest and a skill class contain? |
| [aria_skills/SKILL_AUTO_WIRING_SPEC.md](../aria_skills/SKILL_AUTO_WIRING_SPEC.md) | How was auto-wiring specified and built? A record of 2026-03-12, kept where Aria can read it. |
| `aria_skills/<skill>/SKILL.md` | One per skill: what do its tools do? Served to Aria by `skill_guide__read`; read by path, never moved. |

## Aria's own files

Run-time input, not documentation: what the agents are told. They change only under their own tickets.

| Document | The question it answers |
|---|---|
| `aria_mind/*.md` | What is each agent told about identity, tools, goals, security, memory and the heartbeat? `aria_mind/AGENTS.md` declares which agent loads which file. `SOUL.md`, `IDENTITY.md` and `aria_mind/soul/` never change. |
| [aria_mind/README.md](../aria_mind/README.md) | Which mind file is in which agent's system prompt, and how much does each agent carry on every turn? Generated, like the reference pages. |
| [aria_mind/CHANGES.md](../aria_mind/CHANGES.md) | What did each deploy change for Aria? Written for her. |
| [aria_mind/operator/NOTICE.example.md](../aria_mind/operator/NOTICE.example.md) | How does the operator write the notice the agents read after a deploy? |
| `stacks/brain/identity_seed.default/*.md` | Which identity files are copied into her memory on a new instance? |

## Session prompts

For development sessions with a coding assistant, not for Aria.

| Document | The question it answers |
|---|---|
| [prompts/PO_SCRUM_SPRINT.md](../prompts/PO_SCRUM_SPRINT.md) | How does a sprint session work: roles, hard constraints, commands? |
| [prompts/sprint/context.md](../prompts/sprint/context.md) | What does a session read first? |
| [prompts/sprint/ticket-format.md](../prompts/sprint/ticket-format.md) | How is a ticket written? |
| [prompts/sprint/execution-and-deploy.md](../prompts/sprint/execution-and-deploy.md) | How is a ticket executed, tested and deployed? |
| [prompts/sprint/ceremonies.md](../prompts/sprint/ceremonies.md) | How do planning, standup, review and retrospective run? |
| [prompts/sprint/working-with-aria.md](../prompts/sprint/working-with-aria.md) | When may a session ask Aria, and what does it read instead? |
| [prompts/agent-workflow.md](../prompts/agent-workflow.md) | How does a session plan, verify and record lessons? |
| [tasks/lessons.md](../tasks/lessons.md) | What did earlier sessions learn? Grouped by theme. |
| `prompts/rpg/*.md` | What is each role-play agent told? |

## Published texts

They tell of their date. The `.html` files in `articles/` are web pages: open them in a browser.

| Document | The question it answers |
|---|---|
| [articles/article_llm_self_awareness_experiment.md](../articles/article_llm_self_awareness_experiment.md) | What did the self-awareness experiment show? |
| [articles/linkedin_article_llm_self_awareness.md](../articles/linkedin_article_llm_self_awareness.md) | The short version of that article. |

## Archive

Records. Nothing here is maintained; each says so in its first line and points back to this page.

| Record | What it was | Where the question is answered now |
|---|---|---|
| [docs/archive/AUDIT_REPORT.md](archive/AUDIT_REPORT.md) | The audit of the site and the API at v1.1 | [CHANGELOG.md](../CHANGELOG.md) |
| [docs/archive/PRODUCTION_REVIEW_2026-10-18.md](archive/PRODUCTION_REVIEW_2026-10-18.md) | The review of the running system on 2026-10-18, with its deployment addendum | [CHANGELOG.md](../CHANGELOG.md) |
| [docs/archive/RELEASE_NOTES_golden-v3.md](archive/RELEASE_NOTES_golden-v3.md) | The notes of the release of 2026-02-28 | [CHANGELOG.md](../CHANGELOG.md) |
| [docs/archive/benchmarks.md](archive/benchmarks.md) | Engine benchmarks of 2026-02-19, with their data in `benchmarks.json` | no later measurement |
| [docs/archive/STREAMING_TOOL_PIPELINE_PROJECT.md](archive/STREAMING_TOOL_PIPELINE_PROJECT.md) | The plan of the streaming and tool pipeline review, March 2026 | [ARCHITECTURE.md](../ARCHITECTURE.md) |
| [docs/archive/MODEL_CENTRALISATION_SPRINT.md](archive/MODEL_CENTRALISATION_SPRINT.md) | The sprint prompt that moved every model name into the catalog | [MODELS.md](../MODELS.md) |
| [docs/archive/P0_SANDBOX_AND_SKILL_LOADING_AUDIT.md](archive/P0_SANDBOX_AND_SKILL_LOADING_AUDIT.md) | The audit of the sandbox and of skill loading, 2026-03-12 | [aria_skills/HOW_TO_ADD_A_SKILL.md](../aria_skills/HOW_TO_ADD_A_SKILL.md) |
| [docs/archive/ARIA_COMPLETE_REFERENCE.md](archive/ARIA_COMPLETE_REFERENCE.md) | A development reference of February 2026 | this page |
| [docs/archive/SKILL_CREATION_GUIDE.md](archive/SKILL_CREATION_GUIDE.md) | The skill tutorial written before auto-wiring | [aria_skills/HOW_TO_ADD_A_SKILL.md](../aria_skills/HOW_TO_ADD_A_SKILL.md) |
| [docs/archive/DEPLOYMENT_2026-12-18.md](archive/DEPLOYMENT_2026-12-18.md) | The parts of the deployment guide that no page took over: the deploy to a remote host, the variable tables, the script runner, the checklists | [docs/operations/deploy.md](operations/deploy.md) |
| [docs/archive/STRUCTURE_2026-02-24.md](archive/STRUCTURE_2026-02-24.md) | The full directory tree with counts and module lists, last checked against the files on 2026-02-24 | [STRUCTURE.md](../STRUCTURE.md) |
| [docs/archive/API_ENDPOINT_INVENTORY.md](archive/API_ENDPOINT_INVENTORY.md) | The API routes of 26 February 2026 | [docs/reference/api.md](reference/api.md) |
| [docs/archive/ANALYSIS_SYSTEM.md](archive/ANALYSIS_SYSTEM.md) | Sentiment, patterns and memory compression as they worked in February 2026 | [docs/reference/tools.md](reference/tools.md) |
| [docs/archive/ticket-agent-access.md](archive/ticket-agent-access.md) | The plan of one operation on the maintainer's system, December 2026 | no longer needed |

`docs/archive/system_prompt.txt` is a prompt of February 2026 that nothing reads.
