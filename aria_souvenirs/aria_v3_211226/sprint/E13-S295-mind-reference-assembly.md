# E13-S295: Correct the generated mind-file assembly reference
**Epic:** E13 — documentation accuracy | **Priority:** P2 | **Points:** 2

**Status:** Fix integrated in the isolated review branch; not deployed.

## Historical problem and resolution

The original reference claimed each declared mind-file list was carried whole
and in list order and called checkout file sizes the size on every turn. Those
statements overlooked database-selected lists, priority ordering, optional
deferred reference sections and instance overlays.

The isolated correction changes the generator and its generated reference,
distinguishing declarations and checkout sizes from a running agent's prompt.
It does not change prompt assembly, identity or tools. The historical proposal
was a documentation correction, not proof of any live agent's configuration.

## Verification and limits

Check `scripts/generate_reference_docs.py --check` and the semantic assertions
in `tests/unit/test_reference_docs.py`: freshness alone can reproduce a false
statement. Check the full generated diff before accepting changes. No
deployment or runtime prompt verification follows from these checks.

## Constraints

| Rule | Evaluation |
|---|---|
| 0 | No runtime behavior or tool change. |
| 1 | Documentation generator only. |
| 2 | No secret access. |
| 3 | No model selection change. |
| 4 | Isolated Compose acceptance remains a release gate. |
| 5 | No Aria runtime writes. |
| 6 | No soul changes. |
| 7 | No new dependency. |
| 8 | Correct the generator rather than hand-editing generated output. |
| 9 | No persistent store added. |
| 10 | No model call added. |
