---
name: aria-performance
description: Log and query Aria's performance reviews and self-assessments.
metadata: {"aria": {"emoji": "📊", "requires": {"env": ["DATABASE_URL"]}}}
---

# aria-performance

Log and query Aria's performance reviews, self-assessments, and improvement tracking.

## Usage

```tool
performance__<function>(<json_args>)
```

## Functions

### perf_log
Log a performance review entry.

```tool
# (no registered tool "performance__perf_log" - callable names are in `tools` returned by skill_guide__read)
```

### perf_list
Get performance history.

```tool
# (no registered tool "performance__perf_list" - callable names are in `tools` returned by skill_guide__read)
```

### perf_stats
Get performance trends and statistics.

```tool
# (no registered tool "performance__perf_stats" - callable names are in `tools` returned by skill_guide__read)
```

## API Endpoint

- `GET /performance` - List performance logs
- `POST /performance` - Create performance entry

## Database Schema

**performance_log:**
| Column | Type | Description |
|--------|------|-------------|
| id | SERIAL | Primary key |
| period | TEXT | Review period |
| score | NUMERIC | Performance score |
| summary | TEXT | Summary text |
| strengths | JSONB | Strengths array |
| improvements | JSONB | Improvements array |
| metadata | JSONB | Additional data |
| created_at | TIMESTAMP | Creation time |
