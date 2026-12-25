# Contributing

Thank you for wanting to help. You do not have to be an expert. A clear report of a problem, a better sentence in a document, or a test on a system we do not have (Linux, Windows with WSL, Ollama) is real help.

- **Something does not work, or you have an idea:** open an [issue](https://github.com/Najia-afk/Aria_Blue/issues).
- **A security problem:** not in public, please. See [SECURITY.md](SECURITY.md).
- **A small change:** send a pull request.
- **A big change:** open an issue first, so that nobody works for nothing. Aria has a direction of her own, and some ideas do not fit: [the decisions](docs/decisions/README.md).

One person looks at everything in their free time. It may take a while. Please be kind: [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

**Licence of your work.** What comes in goes out under the same licence. With a pull request you give your work under [Apache-2.0](LICENSE), and you say that you have the right to do so. There is nothing to sign. Do not bring in code, text or pictures of others without saying where they come from and under which licence. If an AI helped you, that is fine: you are still the one who has read it and answers for it.

## Development Setup

### Prerequisites

| Requirement | Version | Notes |
|-------------|---------|-------|
| **Python** | 3.14+ | Required for all engine and skill code |
| **Docker** with Compose | Latest stable | Only to run Aria herself |
| **Git** | 2.x+ | Version control |

### Quick Start

Getting the files and starting Aria is the [quick start](docs/operations/quickstart.md). The host suite needs no running Aria. For development on your computer:

```bash
# 1. Create virtual environment
python3.14 -m venv .venv
# Windows:
.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

# 2. Install dependencies
python -m pip install -r stacks/brain/locks/aria-dev.txt
python -m pip install --no-deps -e .

# 3. Set PYTHONPATH so aria_engine can resolve the db package
#    (src/api/db is mounted as /db inside Docker but must be added
#    manually for local dev outside Docker. This lets Python find
#    db.models, db.session etc. without a Docker volume mount):
export PYTHONPATH="$PWD/src/api:$PYTHONPATH"

# 4. Run the host suite from the repository root: the command is under "Running Tests" below
```

### Environment Configuration

Keys live in `stacks/brain/.env`. **Never commit `.env` files.** `.env.example` names every variable. Ports, limits and switches are listed in `aria_models/settings.yaml` and changed on the Settings page.

---

## Architecture Rules

The rules a change must keep are the hard constraints of the sprint prompt, [prompts/PO_SCRUM_SPRINT.md](prompts/PO_SCRUM_SPRINT.md) ("Hard Constraints"): six constraints on the data path, secrets, model names, Docker, the writable path and the soul, then the owner's standing rules, each with its dated record in [docs/decisions/](docs/decisions/README.md). `tests/check_architecture.py` checks the data path, and the pre-commit hook (`make hooks`) runs it.

Data flows one way:

```
Skills → api_client → FastAPI → SQLAlchemy ORM → PostgreSQL
```

How the layers are built: [ARCHITECTURE.md](ARCHITECTURE.md). Which skill sits in which layer: the `layer` field of its `skill.json`.

---

## Creating a New Skill

One guide tells how to write a skill: [aria_skills/HOW_TO_ADD_A_SKILL.md](aria_skills/HOW_TO_ADD_A_SKILL.md). What its manifest and its class must contain: [aria_skills/SKILL_STANDARD.md](aria_skills/SKILL_STANDARD.md).

---

## Pull Request Process

### Before Submitting

1. **Run the host suite**: the command is under [Running Tests](#running-tests)
2. **Run architecture validation**: `python tests/check_architecture.py`
3. **Verify no raw SQL**: `grep -rn "text(" aria_skills/ aria_engine/ --include="*.py"` should return nothing unexpected
4. **Update documentation** if you changed APIs, skills, or architecture
5. **Add tests** for any new endpoints or skill functions

### PR Checklist

- [ ] The host suite passes locally ([Running Tests](#running-tests))
- [ ] Architecture rules respected (no cross-layer imports)
- [ ] New skills follow `SKILL_STANDARD.md`
- [ ] Documents updated, and the generated pages made again (`python scripts/generate_reference_docs.py`)
- [ ] No hardcoded model names or secrets
- [ ] Type annotations on all public functions
- [ ] Docstrings on all public classes and methods

Small pull requests are read sooner. Split a change of more than about 500 lines if you can.

---

## Testing Standards

### Test Location

- **Unit tests**: `tests/unit/` — no database, no network
- **Skill tests**: `tests/skills/` — skills against a mocked API client
- **Live API tests**: most files directly under `tests/`, `tests/integration/` and `tests/e2e/` — they send requests to a running API (read "Running Tests" before running one)

### Test Requirements

1. All new endpoints must have corresponding tests
2. All new skill functions must have unit tests
3. Tests must be independent (no shared mutable state)
4. Use `conftest.py` fixtures for common setup (DB sessions, API clients)
5. Tests must pass without a running Docker stack (mocked dependencies)

### Running Tests

This section is the one place that states the test command; other pages point here. The host suite names its paths:

```bash
python -m pytest tests/unit tests/skills tests/test_streaming_activity.py tests/test_chat_activity_dom.py tests/test_backup_delivery.py
```

Never give pytest the whole `tests/` directory, and never run it without a path: `pyproject.toml` sets `testpaths` to that directory. The live API tests listed above send their requests to a running API, and on the machine that runs the stack that is the live instance.

- **One file**: its path, for example `python -m pytest tests/unit/test_document_guards.py`. That test fails when a tracked document or a make recipe offers the whole directory again.
- **Shortcuts**: `make test` runs the host suite; `make test-coverage` runs it with a coverage report.
- **Live tests**: a test that reaches a live instance needs `ARIA_TEST_API_URL`, the address of that instance.
- **CI**: every pull request runs the host suite, the architecture check and the document guards.

---

## Coding Conventions

### Python Style

| Convention | Standard |
|-----------|----------|
| **Formatter** | Follow PEP 8, max line length 120 |
| **Type hints** | Required on all public function signatures |
| **Docstrings** | Required on all public classes and methods |
| **Imports** | stdlib → third-party → local, separated by blank lines |
| **Naming** | `snake_case` for functions/variables, `PascalCase` for classes |
| **Async** | Use `async/await` for all I/O-bound operations |

### Docstring Format

```python
async def create_goal(self, title: str, priority: int = 3) -> SkillResult:
    """
    Create a new goal in the tracking system.

    Args:
        title: Goal title (max 200 chars).
        priority: Priority level 1-5 (1 = highest).

    Returns:
        SkillResult with created goal data on success.
    """
```

### Error Handling

- Skills return `SkillResult.ok(data)` or `SkillResult.fail(error_message)`
- API endpoints raise `HTTPException` with appropriate status codes
- Engine modules use custom exceptions from `aria_engine/exceptions.py`
- Always log errors with structured logging (`logger.error(...)`)

### Commit Messages

```
<type>: <short description>

Types: feat, fix, docs, refactor, test, chore, perf
Examples:
  feat: add unified search skill
  fix: resolve session timeout in heartbeat
  docs: update SKILLS.md layer table
  test: add pattern_recognition unit tests
```

---

## Project Structure Overview

Which directory holds what: [STRUCTURE.md](STRUCTURE.md). Every document, with the question it answers: [docs/index.md](docs/index.md).

---

## Getting Help

- **Architecture questions**: See `ARCHITECTURE.md`
- **Skill development**: See `aria_skills/HOW_TO_ADD_A_SKILL.md` and `aria_skills/SKILL_STANDARD.md`
- **API reference**: See `API.md` and `docs/reference/api.md`
- **Running and deploying**: See `docs/operations/`
- **Decisions and standing rules**: See `docs/decisions/`
- **Model routing**: See `MODELS.md`

---

*Aria Blue ⚡️ — Python 3.14+ · FastAPI · PostgreSQL · Docker*
