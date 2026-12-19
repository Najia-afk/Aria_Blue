```skill
---
name: aria-pattern-recognition
description: "🔍 Behavioral pattern detection in memory streams"
metadata: {"aria": {"emoji": "🔍"}}
---

# aria-pattern-recognition

Her tools over the findings store. Detection reads tables, so it runs in the API
(`POST /analysis/patterns/detect`, through `api_client`); what it finds is kept in
`aria_data.pattern_findings`, one finding per kind and subject, and is no semantic memory.

## Kinds of finding

| Kind | What it counts, over the last 30 days |
|------|----------------------------------------|
| `ticket_blocked` | Tickets of one kind moved to a blocked state |
| `ticket_reopened` | Tickets of one kind closed and then opened again |
| `ticket_title_repeated` | A ticket title that was made again |
| `job_failure` | A scheduled job that failed again with the same error |
| `tool_failure` | A tool that failed repeatedly for one agent |
| `knowledge_gap` | A search or read tool that answered no rows repeatedly for one agent |
| `topic_recurrence` | A subject that recurs in the memories, the words of job names and activity actions left out |

## Usage

```bash
# Run full pattern detection (auto-fetches memories if empty)
pattern_recognition__detect_patterns({})

# With explicit memories and confidence threshold
pattern_recognition__detect_patterns({"min_confidence": 0.5})

# Get recurring topics
pattern_recognition__get_recurring({"min_frequency": 0.3})

# Get emerging interests
pattern_recognition__get_emerging({"min_growth_rate": 2.0})

# Check detection stats
pattern_recognition__get_pattern_stats({})
```

## Functions

### detect_patterns
Asks the API to detect (POST /analysis/patterns/detect). The API reads the tickets and their
events, the runs of jobs, the tool calls and the memories of the last 30 days and keeps what
recurs in the findings store (aria_data.pattern_findings), one finding per kind and subject.
Nothing is written to semantic memory. Kinds: `ticket_blocked`, `ticket_reopened`,
`ticket_title_repeated`, `job_failure`, `tool_failure`, `knowledge_gap`, `topic_recurrence`.
Confidence = support / (support + minimum support); the trend compares the two halves of the period.

### get_recurring
Reads the store: the findings that recur at least `min_frequency` times a day.

### get_emerging
Reads the store: the findings whose later half of the period holds `min_growth_rate` times the
events of the earlier half, and the new ones.

### get_pattern_stats
Reads the store: findings by kind and by trend, and when detection last ran.

## Web Dashboard

Available at `/patterns` in the Aria web UI: the findings ranked by how often they recur, with
their trend and links to the tickets or events behind them.

## Dependencies
- `api_client` (the detect route and the findings store)
```
