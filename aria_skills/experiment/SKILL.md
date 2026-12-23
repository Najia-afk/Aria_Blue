# aria-experiment

Support level: advanced compatibility (specialist use)

Keep an experiment: what you expect, what you measured, what came out.

## When it is worth it
When you can say beforehand what result would prove you wrong. Without that, a note or a ticket does the same.

## One way to use it
1. `create_experiment` with a `name` and a `hypothesis`. It becomes a ticket.
2. `log_metrics` with what was really measured.
3. `complete_experiment` with the `conclusion`: its ticket is done. "It did not hold" is a result.

When it came from a brainstorm, `brainstorm__follow_idea` with that ticket links the two.

## What is kept
- Experiments are kept in a file and in activity rows. A registered model is kept in memory until the API restarts;
  `promote_model` changes a note and deploys nothing.
- Other tools: `compare_experiments` (one metric), `register_model`.
