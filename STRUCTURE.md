# Where things are

Which folder holds what. Every document is on [the map](docs/index.md).

| Path | What it holds |
|---|---|
| `aria_mind/` | Aria's own files: who she is, what each agent is told, the scheduled jobs (`cron_jobs.yaml`). `SOUL.md`, `IDENTITY.md` and `soul/` never change |
| `aria_engine/` | The engine: chat, scheduler, sessions, running tools, the daily allowance, the guards. `tickets/` holds the rules for her work items |
| `aria_skills/` | Her tools, one folder for each skill |
| `aria_agents/` | Loading the agents and letting them work together |
| `aria_models/` | The list of models and setups (`models.yaml`), the optional parts (`modules.yaml`), the settings with their defaults (`settings.yaml`) and the rules for her files (`workspace.yaml`) |
| `src/api/` | The API: `routers/`, the tables in `db/models.py`, the schema steps in `db/session.py` |
| `src/web/` | The dashboard: `app.py`, `templates/`, `static/` |
| `stacks/brain/` | What Docker starts: `docker-compose.yml`, the example settings, the gateway and proxy settings, exact package versions in `locks/` |
| `stacks/sandbox/` | The closed room where she tries code |
| `aria_memories/` | The one place where she writes. Made at the first start; git does not track it |
| `aria_souvenirs/` | Her diary of the project: dated records of past work. They describe their day, not today, and are not edited |
| `docs/` | Documents: `operations/` (run her), `reference/` (generated from the code), `decisions/` (what the owner decided), `legal/`, `archive/` |
| `scripts/` | Commands for the computer she runs on: first start, doctor, backup, export, removal; and the generators |
| `deploy/` | Files for services outside Docker, such as the model server on a Mac |
| `tests/` | `tests/unit` and `tests/skills` need no running system. Most other tests do: [CONTRIBUTING.md](CONTRIBUTING.md#running-tests) |
| `prompts/` | Working instructions for development sessions, and the role-play agents in `rpg/` |
| `tasks/` | `lessons.md`: what earlier sessions learned |
| `articles/`, `images/` | Published texts and pictures |
| `.github/` | The automatic checks, and the forms for issues and pull requests |

**How data moves:** database ↔ ORM ↔ API ↔ `api_client` ↔ skills ↔ agents. A skill holds no SQL. [ARCHITECTURE.md](ARCHITECTURE.md) explains why.
