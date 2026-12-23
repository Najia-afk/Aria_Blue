# How a development session works

For a person or a coding assistant who changes this repository. The rules themselves are the hard constraints of [PO_SCRUM_SPRINT.md](PO_SCRUM_SPRINT.md).

1. **Read first.** Look at the code and the documents before you plan. Take facts from their owner, named at the top of [the map](../docs/index.md).
2. **Plan** when a task has more than a few steps. When something goes wrong, stop and plan again.
3. **Find the real cause.** Change only what is needed, in the simplest way.
4. **Look at what she already knows.** Aria's logs and tickets often name the cause: `docker logs aria-engine --tail=100`, and the page System health. When a session may write to her: [working-with-aria.md](sprint/working-with-aria.md).
5. **Prove that it works.** Run the tests of the parts you changed, look at the result, and say what you did not test.
6. **Write down what you learned** in [tasks/lessons.md](../tasks/lessons.md), under its theme.

**Security in every change:** no secret in git, no text from outside that is trusted without a check, no new right that is not needed, exact versions for new packages.
