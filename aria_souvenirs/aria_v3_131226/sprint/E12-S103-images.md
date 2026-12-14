# S-103: Freeze every Docker image by digest and stage tested upgrades
**Epic:** E12 - Recovery | **Priority:** P1 | **Points:** 5 | **Phase:** 1

Status: **PARTLY APPLIED 2026-12-13 (after this ticket was written; both reviews rejected the text as stale).** Actual state:
Part A1 applied: the six locally present images are pinned by digest in `stacks/brain/docker-compose.yml`. Two Part B rows applied after side-by-side
rehearsal: Traefik `v3.8.2@sha256:2726…` (was v3.1.7) and browserless `v2.66.0@sha256:8682…` (was v2.42.0); each has a rollback comment above its `image:` line.
`aria-db`, `litellm`, `docker-socket-proxy` and `certs-init` still run from containers created before the pin, so **`docker compose up -d` would recreate them**
(same image, but a database restart): deploy code with `docker restart`, not `up -d`, until that recreate is scheduled. Everything else in Part A2 and Part B is open.
Line numbers below predate these edits. Original status follows. DRAFT review ticket, 2026-12-13. Nothing in this ticket had been applied when it was written. Baseline `7267710` (working tree dirty from other in-flight tickets; this review changed only this file). The review was read-only on production: no pull, no compose up/down/restart, no image removal, no `.env` read or print. Raise to P0 if Traefik ports 8080/8443 are reachable from outside the LAN (unverified).

## Problem

### P1. Ten of eleven compose images and all seven `FROM` lines are tag-only

`stacks/brain/docker-compose.yml` has one digest pin (line 128). Everything else resolves by tag at pull or build time.

| File:line | Service | Image as written | Digest pin | Running | Local digest (`docker image inspect … .RepoDigests`) |
|---|---|---|---|---|---|
| `stacks/brain/docker-compose.yml:4` | aria-db | `pgvector/pgvector:0.8.2-pg17` | no | yes | `sha256:494dff7e67e7bc2c826b94c331364978d145ebb86fd338154138b084223b7f67` |
| `:29` | aria-browser | `ghcr.io/browserless/chromium:v2.42.0` | no | yes | `sha256:71ae7fa09bd1bf78efaa2803d75c837ab5a56e0d7637695bff3077d87248e642` |
| `:128` | tor-proxy (profile `tor`) | `dperson/torproxy:latest@sha256:d8b5f1cf…eec53` | **yes** | no | not present locally |
| `:147` | certs-init (one-shot) | `alpine:3.20.6` | no | no, exited 0 | `sha256:de4fe7064d8f98419ea6b49190df1abbf43450c1702eeb864fe9ced453c1cc5f` |
| `:170` | traefik | `traefik:v3.1.7` | no | yes | `sha256:74d72c7a1345984f186bddbabcc462b2128d0d8054177dc84afaeac4db1f0f56` |
| `:229` | litellm | `ghcr.io/berriai/litellm:main-v1.81.12-stable` | no | yes | `sha256:bbe33922e37bb76a065f85b847cb34744e98b408df66c6c4b4425e48b9e8c573` |
| `:268` | prometheus (profile `monitoring`) | `prom/prometheus:v2.51.0` | no | no | not present locally |
| `:299` | grafana (profile `monitoring`) | `grafana/grafana:11.4.0` | no | no | not present locally |
| `:411` | pgadmin (profile `monitoring`) | `dpage/pgadmin4:8.14` | no | no | not present locally |
| `:609` | docker-socket-proxy | `tecnativa/docker-socket-proxy:0.2.0` | no | yes | `sha256:083bd0ed8783e366d745f332f0e4489816dd35d984bef8f16e6d89484a22c082` |
| `:639` | jaeger (profile `tracing`) | `jaegertracing/all-in-one:1.62` | no | no | not present locally |
| `Dockerfile:3`, `Dockerfile:25` | aria-engine (`compose:48-50`), aria-brain (`compose:329-331`) | `python:3.13-slim` | no | yes (built image) | base not present locally |
| `src/web/Dockerfile:3`, `:11` | aria-web (`compose:436-438`) | `python:3.13-slim` | no | yes (built image) | base not present locally |
| `src/api/Dockerfile:3`, `:11` | aria-api (`compose:490-492`) | `python:3.13-slim` | no | yes (built image) | base not present locally |
| `stacks/sandbox/Dockerfile:2` | aria-sandbox (`compose:657-659`, context `../sandbox`) | `python:3.13-alpine` | no | yes (built image) | base not present locally |

There is no `Dockerfile*` under `stacks/brain/`. The sandbox Dockerfile is outside that tree but is the one compose builds.

Mutable references:

* `python:3.13-slim` and `python:3.13-alpine` are minor-only tags. The five running images already disagree: aria-api and aria-engine carry Python 3.13.16, aria-web and aria-brain 3.13.15, aria-sandbox 3.13.12 (`PYTHON_VERSION` in each image config). The tag points at 3.13.18 today.
* `dperson/torproxy:latest` is `latest`, mitigated by the digest on line 128.
* `jaegertracing/all-in-one:1.62` is minor-only **and does not exist**. Docker Hub returns 404 for `1.62`; only `1.62.0` is published. `--profile tracing` cannot pull as written.
* `pgvector/pgvector:0.8.2-pg17` was re-pushed upstream on 2026-05-15. The registry now serves `sha256:feb68f4f15446397d8cac7f4fe48fe4586de83160d1fc48b46283312d1a33966`; production runs `sha256:494dff7e…` from 2026-02-26. A pull would silently replace the database image. The old digest is still served.
* The built images `brain-aria-{api,engine,web,brain,sandbox}:latest` are local `latest` tags with no `image:` key.

The other running tags (`traefik:v3.1.7`, `alpine:3.20.6`, `chromium:v2.42.0`, `litellm:main-v1.81.12-stable`, `docker-socket-proxy:0.2.0`) still resolve upstream to the digest held locally.

### P2. Compromise check

No public report was found of a hijacked registry namespace or backdoored image for any image above. That is a negative search result, not proof.

**LiteLLM PyPI compromise, 2026-03-24 (confirmed, does not affect this stack).**

* Affected artifacts: PyPI `litellm==1.82.7` (payload in `proxy_server.py`) and `litellm==1.82.8` (same payload plus `litellm_init.pth`). They were live from 10:39 UTC for about 40 minutes, then quarantined. Both are absent from the PyPI index today.
* BerriAI states the official `ghcr.io/berriai/litellm` image was not impacted. `main-v1.81.12-stable` was built 2026-02-21 from commit `ba0d541b1982`, which BerriAI lists as audited clean. It is **outside** the affected range.
* Checked on this host: the litellm container reports 1.81.12 and has no `litellm_init.pth`. aria-api, aria-engine and aria-brain report 1.82.0 and have no `.pth` files. The PyPI wheel hash for 1.82.0 (`5496b5d4532cccdc…`) matches BerriAI's verified-clean list. The registry still serves `bbe33922…` for both `main-v1.81.12-stable` and `v1.81.12-stable`.
* Unverified: BerriAI's Docker table lists `e24022878ccc…` for `1.81.12-stable`. That value matches no index, platform manifest or config digest in ghcr for this tag. What it hashes is not stated, so it could not be used as a cross-check.
* `compose:228` says "DO NOT upgrade past v1.81.12". That is wrong on two counts: the image line was never affected, and clean releases exist from v1.83.0. The comment now blocks security patching.

**Critical and high advisories on what is running** (OSV, queried 2026-12-13):

| Component | Finding | Exposure here |
|---|---|---|
| LiteLLM proxy 1.81.12 | 3 critical, 9 high. CVE-2026-49468 host-header auth bypass (fixed 1.84.0); CVE-2026-35030 OIDC cache collision (fixed 1.83.0); CVE-2026-37004 and CVE-2026-42203 `/prompts/test` template injection (fixed 1.83.7); CVE-2026-42271 command execution via MCP stdio test (fixed 1.83.7). CVE-2026-42208 SQL injection covers 1.81.16 to 1.83.6, so 1.81.12 is **outside** it. | `stacks/brain/traefik-dynamic.template.yaml:90-97` and `:188-195` publish LiteLLM at `/litellm-proxy` on both entrypoints with only `litellm-proxy-strip` (`:235-238`). These are working-tree line numbers; someone else added four uncommitted lines at the top of that file at 19:10 during this review, so subtract 4 for baseline `7267710`. No auth middleware and no `Host()` matcher, so the upstream Host validation that the CVE-2026-49468 workaround needs is absent. Exploitability unverified; no test traffic was sent. |
| Traefik v3.1.7 | End of life since 2024-10-28; 3.1.7 was the last 3.1 release. 42 GitHub advisories apply: 3 critical, 20 high. Relevant to this config (file provider, `stripPrefix`, `basicAuth`): GHSA-5423-jcjm-2gpv request smuggling (critical, fixed 3.3.6); CVE-2026-48020 StripPrefix auth bypass (fixed 3.6.19/3.7.3); CVE-2025-32431 path matchers (fixed 3.3.6); CVE-2026-88009 rootless request target (fixed 3.7.13); GHSA-4hjq-9h5c-252j HTTP/2 panic (fixed 3.6.10). The other two criticals need `replacePathRegex` or HTTP/3, which this config does not use. | Front door for every route. Exploitability against these exact routes unverified. |
| docker-socket-proxy 0.2.0 | CVE-2026-78122 (high): with `CONTAINERS=1`, GET `/containers/{id}/archive`, `export`, `logs`, `top` are not gated. `compose:613-614` sets `CONTAINERS: 1` and `POST: 1`. The upstream fix PR #183 is still open, so **no release fixes it**. | Backend network only, no published port. Any container on `backend` can read other containers' files and logs. |
| browserless v2.42.0 | CVE-2026-92811 (medium 6.5): token holders can read container files through Playwright endpoints; affects 1.44.0 to 2.56.7. Chromium inside is from 2026-02; its CVEs were not enumerated (unverified). | Running. |
| pgvector 0.8.2 / PostgreSQL 17.9 | 0.8.3 fixes possible HNSW index corruption during vacuum; 0.8.7 fixes an IVFFlat build buffer overflow. PostgreSQL 17 is at 17.12; CVEs fixed in 17.10 to 17.12 were not enumerated (unverified). | Running, holds all data. |
| SDK `litellm==1.82.0` in aria-api/engine/brain | Version is inside the proxy CVE ranges including CVE-2026-42208. | Code imports only `acompletion` and `token_counter` (`aria_engine/llm_gateway.py:26-27`, `aria_engine/context_manager.py:236`); no `litellm.proxy` import. Proxy CVEs are not reachable through our images. |

Not running, image not present, profile-gated: Prometheus v2.51.0 (CVE-2026-42154, CVE-2026-42151 high; 2.x no longer in the supported list); Grafana 11.4.0 (all 11.x unsupported; CVE-2025-4123 and CVE-2025-6023 high XSS); pgAdmin 8.14 (5 critical including RCE CVE-2025-2945, CVE-2025-12762, CVE-2025-13780, CVE-2026-7813); Jaeger v1 (end of life 2025-12-31); `dperson/torproxy` (image last pushed 2021-03-31, source last pushed 2023-12-03, no releases; `compose:136` publishes the Tor control port). Alpine 3.20 has been end of life since 2026-04-01.

### P3. Python dependency pinning in our own images

* LiteLLM is **not** installed unpinned anywhere. `pyproject.toml:29` and `src/api/requirements.txt:19` both pin `litellm==1.82.0`, installed by `Dockerfile:22` and `src/api/Dockerfile:8`. aria-web and aria-sandbox do not install it.
* No installed distribution in the five running Aria containers matches an OSV malicious-package (`MAL-`) record.
* Everything else floats, with no lock file, constraints file or `--require-hashes`:
  * `stacks/sandbox/Dockerfile:5` installs `httpx pyyaml structlog pytest` with no version at all.
  * `src/web/requirements.txt:1-8` and `src/api/requirements.txt:4-15,20-21` are lower bounds only.
  * `pyproject.toml:23-27,32-41` are ranges; `:46-47` installs unbounded `pytest` into production through `.[checks]` (`Dockerfile:22`); `:114` leaves the `hatchling` build backend unpinned.
  * All transitive dependencies are unpinned. Evidence of drift: `filelock` is 4.2.2, 4.0.12 and 4.0.3 in aria-api, aria-engine and aria-brain.
  * OS packages are unpinned at `Dockerfile:7,29`, `src/api/Dockerfile:15`, `stacks/sandbox/Dockerfile:4`.

A rebuild during a future bad-release window would install whatever PyPI serves for every package except litellm. No fix block is proposed here; open a follow-up ticket for a hashed lock file.

## Root Cause

* The "Aria v3 freeze" was done by tag. `compose:127` reads "pinned to digest (no versioned tags available)" and is the only digest. `compose:227` reads "pinned to stable release v1.81.12", which is a tag. Tags are pointers the publisher can move, as the pgvector re-push shows.
* `FROM python:3.13-slim` is evaluated at each build, so images built on 2026-03-06, 2026-09-25, 2026-10-05 and 2026-10-18 took four different bases.
* There is no `pull_policy` and no digest anywhere else in `stacks/brain/docker-compose.yml`, so `docker compose pull` or a rebuild on a clean host changes content without a diff.
* The LiteLLM incident was recorded as a ceiling on the image tag (`compose:228`) instead of a statement about two PyPI versions. Upgrades stopped, and the proxy stayed 10 months behind its security fixes.
* Profile services (`:268`, `:299`, `:411`, `:639`) are never started here, so their staleness and the non-existent Jaeger tag went unnoticed.

## Fix

Two independent parts. **Do not apply either without owner approval.**

### Part A: FREEZE (no version change)

**A1. Images present locally.** File `stacks/brain/docker-compose.yml`. Each digest below is the `RepoDigests` value on this host, and each `tag@digest` reference already resolves locally to the running image ID. Line numbers do not shift.

Line 4, BEFORE:
```yaml
    image: pgvector/pgvector:0.8.2-pg17
```
AFTER:
```yaml
    image: pgvector/pgvector:0.8.2-pg17@sha256:494dff7e67e7bc2c826b94c331364978d145ebb86fd338154138b084223b7f67
```

Line 29, BEFORE:
```yaml
    image: ghcr.io/browserless/chromium:v2.42.0
```
AFTER:
```yaml
    image: ghcr.io/browserless/chromium:v2.42.0@sha256:71ae7fa09bd1bf78efaa2803d75c837ab5a56e0d7637695bff3077d87248e642
```

Line 147, BEFORE:
```yaml
    image: alpine:3.20.6
```
AFTER:
```yaml
    image: alpine:3.20.6@sha256:de4fe7064d8f98419ea6b49190df1abbf43450c1702eeb864fe9ced453c1cc5f
```

Line 170, BEFORE:
```yaml
    image: traefik:v3.1.7
```
AFTER:
```yaml
    image: traefik:v3.1.7@sha256:74d72c7a1345984f186bddbabcc462b2128d0d8054177dc84afaeac4db1f0f56
```

Line 229, BEFORE:
```yaml
    image: ghcr.io/berriai/litellm:main-v1.81.12-stable
```
AFTER:
```yaml
    image: ghcr.io/berriai/litellm:main-v1.81.12-stable@sha256:bbe33922e37bb76a065f85b847cb34744e98b408df66c6c4b4425e48b9e8c573
```

Line 609, BEFORE:
```yaml
    image: tecnativa/docker-socket-proxy:0.2.0
```
AFTER:
```yaml
    image: tecnativa/docker-socket-proxy:0.2.0@sha256:083bd0ed8783e366d745f332f0e4489816dd35d984bef8f16e6d89484a22c082
```

Line 128 is already pinned; leave it unchanged.

Operational note: the edit is inert until the next `docker compose up -d`. Compose is then expected to recreate these six services because the service definition changed, even though the image ID is identical. That includes `aria-db`. Confirm with a dry run and schedule it; do not let it happen as a side effect of another ticket.

A Traefik recreate would also load the uncommitted `stacks/brain/traefik-dynamic.template.yaml` change now in the working tree (a TLS 1.3 minimum added by someone else at 19:10 on 2026-12-13, not part of this ticket). The running Traefik renders that template only at container start and has been up 12 days, so it should not have loaded it (not checked inside the container). Decide on that change before any recreate.

**A2. Images not present locally (owner decision required).** No local digest exists for these, so the "digest currently present locally" rule cannot be met. The digests below were read from the registry on 2026-12-13 with a manifest HEAD request, without pulling. They are **not** local digests and nothing here has run them.

| File:line | BEFORE | AFTER (registry-resolved) | Caveat |
|---|---|---|---|
| `compose:268` | `image: prom/prometheus:v2.51.0` | `image: prom/prometheus:v2.51.0@sha256:5ccad477d0057e62a7cd1981ffcc43785ac10c5a35522dc207466ff7e7ec845f` | Same tag, never run here |
| `compose:299` | `image: grafana/grafana:11.4.0` | `image: grafana/grafana:11.4.0@sha256:d8ea37798ccc41061a62ab080f2676dda6bf7815558499f901bdb0f533a456fb` | Same tag, never run here |
| `compose:411` | `image: dpage/pgadmin4:8.14` | `image: dpage/pgadmin4:8.14@sha256:8a68677a97b8c8d1427dc915672a26d2c4a04376916a68256f53d669d6171be7` | Same tag, never run here |
| `compose:639` | `image: jaegertracing/all-in-one:1.62` | `image: jaegertracing/all-in-one:1.62.0@sha256:836e9b69c88afbedf7683ea7162e179de63b1f981662e83f5ebb68badadc710f` | Tag text corrected because `1.62` does not exist |
| `Dockerfile:3` | `FROM python:3.13-slim AS builder` | `FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS builder` | **Version change on next rebuild** |
| `Dockerfile:25` | `FROM python:3.13-slim` | `FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7` | as above |
| `src/web/Dockerfile:3` | `FROM python:3.13-slim AS builder` | same replacement as `Dockerfile:3` | as above |
| `src/web/Dockerfile:11` | `FROM python:3.13-slim` | same replacement as `Dockerfile:25` | as above |
| `src/api/Dockerfile:3` | `FROM python:3.13-slim AS builder` | same replacement as `Dockerfile:3` | as above |
| `src/api/Dockerfile:11` | `FROM python:3.13-slim` | same replacement as `Dockerfile:25` | as above |
| `stacks/sandbox/Dockerfile:2` | `FROM python:3.13-alpine` | `FROM python:3.13-alpine@sha256:b47659d21a60135f52f162f9a9234784dcef99bdbaf6cd57c8486bfd0eddb29d` | as above |

The Python digests are today's `3.13-slim` and `3.13-alpine`, which are 3.13.18. The running images were built on 3.13.15, 3.13.16 and 3.13.12, and those base digests were not recorded and cannot be recovered from this host. Pinning `FROM` therefore freezes future builds; it does not reproduce the images now running. The four profile images can instead be left unpinned until Part B replaces them, since all four are unsupported upstream.

Residual gap: the five built images cannot be digest-pinned from compose because they have no `image:` key. Their current IDs are `aria-api 52047a208903`, `aria-engine f05f5310a963`, `aria-web 6410597ac216`, `aria-brain 3cb0bd6b1482`, `aria-sandbox bac24c8b02a1`.

### Part B: UPGRADE CANDIDATES (not applied)

Every row **must be tested in an isolated compose project with separate volumes before production**. `-p <other-name>` alone is not isolation for this file: it sets 16 fixed `container_name:` values, publishes fixed host ports, and bind-mounts `../../aria_memories` read-write (`compose:81,385,571`). Use a dedicated test compose or override that drops `container_name`, remaps ports, uses its own named volumes and never mounts production `aria_memories` or the production database volume. Pin each accepted target as `tag@sha256:` in the same change.

| Image | Current | Recommended target | Why | Risk | Isolated test required |
|---|---|---|---|---|---|
| `ghcr.io/berriai/litellm` | `main-v1.81.12-stable` | `v1.108.31` (1.108 LTS line; registry digest `sha256:db9120fe865a58519ec17dc3315e6149601bc86731e3e97b24dc248b283cc205` on 2026-12-13). Verify the cosign signature. Replace the `compose:227-228` comments. | Clears the 3 critical and 9 high proxy advisories; no OSV record against 1.108.31 today. | High. 27 minor versions, automatic schema migrations on the LiteLLM database (`STORE_MODEL_IN_DB`), config and model-alias behaviour may differ. Migrations are one-way. | **Yes.** Restore a copy of the LiteLLM database into a separate volume; check `/health/readiness`, every `litellm-config.yaml` model, streaming and tool calls. |
| `traefik` | `v3.1.7` | `v3.8.2` (only line in active support; released 2026-12-10). Fallback `v3.7.22` if 3.8 regresses. | 3.1 has been unsupported for 26 months; clears all 42 advisories. No OSV record against 3.8.2 or 3.7.22 today; advisories published 2026-12-09 to 12-11 may not be indexed yet. | High. Seven minor versions; path normalisation and encoded-character handling were tightened in several of the fixes and can change `stripPrefix` routing. | **Yes.** Stub backends; exercise every router in `traefik-dynamic.template.yaml`, websockets on `/socket.io`, dashboard basic auth, the healthcheck. |
| `pgvector/pgvector` | `0.8.2-pg17` (PostgreSQL 17.9) | `0.8.7-pg17-bookworm`. Do not take `1.0.0` yet. | HNSW vacuum corruption fix (0.8.3), IVFFlat overflow fix (0.8.7), newer PostgreSQL 17 minor (exact minor unverified). Staying on bookworm avoids a libc collation change; 1.0.0 (2026-12-08) changes scan defaults and moves the default tag to trixie. | High. It is the database. Needs `ALTER EXTENSION vector UPDATE`. | **Yes.** Restore the latest verified backup into a separate volume; compare row counts and index validity as in the S-100 restore drill. |
| `ghcr.io/browserless/chromium` | `v2.42.0` | `v2.66.0` (digest `sha256:8682b53d1709109055daa0a9f55e3d9253210c902749d696469ed90fcf357429` on 2026-12-13) | Fixes CVE-2026-92811; ten months of Chromium updates. | Medium. API or launch-flag changes. | **Yes.** Run the browser skill's navigation and screenshot paths. |
| `tecnativa/docker-socket-proxy` | `0.2.0` | `3.4@sha256:<digest taken at test time>` | Upstream deprecated version tags at v0.6.0; supported tags are `lts`, `latest` and `3.4`, all rebuilt weekly, so a digest is mandatory. Newer HAProxy base. | Medium. **Does not fix CVE-2026-78122.** Separately review whether `POST: 1` with `CONTAINERS: 1` is needed and which services share `backend`. | **Yes.** Confirm the API's container calls via `DOCKER_HOST` (`compose:534`) still work and denied endpoints return 403. |
| `alpine` | `3.20.6` | `3.24.4` | 3.20 has been end of life since 2026-04-01; 3.24 is supported to 2028-06. | Low. One-shot certificate generator. | **Yes.** Run `certs-init` against an empty test `certs` directory. |
| `python` (4 Dockerfiles) | `3.13-slim`, `3.13-alpine` | `3.13.18-slim-trixie@sha256:…` and `3.13.18-alpine3.25@sha256:…`, digests taken at test time | Explicit patch and OS release instead of a floating minor. The four Debian images already run trixie; the sandbox runs Alpine 3.23, so its row also moves the OS release. 3.13 is security-fix-only since 2026-10. | Medium. Rebuild re-resolves every unpinned Python dependency (see P3). | **Yes.** Build all five images in the test project and run the test suite before any production rebuild. |
| `prom/prometheus` | `v2.51.0` | `v3.13.7` (LTS, supported to 2027-07-31) | 2.x no longer supported; fixes CVE-2026-42154 and CVE-2026-42151. | Medium. v2 to v3 changes flags, config and on-disk format. | **Yes.** Fresh volume; load `prometheus.yml` and `prometheus-alerts.yml`. |
| `grafana/grafana` | `11.4.0` | `13.3.3` (supported to 2027-07-20). Fallback `12.4.17`. | All 11.x releases are unsupported. | Medium. Two major versions; provisioning and plugin changes. | **Yes.** Fresh volume; load `grafana/provisioning`. |
| `dpage/pgadmin4` | `8.14` | `9.20` | Five critical advisories including RCE. | Medium. Major version; stored server definitions. | **Yes.** Fresh volume; never point the test at the production database. |
| `jaegertracing/all-in-one` | `1.62` (tag does not exist) | `jaegertracing/jaeger:2.23.0` | Jaeger v1 ended 2025-12-31; v2 is a different image and configuration. | Medium. The service block and environment must be rewritten. | **Yes.** Send one OTLP trace and read it back. |
| `dperson/torproxy` | `latest@sha256:d8b5f1cf…` | Retire, or replace with an in-repo image built from a digest-pinned Alpine plus its `tor` package. No third-party replacement was vetted. | Image is from 2021 and unmaintained. | Medium. Also stop publishing the control port (`compose:136`). | **Yes**, if kept. |
| PyPI `litellm` SDK | `==1.82.0` | Keep until the proxy upgrade is accepted, then move to the matching LTS patch in `pyproject.toml:29` and `src/api/requirements.txt:19`, with a hashed lock file. | 1.82.0 is verified clean and the proxy CVEs are not reachable from SDK-only use. | Medium. | **Yes.** Rebuild in the test project. |

Suggested order: LiteLLM and Traefik first, then pgvector after S-100 is accepted, then the rest.

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ❌ | No application code, imports or data access change. Only image references. |
| 2 | .env for secrets (zero in code) | ✅ | No `.env` read, print or edit. Digests are public identifiers. Never run plain `docker compose config`: it prints interpolated secrets. Use `config --images` only. |
| 3 | models.yaml single source of truth | ✅ | No model names added. The LiteLLM upgrade test must confirm `aria_models/models.yaml` still resolves through the gateway; `litellm-config.yaml` is not edited here. |
| 4 | Docker-first testing | ✅ | Part A is verified by local resolution and a dry run. Part B must pass in an isolated compose project with separate volumes before the Mac Mini stack is touched. |
| 5 | aria_memories only writable path | ✅ | Aria writes nothing. The test project must not mount production `aria_memories` read-write. This ticket file is a developer artefact under `plans/sprint/`. |
| 6 | No soul modification | ✅ | No file under `aria_mind/soul/` or any identity file is touched. |

## Dependencies

* **S-100 (backup) must be accepted before any Part B database work.** The pgvector and LiteLLM rows restore from backup into test volumes, and `RECOVERY-2026-12-13.md` records an open warning on the separate LiteLLM database dump. Part A1 does not depend on S-100, but its container recreation should not happen before a verified backup exists.
* **S-101 and S-102** are independent. Both are on hold pending rebuilds; if Part A2 pins `FROM`, their next rebuild picks up Python 3.13.18. Agree the order first.
* **Follow-up, not yet filed:** hashed Python lock file for all four Dockerfiles (P3); auth and `Host()` matching on the `/litellm-proxy` routers; docker-socket-proxy scope review.
* Part B depends on Part A being merged, so every upgrade is a reviewable digest-to-digest diff.

## Verification

All commands are read-only. Run from `/Users/najia/aria`.

```bash
# 1. Before any edit: one digest pin exists.
grep -cE '^[[:space:]]+image: [^[:space:]]+@sha256:[0-9a-f]{64}$' stacks/brain/docker-compose.yml
# EXPECTED: 1

# 2. After A1: seven pins, four unpinned profile images.
grep -cE '^[[:space:]]+image: [^[:space:]]+@sha256:[0-9a-f]{64}$' stacks/brain/docker-compose.yml
# EXPECTED: 7
grep -nE '^[[:space:]]+image:' stacks/brain/docker-compose.yml | grep -v '@sha256:' | cut -d: -f1 | tr '\n' ' '
# EXPECTED: 268 299 411 639
# (after A2 as well: first command prints 11, second prints nothing)

# 3. Every A1 reference resolves locally, without a pull, to its own digest.
for r in \
 pgvector/pgvector:0.8.2-pg17@sha256:494dff7e67e7bc2c826b94c331364978d145ebb86fd338154138b084223b7f67 \
 ghcr.io/browserless/chromium:v2.42.0@sha256:71ae7fa09bd1bf78efaa2803d75c837ab5a56e0d7637695bff3077d87248e642 \
 alpine:3.20.6@sha256:de4fe7064d8f98419ea6b49190df1abbf43450c1702eeb864fe9ced453c1cc5f \
 traefik:v3.1.7@sha256:74d72c7a1345984f186bddbabcc462b2128d0d8054177dc84afaeac4db1f0f56 \
 ghcr.io/berriai/litellm:main-v1.81.12-stable@sha256:bbe33922e37bb76a065f85b847cb34744e98b408df66c6c4b4425e48b9e8c573 \
 tecnativa/docker-socket-proxy:0.2.0@sha256:083bd0ed8783e366d745f332f0e4489816dd35d984bef8f16e6d89484a22c082
do [ "$(docker image inspect "$r" --format '{{.Id}}')" = "sha256:${r##*sha256:}" ] && echo OK || echo "FAIL $r"; done
# EXPECTED: six lines, each "OK"

# 4. Running containers are untouched by the edit.
for c in aria-db aria-browser traefik litellm docker-socket-proxy; do docker inspect "$c" --format '{{.Name}} {{.Image}}'; done
# EXPECTED:
# /aria-db sha256:494dff7e67e7bc2c826b94c331364978d145ebb86fd338154138b084223b7f67
# /aria-browser sha256:71ae7fa09bd1bf78efaa2803d75c837ab5a56e0d7637695bff3077d87248e642
# /traefik sha256:74d72c7a1345984f186bddbabcc462b2128d0d8054177dc84afaeac4db1f0f56
# /litellm sha256:bbe33922e37bb76a065f85b847cb34744e98b408df66c6c4b4425e48b9e8c573
# /docker-socket-proxy sha256:083bd0ed8783e366d745f332f0e4489816dd35d984bef8f16e6d89484a22c082

# 5. The file still parses. Prints image names only, never secrets.
docker compose -p s103-render-check --project-directory stacks/brain \
  -f stacks/brain/docker-compose.yml --profile '*' config --images | grep -c '@sha256:'
# EXPECTED: 7

# 6. Scope of the A1 change.
git --no-pager diff --stat -- stacks/brain/docker-compose.yml | tail -1
# EXPECTED: 1 file changed, 6 insertions(+), 6 deletions(-)

# 7. No known-bad LiteLLM anywhere.
for c in litellm aria-api aria-engine aria-brain; do docker exec "$c" python -c \
 "import importlib.metadata as m,glob,sysconfig;print('$c',m.version('litellm'),len(glob.glob(sysconfig.get_paths()['purelib']+'/litellm_init.pth')))"; done
# EXPECTED:
# litellm 1.81.12 0
# aria-api 1.82.0 0
# aria-engine 1.82.0 0
# aria-brain 1.82.0 0
```

Checks 1, 3, 4 and 7 were run during this review and returned the expected output. Checks 2 and 5 were confirmed by piping the edited text to `docker compose -f -` without writing a file. Check 6 has not been run because nothing was edited.

Part B acceptance, per row, in the isolated project only: the service reaches `healthy`, the row's listed functional check passes, and `docker compose -p brain ps` on production still shows the same ten containers with unchanged start times.

## Prompt for Agent

You are executing S-103 Part A1 only, on the production Mac Mini, in `/Users/najia/aria`. Part A2 and Part B need separate written approval from the owner; do not start them.

**Read first**
* `aria_souvenirs/aria_v3_131226/sprint/E12-S103-images.md`, all of it.
* `stacks/brain/docker-compose.yml` lines 1-5, 26-30, 125-129, 144-148, 167-171, 226-230, 606-610.
* `aria_souvenirs/aria_v3_131226/sprint/RECOVERY-2026-12-13.md` for the current hold on production changes.

**Steps**
1. Run Verification 1, 3 and 4. Stop and report if any output differs; a different local digest means the host changed after this review.
2. Edit exactly six lines in `stacks/brain/docker-compose.yml` (4, 29, 147, 170, 229, 609) using the Part A1 BEFORE/AFTER blocks. Change nothing else, including comments and line 128.
3. Run Verification 2, 5 and 6.
4. Run `docker compose -p brain --project-directory stacks/brain -f stacks/brain/docker-compose.yml --dry-run up -d` and record which services it would recreate. Do **not** run it without `--dry-run`.
5. Run Verification 4 and 7 again to confirm nothing running changed.
6. Report the dry-run result to the owner and wait. The owner schedules the real `up -d`.

**Constraints**
* No `docker pull`, `docker compose pull`, `up`, `down`, `restart`, `build`, or image removal.
* Never read, print or edit `.env`; never run `docker compose config` without `--images` (constraint 2).
* No application code, `models.yaml`, `aria_memories/` or `aria_mind/soul/` changes (constraints 1, 3, 5, 6).
* No git commit unless the owner asks.
* Any upgrade testing happens only in an isolated compose project with separate volumes (constraint 4).

**Verification to run after completion:** 2, 3, 4, 5, 6, 7 above, each matching its EXPECTED output.

## Sources

Queried 2026-12-13.

* LiteLLM incident and verified-clean lists: https://docs.litellm.ai/blog/security-update-march-2026 and https://github.com/BerriAI/litellm-docs/blob/main/blog/security_update_march_2026/index.md
* LiteLLM CVE-2026-42208: https://docs.litellm.ai/blog/cve-2026-42208-litellm-proxy-sql-injection and https://github.com/advisories/GHSA-r75f-5x8p-qvmc
* LiteLLM CVE-2026-49468: https://github.com/advisories/GHSA-4xpc-pv4p-pm3w
* LiteLLM LTS line: https://docs.litellm.ai/release_notes/v1.108.27/v1-108-27; releases: https://github.com/BerriAI/litellm/releases; PyPI index: https://pypi.org/pypi/litellm/json
* Advisory counts per version (LiteLLM, Traefik, pgAdmin, Prometheus, Grafana, Jaeger, installed Python packages): OSV API, https://api.osv.dev/v1/query
* Traefik support lines: https://endoflife.date/traefik; releases: https://github.com/traefik/traefik/releases; advisories: https://github.com/traefik/traefik/security/advisories
* docker-socket-proxy CVE-2026-78122: https://github.com/advisories/ghsa-gxmj-gjp2-h2mv; open fix: https://github.com/Tecnativa/docker-socket-proxy/pull/183; tag deprecation: https://github.com/Tecnativa/docker-socket-proxy/releases
* browserless CVE-2026-92811: https://www.sentinelone.com/vulnerability-database/cve-2026-92811/; releases: https://github.com/browserless/browserless/releases
* pgvector changelog: https://github.com/pgvector/pgvector/blob/master/CHANGELOG.md; tag history: https://hub.docker.com/r/pgvector/pgvector/tags
* Grafana: https://endoflife.date/grafana; https://grafana.com/blog/grafana-security-release-medium-and-high-severity-security-fixes-for-cve-2025-4123-and-cve-2025-3580/; https://grafana.com/blog/grafana-security-release-medium-and-high-severity-fixes-for-cve-2025-6197-and-cve-2025-6023/
* pgAdmin: https://www.pgadmin.org/security/; tags: https://hub.docker.com/r/dpage/pgadmin4/tags
* Jaeger v1 end of life: https://www.jaegertracing.io/download/ and https://github.com/jaegertracing/jaeger/issues/6321
* Prometheus, Alpine, Python, PostgreSQL support dates: https://endoflife.date/prometheus, https://endoflife.date/alpine-linux, https://endoflife.date/python, https://endoflife.date/postgresql
* torproxy staleness: https://hub.docker.com/r/dperson/torproxy/tags and https://github.com/dperson/torproxy
* Registry digests: manifest HEAD requests to `registry-1.docker.io` and `ghcr.io`, no pull.
