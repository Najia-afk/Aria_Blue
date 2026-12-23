# aria-fact-check

Support level: advanced compatibility (specialist use)

Keep claims and your verdicts on them. The skill opens no page and looks nothing up: reading the sources is your part.

## When it is worth it
When a text you will rely on or publish states something you have not seen yourself.

## One way to use it
1. `extract_claims` lists the sentences that state something. Only the first one becomes a ticket.
2. Read the sources (the browser skill).
3. `assess_claim` with the `verdict`, the `evidence` with its addresses and your `confidence`: its ticket is done.

`quick_check` only looks at the words of a sentence (numbers, "always", "never"); it does not say whether it is true.
`compare_sources` counts what you tell it. Claims live in memory until the API restarts, so assess a claim soon.
