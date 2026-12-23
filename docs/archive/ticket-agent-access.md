> A record, not maintained: a plan for one operation on the maintainer's system, December 2026. What is true today: [the map](../index.md).

# Ticket skill access: propagation plan

The seven declarations in `aria_mind/AGENTS.md` seed new rows. They do **not**
add `tickets` to existing app-managed rows: the normal sync skips their skills,
and with auto-wiring enabled it also preserves skills on other existing rows.
The chat and streaming tool filters read the stored `agent_state.skills`, not
the declarations. Do not use forced sync or disable auto-wiring to propagate
this change: either can overwrite other configuration or skills.

This is a plan for a later coordinated operation, **not an authorization to
deploy or update production**:

1. Review and approve the release and the operator's backup and rollback plan.
   Quiesce skill/configuration writers through preflight, update and verification.
   Re-read all agent rows, including skills, focus, isolation, exclusions and
   `app_managed`; the earlier inspection is not a current snapshot. Stop if a
   selected row is missing, isolated, excludes `tickets`, or is no longer
   app-managed, or if any list/metadata needed for comparison is invalid.
2. With the exact release's manifests, registry, settings and skill cap, simulate
   the complete startup sync and auto-wire against those snapshots, including
   the isolated publisher. For the seven selected rows, simulate adding only
   `tickets` to each current skill list before wiring. Require each resulting
   skill set to equal its snapshot plus `tickets`; require every other row's
   skill set and isolation to remain unchanged, including publisher. Stop on
   any trimming, exclusion, unexpected addition or removal. Counts of 12–24
   alone do not prove this: affinity, dependencies and the configured cap matter.
3. Under a transaction/locking or equivalent concurrency control, recheck the
   snapshots and append `tickets` idempotently to only those seven current
   lists; preserve every other column. Abort on any mismatch. Do not replace a
   list with the markdown declaration. This update has **not** been executed.
4. Coordinate the approved release using `docs/operations/deploy.md`. Repeat the
   preflight if rows, manifests or settings change before startup. Verify stored
   lists, exclusions and publisher against the snapshots after startup, and that
   new turns for the seven offer ticket tools. Stop and use the approved
   rollback plan if verification fails; existing turns can retain their filter.

Until the snapshot, simulation, concurrency controls and release are reviewed,
there is no verified production propagation procedure for the current state.
