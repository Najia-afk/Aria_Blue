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

### log_review
Store a review: what went well, what failed, what to improve. The weekly summary job calls it once a week.

```tool
performance__log_review({"period": "2026-12-21", "successes": ["..."], "failures": ["..."], "improvements": ["..."]})
```

### get_reviews
The newest reviews.

```tool
performance__get_reviews({"limit": 1})
```

### get_improvement_summary
The improvements named most often across the reviews.

```tool
performance__get_improvement_summary({})
```

### get_metrics
Calls, failures and times of this skill itself.

```tool
performance__get_metrics({})
```

## API Endpoint

- `GET /performance` - List performance logs
- `POST /performance` - Create performance entry

## Database Schema

Table `aria_data.performance_log`: `review_period`, `successes`, `failures`, `improvements` (text, one item per line), `created_at`.
The page is Operations ▸ Health ▸ Self-reviews.
