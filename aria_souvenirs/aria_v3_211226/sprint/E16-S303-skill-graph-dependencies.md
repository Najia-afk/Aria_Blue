# E16-S303: Restore declared skill dependency paths
**Epic:** E16 — Data and graph fidelity | **Priority:** P1 | **Points:** 3 | **Phase:** 1
**Status:** Implemented and service-free regression verified in isolation; not deployed.

## Implementation evidence

The two-pass repair and regression are applied. The unit suite intentionally
stubs the `db` namespace, so the final test uses distinct fake entity/relation
types and isolates `_clear_skill_graph`; it does not pretend to exercise real
database transactions. Before the fix its exact-edge assertion failed with
only the reverse manifest-name edge. After the fix it passes with both edges
and the unknown-dependency warning. Real PostgreSQL rollback/Compose acceptance
remains an integration gate, not a completed check.

## What this changes for Aria

Skill-graph traversal can show declared `depends_on` paths even when the dependency is
alphabetically later. Existing skills, organic knowledge, routes and tools remain available;
this adds graph edges, not a new veto on her work.

## Problem

At source revision `65fdf8afb4efc86a7421171a948b5bfc0ae9f80f`, the manifest
`aria_skills/agent_manager/skill.json:2,7` names the skill `aria-agent-manager` but declares
`api_client` and `session_manager` as directory-key dependencies. Startup calls
`sync_skill_graph()` (`src/api/main.py:288-297`); manual sync calls the same function
(`src/api/routers/knowledge.py:210-218`). A source-only enumeration found 46 declared
dependencies, all matching non-template skill directories and none matching manifest names.
Thus no such dependency edges are constructed by the current code. This is not a live DB count.

## Root Cause

`src/api/graph_sync.py:135-156` keys skill entities by manifest `name`, while
`src/api/graph_sync.py:193-198` uses each directory-valued dependency as a name key, during the
same loop. Even if names matched, later entities do not yet exist. Organic KG is not involved.

## Fix

Apply these exact changes to `src/api/graph_sync.py` at the cited revision. No caller signature,
route, ORM schema or API client change is needed: both existing callers invoke this function
without arguments and its `stats` shape is unchanged.

At line 106, **BEFORE**:

```python
            entity_map: dict[str, SkillGraphEntity] = {}  # key → entity
```

**AFTER**:

```python
            entity_map: dict[str, SkillGraphEntity] = {}  # key → entity
            skill_dirs: dict[str, SkillGraphEntity] = {}
```

At lines 141–143, **BEFORE**:

```python
                focus_list = skill.get("focus_affinity", [])
                deps = skill.get("dependencies", [])
                tools = skill.get("tools", [])
```

**AFTER**:

```python
                focus_list = skill.get("focus_affinity", [])
                tools = skill.get("tools", [])
```

At lines 155–158, **BEFORE**:

```python
                db.add(se)
                entity_map[skill_key] = se
                stats["skills"] += 1
```

**AFTER**:

```python
                db.add(se)
                entity_map[skill_key] = se
                skill_dirs[skill["_dir"]] = se
                stats["skills"] += 1
```

Replace lines 193–198, preserving the shown indentation. **BEFORE**:

```python
                # depends_on
                for dep in deps:
                    dep_key = f"skill:{dep}"
                    if dep_key in entity_map:
                        db.add(_make_relation(se.id, entity_map[dep_key].id, "depends_on"))
                        stats["relations"] += 1
```

**AFTER**:

```python
            # Dependencies refer to skill directories; resolve after all skills exist.
            for skill in skills:
                source = skill_dirs.get(skill["_dir"])
                if source is None:
                    continue
                for dep in skill.get("dependencies", []):
                    target = skill_dirs.get(dep) or entity_map.get(f"skill:{dep}")
                    if target is None:
                        logger.warning("Unknown skill dependency %s for %s", dep, skill["_dir"])
                        continue
                    db.add(_make_relation(source.id, target.id, "depends_on"))
                    stats["relations"] += 1
```

Directory keys take precedence; the existing manifest-name form remains supported. Duplicate
skill names still follow the existing skip behavior, and unknown dependencies are logged, not
silently treated as edges. All entities exist before dependency edges are added, and each
declaration is considered once. This does **not** make regenerated UUIDs stable and does not
alter the separate legacy generator; see the review for those design issues.

Add `tests/unit/test_skill_graph_dependencies.py`; **BEFORE**: file absent. **AFTER**:

```python
import pytest

import graph_sync
from db.models import SkillGraphEntity, SkillGraphRelation


class FakeDB:
    def __init__(self):
        self.rows = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    def begin(self):
        return self

    async def execute(self, statement):
        class Result:
            rowcount = 0
        return Result()

    def add(self, row):
        self.rows.append(row)


@pytest.mark.asyncio
async def test_dependency_resolution_is_two_pass_and_accepts_names(monkeypatch, caplog):
    skills = [
        {"_dir": "alpha", "name": "aria-alpha",
         "dependencies": ["omega", "missing"]},
        {"_dir": "omega", "name": "aria-omega",
         "dependencies": ["aria-alpha"]},
    ]
    db = FakeDB()
    monkeypatch.setattr(graph_sync, "_read_skill_jsons", lambda: skills)
    monkeypatch.setattr(graph_sync, "AsyncSessionLocal", lambda: db)

    stats = await graph_sync.sync_skill_graph()

    names = {row.id: row.name for row in db.rows if isinstance(row, SkillGraphEntity)}
    edges = [(names[row.from_entity], names[row.to_entity])
             for row in db.rows
             if isinstance(row, SkillGraphRelation) and row.relation_type == "depends_on"]
    assert sorted(edges) == [("aria-alpha", "aria-omega"), ("aria-omega", "aria-alpha")]
    assert stats["relations"] == 2
    assert "Unknown skill dependency missing for alpha" in caplog.text
```

## Constraints

| # | Constraint | Applies | Notes |
|---|---|---|---|
| 0 | Autonomy | ✅ | Adds information; no veto or withdrawn capability. |
| 1 | Layer contract | ✅ | Existing API-internal ORM sync and callers remain; no skill DB access. |
| 2 | Secrets in environment | ✅ | No secret or configuration introduced. |
| 3 | models.yaml | ❌ | No model selection or routing. |
| 4 | Docker-first testing | ✅ | Add the service-free test below; integration owner runs container-version suite in an isolated clone before deploy. No Docker is authorized in this review. |
| 5 | Writable artifact paths | ✅ | No new runtime files. Test and source are repository files. |
| 6 | Soul unchanged | ✅ | No mind or soul changes. |
| 7 | Open/free commercial use | ✅ | Existing Python/SQLAlchemy only. |
| 8 | Modular / source of truth | ✅ | Reads manifest declarations; directory identity is already supplied by `_read_skill_jsons`; no hardcoded skill list. |
| 9 | Retention and cleanup | ✅ | No new store: existing dedicated graph is transactionally cleared/rebuilt on sync (`src/api/graph_sync.py:65-70,99-104`); organic KG is untouched. Its UUIDs remain ephemeral across rebuilds. |
| 10 | LiteLLM model calls | ❌ | No model call. |

## Dependencies

None. No E15-S297–E15-S302 chat work is required. Deployment remains separately governed by the
existing integration/backup and operator process; this ticket does not deploy. The legacy
generator and traversal-cache redesign are separate work and do not block this repair.

## Verification

From a clone root, using the session's pre-existing interpreter and sanitized environment:

```bash
env -i HOME="$HOME" PATH="$PATH" PYTHONPATH="$PWD/src/api:$PWD" \
  LITELLM_LOCAL_MODEL_COST_MAP=True ../chat-test-env/bin/python -m pytest -q \
  -p no:cacheprovider tests/unit/test_skill_graph_dependencies.py \
  tests/skills/test_kg_cache.py tests/skills/test_knowledge_graph.py tests/test_rpg_router.py
# EXPECTED: 46 tests pass; no service, API, model or Docker access.
```

The new test fails against the old implementation (only the reverse name edge); it covers a forward
directory reference, a reverse manifest-name reference, one missing reference and exact edge
count. It is an isolated fake-session test, not proof of database transaction behavior.
At integration time also run existing container-version tests and use a disposable PostgreSQL
instance to verify both sync entry points and rollback before any deploy; expect both declared
edges with no organic-KG deletions. Never invoke the legacy generator against existing data.

## Prompt for Agent

Work in an isolated clone; do not contact production, use a model, deploy, edit soul files or
read runtime memories. Read `src/api/graph_sync.py:44-205`,
`src/api/main.py:288-297`, `src/api/routers/knowledge.py:210-218`,
`src/api/db/models.py:294-339`, and `aria_skills/agent_manager/skill.json:1-9`.
1. Confirm this ticket's BEFORE blocks still match; stop rather than guessing if they do not.
2. Apply each exact replacement above and add the exact test file above.
3. Keep constraints 0–10 as evaluated; don't touch the organic graph or old generator.
4. Run the exact sanitized verification command above; require 46 passing tests.
5. Report results and any incompatibility; do not deploy. The integrator owns isolated
   container-version and disposable-PostgreSQL validation.
