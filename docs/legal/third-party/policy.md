# Licence policy and exceptions

Policy source: `src/api/data/component_policy.yaml`. The inventory is `src/api/data/stack_components.json`.

Components must be open source/free and commercially usable for this project. Copyleft licences are accepted only for an image or other separate service that runs unmodified.

## Exceptions

| Component | Licence | Since | Decision | Reason |
|---|---|---|---|---|
| certifi | MPL-2.0 | 2026-12-19 | to decide | file-level copyleft; imported unmodified, no MPL file is changed |
| psycopg | LGPL-3.0-only | 2026-12-19 | to decide | the database driver of aria-api, loaded unmodified by SQLAlchemy and replaceable as an installed package |
| psycopg-binary | LGPL-3.0-only | 2026-12-19 | to decide | the binary build of psycopg, same use |
| psycopg2-binary | LGPL-3.0-or-later | 2026-12-19 | to decide | installed in aria-web and imported by nothing; leaves with its requirement line |
| tqdm | MPL-2.0 AND MIT | 2026-12-19 | to decide | file-level copyleft; imported unmodified |

## Still to confirm

A component with no licence source is marked `to confirm`. It is not automatically approved.
