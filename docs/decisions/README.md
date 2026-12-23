# Decisions

What the owner decided, written down once: one short dated record for each decision, numbered as the hard constraints of the sprint prompt are numbered. A record is not rewritten after its date; a later decision gets its own record, which names the one it replaces.

| No. | Decision | Date | Status |
|---|---|---|---|
| 0 | [Aria is autonomous and stays autonomous](0000-aria-is-autonomous-and-stays-autonomous.md) | 2026-12-18 | in force |
| 7 | [Open source and free, commercial use possible](0007-open-source-and-free-commercial-use-possible.md) | 2026-12-18 | in force |
| 8 | [Modular, one source of truth, nothing hardcoded](0008-modular-one-source-of-truth-nothing-hardcoded.md) | 2026-12-18 | in force |
| 9 | [Every store states its retention and clean-up](0009-every-store-states-its-retention-and-clean-up.md) | 2026-12-18 | in force |
| 10 | [Every model call goes through the LiteLLM proxy](0010-every-model-call-goes-through-the-litellm-proxy.md) | 2026-12-18 | in force |
| 11 | [Aria is published under Apache-2.0](0011-aria-is-published-under-apache-2-0.md) | 2026-12-23 | in force |

Numbers 1 to 6 are the six constraints on the data path, secrets, model names, Docker, the writable path and the soul. They are older than this folder: their text is in the sprint prompt, [`prompts/PO_SCRUM_SPRINT.md`](../../prompts/PO_SCRUM_SPRINT.md) ("Hard Constraints"), which also carries the short form of the records above. `tests/unit/test_document_guards.py` holds each record to the title the prompt gives its rule.

## Writing a record

Take the shape of an existing one: the title with its number, the date, the status, who decided, the decision in the owner's words, what it asks of a change. Half a page. Then add its row to the table above and to [the map](../index.md).
